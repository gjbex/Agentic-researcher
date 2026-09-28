"""M4 WP7 reviewed-specification installation and shared binding admission."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from io import StringIO
from pathlib import Path

from agentic_researcher.adapters.filesystem.specification_onboarding import (
    SpecificationFilesystemEffectExecutor,
)
from agentic_researcher.application import ProvisioningPlanDocument
from agentic_researcher.domain import raw_octets_digest
from agentic_researcher.interfaces.cli.main import main
from agentic_researcher.ports import framework_failure
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
EXPERIMENT_ID = "local-mesh-convergence"


def _sources(tmp_path: Path, project: Path) -> tuple[Path, Path]:
    data = project / "data" / "analytic-reference.json"
    data.write_bytes(ANALYTIC_REFERENCE_BYTES)
    installed = project / "research" / "studies" / STUDY_ID
    study_text = (installed / "study.toml").read_text(encoding="utf-8")
    study_text = (
        study_text.replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            "\n".join(
                (
                    'identity = "generated deterministically from cos(x) at the declared evaluation points"',
                    "",
                    "[datasets.binding]",
                    "schema_version = 1",
                    'kind = "regular-file"',
                    'logical_path = "data/analytic-reference.json"',
                    'backend_id = "local-results"',
                    f'sha256 = "{raw_octets_digest(ANALYTIC_REFERENCE_BYTES)}"',
                    f"size_bytes = {len(ANALYTIC_REFERENCE_BYTES)}",
                    "",
                    "[datasets.binding.locator]",
                    'kind = "file"',
                    'path = "data/analytic-reference.json"',
                )
            ),
            1,
        )
        .replace(
            f'id = "{EXPERIMENT_ID}"\nrevision = 1',
            f'id = "{EXPERIMENT_ID}"\nrevision = 2',
            1,
        )
    )
    experiment_text = (
        (installed / "experiments" / f"{EXPERIMENT_ID}.toml")
        .read_text(encoding="utf-8")
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 1", "revision = 2", 1)
    )
    study_source = tmp_path / "reviewed-study.toml"
    experiment_source = tmp_path / "reviewed-experiment.toml"
    study_source.write_text(study_text, encoding="utf-8")
    experiment_source.write_text(experiment_text, encoding="utf-8")
    shutil.rmtree(installed)
    return study_source, experiment_source


def _invoke(*arguments: str) -> tuple[int, dict[str, object]]:
    output = StringIO()
    status = main(arguments, stdout=output, stderr=StringIO())
    return status, json.loads(output.getvalue())


def _execute(
    project: Path,
    operation: tuple[str, str],
    plan: ProvisioningPlanDocument,
    plan_path: Path,
    key: str,
) -> tuple[int, dict[str, object]]:
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    return _invoke(
        "--project",
        str(project),
        "--json",
        *operation,
        "--plan",
        plan_path.name,
        "--approve-plan",
        plan.plan_digest,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        key,
    )


def test_cli_installs_exact_study_and_experiment_and_replays(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, project)
    study_source, experiment_source = _sources(tmp_path, project)

    human = StringIO()
    assert (
        main(
            (
                "--project",
                str(project),
                "study",
                "add",
                "--source",
                str(study_source),
                "--actor",
                "researcher:test",
                "--preview",
            ),
            stdout=human,
            stderr=StringIO(),
        )
        == 0
    )
    assert "study.add preview" in human.getvalue()
    assert not (project / "research" / "studies" / STUDY_ID).exists()

    status, preview_value = _invoke(
        "--project",
        str(project),
        "--json",
        "study",
        "add",
        "--source",
        str(study_source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, preview_value
    study_plan = ProvisioningPlanDocument.model_validate(preview_value)
    assert [item.status for item in study_plan.plan.readiness] == ["ready"] * 5
    status, installed = _execute(
        project, ("study", "add"), study_plan, tmp_path / "study-plan.json", "study-add"
    )
    assert status == 0, installed
    assert installed["status"] == "completed"
    installed_study = project / "research" / "studies" / STUDY_ID / "study.toml"
    assert installed_study.read_bytes() == study_source.read_bytes()

    status, replayed = _execute(
        project, ("study", "add"), study_plan, tmp_path / "study-plan.json", "study-add"
    )
    assert status == 0, replayed
    assert replayed["status"] == "replayed"
    assert replayed["manifest"] == installed["manifest"]

    status, preview_value = _invoke(
        "--project",
        str(project),
        "--json",
        "experiment",
        "add",
        "--study",
        STUDY_ID,
        "--source",
        str(experiment_source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, preview_value
    experiment_plan = ProvisioningPlanDocument.model_validate(preview_value)
    assert [item.status for item in experiment_plan.plan.readiness] == ["ready"] * 5
    status, installed = _execute(
        project,
        ("experiment", "add"),
        experiment_plan,
        tmp_path / "experiment-plan.json",
        "experiment-add",
    )
    assert status == 0, installed
    assert installed["status"] == "completed"
    target = (
        project
        / "research"
        / "studies"
        / STUDY_ID
        / "experiments"
        / f"{EXPERIMENT_ID}.toml"
    )
    assert target.read_bytes() == experiment_source.read_bytes()

    human = StringIO()
    assert (
        main(
            (
                "--project",
                str(project),
                "experiment",
                "add",
                "--plan",
                "experiment-plan.json",
                "--approve-plan",
                experiment_plan.plan_digest,
                "--actor",
                "researcher:test",
                "--idempotency-key",
                "experiment-add",
            ),
            stdout=human,
            stderr=StringIO(),
        )
        == 0
    )
    assert "Experiment installation: replayed" in human.getvalue()


def test_preview_blocks_stale_binding_and_execution_rechecks_source(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, project)
    study_source, _ = _sources(tmp_path, project)

    (project / "data" / "analytic-reference.json").write_bytes(b"stale")
    status, blocked = _invoke(
        "--project",
        str(project),
        "--json",
        "study",
        "add",
        "--source",
        str(study_source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, blocked
    assert blocked["plan"]["readiness"][3]["status"] == "blocked"

    (project / "data" / "analytic-reference.json").write_bytes(ANALYTIC_REFERENCE_BYTES)
    status, preview_value = _invoke(
        "--project",
        str(project),
        "--json",
        "study",
        "add",
        "--source",
        str(study_source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0
    plan = ProvisioningPlanDocument.model_validate(preview_value)
    study_source.write_text(
        study_source.read_text() + "\n# changed\n", encoding="utf-8"
    )
    status, failure = _execute(
        project, ("study", "add"), plan, tmp_path / "stale-plan.json", "stale-source"
    )
    assert status == 3, failure
    assert failure["error"]["code"] == "reference.stale"
    assert not (project / "research" / "studies" / STUDY_ID / "study.toml").exists()


def test_study_installation_recovers_after_directory_checkpoint(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, project)
    study_source, _ = _sources(tmp_path, project)
    status, preview_value = _invoke(
        "--project",
        str(project),
        "--json",
        "study",
        "add",
        "--source",
        str(study_source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, preview_value
    plan = ProvisioningPlanDocument.model_validate(preview_value)
    plan_path = tmp_path / "recovery-plan.json"

    original = SpecificationFilesystemEffectExecutor.apply
    injected = False

    def fail_document_once(self, effect, *, context):
        nonlocal injected
        if effect.effect_id == "specification.document" and not injected:
            injected = True
            raise framework_failure(
                "storage.write-failed",
                "Injected failure after the directory checkpoint.",
                context=context,
                retry="safe",
                effect="partial",
            )
        return original(self, effect, context=context)

    monkeypatch.setattr(
        SpecificationFilesystemEffectExecutor, "apply", fail_document_once
    )
    status, failure = _execute(
        project,
        ("study", "add"),
        plan,
        plan_path,
        "recover-study-add",
    )
    assert status == 8, failure
    target = project / "research" / "studies" / STUDY_ID / "study.toml"
    assert target.parent.is_dir()
    assert not target.exists()

    monkeypatch.setattr(SpecificationFilesystemEffectExecutor, "apply", original)
    status, recovered = _execute(
        project,
        ("study", "add"),
        plan,
        plan_path,
        "recover-study-add",
    )
    assert status == 0, recovered
    assert recovered["status"] == "completed"
    assert target.read_bytes() == study_source.read_bytes()


def test_incomplete_generated_template_is_rejected_with_typed_diagnostic(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, project)
    source = project / "research" / "templates" / "study-v2.toml"
    if not source.exists():
        source = tmp_path / "incomplete.toml"
        source.write_text(
            'schema_version = 2\nid = "todo"\ndraft_incomplete = true\n',
            encoding="utf-8",
        )
    status, failure = _invoke(
        "--project",
        str(project),
        "--json",
        "study",
        "add",
        "--source",
        str(source),
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 2
    assert failure["error"]["code"] == "input.invalid"


def test_doctor_final_readiness_uses_experiment_plan_admission(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, project)
    study_source, experiment_source = _sources(tmp_path, project)
    study_root = project / "research" / "studies" / STUDY_ID
    (study_root / "experiments").mkdir(parents=True)
    (study_root / "study.toml").write_bytes(study_source.read_bytes())
    (study_root / "experiments" / f"{EXPERIMENT_ID}.toml").write_bytes(
        experiment_source.read_bytes()
    )
    (project / "pyproject.toml").write_text(
        "[project]\nname = 'fixture'\n", encoding="utf-8"
    )
    (project / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    owner = project / "results" / "records" / "00000000-0000-4000-8000-000000000001"
    owner.mkdir(parents=True)
    subprocess.run(("git", "init", "--quiet"), cwd=project, check=True)
    subprocess.run(("git", "config", "user.name", "WP7 test"), cwd=project, check=True)
    subprocess.run(
        ("git", "config", "user.email", "wp7@example.invalid"),
        cwd=project,
        check=True,
    )
    subprocess.run(
        ("git", "config", "commit.gpgsign", "false"), cwd=project, check=True
    )
    subprocess.run(("git", "add", "."), cwd=project, check=True)
    subprocess.run(
        ("git", "commit", "--quiet", "-m", "WP7 fixture"),
        cwd=project,
        check=True,
    )

    executable = Path(sys.executable).resolve(strict=True)
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp7-local"',
                "",
                "[[projects]]",
                'project_uid = "00000000-0000-4000-8000-000000000001"',
                "approval_rules = []",
                "",
                "[[projects.executables]]",
                'id = "python"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{raw_octets_digest(executable.read_bytes())}"',
                "",
            )
        ),
        encoding="utf-8",
    )

    common = (
        "--project",
        str(project),
        "--site-config",
        str(site),
        "--json",
    )
    status, report = _invoke(
        *common,
        "project",
        "doctor",
        "--study",
        STUDY_ID,
        "--experiment",
        EXPERIMENT_ID,
    )
    assert status == 0, report
    assert report["status"] == "ready", json.dumps(report, indent=2)
    assert report["findings"][-1] == {
        "code": "project.execution",
        "status": "ready",
        "message": "The selected Experiment is admitted by experiment plan.",
        "remedy": None,
        "reference": None,
    }

    status, plan = _invoke(
        *common,
        "experiment",
        "plan",
        "--study",
        STUDY_ID,
        "--experiment",
        EXPERIMENT_ID,
    )
    assert status == 0, plan
    assert all(item["status"] == "ready" for item in plan["readiness"])

"""M5 WP6 linked-reproduction and provenance-audit skill contracts."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import (
    ProjectInspection,
    ProjectReadinessReport,
    ReproductionPreview,
    RunReproductionResult,
    RunStatusView,
    RunSubmissionResult,
    SpecificationValidationReport,
    StudyEvidenceView,
)
from agentic_researcher.domain import FrameworkError
from agentic_researcher.schema_registry import PUBLIC_SCHEMAS
from scripts.check_skills import OPERATION_CONTRACTS, SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
SATISFIED = "local-mesh-convergence"
ACTOR = "researcher:skill-test"
SKILL_OPERATIONS = {
    "reproduce-result": {"run.status", "run.reproduce", "run.compare"},
    "audit-experiment-provenance": {
        "project.inspect",
        "project.doctor",
        "study.validate",
        "experiment.validate",
        "study.get",
        "run.status",
    },
}


def _packages(disposable_skill_root: Path) -> dict[str, SkillPackage]:
    result = validate_skill_root(disposable_skill_root)
    assert result.failures == ()
    return {package.name: package for package in result.packages}


def _operations(package: SkillPackage) -> dict[str, dict[str, object]]:
    operations = package.binding["operations"]
    assert isinstance(operations, list)
    return {entry["operation"]: entry for entry in operations}


def _invoke(
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (str(COMMAND), *arguments),
        cwd=cwd,
        env=environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
    )


def _argv(entry: dict[str, object], **substitutions: str) -> tuple[str, ...]:
    raw = entry["argv"]
    assert isinstance(raw, list)
    values = {"agentic-researcher": str(COMMAND), **substitutions}
    result = tuple(values.get(str(item), str(item)) for item in raw)
    assert not any(item.startswith("<") and item.endswith(">") for item in result)
    return result


def _document(completed: subprocess.CompletedProcess[str], model):
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    return model.model_validate_json(completed.stdout)


def _submit(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    experiment: str,
    key: str,
    cwd: Path,
    environment: dict[str, str],
) -> tuple[subprocess.CompletedProcess[str], RunSubmissionResult]:
    arguments = _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<study-slug>": STUDY,
            "<experiment-slug>": experiment,
            "<researcher-actor>": ACTOR,
            "<caller-idempotency-key>": key,
        },
    )
    assert arguments[-1] == "--preview"
    preview = _invoke(arguments[1:], cwd=cwd, environment=environment)
    assert preview.returncode == 0, (preview.stdout, preview.stderr)
    completed = _invoke(arguments[1:-1], cwd=cwd, environment=environment)
    return completed, _document(completed, RunSubmissionResult)


def _selection(result: RunSubmissionResult, path: Path) -> Path:
    path.write_text(result.selection.model_dump_json(), encoding="utf-8")
    return path


def _reproduce_arguments(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    source: Path,
    key: str,
    preview: bool,
) -> tuple[str, ...]:
    arguments = _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<source-evidence-selection-file>": source.name,
            "<researcher-actor>": ACTOR,
            "<caller-idempotency-key>": key,
        },
    )
    assert arguments[-1] == "--preview"
    return arguments if preview else arguments[:-1]


def _remove_output(project: Path, name: str) -> None:
    path = project / "results" / name
    if path.exists():
        path.unlink()


def _generated_snapshot(project: Path) -> tuple[tuple[str, str], ...]:
    roots = (project / ".research", project / "results")
    return tuple(
        (
            path.relative_to(project).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for root in roots
        if root.exists()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    )


def test_wp6_skill_operations_match_public_installed_contracts(
    disposable_skill_root: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    schema_titles = {item.root_type.__name__ for item in PUBLIC_SCHEMAS}

    for skill_name, expected in SKILL_OPERATIONS.items():
        package = packages[skill_name]
        operations = _operations(package)
        assert set(operations) == expected
        assert package.binding["preflight"]["missing-information"] == (
            "stop-before-invocation"
        )
        assert package.binding["preflight"]["missing-authority"] == (
            "stop-before-mutation"
        )
        for operation, entry in operations.items():
            contract = OPERATION_CONTRACTS[operation]
            completed = _invoke(
                (*contract.command, "--help"),
                cwd=tmp_path,
                environment=isolated_cli_environment,
            )
            assert completed.returncode == 0
            assert completed.stdout.startswith(
                f"usage: agentic-researcher {' '.join(contract.command)}"
            )
            assert completed.stderr == ""
            assert tuple(entry["request-models"]) == contract.request_models
            assert tuple(entry["result-models"]) == contract.result_models
            assert (
                set(contract.request_models + contract.result_models) <= schema_titles
            )
            assert entry["effect"] == contract.effect
            assert entry["policy-action"] == contract.policy_action
            assert entry["approval"] == contract.approval
            assert entry["error-model"] == "FrameworkError"
            assert 0 in entry["exits"]

    reproduce = _operations(packages["reproduce-result"])
    audit = _operations(packages["audit-experiment-provenance"])
    assert reproduce["run.reproduce"]["argv"][-1] == "--preview"
    assert "--allow-environment-change" not in reproduce["run.reproduce"]["argv"]
    assert reproduce["run.compare"]["argv"][-1] == "--preview"
    assert 9 in reproduce["run.reproduce"]["exits"]
    assert 10 in reproduce["run.reproduce"]["exits"]
    assert all(entry["effect"] == "read-only" for entry in audit.values())
    assert all("--actor" not in entry["argv"] for entry in audit.values())


def test_reproduction_skill_creates_exact_distinct_linked_run_and_replays(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    reproduce = _operations(packages["reproduce-result"])
    source_process, source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        experiment=SATISFIED,
        key="m5-wp6-exact-source",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert source_process.returncode == 0
    source_file = _selection(source, tmp_path / "exact-source.json")
    _remove_output(skill_project, "local-metrics.json")

    status_arguments = _argv(
        reproduce["run.status"],
        **{
            "<project-directory>": str(skill_project),
            "<site-config-file>": str(skill_site_config),
            "<source-run-uuid>": source.selection.run.id,
        },
    )
    status_process = _invoke(
        status_arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert status_process.returncode == 0
    status = _document(status_process, RunStatusView)
    assert status.selected_snapshot is None
    assert source.selection.attempt in status.finalized_attempts
    assert source.selection.manifest in status.manifests

    arguments = _reproduce_arguments(
        reproduce["run.reproduce"],
        project=skill_project,
        site=skill_site_config,
        source=source_file,
        key="m5-wp6-exact-reproduction",
        preview=True,
    )
    before = tuple(skill_project.rglob("run/*.json"))
    preview_process = _invoke(
        arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert preview_process.returncode == 0
    preview = _document(preview_process, ReproductionPreview)
    assert preview.source == source.selection
    assert preview.allow_environment_change is False
    assert all(item.status == "ready" for item in preview.identity_findings)
    assert tuple(skill_project.rglob("run/*.json")) == before

    first_process = _invoke(
        arguments[1:-1], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert first_process.returncode == 0
    first = _document(first_process, RunReproductionResult)
    replay_process = _invoke(
        arguments[1:-1], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert replay_process.returncode == 0
    replay = _document(replay_process, RunReproductionResult)
    assert replay == first
    assert first.source == source.selection
    assert first.reproduced.selection.run != source.selection.run
    assert first.reproduced.outcome == "satisfied"
    assert first.environment_changes == ()
    assert first.comparison is not None
    assert len(tuple(skill_project.rglob("run/*.json"))) == len(before) + 1


def test_reproduction_skill_preserves_unsatisfied_and_rejects_failed_source(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    reproduce = _operations(packages["reproduce-result"])["run.reproduce"]

    unsatisfied_process, unsatisfied = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        experiment="local-failing-validation",
        key="m5-wp6-unsatisfied-source",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert unsatisfied_process.returncode == 10
    unsatisfied_file = _selection(unsatisfied, tmp_path / "unsatisfied-source.json")
    _remove_output(skill_project, "local-invalid-metrics.json")
    arguments = _reproduce_arguments(
        reproduce,
        project=skill_project,
        site=skill_site_config,
        source=unsatisfied_file,
        key="m5-wp6-unsatisfied-reproduction",
        preview=True,
    )
    preview_process = _invoke(
        arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert preview_process.returncode == 0
    assert all(
        item.status == "ready"
        for item in _document(preview_process, ReproductionPreview).identity_findings
    )
    completed = _invoke(
        arguments[1:-1], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert completed.returncode == 10
    result = _document(completed, RunReproductionResult)
    assert result.reproduced.outcome == "checks-unsatisfied"
    assert result.reproduced.run_state == "verified"
    assert result.comparison is not None

    _remove_output(skill_project, "local-invalid-metrics.json")
    failed_process, failed = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        experiment="local-process-failure",
        key="m5-wp6-process-failed-source",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert failed_process.returncode == 9
    failed_file = _selection(failed, tmp_path / "failed-source.json")
    before = tuple(skill_project.rglob("run/*.json"))
    failed_preview = _invoke(
        _reproduce_arguments(
            reproduce,
            project=skill_project,
            site=skill_site_config,
            source=failed_file,
            key="m5-wp6-process-failed-reproduction",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert failed_preview.returncode == 7
    error = _document(failed_preview, FrameworkError)
    assert error.error.code == "integrity.incomplete-inventory"
    assert error.error.effect == "none"
    assert tuple(skill_project.rglob("run/*.json")) == before


def test_reproduction_skill_stops_on_non_environment_identity_change(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    reproduce = _operations(packages["reproduce-result"])["run.reproduce"]
    source_process, source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        experiment=SATISFIED,
        key="m5-wp6-blocked-source",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert source_process.returncode == 0
    source_file = _selection(source, tmp_path / "blocked-source.json")
    _remove_output(skill_project, "local-metrics.json")
    readme = skill_project / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8") + "\nChanged after source execution.\n",
        encoding="utf-8",
    )

    before = tuple(skill_project.rglob("run/*.json"))
    process = _invoke(
        _reproduce_arguments(
            reproduce,
            project=skill_project,
            site=skill_site_config,
            source=source_file,
            key="m5-wp6-blocked-reproduction",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert process.returncode == 0
    preview = _document(process, ReproductionPreview)
    code = next(
        item for item in preview.identity_findings if item.code == "reproduction.code"
    )
    assert code.status == "blocked"
    assert tuple(skill_project.rglob("run/*.json")) == before


def test_provenance_audit_reports_missing_and_mutable_findings_without_mutation(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    audit = _operations(packages["audit-experiment-provenance"])
    source_process, source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        experiment=SATISFIED,
        key="m5-wp6-audit-source",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert source_process.returncode == 0
    selection = _selection(source, tmp_path / "audit-source.json")
    input_path = skill_project / "data/analytic-reference.json"
    input_path.write_bytes(input_path.read_bytes() + b"\n")
    before = _generated_snapshot(skill_project)

    common = {
        "<project-directory>": str(skill_project),
        "<site-config-file>": str(skill_site_config),
        "<study-slug>": STUDY,
        "<experiment-slug>": SATISFIED,
        "<exact-evidence-selection-file>": selection.name,
        "<run-uuid>": source.selection.run.id,
    }
    expected_models = {
        "project.inspect": ProjectInspection,
        "project.doctor": ProjectReadinessReport,
        "study.validate": SpecificationValidationReport,
        "experiment.validate": SpecificationValidationReport,
        "study.get": StudyEvidenceView,
        "run.status": RunStatusView,
    }
    documents = {}
    for operation, model in expected_models.items():
        arguments = _argv(audit[operation], **common)
        completed = _invoke(
            arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
        )
        assert completed.returncode == 0, (operation, completed.stdout)
        documents[operation] = _document(completed, model)

    inspection = documents["project.inspect"]
    doctor = documents["project.doctor"]
    study_validation = documents["study.validate"]
    experiment_validation = documents["experiment.validate"]
    evidence = documents["study.get"]
    status = documents["run.status"]
    assert study_validation.valid is True
    assert experiment_validation.valid is True
    assert study_validation.specification in inspection.studies
    assert experiment_validation.specification is not None
    assert (
        experiment_validation.specification.project_uid
        == inspection.project.project_uid
    )
    assert doctor.status == "blocked"
    assert any(
        item.code == "project.inputs" and item.status == "blocked"
        for item in doctor.findings
    )
    assert source.selection in evidence.evidence
    assert evidence.missing
    assert status.selected_snapshot is None
    assert source.selection.attempt in status.finalized_attempts
    assert source.selection.manifest in status.manifests
    assert _generated_snapshot(skill_project) == before
    assert not tuple(skill_project.rglob("study-synthesis/*.json"))
    assert not tuple(skill_project.rglob("promotion/*.json"))

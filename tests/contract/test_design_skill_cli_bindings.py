"""M5 WP3 Study and Experiment design skills through the installed CLI."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import (
    ExperimentInstallationResult,
    ProvisioningPlanDocument,
    RunPlanPreview,
    SpecificationValidationReport,
    StudyInstallationResult,
    StudyPlanPreview,
)
from agentic_researcher.domain import FrameworkError
from agentic_researcher.schema_registry import PUBLIC_SCHEMAS
from scripts.check_skills import OPERATION_CONTRACTS, SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
EXPERIMENT = "local-mesh-convergence"
DESIGN_OPERATIONS = {
    "design-computational-study": {
        "project.inspect",
        "project.doctor",
        "study.add",
        "study.validate",
        "study.plan",
    },
    "design-computational-experiment": {
        "project.inspect",
        "experiment.add",
        "experiment.validate",
        "experiment.plan",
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


def _save_plan(plan: ProvisioningPlanDocument, path: Path) -> Path:
    path.write_text(plan.model_dump_json(), encoding="utf-8")
    return path


def _execute_plan(
    *,
    project: Path,
    noun: str,
    plan: ProvisioningPlanDocument,
    path: Path,
    key: str,
    cwd: Path,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return _invoke(
        (
            "--project",
            str(project),
            "--json",
            noun,
            "add",
            "--plan",
            _save_plan(plan, path).name,
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            "researcher:skill-test",
            "--idempotency-key",
            key,
        ),
        cwd=cwd,
        environment=environment,
    )


def test_design_skill_operations_match_public_installed_contracts(
    disposable_skill_root: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    schema_titles = {item.root_type.__name__ for item in PUBLIC_SCHEMAS}

    for skill_name, expected_operations in DESIGN_OPERATIONS.items():
        package = packages[skill_name]
        operations = _operations(package)
        assert set(operations) == expected_operations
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

        mutation = operations[f"{skill_name.removeprefix('design-computational-')}.add"]
        assert mutation["argv"][-1] == "--preview"
        assert mutation["approval"] == "actor-key-plan-digest"


def test_study_design_preview_rejection_then_exact_install_validate_and_plan(
    disposable_skill_root: Path,
    skill_project: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(
        _packages(disposable_skill_root)["design-computational-study"]
    )
    study_root = skill_project / "research" / "studies" / STUDY
    source = tmp_path / "reviewed-study.toml"
    source.write_bytes((study_root / "study.toml").read_bytes())
    shutil.rmtree(study_root)
    target = study_root / "study.toml"

    preview_argv = _argv(
        operations["study.add"],
        **{
            "<project-directory>": str(skill_project),
            "<absolute-reviewed-study-file>": str(source),
            "<researcher-actor>": "researcher:skill-test",
        },
    )
    previewed = _invoke(
        preview_argv[1:], cwd=tmp_path, environment=isolated_cli_environment
    )

    assert previewed.returncode == 0
    plan = _document(previewed, ProvisioningPlanDocument)
    assert all(item.status == "ready" for item in plan.plan.readiness)
    assert not target.exists()
    assert not (skill_project / ".research").exists()

    # A researcher can reject the draft or preview here; preview is not mutation.
    assert source.is_file()
    assert not target.exists()

    plan_path = _save_plan(plan, tmp_path / "study-plan.json")
    missing_approval = _invoke(
        (
            "--project",
            str(skill_project),
            "--json",
            "study",
            "add",
            "--plan",
            plan_path.name,
            "--actor",
            "researcher:skill-test",
            "--idempotency-key",
            "design-study-install",
        ),
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert missing_approval.returncode == 2
    assert _document(missing_approval, FrameworkError).error.code == "input.invalid"
    assert not target.exists()

    installed = _execute_plan(
        project=skill_project,
        noun="study",
        plan=plan,
        path=plan_path,
        key="design-study-install",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert installed.returncode == 0, (installed.stdout, installed.stderr)
    result = _document(installed, StudyInstallationResult)
    assert result.status == "completed"
    assert target.read_bytes() == source.read_bytes()

    validated = _invoke(
        _argv(
            operations["study.validate"],
            **{
                "<project-directory>": str(skill_project),
                "<study-slug>": STUDY,
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert validated.returncode == 0
    assert _document(validated, SpecificationValidationReport).valid is True

    planned = _invoke(
        _argv(
            operations["study.plan"],
            **{
                "<project-directory>": str(skill_project),
                "<study-slug>": STUDY,
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert planned.returncode == 0
    assert _document(planned, StudyPlanPreview).study.study_id == STUDY


def test_experiment_design_preview_install_validate_plan_and_occupied_stop(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(
        _packages(disposable_skill_root)["design-computational-experiment"]
    )
    target = (
        skill_project
        / "research"
        / "studies"
        / STUDY
        / "experiments"
        / f"{EXPERIMENT}.toml"
    )
    source = tmp_path / "reviewed-experiment.toml"
    source.write_bytes(target.read_bytes())
    target.unlink()

    preview_argv = _argv(
        operations["experiment.add"],
        **{
            "<project-directory>": str(skill_project),
            "<study-slug>": STUDY,
            "<absolute-reviewed-experiment-file>": str(source),
            "<researcher-actor>": "researcher:skill-test",
        },
    )
    previewed = _invoke(
        preview_argv[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert previewed.returncode == 0
    plan = _document(previewed, ProvisioningPlanDocument)
    assert all(item.status == "ready" for item in plan.plan.readiness)
    assert not target.exists()

    installed = _execute_plan(
        project=skill_project,
        noun="experiment",
        plan=plan,
        path=tmp_path / "experiment-plan.json",
        key="design-experiment-install",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert installed.returncode == 0, (installed.stdout, installed.stderr)
    result = _document(installed, ExperimentInstallationResult)
    assert result.status == "completed"
    assert target.read_bytes() == source.read_bytes()

    validated = _invoke(
        _argv(
            operations["experiment.validate"],
            **{
                "<project-directory>": str(skill_project),
                "<study-slug>": STUDY,
                "<experiment-slug>": EXPERIMENT,
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert validated.returncode == 0
    assert _document(validated, SpecificationValidationReport).valid is True

    planned = _invoke(
        _argv(
            operations["experiment.plan"],
            **{
                "<project-directory>": str(skill_project),
                "<site-config-file>": str(skill_site_config),
                "<study-slug>": STUDY,
                "<experiment-slug>": EXPERIMENT,
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert planned.returncode == 0
    assert _document(planned, RunPlanPreview).experiment.experiment_id == EXPERIMENT

    occupied_bytes = target.read_bytes()
    occupied = _invoke(
        preview_argv[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert occupied.returncode == 0
    occupied_plan = _document(occupied, ProvisioningPlanDocument)
    assert occupied_plan.plan.readiness[-1].status == "blocked"
    assert target.read_bytes() == occupied_bytes


def test_incomplete_contradictory_and_invalid_relationship_drafts_stop(
    disposable_skill_root: Path,
    skill_project: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    study_add = _operations(packages["design-computational-study"])["study.add"]
    experiment_add = _operations(packages["design-computational-experiment"])[
        "experiment.add"
    ]

    incomplete_project = tmp_path / "incomplete-project"
    contradictory_project = tmp_path / "contradictory-project"
    invalid_experiment_project = tmp_path / "invalid-experiment-project"
    for target in (
        incomplete_project,
        contradictory_project,
        invalid_experiment_project,
    ):
        shutil.copytree(skill_project, target)

    incomplete_source = tmp_path / "incomplete-study.toml"
    incomplete_source.write_text(
        'schema_version = 2\nid = "unresolved-study"\nrevision = 1\n'
        'project_id = "tiny-study"\ndraft_incomplete = true\n',
        encoding="utf-8",
    )
    incomplete = _invoke(
        _argv(
            study_add,
            **{
                "<project-directory>": str(incomplete_project),
                "<absolute-reviewed-study-file>": str(incomplete_source),
                "<researcher-actor>": "researcher:skill-test",
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert incomplete.returncode == 2
    assert _document(incomplete, FrameworkError).error.code == "input.invalid"
    assert not (
        incomplete_project / "research" / "studies" / "unresolved-study"
    ).exists()

    contradictory_root = contradictory_project / "research" / "studies" / STUDY
    contradictory_source = tmp_path / "contradictory-study.toml"
    contradictory_source.write_text(
        (contradictory_root / "study.toml")
        .read_text(encoding="utf-8")
        .replace("depends_on = []", 'depends_on = ["mesh-convergence"]', 1),
        encoding="utf-8",
    )
    shutil.rmtree(contradictory_root)
    contradictory = _invoke(
        _argv(
            study_add,
            **{
                "<project-directory>": str(contradictory_project),
                "<absolute-reviewed-study-file>": str(contradictory_source),
                "<researcher-actor>": "researcher:skill-test",
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert contradictory.returncode == 2
    assert _document(contradictory, FrameworkError).error.code == "input.invalid"
    assert not (contradictory_root / "study.toml").exists()

    invalid_target = (
        invalid_experiment_project
        / "research"
        / "studies"
        / STUDY
        / "experiments"
        / f"{EXPERIMENT}.toml"
    )
    invalid_source = tmp_path / "invalid-relationship-experiment.toml"
    invalid_source.write_text(
        invalid_target.read_text(encoding="utf-8").replace(
            'claim_ids = ["second-order"]',
            'claim_ids = ["unknown-claim"]',
            1,
        ),
        encoding="utf-8",
    )
    invalid_target.unlink()
    invalid = _invoke(
        _argv(
            experiment_add,
            **{
                "<project-directory>": str(invalid_experiment_project),
                "<study-slug>": STUDY,
                "<absolute-reviewed-experiment-file>": str(invalid_source),
                "<researcher-actor>": "researcher:skill-test",
            },
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert invalid.returncode == 2
    assert _document(invalid, FrameworkError).error.code == "input.invalid"
    assert not invalid_target.exists()

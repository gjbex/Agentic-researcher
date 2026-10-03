"""M5 skill declarations against the independently installed CLI contract."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import (
    ProjectInspection,
    ProjectReadinessReport,
    RunPlanPreview,
    SpecificationValidationReport,
    StudyPlanPreview,
)
from agentic_researcher.domain import FrameworkError
from agentic_researcher.schema_registry import PUBLIC_SCHEMAS
from scripts.check_skills import OPERATION_CONTRACTS, validate_skill_root

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
EXPERIMENT = "local-mesh-convergence"
RESULT_MODELS = {
    "project.inspect": ProjectInspection,
    "project.doctor": ProjectReadinessReport,
    "study.validate": SpecificationValidationReport,
    "study.plan": StudyPlanPreview,
    "experiment.validate": SpecificationValidationReport,
    "experiment.plan": RunPlanPreview,
}


def _package(disposable_skill_root: Path, name: str = "plan-experiment-run"):
    result = validate_skill_root(disposable_skill_root)
    assert result.failures == ()
    packages = {package.name: package for package in result.packages}
    return packages[name]


def _operations(disposable_skill_root: Path) -> dict[str, dict[str, object]]:
    operations = _package(disposable_skill_root).binding["operations"]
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


def _concrete_argv(
    entry: dict[str, object], *, project: Path, site: Path
) -> tuple[str, ...]:
    raw = entry["argv"]
    assert isinstance(raw, list)
    substitutions = {
        "agentic-researcher": str(COMMAND),
        "<project-directory>": str(project),
        "<site-config-file>": str(site),
        "<study-slug>": STUDY,
        "<experiment-slug>": EXPERIMENT,
    }
    return tuple(substitutions.get(str(item), str(item)) for item in raw)


def _project_snapshot(root: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def _validated_document(completed: subprocess.CompletedProcess[str], model):
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    parsed = json.loads(completed.stdout)
    assert isinstance(parsed, dict)
    return model.model_validate(parsed)


def test_documented_operations_resolve_to_help_models_and_exit_contracts(
    disposable_skill_root: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    assert COMMAND.is_file()
    assert not any(
        marker in key.upper()
        for key in isolated_cli_environment
        for marker in ("CREDENTIAL", "SECRET", "TOKEN", "AWS_ACCESS_KEY")
    )
    operations = _operations(disposable_skill_root)
    schema_titles = {item.root_type.__name__ for item in PUBLIC_SCHEMAS}

    assert set(operations) == set(RESULT_MODELS)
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
        assert set(contract.request_models + contract.result_models) <= schema_titles
        assert entry["error-model"] == "FrameworkError"
        assert "FrameworkError" in schema_titles
        assert 0 in entry["exits"]
        assert 10 not in entry["exits"]


def test_documented_planning_commands_emit_one_typed_document_without_mutation(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(disposable_skill_root)
    before = _project_snapshot(skill_project)
    results = {}

    for operation, entry in operations.items():
        argv = _concrete_argv(entry, project=skill_project, site=skill_site_config)
        completed = _invoke(
            argv[1:], cwd=tmp_path, environment=isolated_cli_environment
        )
        assert completed.returncode == 0, (
            operation,
            completed.stdout,
            completed.stderr,
        )
        results[operation] = _validated_document(completed, RESULT_MODELS[operation])

    assert results["study.validate"].valid is True
    assert results["experiment.validate"].valid is True
    assert results["study.plan"].study.study_id == STUDY
    assert results["experiment.plan"].experiment.experiment_id == EXPERIMENT
    assert _project_snapshot(skill_project) == before
    assert not (skill_project / ".research").exists()
    assert not (skill_project / "results").exists()


def test_invalid_specification_returns_typed_report_without_generated_state(
    skill_project: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    experiment = (
        skill_project
        / "research"
        / "studies"
        / STUDY
        / "experiments"
        / f"{EXPERIMENT}.toml"
    )
    experiment.write_text(
        experiment.read_text(encoding="utf-8").replace(
            'hypothesis = "Centered differences converge at second order over the declared step sizes"\n',
            "",
            1,
        ),
        encoding="utf-8",
    )
    before = _project_snapshot(skill_project)

    completed = _invoke(
        (
            "--project",
            str(skill_project),
            "--json",
            "experiment",
            "validate",
            "--study",
            STUDY,
            "--experiment",
            EXPERIMENT,
        ),
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert completed.returncode == 2
    report = _validated_document(completed, SpecificationValidationReport)
    assert report.valid is False
    assert report.findings
    assert _project_snapshot(skill_project) == before
    assert not (skill_project / ".research").exists()
    assert not (skill_project / "results").exists()


def test_unavailable_capability_returns_typed_error_without_generated_state(
    skill_project: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    before = _project_snapshot(skill_project)
    completed = _invoke(
        (
            "--project",
            str(skill_project),
            "--json",
            "experiment",
            "plan",
            "--study",
            STUDY,
            "--experiment",
            EXPERIMENT,
        ),
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert completed.returncode == 6
    error = _validated_document(completed, FrameworkError)
    assert error.error.code == "capability.unavailable"
    assert error.error.effect == "none"
    assert error.error.retry == "after-change"
    assert _project_snapshot(skill_project) == before
    assert not (skill_project / ".research").exists()
    assert not (skill_project / "results").exists()


def test_missing_information_stops_before_invocation(
    disposable_skill_root: Path,
) -> None:
    binding = _package(disposable_skill_root).binding
    preflight = binding["preflight"]

    assert preflight == {
        "required-context": [
            "project",
            "study",
            "experiment",
            "intended-overrides",
        ],
        "missing-information": "stop-before-invocation",
        "missing-authority": "stop-before-mutation",
    }
    for entry in binding["operations"]:
        assert entry["required"]
        assert entry["stop-condition"]

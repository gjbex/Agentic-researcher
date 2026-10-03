"""M5 WP4 versioned-input skill through the installed CLI contract."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentic_researcher.domain import FrameworkError
from agentic_researcher.schema_registry import PUBLIC_SCHEMAS
from scripts.check_skills import OPERATION_CONTRACTS, SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
DATASET = "analytic-reference"
OPERATIONS = {
    "project.doctor",
    "study.validate",
    "experiment.validate",
    "data.register",
    "data.materialize",
}


def _package(disposable_skill_root: Path) -> SkillPackage:
    result = validate_skill_root(disposable_skill_root)
    assert result.failures == ()
    return next(
        package
        for package in result.packages
        if package.name == "prepare-versioned-inputs"
    )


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


def _error(completed: subprocess.CompletedProcess[str]) -> FrameworkError:
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    return FrameworkError.model_validate_json(completed.stdout)


def _registration_argv(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    source: Path,
) -> tuple[str, ...]:
    return _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<absolute-source-file>": str(source),
            "<portable-target>": "data/prepared-input.bin",
            "<backend-id>": "dvc",
            "<study-slug>": STUDY,
            "<dataset-id>": DATASET,
            "<portable-target-dvc-metadata>": "data/prepared-input.bin.dvc",
            "<source-origin>": "reviewed local instrument export",
            "<known-license-or-access>": "internal research use",
            "<researcher-actor>": "researcher:skill-test",
        },
    )


def _project_snapshot(root: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(root): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(root).parts
    }


def test_input_skill_operations_match_public_installed_contracts(
    disposable_skill_root: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    package = _package(disposable_skill_root)
    operations = _operations(package)
    schema_titles = {item.root_type.__name__ for item in PUBLIC_SCHEMAS}

    assert set(operations) == OPERATIONS
    assert package.binding["preflight"] == {
        "required-context": [
            "project",
            "member-selector",
            "input-classification",
            "origin",
            "ownership",
            "preprocessing-limitations",
            "intended-action",
        ],
        "missing-information": "stop-before-invocation",
        "missing-authority": "stop-before-mutation",
    }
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
        assert entry["effect"] == contract.effect
        assert entry["policy-action"] == contract.policy_action
        assert entry["approval"] == contract.approval
        assert entry["error-model"] == "FrameworkError"
        assert 0 in entry["exits"]

    assert operations["data.register"]["argv"][-1] == "--preview"
    assert operations["data.register"]["approval"] == "actor-key-plan-digest"
    assert operations["data.materialize"]["argv"][-1] == "--preview"
    assert operations["data.materialize"]["approval"] == "actor-key"


@pytest.mark.parametrize("source_kind", ["symlink", "directory", "special-file"])
def test_registration_rejects_unsafe_source_types_without_mutation(
    source_kind: str,
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    source = tmp_path / f"unsafe-{source_kind}"
    if source_kind == "symlink":
        regular = tmp_path / "regular-source.bin"
        regular.write_bytes(b"source bytes")
        source.symlink_to(regular)
    elif source_kind == "directory":
        source.mkdir()
    else:
        os.mkfifo(source)
    operations = _operations(_package(disposable_skill_root))
    before = _project_snapshot(skill_project)

    completed = _invoke(
        _registration_argv(
            operations["data.register"],
            project=skill_project,
            site=skill_site_config,
            source=source,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert completed.returncode in {2, 3}
    error = _error(completed)
    assert error.error.code in {"input.path-invalid", "reference.not-found"}
    assert error.error.effect == "none"
    assert _project_snapshot(skill_project) == before
    assert not (skill_project / "data/prepared-input.bin").exists()
    assert not (skill_project / ".research").exists()


def test_registration_reports_missing_dvc_site_capability_before_mutation(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    source = tmp_path / "regular-source.bin"
    source.write_bytes(b"exact local bytes\n")
    operations = _operations(_package(disposable_skill_root))
    before = _project_snapshot(skill_project)

    completed = _invoke(
        _registration_argv(
            operations["data.register"],
            project=skill_project,
            site=skill_site_config,
            source=source,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert completed.returncode == 6
    error = _error(completed)
    assert error.error.code == "capability.unavailable"
    assert error.error.effect == "none"
    assert _project_snapshot(skill_project) == before
    assert not (skill_project / "data/prepared-input.bin").exists()
    assert not (skill_project / ".research").exists()


def test_skill_declares_unsupported_network_and_credential_boundary(
    disposable_skill_root: Path,
) -> None:
    package = _package(disposable_skill_root)
    instructions = (package.root / "SKILL.md").read_text(encoding="utf-8").lower()
    binding = (
        (package.root / "references/cli-binding.md").read_text(encoding="utf-8").lower()
    )

    assert "network" in instructions
    assert "credential" in instructions
    assert "before mutation" in instructions
    assert "network remote" in binding
    assert "credential" in binding
    assert "direct backend invocation" in binding

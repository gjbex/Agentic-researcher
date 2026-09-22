"""Installed-entry subprocess acceptance for the WP7 production boundary."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import ProjectInspection
from agentic_researcher.domain import FrameworkError

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY = REPOSITORY_ROOT / "examples" / "tiny-study"
COMMAND = Path(sys.executable).with_name("agentic-researcher")


def _run(*arguments: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (str(COMMAND), *arguments),
        cwd=cwd,
        check=False,
        text=True,
        capture_output=True,
    )


def test_installed_entry_point_help_and_read_only_json(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)

    help_result = _run("--help", cwd=tmp_path)
    inspected = _run(
        "--project", "project", "--json", "project", "inspect", cwd=tmp_path
    )

    assert help_result.returncode == 0
    assert help_result.stdout.startswith("usage: agentic-researcher")
    assert "project" in help_result.stdout
    assert "study" in help_result.stdout
    assert "experiment" in help_result.stdout
    assert "run" in help_result.stdout
    assert help_result.stderr == ""
    assert inspected.returncode == 0
    assert inspected.stderr == ""
    inspection = ProjectInspection.model_validate_json(inspected.stdout)
    assert inspection.project.project_id == "tiny-study"
    assert inspected.stdout.count("\n") == 1
    assert not (root / ".research").exists()
    assert not (root / "results").exists()


def test_subprocess_streams_parser_errors_and_unavailable_execution(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    invalid = _run("--json", "project", "inspect", "--unknown", cwd=tmp_path)
    deferred = _run(
        "--project",
        "project",
        "--json",
        "run",
        "submit",
        "--study",
        "finite-difference-convergence",
        "--experiment",
        "local-process-failure",
        "--actor",
        "researcher:test",
        "--idempotency-key",
        "wp7-deferred",
        "--preview",
        cwd=tmp_path,
    )

    invalid_error = FrameworkError.model_validate_json(invalid.stdout)
    deferred_error = FrameworkError.model_validate_json(deferred.stdout)
    assert invalid.returncode == 2
    assert invalid_error.error.code == "input.invalid"
    assert invalid.stderr == ""
    assert deferred.returncode == 6
    assert deferred_error.error.code == "capability.unavailable"
    assert deferred.stderr == ""
    assert not (root / ".research").exists()
    assert not (root / "results").exists()

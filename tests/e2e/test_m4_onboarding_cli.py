"""M4 WP8 empty-directory and fresh-clone installed-command acceptance."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from scripts.check_onboarding import run_acceptance

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_installed_command_reaches_first_run_and_fresh_clone_reproduction(
    tmp_path: Path,
) -> None:
    command = Path(sys.executable).with_name("agentic-researcher")
    dvc = Path(sys.executable).with_name("dvc")
    uv = shutil.which("uv")
    if not dvc.is_file():
        pytest.skip("the optional dvc-test dependency group is not installed")
    if uv is None:
        pytest.skip("uv is required for the locked environment acceptance")

    result = run_acceptance(
        command=command,
        root=tmp_path / "acceptance",
        fixture=REPOSITORY_ROOT / "examples/tiny-study",
        pyproject=REPOSITORY_ROOT / "pyproject.toml",
        lock=REPOSITORY_ROOT / "uv.lock",
        uv=Path(uv),
        python=Path(sys.executable),
        dvc=dvc,
    )

    assert result["first_run_outcome"] == "satisfied"
    assert result["reproduction_outcome"] == "satisfied"
    assert result["reproduction_compared"] is True
    assert result["clone_git_clean"] is True

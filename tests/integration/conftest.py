"""Exact-version disposable DVC repositories shared by integration tests."""

import sys
from pathlib import Path

import pytest

from tests.dvc_fixture import DvcFixtureRepository, build_dvc_fixture


@pytest.fixture
def dvc_repository(tmp_path: Path) -> DvcFixtureRepository:
    executable = Path(sys.executable).with_name("dvc")
    if not executable.is_file():
        pytest.skip("the optional dvc-test dependency group is not installed")
    version = _run_version(executable)
    if version != "3.67.1":
        pytest.skip(f"the fixture requires DVC 3.67.1, found {version!r}")
    return build_dvc_fixture(tmp_path, executable.resolve())


def _run_version(executable: Path) -> str:
    import subprocess

    completed = subprocess.run(
        (str(executable), "--version"),
        check=True,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    return completed.stdout.decode("utf-8").strip()

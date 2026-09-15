"""Offline acceptance tests for the Git/DVC tiny-study fixture."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests.dvc_fixture import (
    ANALYTIC_REFERENCE_MD5,
    ANALYTIC_REFERENCE_SHA256,
    DvcFixtureRepository,
    build_dvc_fixture,
    md5,
    sha256,
)


@pytest.fixture
def dvc_repository(tmp_path: Path) -> DvcFixtureRepository:
    executable = shutil.which("dvc")
    if executable is None:
        pytest.skip("the optional dvc-test dependency group is not installed")
    version = _run_version(Path(executable))
    if version != "3.67.1":
        pytest.skip(f"the fixture requires DVC 3.67.1, found {version!r}")
    return build_dvc_fixture(tmp_path, Path(executable).resolve())


def test_materializes_exact_input_from_disposable_local_remote(
    dvc_repository: DvcFixtureRepository,
) -> None:
    input_path = dvc_repository.root / "data" / "analytic-reference.json"

    assert md5(input_path) == ANALYTIC_REFERENCE_MD5
    assert sha256(input_path) == ANALYTIC_REFERENCE_SHA256
    assert dvc_repository.remote.is_relative_to(input_path.parents[2])
    assert (dvc_repository.root / ".dvc" / "config").read_text(encoding="utf-8") == "\n"
    local_config = (dvc_repository.root / ".dvc" / "config.local").read_text(
        encoding="utf-8"
    )
    assert str(dvc_repository.remote) in local_config
    assert dvc_repository.git("rev-parse", "HEAD").stdout.decode().strip() == (
        dvc_repository.baseline_revision
    )
    dvc_repository.assert_git_clean()


def test_executes_passing_and_scientific_failure_stages_offline(
    dvc_repository: DvcFixtureRepository,
) -> None:
    dvc_repository.dvc("repro", "simulate", "simulate-invalid")

    metrics = json.loads(
        (dvc_repository.root / "results" / "metrics.json").read_text(encoding="utf-8")
    )
    invalid = json.loads(
        (dvc_repository.root / "results" / "invalid-metrics.json").read_text(
            encoding="utf-8"
        )
    )
    plot = dvc_repository.root / "results" / "convergence.png"

    assert metrics["mode"] == "centered-difference"
    assert all(
        order == pytest.approx(2.0, abs=0.01) for order in metrics["observed_orders"]
    )
    assert invalid["mode"] == "controlled-first-order"
    assert invalid["observed_orders"] == [1.0, 1.0, 1.0, 1.0]
    assert plot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert (
        sha256(plot)
        == "5fd01be2d8570acbacc697863b6ed3d68eb63dfeea411d4b257b39a84bd6de7f"
    )
    dvc_repository.assert_git_clean()


def test_process_failure_is_a_distinct_expected_fixture_effect(
    dvc_repository: DvcFixtureRepository,
) -> None:
    completed = dvc_repository.dvc("repro", "simulate-process-failure", check=False)

    assert completed.returncode != 0
    diagnostics = completed.stdout + completed.stderr
    assert b"controlled process failure before output creation" in diagnostics
    assert not (dvc_repository.root / "results" / "process-failure.json").exists()
    dvc_repository.assert_git_clean()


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

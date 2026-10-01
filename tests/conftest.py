"""Shared pytest fixtures for domain-contract tests."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.domain_test_values import DOMAIN_TEST_VALUES, DomainTestValues
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"


def _isolated_process_environment(tmp_path: Path) -> dict[str, str]:
    environment = {
        key: os.environ[key]
        for key in ("LANG", "LC_ALL", "PATH", "SYSTEMROOT", "TZ", "WINDIR")
        if key in os.environ
    }
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
            "XDG_STATE_HOME": str(tmp_path / "state"),
        }
    )
    return environment


@pytest.fixture(scope="session")
def domain_test_values() -> DomainTestValues:
    """Return deterministic values valid under the accepted identity ADR."""
    return DOMAIN_TEST_VALUES


@pytest.fixture
def disposable_skill_root(tmp_path: Path) -> Path:
    """Copy canonical skills into an isolated root, never a user skill directory."""
    root = tmp_path / "skills"
    root.mkdir()
    shutil.copytree(
        REPOSITORY_ROOT / "skills" / "plan-experiment-run",
        root / "plan-experiment-run",
    )
    return root


@pytest.fixture
def skill_project(tmp_path: Path) -> Path:
    """Create a disposable clean Git Project for read-only skill scenarios."""
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, root)
    payload = root / "data" / "analytic-reference.json"
    payload.write_bytes(ANALYTIC_REFERENCE_BYTES)
    digest = "sha256:" + hashlib.sha256(ANALYTIC_REFERENCE_BYTES).hexdigest()
    study_root = root / "research" / "studies" / "finite-difference-convergence"
    study = study_root / "study.toml"
    study.write_text(
        study.read_text(encoding="utf-8")
        .replace("schema_version = 1", "schema_version = 2", 1)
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
                    f'sha256 = "{digest}"',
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
            'id = "local-mesh-convergence"\nrevision = 1',
            'id = "local-mesh-convergence"\nrevision = 2',
            1,
        ),
        encoding="utf-8",
    )
    experiment = study_root / "experiments" / "local-mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text(encoding="utf-8")
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 1", "revision = 2", 1),
        encoding="utf-8",
    )
    environment = _isolated_process_environment(tmp_path)
    for arguments in (
        ("init", "--quiet"),
        ("config", "user.name", "M5 skill acceptance"),
        ("config", "user.email", "skills@example.invalid"),
        ("config", "commit.gpgsign", "false"),
        ("add", "."),
        ("commit", "--quiet", "-m", "Skill scenario baseline"),
    ):
        subprocess.run(
            ("git", *arguments),
            cwd=root,
            env=environment,
            check=True,
            shell=False,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )
    return root


@pytest.fixture
def skill_site_config(tmp_path: Path) -> Path:
    """Bind only the current interpreter in disposable local Site state."""
    executable = Path(sys.executable).resolve(strict=True)
    digest = "sha256:" + hashlib.sha256(executable.read_bytes()).hexdigest()
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "m5-skill-planning"',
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
                f'value = "{digest}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    return site


@pytest.fixture
def isolated_cli_environment(tmp_path: Path) -> dict[str, str]:
    """Confine CLI config/state discovery to the disposable test directory."""
    return _isolated_process_environment(tmp_path)

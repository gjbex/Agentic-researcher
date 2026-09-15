"""Disposable, offline Git/DVC repository builder for integration tests."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ANALYTIC_REFERENCE_BYTES = (
    b'{"analytic_derivative":0.8775825618903728,'
    b'"evaluation_point":0.5,"schema_version":1}\n'
)
ANALYTIC_REFERENCE_MD5 = "8e76f685b940cce27a477a57dcc85001"
ANALYTIC_REFERENCE_SHA256 = (
    "3caa33270b9b28418177e92965cb1340fe902b47bf89b8182036ec88056841ec"
)


@dataclass(frozen=True)
class DvcFixtureRepository:
    """Paths and fixed process environment for one disposable fixture."""

    root: Path
    remote: Path
    dvc_executable: Path
    environment: dict[str, str]
    baseline_revision: str

    def dvc(self, *arguments: str, check: bool = True) -> subprocess.CompletedProcess:
        """Invoke the admitted executable with an exact argument tuple."""
        return _run(
            (str(self.dvc_executable), *arguments),
            cwd=self.root,
            environment=self.environment,
            check=check,
        )

    def git(self, *arguments: str) -> subprocess.CompletedProcess:
        """Invoke Git without consulting ambient user configuration."""
        return _run(
            ("git", *arguments),
            cwd=self.root,
            environment=self.environment,
        )

    def assert_git_clean(self) -> None:
        status = self.git("status", "--porcelain=v1", "--untracked-files=all")
        assert status.stdout == b"", status.stdout.decode("utf-8", errors="replace")


def build_dvc_fixture(
    temporary_root: Path, dvc_executable: Path
) -> DvcFixtureRepository:
    """Build and seed an isolated Git/DVC copy of the tiny study.

    The source fixture contributes only declarations and DVC metadata. Runtime
    directories, a materialized DVC input, local configuration, and caches are
    excluded from the copy so no test can reuse checkout-owned mutable state.
    """
    source = Path(__file__).resolve().parents[1] / "examples" / "tiny-study"
    repository = temporary_root / "repository"
    remote = temporary_root / "remote"
    site_cache = temporary_root / "dvc-site-cache"
    xdg_cache = temporary_root / "xdg-cache"
    xdg_config = temporary_root / "xdg-config"

    shutil.copytree(source, repository, ignore=_runtime_paths)
    for path in (remote, site_cache, xdg_cache, xdg_config):
        path.mkdir()

    environment = {
        "DVC_NO_ANALYTICS": "1",
        "DVC_SITE_CACHE_DIR": str(site_cache),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "PATH": os.pathsep.join((str(dvc_executable.parent), "/usr/bin", "/bin")),
        "PYTHONDONTWRITEBYTECODE": "1",
        "XDG_CACHE_HOME": str(xdg_cache),
        "XDG_CONFIG_HOME": str(xdg_config),
    }
    fixture = DvcFixtureRepository(
        root=repository,
        remote=remote,
        dvc_executable=dvc_executable,
        environment=environment,
        baseline_revision="pending",
    )

    fixture.git("init", "--quiet")
    fixture.git("config", "user.name", "Agentic Researcher fixture")
    fixture.git("config", "user.email", "fixture@example.invalid")
    fixture.git("config", "commit.gpgsign", "false")
    fixture.git("add", ".")
    fixture.git("commit", "--quiet", "-m", "Initialize tiny DVC fixture")
    baseline_revision = fixture.git("rev-parse", "HEAD").stdout.decode().strip()

    input_path = repository / "data" / "analytic-reference.json"
    input_path.write_bytes(ANALYTIC_REFERENCE_BYTES)
    fixture.dvc("add", "data/analytic-reference.json")
    fixture.dvc("remote", "add", "--local", "fixture", str(remote))
    fixture.dvc("push", "-r", "fixture", "data/analytic-reference.json.dvc")

    input_path.unlink()
    cache = repository / ".dvc" / "cache"
    if cache.exists():
        shutil.rmtree(cache)
    fixture.dvc("pull", "-r", "fixture", "data/analytic-reference.json.dvc")
    assert input_path.read_bytes() == ANALYTIC_REFERENCE_BYTES

    fixture = DvcFixtureRepository(
        root=repository,
        remote=remote,
        dvc_executable=dvc_executable,
        environment=environment,
        baseline_revision=baseline_revision,
    )
    fixture.assert_git_clean()
    return fixture


def _runtime_paths(directory: str, names: list[str]) -> set[str]:
    path = Path(directory)
    ignored: set[str] = set()
    if path.name == "tiny-study":
        ignored.update({".research", "results"} & set(names))
    elif path.name == ".dvc":
        ignored.update({"cache", "tmp", "config.local"} & set(names))
    elif path.name == "data":
        ignored.update({"analytic-reference.json"} & set(names))
    return ignored


def _run(
    argv: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
    check: bool = True,
) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        argv,
        cwd=cwd,
        env=environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    if check and completed.returncode != 0:
        diagnostic = completed.stderr.decode("utf-8", errors="replace")
        raise AssertionError(f"{argv!r} exited {completed.returncode}: {diagnostic}")
    return completed


def md5(path: Path) -> str:
    """Return the DVC fixture's exact MD5 content identity."""
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


def sha256(path: Path) -> str:
    """Return the framework's exact-octet SHA-256 content identity."""
    return hashlib.sha256(path.read_bytes()).hexdigest()

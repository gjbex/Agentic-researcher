"""M3 WP3 acceptance for trusted production bootstrap and composition."""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import RunRequest, raw_octets_digest, specification_ref
from agentic_researcher.ports import FrameworkFailure, OperationContext

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
LOCAL_EXPERIMENT = "local-process-failure"
CORRELATION_ID = "00000000-0000-4000-8000-000000000831"


def _run_git(root: Path, *arguments: str) -> None:
    subprocess.run(
        ("git", *arguments),
        cwd=root,
        check=True,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, root)
    _run_git(root, "init", "--quiet")
    _run_git(root, "config", "user.name", "WP3 test")
    _run_git(root, "config", "user.email", "wp3@example.invalid")
    _run_git(root, "config", "commit.gpgsign", "false")
    _run_git(root, "add", ".")
    _run_git(root, "commit", "--quiet", "-m", "Fixture baseline")
    return root


def _context(operation: str = "runtime.bootstrap") -> OperationContext:
    return OperationContext(correlation_id=CORRELATION_ID, operation=operation)


def _site(tmp_path: Path, *, digest: str | None = None, project_uid: str | None = None):
    executable = Path(sys.executable).resolve(strict=True)
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp3-test"',
                "",
                "[[projects]]",
                'project_uid = "'
                + (project_uid or "00000000-0000-4000-8000-000000000001")
                + '"',
                "approval_rules = []",
                "",
                "[[projects.executables]]",
                'id = "python"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{digest or raw_octets_digest(executable.read_bytes())}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    return site


def _request(root: Path, experiment_id: str = LOCAL_EXPERIMENT) -> RunRequest:
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(root),
        study_id=STUDY_ID,
        experiment_id=experiment_id,
    )
    return RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000832",
        experiment_spec=specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        idempotency_key="wp3-production-local",
        actor="researcher:test",
        parameters=(),
        seeds=(),
        created_at=datetime(2026, 9, 21, tzinfo=UTC),
    )


def test_production_composition_executes_without_test_helpers(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    request = _request(project_root)
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id=LOCAL_EXPERIMENT,
        )
        result = composition.runs.execute_run(
            request,
            project_selection=project_root,
            site_selection=site,
        )

    assert result.attempt_state == "failed"
    assert result.run_state == "failed"
    assert composition.executable_id == "python"
    assert all("/" not in item.backend_id for item in composition.owners)
    durable = project_root / "results" / "records" / composition.project.project_uid
    assert (durable / "run" / f"{result.run.id}.json").is_file()
    assert len(list((durable / "specifications").rglob("*.json"))) == 3


def test_explicit_invalid_site_has_no_fallback(project_root: Path, tmp_path: Path):
    missing = tmp_path / "missing-site.toml"
    with pytest.raises(FrameworkFailure) as caught:
        ProductionBootstrap(
            project_selection=project_root,
            site_selection=missing,
            context=_context(),
        )
    assert caught.value.code == "reference.not-found"


def test_local_composition_does_not_admit_dvc_from_path(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT
        )
    assert composition.executable_id == "python"
    assert all(item.capability != "dvc" for item in composition.capabilities)

    clean = tmp_path / "dvc-project"
    shutil.copytree(TINY_STUDY_ROOT, clean)
    _run_git(clean, "init", "--quiet")
    _run_git(clean, "config", "user.name", "WP3 test")
    _run_git(clean, "config", "user.email", "wp3@example.invalid")
    _run_git(clean, "config", "commit.gpgsign", "false")
    _run_git(clean, "add", ".")
    _run_git(clean, "commit", "--quiet", "-m", "Fixture baseline")
    with ProductionBootstrap(
        project_selection=clean, site_selection=None, context=_context()
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as caught:
            bootstrap.compose(study_id=STUDY_ID, experiment_id="mesh-convergence")
    assert caught.value.code == "capability.unavailable"
    assert not (clean / ".research").exists()
    assert not (clean / "results").exists()


def test_project_drift_stale_executable_and_missing_binding_fail_pre_effect(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    bootstrap = ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    )
    marker = project_root / "project.toml"
    marker.write_text(
        marker.read_text().replace(
            "00000000-0000-4000-8000-000000000001",
            "00000000-0000-4000-8000-000000000099",
            1,
        )
    )
    with pytest.raises(FrameworkFailure) as changed:
        bootstrap.compose(study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT)
    bootstrap.close()
    assert changed.value.code == "reference.stale"
    assert not (project_root / ".research").exists()
    assert not (project_root / "results").exists()

    stale_root = tmp_path / "stale-project"
    shutil.copytree(TINY_STUDY_ROOT, stale_root)
    stale_site = _site(tmp_path, digest="sha256:" + "0" * 64)
    with ProductionBootstrap(
        project_selection=stale_root,
        site_selection=stale_site,
        context=_context(),
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as stale:
            bootstrap.compose(study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT)
    assert stale.value.code == "integrity.digest-mismatch"
    assert not (stale_root / ".research").exists()
    assert not (stale_root / "results").exists()

    unbound_root = tmp_path / "unbound-project"
    shutil.copytree(TINY_STUDY_ROOT, unbound_root)
    with ProductionBootstrap(
        project_selection=unbound_root,
        site_selection=_site(tmp_path),
        context=_context(),
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as unbound:
            bootstrap.compose(study_id=STUDY_ID, experiment_id="local-mesh-convergence")
    assert unbound.value.code == "capability.unsupported"
    assert not (unbound_root / ".research").exists()
    assert not (unbound_root / "results").exists()


def test_unsafe_owner_root_fails_without_touching_target(
    project_root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (project_root / "results").symlink_to(outside, target_is_directory=True)
    with pytest.raises(FrameworkFailure) as caught:
        ProductionBootstrap(
            project_selection=project_root,
            site_selection=_site(tmp_path),
            context=_context(),
        )
    assert caught.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []


def test_composition_source_has_no_test_or_private_adapter_dependency() -> None:
    source = REPOSITORY_ROOT / "src" / "agentic_researcher" / "bootstrap.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    imports = []
    private = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imports.append(node.module)
            private.extend(
                alias.name for alias in node.names if alias.name.startswith("_")
            )
    assert not any(
        module == "tests" or module.startswith("tests.") for module in imports
    )
    assert private == []

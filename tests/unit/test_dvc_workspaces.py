"""Safety contracts for independent DVC execution allocations."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agentic_researcher.adapters.dvc import DvcWorkspaceAllocator
from agentic_researcher.domain import CodeIdentity
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.unit.test_artifact_finalization import _local_project, _local_run


def _git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ("git", *arguments),
        cwd=root,
        check=True,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    return completed.stdout.decode().strip()


def _setup(tmp_path: Path):
    source = tmp_path / "source"
    allocations = tmp_path / "allocations"
    source.mkdir()
    allocations.mkdir()
    (source / "tracked.txt").write_text("baseline\n", encoding="utf-8")
    _git(source, "init", "--quiet")
    _git(source, "config", "user.name", "Workspace test")
    _git(source, "config", "user.email", "workspace@example.invalid")
    _git(source, "config", "commit.gpgsign", "false")
    _git(source, "add", "tracked.txt")
    _git(source, "commit", "--quiet", "-m", "baseline")
    baseline = _git(source, "rev-parse", "HEAD")
    project = _local_project()
    run = _local_run(project).model_copy(
        update={
            "code_identity": CodeIdentity(
                repository=".", revision=baseline, dirty=False
            )
        }
    )
    context = OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000851",
        operation="workspace.allocate",
        idempotency_key="workspace-test",
        reconciliation_operation="workspace.allocate",
    )
    return source, allocations, project, run, context


def test_allocator_creates_independent_clone_and_releases_only_its_allocation(
    tmp_path: Path,
) -> None:
    source, allocations, project, run, context = _setup(tmp_path)
    sibling = allocations / "user-owned"
    sibling.mkdir()
    (sibling / "keep.txt").write_text("keep\n", encoding="utf-8")
    allocator = DvcWorkspaceAllocator(
        allocation_root=allocations, source_root=source, project=project
    )

    workspace = allocator.allocate(run, context=context)

    repository = Path(workspace.repository_root)
    assert repository.is_dir()
    assert (repository / ".git").is_dir()
    assert not (repository / ".git/objects/info/alternates").exists()
    assert _git(repository, "rev-parse", "HEAD") == run.code_identity.revision
    allocator.release(workspace, context=context)
    assert not Path(workspace.allocation_root).exists()
    assert (sibling / "keep.txt").read_text(encoding="utf-8") == "keep\n"


def test_allocator_rejects_symlinked_and_conflicting_ownership(
    tmp_path: Path,
) -> None:
    source, allocations, project, run, context = _setup(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (allocations / project.project_uid).symlink_to(outside, target_is_directory=True)
    allocator = DvcWorkspaceAllocator(
        allocation_root=allocations, source_root=source, project=project
    )

    with pytest.raises(FrameworkFailure) as symlinked:
        allocator.allocate(run, context=context)
    assert symlinked.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []

    (allocations / project.project_uid).unlink()
    workspace = allocator.allocate(run, context=context)
    marker = Path(workspace.allocation_root) / ".agentic-researcher-workspace.json"
    marker.write_text("{}", encoding="utf-8")
    with pytest.raises(FrameworkFailure) as conflict:
        allocator.allocate(run, context=context)
    assert conflict.value.code == "conflict.already-exists"


def test_allocator_rejects_replaced_repository_before_cleanup(tmp_path: Path) -> None:
    source, allocations, project, run, context = _setup(tmp_path)
    allocator = DvcWorkspaceAllocator(
        allocation_root=allocations, source_root=source, project=project
    )
    workspace = allocator.allocate(run, context=context)
    repository = Path(workspace.repository_root)
    displaced = repository.with_name("displaced")
    repository.rename(displaced)
    subprocess.run(
        ("git", "clone", "--quiet", "--no-hardlinks", str(source), str(repository)),
        cwd=source,
        check=True,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )

    with pytest.raises(FrameworkFailure) as changed:
        allocator.release(workspace, context=context)
    assert changed.value.code == "state.path-changed"
    assert repository.is_dir()
    assert displaced.is_dir()

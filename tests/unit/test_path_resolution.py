"""Acceptance tests for anchored, no-follow local path capabilities."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.application import ProjectPathAuthorizer
from agentic_researcher.ports import FrameworkFailure, OperationContext, PathOperation
from tests.unit.test_policy_decision import _project


def _context(operation: str = "path.authorize") -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000098",
        operation=operation,
        idempotency_key="path-request-1",
        reconciliation_operation="path.reconcile",
    )


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    (tmp_path / "inputs" / "nested").mkdir(parents=True)
    (tmp_path / "inputs" / "nested" / "data.bin").write_bytes(b"input-bytes")
    return tmp_path


@pytest.fixture
def resolver(project_root: Path):
    with AnchoredPathResolver(project_root, _project(), context=_context()) as value:
        yield value


@pytest.mark.parametrize(
    "logical_path",
    [
        "",
        "/etc/passwd",
        "../outside",
        "inputs/../outside",
        "inputs\\data.bin",
        "inputs//data.bin",
        "inputs/data.bin/",
        "inputs/./data.bin",
        "C:/outside",
        "file:inputs/data.bin",
        "$HOME/data.bin",
        "~/data.bin",
        "inputs/*.bin",
        "inputs/\0data.bin",
    ],
)
def test_noncanonical_portable_paths_fail_before_filesystem_access(
    project_root: Path, logical_path: str
) -> None:
    authorizer = ProjectPathAuthorizer(_project())

    with pytest.raises(FrameworkFailure) as failure:
        authorizer.authorize(
            logical_path,
            "read",
            expected_kind="file",
            context=_context(),
        )

    assert failure.value.code == "input.path-invalid"
    assert list(project_root.iterdir()) == [project_root / "inputs"]


def test_nested_read_uses_an_anchored_capability(
    resolver: AnchoredPathResolver,
) -> None:
    capability = resolver.authorize(
        "inputs/nested/data.bin",
        "read",
        expected_kind="file",
        context=_context(),
    )

    assert capability.logical_path == "inputs/nested/data.bin"
    assert capability.root.logical_root == "."
    assert resolver.project_root.kind == "project-root"
    assert (
        resolver.read_bytes(capability, context=_context("path.read")) == b"input-bytes"
    )


def test_operation_classes_select_distinct_policy_roots() -> None:
    authorizer = ProjectPathAuthorizer(_project())
    expected: dict[PathOperation, tuple[str, str]] = {
        "write": (".research", "writable-root"),
        "generated-state": (".research", "generated-state-root"),
        "log": (".research", "log-root"),
        "temporary": (".research", "temporary-root"),
        "results": ("results", "results-root"),
    }

    for operation, (root, kind) in expected.items():
        authorization = authorizer.authorize(
            f"{root}/entry.bin",
            operation,
            expected_kind="file",
            context=_context(),
        )
        assert (authorization.logical_root, authorization.root_kind) == (root, kind)


def test_results_operation_rejects_string_prefix_and_wrong_root_without_writing(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    with pytest.raises(FrameworkFailure) as failure:
        resolver.authorize(
            "results-old/output.bin",
            "results",
            expected_kind="file",
            create_parents=True,
            context=_context(),
        )

    assert failure.value.code == "policy.path-denied"
    assert not (project_root / "results-old").exists()
    assert not (project_root / "results").exists()


@pytest.mark.parametrize("link_position", ["intermediate", "final"])
def test_symlinks_below_the_pinned_root_are_never_followed(
    resolver: AnchoredPathResolver,
    project_root: Path,
    tmp_path: Path,
    link_position: str,
) -> None:
    outside = tmp_path.parent / f"outside-{tmp_path.name}-{link_position}"
    outside.mkdir()
    (outside / "secret.bin").write_bytes(b"outside")
    if link_position == "intermediate":
        (project_root / "linked").symlink_to(outside, target_is_directory=True)
        logical_path = "linked/secret.bin"
    else:
        (project_root / "secret-link.bin").symlink_to(outside / "secret.bin")
        logical_path = "secret-link.bin"

    with pytest.raises(FrameworkFailure) as failure:
        resolver.authorize(
            logical_path,
            "read",
            expected_kind="file",
            context=_context(),
        )

    assert failure.value.code == "policy.path-denied"
    assert str(outside) not in failure.value.error.error.message
    assert str(outside) not in str(failure.value.error.error.details)
    assert (outside / "secret.bin").read_bytes() == b"outside"


def test_missing_parents_and_file_are_created_with_restrictive_permissions(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    capability = resolver.authorize(
        ".research/attempts/one/state.json",
        "generated-state",
        expected_kind="file",
        create_parents=True,
        context=_context(),
    )

    created = resolver.atomic_create(
        capability,
        b'{"state":"ready"}',
        context=_context("path.create"),
    )

    assert created.entry_identity is not None
    assert (
        project_root / ".research/attempts/one/state.json"
    ).read_bytes() == b'{"state":"ready"}'
    for directory in (
        project_root / ".research",
        project_root / ".research/attempts",
        project_root / ".research/attempts/one",
    ):
        assert stat.S_IMODE(directory.stat().st_mode) & ~0o700 == 0


def test_directory_creation_returns_a_revalidatable_capability(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    capability = resolver.authorize(
        "results/new-directory",
        "results",
        expected_kind="directory",
        context=_context(),
    )

    created = resolver.create_directory(
        capability, context=_context("path.create-directory")
    )

    resolver.revalidate(created, context=_context("path.revalidate"))
    assert (project_root / "results/new-directory").is_dir()


def test_in_place_file_change_invalidates_a_read_capability(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    capability = resolver.authorize(
        "inputs/nested/data.bin",
        "read",
        expected_kind="file",
        context=_context(),
    )
    (project_root / "inputs/nested/data.bin").write_bytes(b"changed-and-longer")

    with pytest.raises(FrameworkFailure) as failure:
        resolver.read_bytes(capability, context=_context("path.read"))

    assert failure.value.code == "state.path-changed"


def test_changed_parent_invalidates_capability_before_atomic_create(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    (project_root / "results" / "run").mkdir(parents=True)
    capability = resolver.authorize(
        "results/run/output.bin",
        "results",
        expected_kind="file",
        context=_context(),
    )
    (project_root / "results" / "run").rename(project_root / "results" / "old-run")
    (project_root / "results" / "run").mkdir()

    with pytest.raises(FrameworkFailure) as failure:
        resolver.atomic_create(
            capability,
            b"new output",
            context=_context("path.create"),
        )

    assert failure.value.code == "state.path-changed"
    assert not (project_root / "results" / "run" / "output.bin").exists()
    assert not (project_root / "results" / "old-run" / "output.bin").exists()


def test_exact_replacement_rejects_a_changed_destination(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    results = project_root / "results"
    results.mkdir()
    target = results / "output.bin"
    target.write_bytes(b"approved bytes")
    capability = resolver.authorize(
        "results/output.bin",
        "results",
        expected_kind="file",
        replacement="exact",
        context=_context(),
    )
    replacement = results / "replacement.tmp"
    replacement.write_bytes(b"unapproved replacement")
    os.replace(replacement, target)

    with pytest.raises(FrameworkFailure) as failure:
        resolver.atomic_create(
            capability,
            b"framework replacement",
            context=_context("path.create"),
        )

    assert failure.value.code == "state.path-changed"
    assert target.read_bytes() == b"unapproved replacement"


def test_exact_replacement_succeeds_only_for_the_authorized_entry(
    resolver: AnchoredPathResolver, project_root: Path
) -> None:
    results = project_root / "results"
    results.mkdir()
    target = results / "output.bin"
    target.write_bytes(b"old bytes")
    capability = resolver.authorize(
        "results/output.bin",
        "results",
        expected_kind="file",
        replacement="exact",
        context=_context(),
    )

    replaced = resolver.atomic_create(
        capability,
        b"new bytes",
        context=_context("path.replace"),
    )

    resolver.revalidate(replaced, context=_context("path.revalidate"))
    assert target.read_bytes() == b"new bytes"


def test_unexpected_entry_type_is_rejected(resolver: AnchoredPathResolver) -> None:
    with pytest.raises(FrameworkFailure) as failure:
        resolver.authorize(
            "inputs/nested",
            "read",
            expected_kind="file",
            context=_context(),
        )

    assert failure.value.code == "state.precondition-failed"


def test_recursive_inspection_stops_at_a_nested_symlink(
    resolver: AnchoredPathResolver, project_root: Path, tmp_path: Path
) -> None:
    outside = tmp_path.parent / f"outside-tree-{tmp_path.name}"
    outside.mkdir()
    (outside / "secret.bin").write_bytes(b"outside")
    (project_root / "inputs" / "nested" / "escape").symlink_to(
        outside, target_is_directory=True
    )
    capability = resolver.authorize(
        "inputs",
        "hash",
        expected_kind="directory",
        context=_context(),
    )

    with pytest.raises(FrameworkFailure) as failure:
        resolver.inspect_tree(capability, context=_context("path.inspect"))

    assert failure.value.code == "policy.path-denied"
    assert (outside / "secret.bin").read_bytes() == b"outside"


def test_trusted_project_binding_may_resolve_one_bootstrap_symlink(
    project_root: Path, tmp_path: Path
) -> None:
    alias = tmp_path.parent / f"project-alias-{tmp_path.name}"
    alias.symlink_to(project_root, target_is_directory=True)

    with AnchoredPathResolver(alias, _project(), context=_context()) as resolver:
        capability = resolver.authorize(
            "inputs/nested/data.bin",
            "read",
            expected_kind="file",
            context=_context(),
        )
        assert (
            resolver.read_bytes(capability, context=_context("path.read"))
            == b"input-bytes"
        )


def test_missing_nofollow_primitives_are_reported_as_unavailable(
    monkeypatch: pytest.MonkeyPatch, project_root: Path
) -> None:
    monkeypatch.delattr(os, "O_NOFOLLOW")

    with pytest.raises(FrameworkFailure) as failure:
        AnchoredPathResolver(project_root, _project(), context=_context())

    assert failure.value.code == "capability.unavailable"

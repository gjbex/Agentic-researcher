"""Backend-neutral contracts for authorized, anchored filesystem paths."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import BinaryIO, Literal, Protocol

from agentic_researcher.domain import ProjectSpecificationRef, QualifiedSHA256
from agentic_researcher.ports.errors import OperationContext

PathOperation = Literal[
    "read",
    "hash",
    "write",
    "generated-state",
    "results",
    "log",
    "temporary",
]
RootKind = Literal[
    "project-root",
    "readable-root",
    "writable-root",
    "generated-state-root",
    "results-root",
    "log-root",
    "temporary-root",
]
EntryKind = Literal["file", "directory"]
ReplacementPolicy = Literal["forbid", "exact"]


@dataclass(frozen=True, slots=True)
class FilesystemIdentity:
    """Local identity and mutation-sensitive metadata for one entry."""

    device: int
    inode: int
    kind: Literal["file", "directory", "other"]
    permissions: int
    size: int
    modified_ns: int
    changed_ns: int


@dataclass(frozen=True, slots=True)
class LogicalPathAuthorization:
    """Pure policy result before binding to a physical filesystem root."""

    project_spec: ProjectSpecificationRef
    logical_path: str
    logical_root: str
    relative_path: str
    operation: PathOperation
    expected_kind: EntryKind
    replacement: ReplacementPolicy
    create_parents: bool
    root_kind: RootKind


@dataclass(frozen=True, slots=True)
class PinnedRoot:
    """One trusted logical root bound to a pinned host directory."""

    root_id: str
    kind: RootKind
    logical_root: str
    physical_root: str
    identity: FilesystemIdentity
    verification_token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class AnchoredPath:
    """Capability for exactly one operation on one revalidatable path."""

    project_spec: ProjectSpecificationRef
    root: PinnedRoot
    logical_path: str
    relative_path: str
    operation: PathOperation
    expected_kind: EntryKind
    replacement: ReplacementPolicy
    parent_identity: FilesystemIdentity
    entry_identity: FilesystemIdentity | None
    verification_token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class PathEntry:
    """One safely inspected member of an anchored directory tree."""

    logical_path: str
    identity: FilesystemIdentity


@dataclass(frozen=True, slots=True)
class FileContentIdentity:
    """SHA-256 identity and exact length of one stable file read."""

    digest: QualifiedSHA256
    size_bytes: int


class PathResolverPort(Protocol):
    """Authorize and consume race-checked local path capabilities."""

    project_root: PinnedRoot

    def authorize(
        self,
        logical_path: str,
        operation: PathOperation,
        *,
        expected_kind: EntryKind,
        replacement: ReplacementPolicy = "forbid",
        create_parents: bool = False,
        context: OperationContext,
    ) -> AnchoredPath: ...

    def revalidate(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> None: ...

    def read_bytes(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> bytes: ...

    def hash_file(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> FileContentIdentity: ...

    def atomic_create(
        self,
        capability: AnchoredPath,
        payload: bytes,
        *,
        context: OperationContext,
    ) -> AnchoredPath: ...

    def atomic_copy(
        self,
        source: AnchoredPath,
        destination: AnchoredPath,
        expected: FileContentIdentity,
        *,
        context: OperationContext,
    ) -> AnchoredPath: ...

    def open_new_file(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> BinaryIO: ...

    def create_directory(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> AnchoredPath: ...

    def inspect_tree(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> tuple[PathEntry, ...]: ...


__all__ = [
    "AnchoredPath",
    "EntryKind",
    "FileContentIdentity",
    "FilesystemIdentity",
    "LogicalPathAuthorization",
    "PathEntry",
    "PathOperation",
    "PathResolverPort",
    "PinnedRoot",
    "ReplacementPolicy",
    "RootKind",
]

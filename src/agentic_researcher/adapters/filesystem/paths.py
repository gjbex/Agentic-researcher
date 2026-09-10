"""Race-aware local path resolver built on pinned directory descriptors."""

from __future__ import annotations

import errno
import hashlib
import os
import secrets
import stat
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from agentic_researcher.application.paths import (
    ProjectPathAuthorizer,
    portable_path_parts,
)
from agentic_researcher.domain import EffectState, ProjectSpec, specification_ref
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import (
    AnchoredPath,
    EntryKind,
    FileContentIdentity,
    FilesystemIdentity,
    LogicalPathAuthorization,
    PathEntry,
    PathOperation,
    PinnedRoot,
    ReplacementPolicy,
)

_READ_OPERATIONS = frozenset({"read", "hash"})
_MUTATING_OPERATIONS = frozenset(
    {"write", "generated-state", "results", "log", "temporary"}
)
PathFaultInjector = Callable[[str, str], None]


@dataclass(slots=True)
class _RootToken:
    descriptor: int
    physical_path: Path
    identity: FilesystemIdentity


def _identity(status: os.stat_result) -> FilesystemIdentity:
    if stat.S_ISREG(status.st_mode):
        kind = "file"
    elif stat.S_ISDIR(status.st_mode):
        kind = "directory"
    else:
        kind = "other"
    return FilesystemIdentity(
        device=status.st_dev,
        inode=status.st_ino,
        kind=kind,
        permissions=stat.S_IMODE(status.st_mode),
        size=status.st_size,
        modified_ns=status.st_mtime_ns,
        changed_ns=status.st_ctime_ns,
    )


def _same_entry(left: FilesystemIdentity, right: FilesystemIdentity) -> bool:
    return (left.device, left.inode, left.kind) == (
        right.device,
        right.inode,
        right.kind,
    )


class AnchoredPathResolver:
    """Bind Project path policy to no-follow, directory-relative operations."""

    implementation_id = "posix-dirfd-nofollow-v1"

    def __init__(
        self,
        project_root: Path,
        project: ProjectSpec,
        *,
        context: OperationContext,
        fault_injector: PathFaultInjector | None = None,
    ) -> None:
        self._ensure_primitives(context)
        if project.paths.repository_root != ".":
            raise framework_failure(
                "input.path-invalid",
                "A root-level Project binding requires repository_root '.'.",
                context=context,
                retry="never",
                effect="none",
                details={"reason": "repository-root-not-dot"},
            )
        self._authorizer = ProjectPathAuthorizer(project)
        self._project_ref = specification_ref(project)
        self._marker = object()
        self._closed = False
        self._fault_injector = fault_injector
        self._bound_roots: dict[tuple[str, str], PinnedRoot] = {}
        self._tokens: list[_RootToken] = []
        try:
            resolved = project_root.resolve(strict=True)
            descriptor = os.open(
                resolved,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
            )
            root_identity = _identity(os.fstat(descriptor))
            if root_identity.kind != "directory":
                raise OSError(errno.ENOTDIR, "Project root is not a directory")
        except (FileNotFoundError, NotADirectoryError) as error:
            raise framework_failure(
                "reference.not-found",
                "The selected Project root does not exist as a directory.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_root": "."},
            ) from error
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The selected Project root could not be pinned.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0, "logical_root": "."},
            ) from error
        self._project_token = _RootToken(descriptor, resolved, root_identity)
        self._tokens.append(self._project_token)
        self.project_root = PinnedRoot(
            root_id="project:project-root:.",
            kind="project-root",
            logical_root=".",
            physical_root=str(resolved),
            identity=root_identity,
            verification_token=self._project_token,
        )
        self._bound_roots[("project-root", ".")] = self.project_root

    def __enter__(self) -> AnchoredPathResolver:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def close(self) -> None:
        """Release every pinned descriptor owned by this resolver."""
        if self._closed:
            return
        self._closed = True
        for token in reversed(self._tokens):
            try:
                os.close(token.descriptor)
            except OSError:
                pass

    def authorize(
        self,
        logical_path: str,
        operation: PathOperation,
        *,
        expected_kind: EntryKind,
        replacement: ReplacementPolicy = "forbid",
        create_parents: bool = False,
        context: OperationContext,
    ) -> AnchoredPath:
        self._ensure_open(context)
        authorization = self._authorizer.authorize(
            logical_path,
            operation,
            expected_kind=expected_kind,
            replacement=replacement,
            create_parents=create_parents,
            context=context,
        )
        root = self._pin_root(authorization, context)
        parent, entry = self._snapshot(
            root,
            authorization,
            create_parents=create_parents,
            enforce_destination_policy=True,
            context=context,
        )
        return AnchoredPath(
            project_spec=authorization.project_spec,
            root=root,
            logical_path=authorization.logical_path,
            relative_path=authorization.relative_path,
            operation=authorization.operation,
            expected_kind=authorization.expected_kind,
            replacement=authorization.replacement,
            parent_identity=parent,
            entry_identity=entry,
            verification_token=self._marker,
        )

    def revalidate(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> None:
        self._authenticate(capability, context)
        try:
            self._verify_root(capability.root, context)
            authorization = self._authorization_from(capability)
            parent, entry = self._snapshot(
                capability.root,
                authorization,
                create_parents=False,
                enforce_destination_policy=False,
                context=context,
            )
        except FrameworkFailure as error:
            if error.code == "capability.unavailable":
                raise
            raise self._changed(capability, context) from error
        except OSError as error:
            raise self._changed(capability, context) from error
        if parent != capability.parent_identity or entry != capability.entry_identity:
            raise self._changed(capability, context)

    def read_bytes(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> bytes:
        if (
            capability.operation not in _READ_OPERATIONS
            or capability.expected_kind != "file"
        ):
            raise self._wrong_capability(
                "Reading bytes requires a file read or hash capability.", context
            )
        self.revalidate(capability, context=context)
        parent_fd, name = self._open_parent(capability, context)
        try:
            descriptor = os.open(
                name,
                os.O_RDONLY | os.O_NOFOLLOW,
                dir_fd=parent_fd,
            )
            try:
                before = _identity(os.fstat(descriptor))
                if before != capability.entry_identity or before.kind != "file":
                    raise self._changed(capability, context)
                chunks: list[bytes] = []
                while chunk := os.read(descriptor, 1024 * 1024):
                    chunks.append(chunk)
                after = _identity(os.fstat(descriptor))
                if after != before:
                    raise self._changed(capability, context)
                return b"".join(chunks)
            finally:
                os.close(descriptor)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise self._read_failure(capability, context, error) from error
        finally:
            os.close(parent_fd)

    def hash_file(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> FileContentIdentity:
        """Hash a stable file as a stream without retaining its payload."""
        if (
            capability.operation not in _READ_OPERATIONS
            or capability.expected_kind != "file"
        ):
            raise self._wrong_capability(
                "Hashing requires a file read or hash capability.", context
            )
        self.revalidate(capability, context=context)
        parent_fd, name = self._open_parent(capability, context)
        try:
            if capability.entry_identity is None:
                raise self._changed(capability, context)
            return self._hash_at(
                parent_fd,
                name,
                capability.entry_identity,
                capability,
                context,
            )
        except FrameworkFailure:
            raise
        except OSError as error:
            raise self._read_failure(capability, context, error) from error
        finally:
            os.close(parent_fd)

    def atomic_create(
        self,
        capability: AnchoredPath,
        payload: bytes,
        *,
        context: OperationContext,
    ) -> AnchoredPath:
        if (
            capability.operation not in _MUTATING_OPERATIONS
            or capability.expected_kind != "file"
        ):
            raise self._wrong_capability(
                "Atomic file creation requires a writable file capability.", context
            )
        if capability.relative_path == ".":
            raise self._wrong_capability(
                "A bound root cannot be replaced as a file target.", context
            )
        if capability.replacement == "forbid" and capability.entry_identity is not None:
            raise framework_failure(
                "conflict.already-exists",
                "The file creation capability does not permit replacement.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": capability.logical_path},
            )
        self.revalidate(capability, context=context)
        parent_fd, name = self._open_parent(capability, context)
        temporary_name: str | None = None
        published = False
        try:
            temporary_name, temporary_fd = self._create_temporary(parent_fd)
            try:
                self._inject("write", capability)
                view = memoryview(payload)
                while view:
                    written = os.write(temporary_fd, view)
                    if written == 0:
                        raise OSError(errno.EIO, "zero-byte file write")
                    view = view[written:]
                self._inject("flush", capability)
                os.fsync(temporary_fd)
            finally:
                os.close(temporary_fd)

            current = self._stat_optional(parent_fd, name, capability, context)
            if current != capability.entry_identity:
                raise self._changed(capability, context)
            self._inject("rename", capability)
            if capability.replacement == "forbid":
                try:
                    os.link(
                        temporary_name,
                        name,
                        src_dir_fd=parent_fd,
                        dst_dir_fd=parent_fd,
                        follow_symlinks=False,
                    )
                except FileExistsError as error:
                    raise self._changed(capability, context) from error
                os.unlink(temporary_name, dir_fd=parent_fd)
                temporary_name = None
            else:
                os.replace(
                    temporary_name,
                    name,
                    src_dir_fd=parent_fd,
                    dst_dir_fd=parent_fd,
                )
                temporary_name = None
            published = True
            os.fsync(parent_fd)
            self._inject("verification", capability)
            entry = self._stat_required(parent_fd, name, capability, context)
            if entry.kind != "file":
                raise self._changed(capability, context)
            actual = self._read_at(parent_fd, name, entry, capability, context)
            if actual != payload:
                raise framework_failure(
                    "integrity.digest-mismatch",
                    "Atomic file readback did not match the supplied bytes.",
                    context=context,
                    retry="unknown",
                    effect="partial",
                    details={"logical_path": capability.logical_path},
                )
            parent = _identity(os.fstat(parent_fd))
            return replace(
                capability,
                parent_identity=parent,
                entry_identity=entry,
            )
        except FrameworkFailure as error:
            if published and error.error.error.effect == "none":
                raise framework_failure(
                    error.code,
                    error.error.error.message,
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"logical_path": capability.logical_path},
                ) from error
            raise
        except OSError as error:
            effect = self._write_effect(
                parent_fd,
                name,
                payload,
                published=published,
                capability=capability,
                context=context,
            )
            raise self._write_failure(capability, context, error, effect) from error
        finally:
            if temporary_name is not None:
                try:
                    os.unlink(temporary_name, dir_fd=parent_fd)
                except OSError:
                    pass
            os.close(parent_fd)

    def atomic_copy(
        self,
        source: AnchoredPath,
        destination: AnchoredPath,
        expected: FileContentIdentity,
        *,
        context: OperationContext,
    ) -> AnchoredPath:
        """Stream one stable source into an atomically published destination."""
        if (
            source.operation not in _READ_OPERATIONS
            or source.expected_kind != "file"
            or destination.operation not in _MUTATING_OPERATIONS
            or destination.expected_kind != "file"
        ):
            raise self._wrong_capability(
                "Atomic copy requires a readable file and a writable file target.",
                context,
            )
        if destination.relative_path == ".":
            raise self._wrong_capability(
                "A bound root cannot be replaced as a file target.", context
            )
        if (
            destination.replacement == "forbid"
            and destination.entry_identity is not None
        ):
            raise framework_failure(
                "conflict.already-exists",
                "The file creation capability does not permit replacement.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": destination.logical_path},
            )
        self.revalidate(source, context=context)
        self.revalidate(destination, context=context)
        source_parent, source_name = self._open_parent(source, context)
        try:
            destination_parent, destination_name = self._open_parent(
                destination, context
            )
        except BaseException:
            os.close(source_parent)
            raise
        temporary_name: str | None = None
        source_fd: int | None = None
        published = False
        try:
            source_fd = os.open(
                source_name,
                os.O_RDONLY | os.O_NOFOLLOW,
                dir_fd=source_parent,
            )
            before = _identity(os.fstat(source_fd))
            if before != source.entry_identity or before.kind != "file":
                raise self._changed(source, context)
            temporary_name, temporary_fd = self._create_temporary(destination_parent)
            digest = hashlib.sha256()
            size = 0
            try:
                self._inject("write", destination)
                while chunk := os.read(source_fd, 1024 * 1024):
                    digest.update(chunk)
                    size += len(chunk)
                    view = memoryview(chunk)
                    while view:
                        written = os.write(temporary_fd, view)
                        if written == 0:
                            raise OSError(errno.EIO, "zero-byte file write")
                        view = view[written:]
                if _identity(os.fstat(source_fd)) != before:
                    raise self._changed(source, context)
                actual = FileContentIdentity(
                    digest=f"sha256:{digest.hexdigest()}", size_bytes=size
                )
                if actual != expected:
                    raise self._changed(source, context)
                self._inject("flush", destination)
                os.fsync(temporary_fd)
            finally:
                os.close(temporary_fd)

            current = self._stat_optional(
                destination_parent, destination_name, destination, context
            )
            if current != destination.entry_identity:
                raise self._changed(destination, context)
            self._inject("rename", destination)
            if destination.replacement == "forbid":
                try:
                    os.link(
                        temporary_name,
                        destination_name,
                        src_dir_fd=destination_parent,
                        dst_dir_fd=destination_parent,
                        follow_symlinks=False,
                    )
                except FileExistsError as error:
                    raise self._changed(destination, context) from error
                os.unlink(temporary_name, dir_fd=destination_parent)
                temporary_name = None
            else:
                os.replace(
                    temporary_name,
                    destination_name,
                    src_dir_fd=destination_parent,
                    dst_dir_fd=destination_parent,
                )
                temporary_name = None
            published = True
            os.fsync(destination_parent)
            self._inject("verification", destination)
            entry = self._stat_required(
                destination_parent, destination_name, destination, context
            )
            verified = self._hash_at(
                destination_parent,
                destination_name,
                entry,
                destination,
                context,
            )
            if verified != expected:
                raise framework_failure(
                    "integrity.digest-mismatch",
                    "Atomic file readback did not match the expected content identity.",
                    context=context,
                    retry="unknown",
                    effect="partial",
                    details={"logical_path": destination.logical_path},
                )
            return replace(
                destination,
                parent_identity=_identity(os.fstat(destination_parent)),
                entry_identity=entry,
            )
        except FrameworkFailure as error:
            if published and error.error.error.effect == "none":
                raise framework_failure(
                    error.code,
                    error.error.error.message,
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"logical_path": destination.logical_path},
                ) from error
            raise
        except OSError as error:
            effect: EffectState = "none"
            if published:
                try:
                    entry = self._stat_required(
                        destination_parent,
                        destination_name,
                        destination,
                        context,
                    )
                    effect = (
                        "complete"
                        if self._hash_at(
                            destination_parent,
                            destination_name,
                            entry,
                            destination,
                            context,
                        )
                        == expected
                        else "partial"
                    )
                except (FrameworkFailure, OSError):
                    effect = "unknown"
            raise self._write_failure(destination, context, error, effect) from error
        finally:
            if source_fd is not None:
                os.close(source_fd)
            if temporary_name is not None:
                try:
                    os.unlink(temporary_name, dir_fd=destination_parent)
                except OSError:
                    pass
            os.close(destination_parent)
            os.close(source_parent)

    def open_new_file(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> BinaryIO:
        """Exclusively open a confined file for a later process to write.

        The returned descriptor, rather than a host path, is intended to be
        handed to a subprocess. Callers must close it and obtain a fresh read
        capability before finalization because writing changes its identity.
        """
        if (
            capability.operation not in _MUTATING_OPERATIONS
            or capability.expected_kind != "file"
            or capability.replacement != "forbid"
        ):
            raise self._wrong_capability(
                "Opening a new file requires a non-replacing writable capability.",
                context,
            )
        if capability.relative_path == "." or capability.entry_identity is not None:
            raise framework_failure(
                "conflict.already-exists",
                "The file creation target already exists.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": capability.logical_path},
            )
        self.revalidate(capability, context=context)
        parent_fd, name = self._open_parent(capability, context)
        descriptor: int | None = None
        created = False
        try:
            descriptor = os.open(
                name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent_fd,
            )
            created = True
            os.fsync(parent_fd)
            entry = self._stat_required(parent_fd, name, capability, context)
            if entry.kind != "file":
                raise self._changed(capability, context)
            stream = os.fdopen(descriptor, "wb", closefd=True)
            descriptor = None
            return stream
        except FileExistsError as error:
            raise self._changed(capability, context) from error
        except FrameworkFailure as error:
            if created and error.error.error.effect == "none":
                raise framework_failure(
                    error.code,
                    error.error.error.message,
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"logical_path": capability.logical_path},
                ) from error
            raise
        except OSError as error:
            effect: EffectState = "complete" if created else "none"
            raise self._write_failure(capability, context, error, effect) from error
        finally:
            if descriptor is not None:
                os.close(descriptor)
            os.close(parent_fd)

    def create_directory(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> AnchoredPath:
        if (
            capability.operation not in _MUTATING_OPERATIONS
            or capability.expected_kind != "directory"
        ):
            raise self._wrong_capability(
                "Directory creation requires a writable directory capability.", context
            )
        if capability.relative_path == "." or capability.entry_identity is not None:
            raise framework_failure(
                "conflict.already-exists",
                "The directory creation target already exists.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": capability.logical_path},
            )
        self.revalidate(capability, context=context)
        parent_fd, name = self._open_parent(capability, context)
        created = False
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent_fd)
            created = True
            os.fsync(parent_fd)
            entry = self._stat_required(parent_fd, name, capability, context)
            if entry.kind != "directory":
                raise self._changed(capability, context)
            return replace(
                capability,
                parent_identity=_identity(os.fstat(parent_fd)),
                entry_identity=entry,
            )
        except FileExistsError as error:
            raise self._changed(capability, context) from error
        except FrameworkFailure as error:
            if created and error.error.error.effect == "none":
                raise framework_failure(
                    error.code,
                    error.error.error.message,
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"logical_path": capability.logical_path},
                ) from error
            raise
        except OSError as error:
            effect: EffectState = "unknown" if created else "none"
            raise self._write_failure(capability, context, error, effect) from error
        finally:
            os.close(parent_fd)

    def inspect_tree(
        self, capability: AnchoredPath, *, context: OperationContext
    ) -> tuple[PathEntry, ...]:
        if (
            capability.operation not in _READ_OPERATIONS
            or capability.expected_kind != "directory"
        ):
            raise self._wrong_capability(
                "Recursive inspection requires a readable directory capability.",
                context,
            )
        self.revalidate(capability, context=context)
        if (
            capability.entry_identity is not None
            and capability.entry_identity.device != capability.root.identity.device
        ):
            raise framework_failure(
                "policy.path-denied",
                "Recursive inspection cannot begin across a filesystem boundary.",
                context=context,
                retry="never",
                effect="none",
                details={
                    "logical_path": capability.logical_path,
                    "rule": "filesystem-boundary",
                },
            )
        directory_fd: int | None = None
        try:
            directory_fd = self._open_directory_target(capability, context)
            entries: list[PathEntry] = []
            base = portable_path_parts(capability.logical_path)
            self._inspect_directory(
                directory_fd,
                base,
                capability,
                context,
                entries,
            )
            return tuple(entries)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise self._read_failure(capability, context, error) from error
        finally:
            if directory_fd is not None:
                os.close(directory_fd)

    def _pin_root(
        self,
        authorization: LogicalPathAuthorization,
        context: OperationContext,
    ) -> PinnedRoot:
        key = (authorization.root_kind, authorization.logical_root)
        existing = self._bound_roots.get(key)
        if existing is not None:
            self._verify_root(existing, context)
            return existing
        if authorization.logical_root == ".":
            token = self._project_token
        else:
            create = authorization.operation in _MUTATING_OPERATIONS
            parts = portable_path_parts(authorization.logical_root)
            descriptor = self._walk_directories(
                self._project_token.descriptor,
                parts,
                create=create,
                logical_path=authorization.logical_root,
                context=context,
            )
            physical = self._project_token.physical_path.joinpath(*parts)
            token = _RootToken(descriptor, physical, _identity(os.fstat(descriptor)))
            self._tokens.append(token)
        root = PinnedRoot(
            root_id=f"project:{authorization.root_kind}:{authorization.logical_root}",
            kind=authorization.root_kind,
            logical_root=authorization.logical_root,
            physical_root=str(token.physical_path),
            identity=token.identity,
            verification_token=token,
        )
        self._bound_roots[key] = root
        return root

    def _snapshot(
        self,
        root: PinnedRoot,
        authorization: LogicalPathAuthorization,
        *,
        create_parents: bool,
        enforce_destination_policy: bool,
        context: OperationContext,
    ) -> tuple[FilesystemIdentity, FilesystemIdentity | None]:
        token = self._token(root, context)
        parts = portable_path_parts(authorization.relative_path)
        if not parts:
            entry = _identity(os.fstat(token.descriptor))
            parent = entry
        else:
            parent_fd = self._walk_directories(
                token.descriptor,
                parts[:-1],
                create=create_parents,
                logical_path=authorization.logical_path,
                context=context,
            )
            try:
                parent = _identity(os.fstat(parent_fd))
                entry = self._stat_optional(
                    parent_fd,
                    parts[-1],
                    None,
                    context,
                    logical_path=authorization.logical_path,
                )
            finally:
                os.close(parent_fd)

        if entry is None:
            if authorization.operation in _READ_OPERATIONS:
                raise framework_failure(
                    "reference.not-found",
                    "The authorized logical path does not exist.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"logical_path": authorization.logical_path},
                )
            if authorization.replacement == "exact":
                raise framework_failure(
                    "state.precondition-failed",
                    "Exact replacement requires an existing target.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"logical_path": authorization.logical_path},
                )
            return parent, None

        if entry.kind != authorization.expected_kind:
            raise framework_failure(
                "state.precondition-failed",
                "The path entry has an unexpected filesystem type.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "logical_path": authorization.logical_path,
                    "expected_type": authorization.expected_kind,
                    "actual_type": entry.kind,
                },
            )
        if (
            enforce_destination_policy
            and authorization.operation in _MUTATING_OPERATIONS
            and authorization.replacement == "forbid"
        ):
            raise framework_failure(
                "conflict.already-exists",
                "The authorized creation target already exists.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": authorization.logical_path},
            )
        return parent, entry

    def _walk_directories(
        self,
        start_fd: int,
        parts: tuple[str, ...],
        *,
        create: bool,
        logical_path: str,
        context: OperationContext,
    ) -> int:
        current = os.dup(start_fd)
        created_any = False
        try:
            for part in parts:
                before = self._lstat_at(current, part, logical_path, context)
                if before is None:
                    if not create:
                        raise framework_failure(
                            "reference.not-found",
                            "A logical path parent does not exist.",
                            context=context,
                            retry="after-change",
                            effect="none",
                            details={"logical_path": logical_path},
                        )
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=current)
                        created_any = True
                        os.fsync(current)
                    except FileExistsError:
                        pass
                    before = self._lstat_at(current, part, logical_path, context)
                if before is None or before.kind != "directory":
                    raise framework_failure(
                        "state.precondition-failed",
                        "A logical path parent is not a directory.",
                        context=context,
                        retry="after-change",
                        effect="none",
                        details={"logical_path": logical_path},
                    )
                try:
                    child = os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=current,
                    )
                except OSError as error:
                    if error.errno in {errno.ENOENT, errno.ENOTDIR, errno.ELOOP}:
                        raise framework_failure(
                            "state.path-changed",
                            "A logical path parent changed before it could be pinned.",
                            context=context,
                            retry="after-change",
                            effect="partial" if created_any else "none",
                            details={"logical_path": logical_path},
                        ) from error
                    raise
                opened = _identity(os.fstat(child))
                if opened != before:
                    os.close(child)
                    raise framework_failure(
                        "state.path-changed",
                        "A logical path parent changed while it was opened.",
                        context=context,
                        retry="after-change",
                        effect="none",
                        details={"logical_path": logical_path},
                    )
                os.close(current)
                current = child
            return current
        except FrameworkFailure as error:
            os.close(current)
            if created_any and error.error.error.effect == "none":
                raise framework_failure(
                    error.code,
                    error.error.error.message,
                    context=context,
                    retry=error.error.error.retry,
                    effect="partial",
                    details={"logical_path": logical_path},
                ) from error
            raise
        except OSError as error:
            os.close(current)
            raise framework_failure(
                "storage.write-failed" if create else "storage.unavailable",
                "A logical path parent could not be inspected or created safely.",
                context=context,
                retry="unknown" if created_any else "after-change",
                effect="partial" if created_any else "none",
                details={"logical_path": logical_path, "errno": error.errno or 0},
            ) from error
        except BaseException:
            os.close(current)
            raise

    def _lstat_at(
        self,
        parent_fd: int,
        name: str,
        logical_path: str,
        context: OperationContext,
    ) -> FilesystemIdentity | None:
        try:
            status = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "A logical path entry could not be inspected safely.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": logical_path, "errno": error.errno or 0},
            ) from error
        identity = _identity(status)
        if stat.S_ISLNK(status.st_mode):
            raise framework_failure(
                "policy.path-denied",
                "Symbolic links are not allowed below a pinned root.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": logical_path, "rule": "no-follow"},
            )
        if identity.kind == "other":
            raise framework_failure(
                "state.precondition-failed",
                "Special filesystem entries are not supported for this operation.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": logical_path, "actual_type": "other"},
            )
        return identity

    def _stat_optional(
        self,
        parent_fd: int,
        name: str,
        capability: AnchoredPath | None,
        context: OperationContext,
        *,
        logical_path: str | None = None,
    ) -> FilesystemIdentity | None:
        return self._lstat_at(
            parent_fd,
            name,
            logical_path or (capability.logical_path if capability else "."),
            context,
        )

    def _stat_required(
        self,
        parent_fd: int,
        name: str,
        capability: AnchoredPath,
        context: OperationContext,
    ) -> FilesystemIdentity:
        identity = self._stat_optional(parent_fd, name, capability, context)
        if identity is None:
            raise self._changed(capability, context)
        return identity

    def _open_parent(
        self, capability: AnchoredPath, context: OperationContext
    ) -> tuple[int, str]:
        token = self._token(capability.root, context)
        parts = portable_path_parts(capability.relative_path)
        if not parts:
            return os.dup(token.descriptor), "."
        parent = self._walk_directories(
            token.descriptor,
            parts[:-1],
            create=False,
            logical_path=capability.logical_path,
            context=context,
        )
        if _identity(os.fstat(parent)) != capability.parent_identity:
            os.close(parent)
            raise self._changed(capability, context)
        return parent, parts[-1]

    def _open_directory_target(
        self, capability: AnchoredPath, context: OperationContext
    ) -> int:
        if capability.relative_path == ".":
            token = self._token(capability.root, context)
            descriptor = os.dup(token.descriptor)
        else:
            parent, name = self._open_parent(capability, context)
            try:
                descriptor = os.open(
                    name,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=parent,
                )
            finally:
                os.close(parent)
        opened = _identity(os.fstat(descriptor))
        if opened != capability.entry_identity:
            os.close(descriptor)
            raise self._changed(capability, context)
        return descriptor

    def _inspect_directory(
        self,
        descriptor: int,
        prefix: tuple[str, ...],
        capability: AnchoredPath,
        context: OperationContext,
        entries: list[PathEntry],
    ) -> None:
        before = _identity(os.fstat(descriptor))
        try:
            names = sorted(os.listdir(descriptor))
        except OSError as error:
            raise self._read_failure(capability, context, error) from error
        for name in names:
            logical = "/".join((*prefix, name))
            identity = self._lstat_at(descriptor, name, logical, context)
            if identity is None:
                raise self._changed(capability, context)
            if identity.device != capability.root.identity.device:
                raise framework_failure(
                    "policy.path-denied",
                    "Recursive inspection cannot cross a filesystem boundary.",
                    context=context,
                    retry="never",
                    effect="none",
                    details={"logical_path": logical, "rule": "filesystem-boundary"},
                )
            entries.append(PathEntry(logical_path=logical, identity=identity))
            if identity.kind == "directory":
                child = os.open(
                    name,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
                try:
                    if _identity(os.fstat(child)) != identity:
                        raise self._changed(capability, context)
                    self._inspect_directory(
                        child,
                        (*prefix, name),
                        capability,
                        context,
                        entries,
                    )
                finally:
                    os.close(child)
        if _identity(os.fstat(descriptor)) != before:
            raise self._changed(capability, context)

    def _read_at(
        self,
        parent_fd: int,
        name: str,
        expected: FilesystemIdentity,
        capability: AnchoredPath,
        context: OperationContext,
    ) -> bytes:
        descriptor = os.open(
            name,
            os.O_RDONLY | os.O_NOFOLLOW,
            dir_fd=parent_fd,
        )
        try:
            if _identity(os.fstat(descriptor)) != expected:
                raise self._changed(capability, context)
            chunks: list[bytes] = []
            while chunk := os.read(descriptor, 1024 * 1024):
                chunks.append(chunk)
            if _identity(os.fstat(descriptor)) != expected:
                raise self._changed(capability, context)
            return b"".join(chunks)
        finally:
            os.close(descriptor)

    def _hash_at(
        self,
        parent_fd: int,
        name: str,
        expected: FilesystemIdentity,
        capability: AnchoredPath,
        context: OperationContext,
    ) -> FileContentIdentity:
        descriptor = os.open(
            name,
            os.O_RDONLY | os.O_NOFOLLOW,
            dir_fd=parent_fd,
        )
        try:
            if _identity(os.fstat(descriptor)) != expected:
                raise self._changed(capability, context)
            digest = hashlib.sha256()
            size = 0
            while chunk := os.read(descriptor, 1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
            if _identity(os.fstat(descriptor)) != expected:
                raise self._changed(capability, context)
            return FileContentIdentity(
                digest=f"sha256:{digest.hexdigest()}", size_bytes=size
            )
        finally:
            os.close(descriptor)

    @staticmethod
    def _create_temporary(parent_fd: int) -> tuple[str, int]:
        for _ in range(32):
            name = f".ar-{secrets.token_hex(16)}.tmp"
            try:
                descriptor = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent_fd,
                )
            except FileExistsError:
                continue
            return name, descriptor
        raise OSError(errno.EEXIST, "could not allocate a temporary entry")

    def _verify_root(self, root: PinnedRoot, context: OperationContext) -> None:
        token = self._token(root, context)
        try:
            descriptor_identity = _identity(os.fstat(token.descriptor))
            path_status = token.physical_path.lstat()
            path_identity = _identity(path_status)
        except OSError as error:
            raise framework_failure(
                "state.path-changed",
                "A pinned root is no longer available at its bound location.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_root": root.logical_root},
            ) from error
        if stat.S_ISLNK(path_status.st_mode) or not (
            _same_entry(descriptor_identity, token.identity)
            and _same_entry(path_identity, token.identity)
        ):
            raise framework_failure(
                "state.path-changed",
                "A pinned root changed after authorization.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_root": root.logical_root},
            )

    def _token(self, root: PinnedRoot, context: OperationContext) -> _RootToken:
        token = root.verification_token
        if not isinstance(token, _RootToken) or not any(
            token is owned for owned in self._tokens
        ):
            raise self._wrong_capability(
                "The pinned root was not created by this resolver.", context
            )
        return token

    def _authenticate(
        self, capability: AnchoredPath, context: OperationContext
    ) -> None:
        self._ensure_open(context)
        if (
            capability.verification_token is not self._marker
            or capability.project_spec != self._project_ref
        ):
            raise self._wrong_capability(
                "The path capability was not issued for this Project binding.", context
            )

    @staticmethod
    def _authorization_from(capability: AnchoredPath) -> LogicalPathAuthorization:
        return LogicalPathAuthorization(
            project_spec=capability.project_spec,
            logical_path=capability.logical_path,
            logical_root=capability.root.logical_root,
            relative_path=capability.relative_path,
            operation=capability.operation,
            expected_kind=capability.expected_kind,
            replacement=capability.replacement,
            create_parents=False,
            root_kind=capability.root.kind,
        )

    def _write_effect(
        self,
        parent_fd: int,
        name: str,
        payload: bytes,
        *,
        published: bool,
        capability: AnchoredPath,
        context: OperationContext,
    ) -> EffectState:
        if not published:
            return "none"
        try:
            entry = self._stat_required(
                parent_fd,
                name,
                capability,
                context,
            )
            return (
                "complete"
                if self._read_at(
                    parent_fd,
                    name,
                    entry,
                    capability,
                    context,
                )
                == payload
                else "partial"
            )
        except (FrameworkFailure, OSError):
            return "unknown"

    @staticmethod
    def _changed(
        capability: AnchoredPath, context: OperationContext
    ) -> FrameworkFailure:
        return framework_failure(
            "state.path-changed",
            "The authorized path or its parent changed before use.",
            context=context,
            retry="after-change",
            effect="none",
            details={"logical_path": capability.logical_path},
        )

    @staticmethod
    def _wrong_capability(message: str, context: OperationContext) -> FrameworkFailure:
        return framework_failure(
            "input.invalid",
            message,
            context=context,
            retry="never",
            effect="none",
        )

    @staticmethod
    def _read_failure(
        capability: AnchoredPath,
        context: OperationContext,
        error: OSError,
    ) -> FrameworkFailure:
        if error.errno in {errno.ENOENT, errno.ENOTDIR, errno.ELOOP}:
            return AnchoredPathResolver._changed(capability, context)
        return framework_failure(
            "storage.unavailable",
            "The authorized path could not be read safely.",
            context=context,
            retry="after-change",
            effect="none",
            details={
                "logical_path": capability.logical_path,
                "errno": error.errno or 0,
            },
        )

    @staticmethod
    def _write_failure(
        capability: AnchoredPath,
        context: OperationContext,
        error: OSError,
        effect: EffectState,
    ) -> FrameworkFailure:
        code = (
            "storage.quota-exceeded"
            if error.errno == errno.ENOSPC
            else "storage.write-failed"
        )
        return framework_failure(
            code,
            "The authorized path could not be written safely.",
            context=context,
            retry="after-change" if effect == "none" else "unknown",
            effect=effect,
            details={
                "logical_path": capability.logical_path,
                "errno": error.errno or 0,
            },
        )

    def _ensure_open(self, context: OperationContext) -> None:
        if self._closed:
            raise framework_failure(
                "capability.unavailable",
                "The anchored path resolver has been closed.",
                context=context,
                retry="after-change",
                effect="none",
            )

    def _inject(self, stage: str, capability: AnchoredPath) -> None:
        if self._fault_injector is not None:
            self._fault_injector(stage, capability.logical_path)

    @staticmethod
    def _ensure_primitives(context: OperationContext) -> None:
        required_flags = ("O_NOFOLLOW", "O_DIRECTORY")
        required_dir_fd = (os.open, os.stat, os.mkdir, os.link, os.unlink)
        if (
            any(not hasattr(os, name) for name in required_flags)
            or any(function not in os.supports_dir_fd for function in required_dir_fd)
            or os.stat not in os.supports_follow_symlinks
        ):
            raise framework_failure(
                "capability.unavailable",
                "This platform lacks required no-follow directory-relative primitives.",
                context=context,
                retry="after-change",
                effect="none",
                details={"capability": "posix-dirfd-nofollow"},
            )


__all__ = ["AnchoredPathResolver"]

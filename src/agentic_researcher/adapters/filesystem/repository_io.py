"""Directory-relative I/O for trusted repository-owner bindings.

The caller selects the owner roots during bootstrap, not through a scientific
request. This helper pins their existing directory identities and provides the
no-follow I/O needed for records, locks, and append-only journals. It is not a
second Project policy resolver or a sandbox for research processes.
"""

from __future__ import annotations

import errno
import fcntl
import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from uuid import uuid4

from agentic_researcher.ports.errors import OperationContext, framework_failure


class RootedFiles:
    """Pin directories and never traverse a link beneath an owner binding."""

    def __init__(self, root: Path) -> None:
        self.root = root.absolute()
        self._pins: dict[Path, tuple[int, int]] = {}
        self._mutex = Lock()
        # Capture existing ancestors without creating state. Missing or unsafe
        # components are handled with typed errors when an operation has context.
        if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
            return
        fd = os.open(self.root.anchor, self._directory_flags)
        prefix = Path(self.root.anchor)
        try:
            for part in self.root.parts[1:]:
                try:
                    child = os.open(part, self._directory_flags, dir_fd=fd)
                except OSError:
                    break
                os.close(fd)
                fd = child
                prefix /= part
                entry = os.fstat(fd)
                self._pins[prefix] = (entry.st_dev, entry.st_ino)
        finally:
            os.close(fd)

    @property
    def _directory_flags(self) -> int:
        return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    @staticmethod
    def _invalid(context: OperationContext):
        return framework_failure(
            "input.path-invalid",
            "Repository I/O requires no-follow directories and regular files.",
            context=context,
            retry="after-change",
            effect="none",
        )

    @contextmanager
    def _parent(self, relative: Path, *, create: bool, context: OperationContext):
        if relative.is_absolute() or ".." in relative.parts or not relative.name:
            raise self._invalid(context)
        if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
            raise framework_failure(
                "capability.unavailable",
                "Repository storage requires directory-relative no-follow I/O.",
                context=context,
                retry="after-change",
                effect="none",
            )
        directory = self.root / relative.parent
        fd = os.open(directory.anchor, self._directory_flags)
        prefix = Path(directory.anchor)
        try:
            for part in directory.parts[1:]:
                try:
                    child = os.open(part, self._directory_flags, dir_fd=fd)
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=fd)
                        os.fsync(fd)
                    except FileExistsError:
                        pass
                    child = os.open(part, self._directory_flags, dir_fd=fd)
                entry = os.fstat(child)
                prefix /= part
                identity = (entry.st_dev, entry.st_ino)
                with self._mutex:
                    previous = self._pins.setdefault(prefix, identity)
                if previous != identity:
                    os.close(child)
                    raise framework_failure(
                        "state.path-changed",
                        "A pinned repository directory changed before I/O.",
                        context=context,
                        retry="after-change",
                        effect="none",
                    )
                os.close(fd)
                fd = child
            yield fd, relative.name
        except OSError as error:
            if error.errno in {errno.ELOOP, errno.ENOTDIR}:
                raise self._invalid(context) from error
            raise
        finally:
            os.close(fd)

    def _regular(self, parent: int, name: str, context: OperationContext) -> bool:
        try:
            entry = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(entry.st_mode):
            raise self._invalid(context)
        return True

    def _open(self, parent: int, name: str, flags: int, context: OperationContext):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise self._invalid(context)
        return fd

    def exists(self, relative: Path, *, context: OperationContext) -> bool:
        try:
            with self._parent(relative, create=False, context=context) as (fd, name):
                return self._regular(fd, name, context)
        except FileNotFoundError:
            return False

    def ensure_directory(self, relative: Path, *, context: OperationContext) -> bool:
        """Create missing no-follow directory components and report new state."""
        probe = relative / ".ar-directory-probe"
        try:
            with self._parent(probe, create=False, context=context):
                return False
        except FileNotFoundError:
            with self._parent(probe, create=True, context=context):
                return True

    def verify_directory(self, relative: Path, *, context: OperationContext) -> None:
        """Require an existing pinned no-follow directory."""
        with self._parent(
            relative / ".ar-directory-probe", create=False, context=context
        ):
            return

    def read_bytes(self, relative: Path, *, context: OperationContext) -> bytes:
        with self._parent(relative, create=False, context=context) as (parent, name):
            with os.fdopen(
                self._open(parent, name, os.O_RDONLY, context), "rb"
            ) as stream:
                return stream.read()

    @staticmethod
    def _write(fd: int, payload: bytes) -> None:
        view = memoryview(payload)
        while view:
            written = os.write(fd, view)
            if written == 0:
                raise OSError(errno.EIO, "zero-byte repository write")
            view = view[written:]
        os.fsync(fd)

    def publish(
        self,
        relative: Path,
        payload: bytes,
        *,
        context: OperationContext,
        replace: bool = False,
        after_temp: Callable[[Path], None] | None = None,
    ) -> None:
        with self._parent(relative, create=True, context=context) as (parent, name):
            self._regular(parent, name, context)
            temporary = f".ar-{uuid4()}.tmp"
            fd = self._open(
                parent, temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, context
            )
            try:
                try:
                    self._write(fd, payload)
                    entry = os.fstat(fd)
                    temporary_identity = (entry.st_dev, entry.st_ino)
                finally:
                    os.close(fd)
                if after_temp is not None:
                    after_temp(self.root / relative.parent / temporary)
                # Reopen from the pinned binding after callbacks/temp writes;
                # a renamed directory or swapped link cannot redirect publication.
                with self._parent(relative, create=False, context=context) as (
                    fresh,
                    _,
                ):
                    if os.fstat(fresh).st_ino != os.fstat(parent).st_ino or (
                        os.fstat(fresh).st_dev != os.fstat(parent).st_dev
                    ):
                        raise self._invalid(context)
                    self._regular(fresh, name, context)
                    self._regular(parent, temporary, context)
                    entry = os.stat(temporary, dir_fd=parent, follow_symlinks=False)
                    if (entry.st_dev, entry.st_ino) != temporary_identity:
                        raise framework_failure(
                            "state.path-changed",
                            "The publication temporary file was replaced.",
                            context=context,
                            retry="after-change",
                            effect="none",
                        )
                    if replace:
                        os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=fresh)
                    else:
                        os.link(
                            temporary,
                            name,
                            src_dir_fd=parent,
                            dst_dir_fd=fresh,
                            follow_symlinks=False,
                        )
                    os.fsync(fresh)
            finally:
                try:
                    os.unlink(temporary, dir_fd=parent)
                except FileNotFoundError:
                    pass

    def append(
        self, relative: Path, payload: bytes, *, context: OperationContext
    ) -> None:
        with self._parent(relative, create=True, context=context) as (parent, name):
            new = not self._regular(parent, name, context)
            fd = self._open(
                parent, name, os.O_WRONLY | os.O_APPEND | os.O_CREAT, context
            )
            try:
                self._write(fd, payload)
            finally:
                os.close(fd)
            if new:
                os.fsync(parent)

    def truncate(
        self, relative: Path, length: int, *, context: OperationContext
    ) -> None:
        with self._parent(relative, create=False, context=context) as (parent, name):
            fd = self._open(parent, name, os.O_RDWR, context)
            try:
                os.ftruncate(fd, length)
                os.fsync(fd)
            finally:
                os.close(fd)

    @contextmanager
    def lock(
        self, relative: Path, *, context: OperationContext, blocking: bool = True
    ) -> Iterator[None]:
        with self._parent(relative, create=True, context=context) as (parent, name):
            self._regular(parent, name, context)
            fd = self._open(parent, name, os.O_RDWR | os.O_CREAT, context)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
                except BlockingIOError as error:
                    raise framework_failure(
                        "state.not-ready",
                        "Another delivery still owns this in-flight operation.",
                        context=context,
                        retry="safe",
                        effect="none",
                    ) from error
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

"""Bounded, read-only Git plumbing for repository admission."""

from __future__ import annotations

import os
import re
import selectors
import shutil
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from agentic_researcher.domain import raw_octets_digest
from agentic_researcher.ports.errors import OperationContext, framework_failure

_COMMANDS = {
    "root": ("rev-parse", "--show-toplevel"),
    "baseline": ("rev-parse", "--verify", "HEAD^{commit}"),
    "object-format": ("rev-parse", "--show-object-format"),
    "dirty": ("status", "--porcelain=v2", "-z", "--untracked-files=all"),
    "tracked": ("ls-files", "-z"),
    "index-state": ("ls-files", "--stage", "-z"),
    "untracked": ("ls-files", "--others", "--exclude-standard", "-z"),
}
GitInspection = Literal[
    "root",
    "baseline",
    "object-format",
    "dirty",
    "tracked",
    "index-state",
    "untracked",
    "revision-file",
    "revision-type",
    "revision-paths",
    "workspace-diff",
    "retention-ref",
    "revision-ancestor",
]
_MAX_BYTES = 8_388_608


class GitInspectionRunner:
    """Execute only the closed read-only commands needed by WP5."""

    def __init__(self, *, operational_environment: Mapping[str, str] | None = None):
        executable = shutil.which("git", path=os.defpath)
        if executable is None:
            self.executable = None
            self.digest = None
        else:
            self.executable = Path(executable).resolve()
            self.digest = raw_octets_digest(self.executable.read_bytes())
        self._environment = {
            name: value
            for name, value in (operational_environment or {}).items()
            if name in {"XDG_CONFIG_HOME", "XDG_CACHE_HOME"}
        }
        self._environment.update(
            PATH=os.defpath,
            LANG="C.UTF-8",
            LC_ALL="C.UTF-8",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_SYSTEM=os.devnull,
            GIT_TERMINAL_PROMPT="0",
        )

    def run(
        self,
        operation: GitInspection,
        *,
        cwd: Path,
        context: OperationContext,
        revision: str | None = None,
        path: str | None = None,
    ) -> bytes:
        """Capture bounded plumbing output, terminating and reaping on failure."""
        if operation == "retention-ref":
            from agentic_researcher.adapters.dvc.retention_names import (
                validate_retention_ref,
            )

            if revision is not None:
                raise ValueError("retention-ref accepts no revision operand")
            validate_retention_ref(path or "")
            arguments = (
                "for-each-ref",
                "--format=%(refname)%00%(objecttype)%00%(objectname)%00%(symref)",
                path,
            )
        elif operation == "revision-ancestor":
            if any(
                re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value or "") is None
                for value in (revision, path)
            ):
                raise ValueError("two full Git object IDs are required")
            arguments = ("merge-base", "--is-ancestor", path, revision)
        elif operation in {
            "revision-file",
            "revision-type",
            "revision-paths",
            "workspace-diff",
        }:
            from agentic_researcher.adapters.dvc.parameters import parameter_path

            if (
                revision is None
                or re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) is None
            ):
                raise ValueError("a full Git revision is required")
            if operation == "revision-file":
                parameter_path(path or "")
                arguments = ("show", f"{revision}:{path}")
            elif operation == "revision-type" and path is None:
                arguments = ("cat-file", "-t", revision)
            elif operation == "revision-paths" and path is None:
                arguments = ("ls-tree", "-r", "--name-only", "-z", revision)
            elif operation == "workspace-diff" and path is None:
                arguments = ("diff", "--name-only", "-z", revision, "--")
            else:
                raise ValueError("revision-type accepts no file operand")
        elif operation in _COMMANDS and revision is None and path is None:
            arguments = _COMMANDS[operation]
        else:
            raise ValueError("unknown Git inspection operation")
        if self.executable is None:
            raise self._failure(
                "capability.unavailable", "Git is unavailable.", context
            )
        try:
            observed = raw_octets_digest(self.executable.read_bytes())
        except OSError as error:
            raise self._failure(
                "capability.unavailable",
                "The pinned Git executable is unavailable.",
                context,
            ) from error
        if observed != self.digest:
            raise self._failure(
                "reference.stale", "The Git executable changed.", context
            )
        argv = (str(self.executable), "--no-optional-locks", *arguments)
        try:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=self._environment,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                close_fds=True,
                start_new_session=True,
            )
        except OSError as error:
            raise self._failure(
                "capability.unavailable", "Git could not launch.", context
            ) from error
        output = bytearray()
        diagnostics = bytearray()
        deadline = time.monotonic() + 10.0
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, output)
                selector.register(process.stderr, selectors.EVENT_READ, diagnostics)
                while selector.get_map():
                    if time.monotonic() >= deadline:
                        raise self._failure(
                            "execution.timeout", "Git inspection timed out.", context
                        )
                    for key, _events in selector.select(timeout=0.02):
                        chunk = os.read(key.fileobj.fileno(), 65_536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        if len(key.data) + len(chunk) > _MAX_BYTES:
                            raise self._failure(
                                "capability.unsupported",
                                "Git output exceeds its bound.",
                                context,
                            )
                        key.data.extend(chunk)
            try:
                status = process.wait(timeout=max(0.001, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as error:
                raise self._failure(
                    "execution.timeout", "Git inspection timed out.", context
                ) from error
            if status != 0:
                raise self._failure(
                    "reference.not-found",
                    "The Git repository or baseline is unavailable.",
                    context,
                )
            return bytes(output)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            process.stdout.close()
            process.stderr.close()

    @staticmethod
    def _failure(code, message: str, context: OperationContext):
        return framework_failure(
            code, message, context=context, retry="after-change", effect="none"
        )

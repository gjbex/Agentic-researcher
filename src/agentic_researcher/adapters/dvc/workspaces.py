"""Recoverable independent-checkout execution for production DVC Runs."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path, PurePosixPath

from pydantic import TypeAdapter, ValidationError

from agentic_researcher.adapters.dvc.commands import DvcCommandFactory
from agentic_researcher.adapters.dvc.data import file_objects, read_local_remote_object
from agentic_researcher.adapters.dvc.executor import (
    DvcProcessExecutor,
    dvc_attempt_name,
    dvc_experiment_ref,
)
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.adapters.dvc.parameters import parse_stage_target
from agentic_researcher.adapters.dvc.planning import (
    DvcPlanningIdentityResolver,
    DvcPlanningInput,
)
from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.application.configuration import PlanningContext
from agentic_researcher.domain import (
    CapabilityEnforcement,
    DvcWorkspaceBinding,
    FilesystemBinding,
    IdentityValue,
    NamedIdentity,
    ProjectSpec,
    Run,
    canonical_bytes,
    canonical_digest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.executors import ExecutionOutcome, PreparedExecution
from agentic_researcher.ports.paths import PathResolverPort
from agentic_researcher.ports.repositories import IdempotencyRepository
from agentic_researcher.ports.workspaces import ExecutionWorkspace

_OUTCOME = TypeAdapter(ExecutionOutcome)
_IDENTITY = TypeAdapter(IdentityValue)
_DESCRIPTOR = ".agentic-researcher-workspace.json"
_MAX_GIT_OUTPUT = 1_048_576
_MAX_DESCRIPTOR_BYTES = 65_536


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


def _failure(
    code: str,
    message: str,
    context: OperationContext,
    *,
    effect: str = "none",
    retry: str = "after-change",
    details: dict[str, bool | int | float | str] | None = None,
) -> FrameworkFailure:
    return framework_failure(
        code,
        message,
        context=context,
        retry=retry,
        effect=effect,
        details=details,
    )


def _read_descriptor(allocation: Path) -> bytes:
    parent_fd = os.open(allocation, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    descriptor_fd = None
    try:
        descriptor_fd = os.open(
            _DESCRIPTOR,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=parent_fd,
        )
        before = os.fstat(descriptor_fd)
        if not stat.S_ISREG(before.st_mode) or before.st_size > _MAX_DESCRIPTOR_BYTES:
            raise ValueError("invalid workspace descriptor")
        chunks = []
        total = 0
        while chunk := os.read(descriptor_fd, 16_384):
            total += len(chunk)
            if total > _MAX_DESCRIPTOR_BYTES:
                raise ValueError("workspace descriptor exceeded its bound")
            chunks.append(chunk)
        after = os.fstat(descriptor_fd)
        at_path = os.stat(_DESCRIPTOR, dir_fd=parent_fd, follow_symlinks=False)

        def identity(item):
            return (
                item.st_dev,
                item.st_ino,
                item.st_mode,
                item.st_size,
                item.st_mtime_ns,
                item.st_ctime_ns,
            )

        if identity(before) != identity(after) or identity(after) != identity(at_path):
            raise ValueError("workspace descriptor changed during read")
        return b"".join(chunks)
    finally:
        if descriptor_fd is not None:
            os.close(descriptor_fd)
        os.close(parent_fd)


class GitWorkspaceRunner:
    """Run only the closed Git operations needed for clone/ref transfer."""

    def __init__(self) -> None:
        inspection = GitInspectionRunner()
        if inspection.executable is None or inspection.digest is None:
            raise RuntimeError("Git is unavailable")
        self.executable = inspection.executable
        self.digest = inspection.digest
        self.environment = {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PATH": os.defpath,
        }

    def allocate(
        self,
        *,
        source: Path,
        destination: Path,
        baseline: str,
        context: OperationContext,
    ) -> None:
        self._run(
            source,
            "clone",
            "--quiet",
            "--no-hardlinks",
            str(source),
            str(destination),
            context=context,
        )
        self._run(
            destination,
            "checkout",
            "--quiet",
            "--detach",
            baseline,
            context=context,
        )
        for key, value in (
            ("user.name", "Agentic Researcher workspace"),
            ("user.email", "workspace@example.invalid"),
            ("commit.gpgsign", "false"),
        ):
            self._run(destination, "config", "--local", key, value, context=context)
        self.verify_allocation(destination, baseline=baseline, context=context)

    def verify_allocation(
        self, destination: Path, *, baseline: str, context: OperationContext
    ) -> None:
        try:
            repository_status = destination.lstat()
            git_dir = (destination / ".git").lstat()
        except OSError as error:
            raise _failure(
                "storage.unavailable",
                "The execution checkout is incomplete.",
                context,
                effect="partial",
                retry="unknown",
            ) from error
        if (
            not stat.S_ISDIR(repository_status.st_mode)
            or not stat.S_ISDIR(git_dir.st_mode)
            or (destination / ".git/objects/info/alternates").exists()
        ):
            raise _failure(
                "capability.unsupported",
                "Execution requires an independent Git checkout without alternates.",
                context,
                effect="partial",
                retry="never",
            )
        if self._line(destination, "rev-parse", "HEAD", context=context) != baseline:
            raise _failure(
                "reference.stale",
                "The execution checkout is not detached at the frozen baseline.",
                context,
                effect="partial",
                retry="never",
            )
        if self._line(
            destination, "rev-parse", "--show-toplevel", context=context
        ) != str(destination):
            raise _failure(
                "input.path-invalid",
                "The execution checkout Git root is ambiguous.",
                context,
                effect="partial",
                retry="never",
            )

    def transfer(
        self,
        *,
        source_owner: Path,
        workspace: Path,
        native_ref: str,
        revision: str,
        baseline: str,
        context: OperationContext,
    ) -> None:
        if self._line(workspace, "rev-parse", native_ref, context=context) != revision:
            raise _failure(
                "reference.stale",
                "The workspace native ref contradicts the exact experiment revision.",
                context,
                effect="partial",
                retry="never",
            )
        self._run(
            source_owner,
            "fetch",
            "--quiet",
            "--no-tags",
            str(workspace),
            native_ref,
            context=context,
        )
        if (
            self._line(source_owner, "rev-parse", "FETCH_HEAD", context=context)
            != revision
        ):
            raise _failure(
                "integrity.digest-mismatch",
                "Git fetched a revision other than the selected native experiment.",
                context,
                effect="partial",
                retry="never",
            )
        if (
            self._line(source_owner, "rev-parse", f"{revision}^1", context=context)
            != baseline
        ):
            raise _failure(
                "reference.stale",
                "The transferred experiment is not based on the frozen baseline.",
                context,
                effect="partial",
                retry="never",
            )
        existing = self._optional_line(
            source_owner, "rev-parse", "--verify", native_ref, context=context
        )
        if existing is not None and existing != revision:
            raise _failure(
                "conflict.already-exists",
                "The durable native ref is occupied by another revision.",
                context,
                effect="partial",
                retry="never",
            )
        if existing is None:
            object_format = self._line(
                source_owner, "rev-parse", "--show-object-format", context=context
            )
            zero = "0" * {"sha1": 40, "sha256": 64}.get(object_format, 0)
            if not zero:
                raise _failure(
                    "capability.unsupported",
                    "The Git object format is unsupported for exact ref transfer.",
                    context,
                    effect="partial",
                    retry="never",
                )
            completed = self._run(
                source_owner,
                "update-ref",
                native_ref,
                revision,
                zero,
                context=context,
                check=False,
            )
            if (
                completed.returncode != 0
                and self._optional_line(
                    source_owner, "rev-parse", "--verify", native_ref, context=context
                )
                != revision
            ):
                raise _failure(
                    "conflict.concurrent-change",
                    "The durable native ref changed during create-once transfer.",
                    context,
                    effect="partial",
                    retry="unknown",
                )

    def _optional_line(
        self, cwd: Path, *arguments: str, context: OperationContext
    ) -> str | None:
        result = self._run(cwd, *arguments, context=context, check=False)
        if result.returncode != 0:
            return None
        return self._decode_line(result.stdout, context)

    def _line(self, cwd: Path, *arguments: str, context: OperationContext) -> str:
        result = self._run(cwd, *arguments, context=context)
        return self._decode_line(result.stdout, context)

    @staticmethod
    def _decode_line(payload: bytes, context: OperationContext) -> str:
        try:
            line = payload.decode("utf-8").removesuffix("\n")
        except UnicodeError as error:
            raise _failure(
                "capability.unsupported", "Git output must be UTF-8.", context
            ) from error
        if not line or "\n" in line or "\r" in line:
            raise _failure(
                "capability.unsupported",
                "Git output must be one bounded line.",
                context,
            )
        return line

    def _run(
        self,
        cwd: Path,
        *arguments: str,
        context: OperationContext,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            if raw_octets_digest(self.executable.read_bytes()) != self.digest:
                raise OSError("Git executable identity changed")
            completed = subprocess.run(
                (str(self.executable), *arguments),
                cwd=cwd,
                env=self.environment,
                check=False,
                shell=False,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise _failure(
                "storage.write-failed",
                "The bounded Git workspace operation could not complete.",
                context,
                effect="partial",
                retry="unknown",
                details={"operation": arguments[0] if arguments else "unknown"},
            ) from error
        if (
            len(completed.stdout) > _MAX_GIT_OUTPUT
            or len(completed.stderr) > _MAX_GIT_OUTPUT
        ):
            raise _failure(
                "policy.limit-exceeded",
                "Git workspace diagnostics exceeded their bound.",
                context,
                effect="partial",
                retry="never",
            )
        if check and completed.returncode != 0:
            raise _failure(
                "storage.write-failed",
                "The bounded Git workspace operation failed.",
                context,
                effect="partial",
                retry="unknown",
                details={
                    "operation": arguments[0] if arguments else "unknown",
                    "exit_status": completed.returncode,
                },
            )
        return completed


class DvcWorkspaceAllocator:
    """Allocate authenticated private directories beneath one pinned site root."""

    def __init__(
        self,
        *,
        allocation_root: Path,
        source_root: Path,
        project: ProjectSpec,
        git: GitWorkspaceRunner | None = None,
    ) -> None:
        if not shutil.rmtree.avoids_symlink_attacks:
            raise RuntimeError(
                "safe workspace cleanup requires descriptor-relative rmtree"
            )
        self.root = allocation_root.resolve(strict=True)
        self.source_root = source_root.resolve(strict=True)
        self.project = project
        self._git = git or GitWorkspaceRunner()
        root_status = self.root.lstat()
        if not stat.S_ISDIR(root_status.st_mode):
            raise ValueError("workspace allocation root must be a directory")
        self._root_identity = (root_status.st_dev, root_status.st_ino)

    def allocate(self, run: Run, *, context: OperationContext) -> ExecutionWorkspace:
        if run.project_spec != specification_ref(self.project):
            raise _failure(
                "reference.stale",
                "The workspace allocator belongs to another Project.",
                context,
                retry="never",
            )
        key = context.idempotency_key
        if key is None:
            raise _failure(
                "input.invalid",
                "Workspace allocation requires an idempotency key.",
                context,
            )
        allocation_id = hashlib.sha256(
            f"{self.project.project_uid}:{run.id}:{key}".encode()
        ).hexdigest()[:32]
        relative = (self.project.project_uid, run.id, allocation_id)
        allocation = self._private_path(relative, context)
        repository = allocation / "repository"
        descriptor = canonical_bytes(
            {
                "schema_version": 1,
                "project": run.project_spec,
                "run": run.exact_ref(),
                "baseline_oid": run.code_identity.revision,
                "allocation_id": allocation_id,
                "source_root": str(self.source_root),
            }
        )
        marker = allocation / _DESCRIPTOR
        if marker.exists() or marker.is_symlink():
            try:
                if _read_descriptor(allocation) != descriptor:
                    raise ValueError("descriptor mismatch")
            except (OSError, ValueError) as error:
                raise _failure(
                    "conflict.already-exists",
                    "The execution allocation has conflicting ownership metadata.",
                    context,
                    effect="partial",
                    retry="never",
                ) from error
        else:
            try:
                parent_fd = os.open(
                    allocation, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                )
                try:
                    descriptor_fd = os.open(
                        marker.name,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600,
                        dir_fd=parent_fd,
                    )
                    try:
                        remaining = memoryview(descriptor)
                        while remaining:
                            written = os.write(descriptor_fd, remaining)
                            if written <= 0:
                                raise OSError("short workspace descriptor write")
                            remaining = remaining[written:]
                        os.fsync(descriptor_fd)
                    finally:
                        os.close(descriptor_fd)
                finally:
                    os.close(parent_fd)
            except OSError as error:
                raise _failure(
                    "storage.write-failed",
                    "The workspace ownership descriptor could not be created.",
                    context,
                    effect="partial",
                    retry="unknown",
                ) from error
        if repository.exists() or repository.is_symlink():
            self._git.verify_allocation(
                repository, baseline=run.code_identity.revision, context=context
            )
        else:
            self._git.allocate(
                source=self.source_root,
                destination=repository,
                baseline=run.code_identity.revision,
                context=context,
            )
        identity = self._identity(allocation, descriptor, context)
        return ExecutionWorkspace(
            allocation_root=str(allocation),
            repository_root=str(repository),
            baseline_oid=run.code_identity.revision,
            identity=identity,
        )

    @contextmanager
    def resolver(self, allocation: ExecutionWorkspace, *, context: OperationContext):
        self._authenticate(allocation, context)
        self._git.verify_allocation(
            Path(allocation.repository_root),
            baseline=allocation.baseline_oid,
            context=context,
        )
        with AnchoredPathResolver(
            Path(allocation.repository_root), self.project, context=context
        ) as resolver:
            yield resolver

    def release(
        self, allocation: ExecutionWorkspace, *, context: OperationContext
    ) -> None:
        path = Path(allocation.allocation_root)
        if not path.exists() and not path.is_symlink():
            return
        self._authenticate(allocation, context)
        shutil.rmtree(path)

    def _authenticate(
        self, allocation: ExecutionWorkspace, context: OperationContext
    ) -> None:
        allocation_path = Path(allocation.allocation_root)
        try:
            relative = allocation_path.relative_to(self.root)
        except ValueError as error:
            raise _failure(
                "input.path-invalid", "Workspace lies outside its pinned root.", context
            ) from error
        if len(relative.parts) != 3 or Path(allocation.repository_root) != (
            allocation_path / "repository"
        ):
            raise _failure(
                "input.path-invalid", "Workspace allocation shape is invalid.", context
            )
        try:
            payload = _read_descriptor(allocation_path)
        except (OSError, ValueError) as error:
            raise _failure(
                "storage.unavailable",
                "Workspace ownership metadata is unavailable.",
                context,
                effect="partial",
                retry="unknown",
            ) from error
        if self._identity(allocation_path, payload, context) != allocation.identity:
            raise _failure(
                "state.path-changed",
                "Workspace allocation identity changed.",
                context,
                effect="partial",
                retry="unknown",
            )

    def _private_path(
        self, components: tuple[str, ...], context: OperationContext
    ) -> Path:
        root_status = self.root.lstat()
        if (root_status.st_dev, root_status.st_ino) != self._root_identity:
            raise _failure(
                "state.path-changed", "Workspace allocation root changed.", context
            )
        descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        current = self.root
        try:
            for component in components:
                if not component or component in {".", ".."} or "/" in component:
                    raise ValueError("invalid allocation component")
                try:
                    os.mkdir(component, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                next_descriptor = os.open(
                    component,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor,
                )
                os.close(descriptor)
                descriptor = next_descriptor
                status = os.fstat(descriptor)
                if stat.S_IMODE(status.st_mode) & ~0o700:
                    raise OSError("allocation directory permissions are not private")
                current /= component
        except (OSError, ValueError) as error:
            raise _failure(
                "input.path-invalid",
                "A private execution allocation could not be established.",
                context,
                effect="partial",
                retry="unknown",
            ) from error
        finally:
            os.close(descriptor)
        return current

    @staticmethod
    def _identity(
        path: Path, descriptor: bytes, context: OperationContext
    ) -> IdentityValue:
        try:
            status = path.lstat()
            repository_status = (path / "repository").lstat()
        except OSError as error:
            raise _failure(
                "storage.unavailable", "Workspace allocation is unavailable.", context
            ) from error
        if not stat.S_ISDIR(status.st_mode) or not stat.S_ISDIR(
            repository_status.st_mode
        ):
            raise _failure(
                "input.path-invalid",
                "Workspace allocation is not a directory.",
                context,
            )
        return IdentityValue(
            kind="workspace-allocation-v1",
            value=canonical_digest(
                {
                    "descriptor": raw_octets_digest(descriptor),
                    "device": str(status.st_dev),
                    "inode": str(status.st_ino),
                    "permissions": oct(stat.S_IMODE(status.st_mode)),
                    "repository_device": str(repository_status.st_dev),
                    "repository_inode": str(repository_status.st_ino),
                    "repository_permissions": oct(
                        stat.S_IMODE(repository_status.st_mode)
                    ),
                }
            ),
        )


class IsolatedDvcExecutor:
    """Wrap DVC execution with allocation, durable transfer, and cleanup."""

    def __init__(
        self,
        *,
        project: ProjectSpec,
        binding: DvcWorkspaceBinding,
        allocator: DvcWorkspaceAllocator,
        source_executor: DvcProcessExecutor,
        source_planning: DvcPlanningIdentityResolver,
        source_context: PlanningContext,
        source_resolver: PathResolverPort,
        admission,
        inputs: dict[str, DvcPlanningInput],
        logs,
        runner,
        isolation_journal: IdempotencyRepository,
        execution_journal: IdempotencyRepository,
        git: GitWorkspaceRunner | None = None,
    ) -> None:
        self.project = project
        self.binding = binding
        self.allocator = allocator
        self.source_executor = source_executor
        self.source_planning = source_planning
        self.source_context = source_context
        self.source_resolver = source_resolver
        self.admission = admission
        self.inputs = dict(inputs)
        self.logs = logs
        self.runner = runner
        self.isolation_journal = isolation_journal
        self.execution_journal = execution_journal
        self.git = git or GitWorkspaceRunner()
        self.source_root = Path(source_resolver.project_root.physical_root)
        self.cache_root = self.source_root / ".dvc/cache"
        self._cache_identity = None
        self.remote_root = Path(binding.object_remote_root).resolve(strict=True)
        remote_status = self.remote_root.lstat()
        self._remote_identity = (
            remote_status.st_dev,
            remote_status.st_ino,
            remote_status.st_mode,
        )

    def inspect(self) -> tuple[CapabilityEnforcement, ...]:
        return self.source_executor.inspect()

    def prepare(self, project, run, **arguments) -> PreparedExecution:
        prepared = self.source_executor.prepare(project, run, **arguments)
        return replace(
            prepared,
            capabilities=self.inspect(),
            descriptor=prepared.descriptor.model_copy(
                update={"name": "isolated-dvc-process"}
            ),
        )

    def submission_recorded(self, *, context: OperationContext) -> bool:
        reservation = self.isolation_journal.read(context=context)
        return (
            reservation is not None
            and "isolation.submitted" in reservation.completed_steps
        )

    def execute(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        working_directory,
        confined_paths,
        logs,
        cancellation,
        on_submitted,
        on_started,
        context: OperationContext,
    ) -> ExecutionOutcome:
        if resolver is not self.source_resolver:
            logs.close(context=context)
            raise _failure(
                "capability.incompatible",
                "The isolated executor requires its pinned source Project.",
                context,
            )
        delegated = False
        try:
            for path in (working_directory, *confined_paths):
                resolver.revalidate(path, context=context)
            self.source_planning.verify_run(prepared.run, self.source_context)
            reservation = self._reserve(prepared.run, context)
            cached = reservation.payload_for("isolation.outcome")
            if cached is not None:
                outcome = self._decode_outcome(cached, context)
                self._release_if_needed(reservation, outcome, context)
                logs.close(context=context)
                return outcome
            allocation = self._allocation(prepared.run, reservation, context)
            with self.allocator.resolver(allocation, context=context) as workspace:
                inner = self._inner(workspace, prepared.run, context)
                self._configure_workspace(workspace, context)

                def submitted() -> None:
                    current = self.isolation_journal.read(context=context)
                    assert current is not None
                    self.isolation_journal.record_step(
                        current, "isolation.submitted", context=context
                    )
                    on_submitted()

                delegated = True
                outcome = inner.execute(
                    prepared=prepared,
                    resolver=workspace,
                    working_directory=workspace.authorize(
                        prepared.run.execution.working_directory,
                        "read",
                        expected_kind="directory",
                        context=context,
                    ),
                    confined_paths=(),
                    logs=logs,
                    cancellation=cancellation,
                    on_submitted=submitted,
                    on_started=on_started,
                    context=context,
                )
                outcome = self._finish(
                    prepared.run, allocation, workspace, outcome, context
                )
            reservation = self.isolation_journal.read(context=context)
            assert reservation is not None
            reservation = self.isolation_journal.record_step(
                reservation,
                "isolation.outcome",
                payload=canonical_bytes(asdict(outcome)).decode(),
                context=context,
            )
            self._release_if_needed(reservation, outcome, context)
            return outcome
        except BaseException:
            if not delegated:
                logs.close(context=context)
            raise

    def reconcile(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        context: OperationContext,
    ) -> ExecutionOutcome:
        if resolver is not self.source_resolver:
            raise _failure(
                "capability.incompatible",
                "DVC reconciliation belongs to another source Project.",
                context,
            )
        reservation = self.isolation_journal.read(context=context)
        if (
            reservation is None
            or "isolation.submitted" not in reservation.completed_steps
        ):
            raise _failure(
                "state.not-ready", "No isolated DVC submission is recorded.", context
            )
        cached = reservation.payload_for("isolation.outcome")
        if cached is not None:
            outcome = self._decode_outcome(cached, context)
            self._release_if_needed(reservation, outcome, context)
            return outcome
        allocation = self._decode_allocation(
            reservation.payload_for("isolation.allocated"), context
        )
        with self.allocator.resolver(allocation, context=context) as workspace:
            inner = self._inner(workspace, prepared.run, context)
            outcome = inner.reconcile(
                prepared=prepared, resolver=workspace, context=context
            )
            outcome = self._finish(
                prepared.run, allocation, workspace, outcome, context
            )
        reservation = self.isolation_journal.read(context=context)
        assert reservation is not None
        reservation = self.isolation_journal.record_step(
            reservation,
            "isolation.outcome",
            payload=canonical_bytes(asdict(outcome)).decode(),
            context=context,
        )
        self._release_if_needed(reservation, outcome, context)
        return outcome

    def _reserve(self, run: Run, context: OperationContext):
        identity = self.source_resolver.project_root.identity
        return self.isolation_journal.reserve(
            canonical_digest(
                {
                    "contract": "isolated-dvc-workspace-v1",
                    "run": run.exact_ref(),
                    "source_root": {
                        "device": str(identity.device),
                        "inode": str(identity.inode),
                        "kind": identity.kind,
                        "permissions": oct(identity.permissions),
                        "size": str(identity.size),
                        "modified_ns": str(identity.modified_ns),
                        "changed_ns": str(identity.changed_ns),
                    },
                    "binding": self.binding,
                }
            ),
            context=context,
        )

    def _allocation(self, run, reservation, context):
        payload = reservation.payload_for("isolation.allocated")
        if payload is not None:
            return self._decode_allocation(payload, context)
        allocation = self.allocator.allocate(run, context=context)
        self.isolation_journal.record_step(
            reservation,
            "isolation.allocated",
            payload=canonical_bytes(asdict(allocation)).decode(),
            context=context,
        )
        return allocation

    def _inner(self, resolver, run, context):
        planning_context = replace(
            self.source_context, project_root=resolver.project_root.physical_root
        )
        planning = DvcPlanningIdentityResolver(
            admission=self.admission,
            inputs=self.inputs,
            logs=self.logs,
            operation_context=context,
            runner=self.runner,
        )
        return DvcProcessExecutor(
            planning=planning,
            planning_context=planning_context,
            journal=self.execution_journal,
            resolver=resolver,
            admission=self.admission,
            logs=self.logs,
            runner=self.runner,
            isolated_workspace=True,
        )

    def _configure_workspace(self, resolver, context):
        self._revalidate_remote(context)
        self._revalidate_cache(context, establish=False)
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        commands = [
            *DvcCommandFactory.configure_cache(directory=str(self.cache_root)),
            DvcCommandFactory.remote_add(
                name=self.binding.remote_name, directory=str(self.remote_root)
            ),
        ]
        for item in sorted(self.inputs.values(), key=lambda value: value.pointer):
            if not item.pointer.endswith(".dvc"):
                raise _failure(
                    "capability.unsupported",
                    "Isolated input restoration currently requires an explicit .dvc pointer.",
                    context,
                )
            commands.append(
                DvcCommandFactory.pull(
                    remote=self.binding.remote_name, target=item.pointer
                )
            )
        for command in commands:
            result = self.runner.run(
                command,
                executable=self.admission.executable,
                admission=self.admission,
                resolver=resolver,
                working_directory=root,
                logs=self.logs(command),
                cancellation=_NeverCancelled(),
                timeout_seconds=60.0,
                context=context,
            )
            if result.state != "succeeded":
                raise _failure(
                    "storage.write-failed",
                    "The isolated DVC workspace could not be configured/materialized.",
                    context,
                    effect="partial" if result.effect != "none" else "none",
                    retry="unknown",
                    details={"operation": command.operation},
                )
        self._revalidate_cache(context, establish=True)

    def _finish(self, run, allocation, resolver, outcome, context):
        binding = FilesystemBinding(
            kind="temporary-root",
            logical_root="execution-workspace",
            physical_root=allocation.repository_root,
            identity=allocation.identity,
        )
        identities = [
            *outcome.identities,
            NamedIdentity(id="dvc-workspace-allocation", identity=allocation.identity),
        ]
        if outcome.state == "succeeded":
            transfer = self._transfer(run, allocation, resolver, outcome, context)
            identities.append(
                NamedIdentity(
                    id="dvc-native-transfer",
                    identity=IdentityValue(
                        kind="dvc-native-transfer-v1", value=transfer
                    ),
                )
            )
        return replace(
            outcome,
            capabilities=self.inspect(),
            identities=tuple(identities),
            additional_bindings=(*outcome.additional_bindings, binding),
        )

    def _transfer(self, run, allocation, resolver, outcome, context):
        self._revalidate_remote(context, effect="partial")
        revision_identities = [
            item for item in outcome.identities if item.id == "dvc-experiment-revision"
        ]
        if len(revision_identities) != 1:
            raise _failure(
                "integrity.incomplete-inventory",
                "Successful isolated execution has no unique experiment revision.",
                context,
                effect="partial",
                retry="unknown",
            )
        revision = revision_identities[0].identity.value.rsplit(":", 1)[1]
        name = dvc_attempt_name(context.idempotency_key or "")
        native_ref = dvc_experiment_ref(run.code_identity.revision, name)
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        targets = tuple(
            dict.fromkeys(
                (
                    run.execution.target,
                    *(item.pointer for item in self.inputs.values()),
                )
            )
        )
        command = DvcCommandFactory.push(
            remote=self.binding.remote_name, targets=targets
        )
        result = self.runner.run(
            command,
            executable=self.admission.executable,
            admission=self.admission,
            resolver=resolver,
            working_directory=root,
            logs=self.logs(command),
            cancellation=_NeverCancelled(),
            timeout_seconds=60.0,
            context=context,
        )
        if result.state != "succeeded":
            raise _failure(
                "storage.finalization-failed",
                "DVC objects could not be transferred to the bound durable owner.",
                context,
                effect="partial",
                retry="unknown",
            )
        self.git.transfer(
            source_owner=self.source_root,
            workspace=Path(allocation.repository_root),
            native_ref=native_ref,
            revision=revision,
            baseline=run.code_identity.revision,
            context=context,
        )
        git = GitInspectionRunner()
        target = parse_stage_target(run.execution.target)
        working = PurePosixPath(run.execution.working_directory)
        pipeline = working / PurePosixPath(target.pipeline)
        lock_path = str(pipeline.with_name("dvc.lock"))
        lock = git.run(
            "revision-file",
            cwd=self.source_root,
            revision=revision,
            path=lock_path,
            context=context,
        )
        expected_paths = {item.path for item in run.expected_outputs}
        selected = [
            item
            for item in file_objects(lock, lock_path, target.stage)
            if item.path in expected_paths
        ]
        if {item.path for item in selected} != expected_paths:
            raise _failure(
                "integrity.incomplete-inventory",
                "Transferred lock metadata omits declared outputs.",
                context,
                effect="partial",
                retry="never",
            )
        objects = []
        for item in selected:
            try:
                payload = read_local_remote_object(self.remote_root, item)
            except (OSError, ValueError) as error:
                raise _failure(
                    "storage.finalization-failed",
                    "A transferred DVC object failed durable read-back.",
                    context,
                    effect="partial",
                    retry="unknown",
                    details={"path": item.path},
                ) from error
            objects.append(
                {
                    "path": item.path,
                    "dvc_object_id": item.object_id,
                    "sha256": raw_octets_digest(payload),
                    "size_bytes": len(payload),
                }
            )
        transfer = canonical_digest(
            {
                "contract": "dvc-native-transfer-v1",
                "native_ref": native_ref,
                "revision": revision,
                "baseline": run.code_identity.revision,
                "remote": self.binding.remote_name,
                "objects": objects,
            }
        )
        reservation = self.isolation_journal.read(context=context)
        assert reservation is not None
        self.isolation_journal.record_step(
            reservation, "isolation.transferred", payload=transfer, context=context
        )
        return transfer

    def _revalidate_remote(self, context, *, effect="none"):
        try:
            status = self.remote_root.lstat()
        except OSError as error:
            raise _failure(
                "state.path-changed",
                "The bound DVC object-remote root is unavailable.",
                context,
                effect=effect,
                retry="unknown",
            ) from error
        if (
            status.st_dev,
            status.st_ino,
            status.st_mode,
        ) != self._remote_identity or not stat.S_ISDIR(status.st_mode):
            raise _failure(
                "state.path-changed",
                "The bound DVC object-remote root changed.",
                context,
                effect=effect,
                retry="unknown",
            )

    def _revalidate_cache(self, context, *, establish):
        try:
            status = self.cache_root.lstat()
        except FileNotFoundError as error:
            if not establish and self._cache_identity is None:
                return
            raise _failure(
                "state.path-changed",
                "The admitted DVC owner cache is unavailable.",
                context,
                effect="partial" if establish else "none",
                retry="unknown",
            ) from error
        except OSError as error:
            raise _failure(
                "state.path-changed",
                "The admitted DVC owner cache cannot be inspected.",
                context,
                effect="partial" if establish else "none",
                retry="unknown",
            ) from error
        identity = (status.st_dev, status.st_ino, status.st_mode)
        if not stat.S_ISDIR(status.st_mode) or (
            self._cache_identity is not None and identity != self._cache_identity
        ):
            raise _failure(
                "state.path-changed",
                "The admitted DVC owner cache changed or is unsafe.",
                context,
                effect="partial" if establish else "none",
                retry="unknown",
            )
        if self._cache_identity is None:
            self._cache_identity = identity

    def _release_if_needed(self, reservation, outcome, context):
        if (
            outcome.state != "succeeded"
            or "isolation.released" in reservation.completed_steps
        ):
            return
        allocation = self._decode_allocation(
            reservation.payload_for("isolation.allocated"), context
        )
        self.allocator.release(allocation, context=context)
        current = self.isolation_journal.read(context=context)
        assert current is not None
        self.isolation_journal.record_step(
            current, "isolation.released", context=context
        )

    @staticmethod
    def _decode_allocation(payload, context):
        try:
            value = json.loads(payload)
            if set(value) != {
                "allocation_root",
                "repository_root",
                "baseline_oid",
                "identity",
            }:
                raise ValueError("invalid allocation members")
            return ExecutionWorkspace(
                allocation_root=value["allocation_root"],
                repository_root=value["repository_root"],
                baseline_oid=value["baseline_oid"],
                identity=_IDENTITY.validate_python(value["identity"]),
            )
        except (TypeError, ValueError, ValidationError) as error:
            raise _failure(
                "integrity.corrupt-record",
                "The isolated workspace checkpoint is malformed.",
                context,
                effect="partial",
                retry="never",
            ) from error

    @staticmethod
    def _decode_outcome(payload, context):
        try:
            return _OUTCOME.validate_json(payload)
        except ValidationError as error:
            raise _failure(
                "integrity.corrupt-record",
                "The isolated execution outcome checkpoint is malformed.",
                context,
                effect="partial",
                retry="never",
            ) from error


__all__ = ["DvcWorkspaceAllocator", "GitWorkspaceRunner", "IsolatedDvcExecutor"]

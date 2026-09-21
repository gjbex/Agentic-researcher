"""Backend-independent contracts for one process execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Literal, Protocol

from agentic_researcher.domain import (
    AttemptExecutionContext,
    CapabilityEnforcement,
    ExecutableBinding,
    ExecutorDescriptor,
    FilesystemBinding,
    NamedIdentity,
    ProcessIdentity,
    ProjectSpec,
    Run,
    RuntimeResourceUsage,
    TerminationReason,
)
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.paths import AnchoredPath, PathResolverPort


class CancellationPort(Protocol):
    """Cooperative, side-effect-free cancellation signal."""

    def is_cancelled(self) -> bool: ...


class LogStreamsPort(Protocol):
    """Framework-owned, separate binary stdout and stderr destinations."""

    stdout: BinaryIO
    stderr: BinaryIO

    def close(self, *, context: OperationContext) -> None: ...


@dataclass(frozen=True, slots=True)
class PreparedExecution:
    """An admitted execution contract with a trusted executable binding.

    Executors requiring attempt-bound tokens build and record their concrete
    argv at submission; other executors carry that argv here already.
    """

    run: Run
    executor_id: str
    descriptor: ExecutorDescriptor
    argv: tuple[str, ...]
    executable_path: str
    executable_identity: NamedIdentity
    environment: tuple[tuple[str, str], ...]
    environment_identities: tuple[NamedIdentity, ...]
    capabilities: tuple[CapabilityEnforcement, ...]


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """Process facts returned normally even when the invocation failed."""

    state: Literal["succeeded", "failed", "cancelled", "lost"]
    exit_status: int | None
    termination: TerminationReason | None
    process: ProcessIdentity | None
    resource_usage: RuntimeResourceUsage
    capabilities: tuple[CapabilityEnforcement, ...]
    child_filesystem_sandbox: Literal["not-sandboxed"]
    environment: tuple[NamedIdentity, ...]
    identities: tuple[NamedIdentity, ...] = ()
    additional_bindings: tuple[FilesystemBinding, ...] = ()

    def execution_context(
        self,
        *,
        resolver: NamedIdentity,
        bindings: tuple[FilesystemBinding, ...],
        captured_at: datetime,
    ) -> AttemptExecutionContext:
        """Build domain provenance without exposing adapter-specific handles."""
        return AttemptExecutionContext.model_validate(
            {
                "resolver": resolver,
                "bindings": (*bindings, *self.additional_bindings),
                "capabilities": self.capabilities,
                "child_filesystem_sandbox": self.child_filesystem_sandbox,
                "process": self.process,
                "environment": self.environment,
                "resource_usage": self.resource_usage,
                "captured_at": captured_at,
            }
        )


SubmittedCallback = Callable[[], None]
StartedCallback = Callable[[ProcessIdentity], None]


class ExecutorPort(Protocol):
    """Prepare and execute an immutable Run through one selected backend."""

    def inspect(self) -> tuple[CapabilityEnforcement, ...]: ...

    def prepare(
        self,
        project: ProjectSpec,
        run: Run,
        *,
        executor_id: str,
        executable: ExecutableBinding,
        context: OperationContext,
    ) -> PreparedExecution: ...

    def execute(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        working_directory: AnchoredPath,
        confined_paths: tuple[AnchoredPath, ...],
        logs: LogStreamsPort,
        cancellation: CancellationPort,
        on_submitted: SubmittedCallback,
        on_started: StartedCallback,
        context: OperationContext,
    ) -> ExecutionOutcome: ...


class RecoverableExecutorPort(ExecutorPort, Protocol):
    """An executor that can reconcile a previously submitted effect, never rerun it."""

    def submission_recorded(self, *, context: OperationContext) -> bool: ...

    def reconcile(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        context: OperationContext,
    ) -> ExecutionOutcome: ...


__all__ = [
    "CancellationPort",
    "ExecutionOutcome",
    "ExecutorPort",
    "LogStreamsPort",
    "PreparedExecution",
    "RecoverableExecutorPort",
    "StartedCallback",
    "SubmittedCallback",
]

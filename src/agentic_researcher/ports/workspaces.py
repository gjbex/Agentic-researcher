"""Backend-neutral contracts for framework-owned execution allocations."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from agentic_researcher.domain import IdentityValue, Run
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.paths import PathResolverPort


@dataclass(frozen=True, slots=True)
class ExecutionWorkspace:
    """One exact private allocation and its independent repository replica."""

    allocation_root: str
    repository_root: str
    baseline_oid: str
    identity: IdentityValue


class ExecutionWorkspaceAllocatorPort(Protocol):
    """Allocate, reopen, and narrowly release one execution workspace."""

    def allocate(
        self, run: Run, *, context: OperationContext
    ) -> ExecutionWorkspace: ...

    def resolver(
        self, allocation: ExecutionWorkspace, *, context: OperationContext
    ) -> AbstractContextManager[PathResolverPort]: ...

    def release(
        self, allocation: ExecutionWorkspace, *, context: OperationContext
    ) -> None: ...


__all__ = ["ExecutionWorkspace", "ExecutionWorkspaceAllocatorPort"]

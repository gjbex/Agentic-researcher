"""Backend-independent execution boundary."""

from __future__ import annotations

from typing import Protocol

from agentic_researcher.domain import CapabilityCheck, ExecutionAttempt, Run
from agentic_researcher.ports.errors import OperationContext


class ExecutorPort(Protocol):
    """Inspect and execute a frozen Run through a configured backend."""

    def inspect(self, run: Run) -> tuple[CapabilityCheck, ...]: ...

    def execute(
        self,
        run: Run,
        *,
        attempt_id: str,
        ordinal: int,
        context: OperationContext,
    ) -> ExecutionAttempt: ...


__all__ = ["ExecutorPort"]

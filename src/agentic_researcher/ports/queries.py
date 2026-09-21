"""Narrow read-only discovery ports for generated research evidence."""

from typing import Protocol, TypeVar

from pydantic import BaseModel

from agentic_researcher.domain import RecordRef, RunLifecycleEvent
from agentic_researcher.ports.errors import OperationContext

RecordT = TypeVar("RecordT", bound=BaseModel)


class ImmutableRecordQueryRepository(Protocol):
    """Verify and enumerate immutable records without creating repository state."""

    def find(
        self,
        kind: str,
        model_type: type[RecordT],
        *,
        record_id: str | None = None,
        context: OperationContext,
    ) -> tuple[tuple[RecordRef, RecordT], ...]: ...


class RunLifecycleQueryRepository(Protocol):
    """Read one Run lifecycle without acquiring or repairing a writer lock."""

    def read(
        self, run_id: str, *, context: OperationContext
    ) -> tuple[RunLifecycleEvent, ...]: ...


__all__ = ["ImmutableRecordQueryRepository", "RunLifecycleQueryRepository"]

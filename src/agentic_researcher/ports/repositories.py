"""Backend-independent persistence and recovery contracts."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Generic, Literal, Protocol, TypeVar

from pydantic import BaseModel

from agentic_researcher.domain import (
    ExperimentSpec,
    ProjectSpec,
    QualifiedSHA256,
    RecordRef,
    SpecificationRef,
    StudySpec,
)
from agentic_researcher.ports.errors import OperationContext

RecordT = TypeVar("RecordT", bound=BaseModel)
EventT = TypeVar("EventT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class AttemptOrdinalReservation:
    """One stable ordinal assigned to an idempotent attempt request."""

    run_id: str
    ordinal: int
    request_digest: QualifiedSHA256
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class IdempotencyReservation:
    """Bounded, restart-safe state for an idempotent operation."""

    operation: str
    key: str
    request_digest: QualifiedSHA256
    state: Literal["in-progress", "completed"]
    recovery_handle: str
    completed_steps: tuple[str, ...] = ()
    step_payloads: tuple[str | None, ...] = ()
    result: RecordRef | None = None
    revision: int = 1

    def payload_for(self, step: str) -> str | None:
        """Return the payload bound to one completed checkpoint, if present."""
        try:
            return self.step_payloads[self.completed_steps.index(step)]
        except ValueError:
            return None


class SpecificationRepository(Protocol):
    """Read exact human-authored specifications without backend leakage."""

    def read(
        self, reference: SpecificationRef, *, context: OperationContext
    ) -> ProjectSpec | StudySpec | ExperimentSpec: ...


class ImmutableRecordRepository(Protocol, Generic[RecordT]):
    """Create and verify immutable generated records."""

    def create(self, record: RecordT, *, context: OperationContext) -> RecordRef: ...

    def read(
        self,
        reference: RecordRef,
        model_type: type[RecordT],
        *,
        context: OperationContext,
    ) -> RecordT: ...


class LifecycleJournal(Protocol, Generic[EventT]):
    """Append and validate ordered lifecycle events."""

    def append(
        self, stream_id: str, event: EventT, *, context: OperationContext
    ) -> tuple[EventT, ...]: ...

    def read(
        self, stream_id: str, *, context: OperationContext
    ) -> tuple[EventT, ...]: ...


class AttemptOrdinalRepository(Protocol):
    """Reserve contiguous attempt ordinals under concurrent delivery."""

    def reserve(
        self,
        run_id: str,
        request_digest: QualifiedSHA256,
        *,
        context: OperationContext,
    ) -> AttemptOrdinalReservation: ...


class IdempotencyRepository(Protocol):
    """Reserve, checkpoint, and complete a bounded operation descriptor."""

    def hold(self, *, context: OperationContext) -> AbstractContextManager[None]:
        """Own one delivery until exit; reject live redelivery as safely retryable."""
        ...

    def reserve(
        self,
        request_digest: QualifiedSHA256,
        *,
        context: OperationContext,
    ) -> IdempotencyReservation: ...

    def record_step(
        self,
        reservation: IdempotencyReservation,
        step: str,
        *,
        payload: str | None = None,
        context: OperationContext,
    ) -> IdempotencyReservation: ...

    def complete(
        self,
        reservation: IdempotencyReservation,
        result: RecordRef,
        *,
        context: OperationContext,
    ) -> IdempotencyReservation: ...

    def read(self, *, context: OperationContext) -> IdempotencyReservation | None: ...


class FinalizationJournal(IdempotencyRepository, Protocol):
    """Restart-safe checkpoint journal for multi-step finalization."""


__all__ = [
    "AttemptOrdinalRepository",
    "AttemptOrdinalReservation",
    "EventT",
    "FinalizationJournal",
    "IdempotencyRepository",
    "IdempotencyReservation",
    "ImmutableRecordRepository",
    "LifecycleJournal",
    "RecordT",
    "SpecificationRepository",
]

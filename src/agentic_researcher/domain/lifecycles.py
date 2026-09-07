"""Immutable Study and Run lifecycle events with pure state projection."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Literal, Self, TypeAlias, TypeVar

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.identifiers import SupportedSchemaVersion
from agentic_researcher.domain.references import (
    RecordRef,
    StudySpecificationRef,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]

StudyState: TypeAlias = Literal["draft", "active", "synthesis", "completed", "archived"]
RunState: TypeAlias = Literal[
    "frozen",
    "staged",
    "executing",
    "executed",
    "failed",
    "verified",
    "promoted",
    "archived",
]

_STUDY_TRANSITIONS: dict[StudyState, frozenset[StudyState]] = {
    "draft": frozenset({"active"}),
    "active": frozenset({"synthesis"}),
    "synthesis": frozenset({"completed"}),
    "completed": frozenset({"archived"}),
    "archived": frozenset(),
}
_RUN_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    "frozen": frozenset({"staged"}),
    "staged": frozenset({"executing"}),
    "executing": frozenset({"executed", "failed"}),
    "executed": frozenset({"verified"}),
    "failed": frozenset(),
    "verified": frozenset({"promoted"}),
    "promoted": frozenset({"archived"}),
    "archived": frozenset(),
}


class _LifecycleEvent(BaseModel):
    """Common immutable fields for one append-only lifecycle transition."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: SupportedSchemaVersion
    sequence: PositiveInt
    occurred_at: AwareDatetime
    idempotency_key: NonEmptyString
    detail: NonEmptyString | None = None

    @field_validator("occurred_at")
    @classmethod
    def require_utc_occurred_at(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("occurred_at must use UTC")
        return value


class StudyLifecycleEvent(_LifecycleEvent):
    """One transition in a Study aggregate's scientific lifecycle."""

    study_spec: StudySpecificationRef
    state: StudyState
    synthesis: RecordRef | None = None

    @model_validator(mode="after")
    def require_completion_evidence(self) -> Self:
        if self.state == "completed":
            if self.synthesis is None or self.synthesis.kind != "study-synthesis":
                raise ValueError(
                    "a completed Study event requires an exact StudySynthesis reference"
                )
        elif self.synthesis is not None:
            raise ValueError("only a completed Study event may reference a synthesis")
        return self


class RunLifecycleEvent(_LifecycleEvent):
    """One transition in an immutable Run's evidence lifecycle."""

    run: RecordRef
    state: RunState
    successful_attempt: RecordRef | None = None
    failed_attempts: tuple[RecordRef, ...] = ()
    validation_results: tuple[RecordRef, ...] = ()
    selection: RecordRef | None = None

    @model_validator(mode="after")
    def require_state_evidence(self) -> Self:
        if self.run.kind != "run":
            raise ValueError("a Run lifecycle event must reference a Run record")

        if self.successful_attempt is not None and (
            self.successful_attempt.kind != "execution-attempt"
        ):
            raise ValueError("successful_attempt must reference an ExecutionAttempt")
        if any(ref.kind != "execution-attempt" for ref in self.failed_attempts):
            raise ValueError("failed_attempts must reference ExecutionAttempt records")
        if any(ref.kind != "validation-result" for ref in self.validation_results):
            raise ValueError(
                "validation_results must reference ValidationResult records"
            )
        if self.selection is not None and self.selection.kind != "promotion":
            raise ValueError("selection must reference a promotion record")

        if self.state == "executed":
            if self.successful_attempt is None:
                raise ValueError(
                    "an executed Run event requires an exact successful-attempt reference"
                )
        elif self.successful_attempt is not None:
            raise ValueError(
                "only an executed Run event may reference a successful attempt"
            )

        if self.state == "failed":
            if not self.failed_attempts:
                raise ValueError(
                    "a failed Run event requires exact exhausted-attempt references"
                )
        elif self.failed_attempts:
            raise ValueError("only a failed Run event may reference failed attempts")

        if self.state == "verified":
            if not self.validation_results:
                raise ValueError(
                    "a verified Run event requires finalized validation evidence"
                )
            _require_unique_refs("validation result", self.validation_results)
        elif self.validation_results:
            raise ValueError(
                "only a verified Run event may reference validation results"
            )

        if self.state == "promoted":
            if self.selection is None:
                raise ValueError(
                    "a promoted Run event requires a deliberate selection record"
                )
        elif self.selection is not None:
            raise ValueError("only a promoted Run event may reference a selection")

        _require_unique_refs("failed attempt", self.failed_attempts)
        return self


def project_study_state(events: Sequence[StudyLifecycleEvent]) -> StudyState:
    """Validate a complete Study event history and return its current state."""
    _require_history_shape(events, initial_state="draft", aggregate="Study")
    first = events[0]
    identity = (first.study_spec.project_uid, first.study_spec.study_id)
    for event in events[1:]:
        if (event.study_spec.project_uid, event.study_spec.study_id) != identity:
            raise ValueError("Study lifecycle events must share one stable identity")
    _require_legal_transitions(events, _STUDY_TRANSITIONS, aggregate="Study")
    return events[-1].state


def project_run_state(events: Sequence[RunLifecycleEvent]) -> RunState:
    """Validate a complete Run event history and return its evidence state."""
    _require_history_shape(events, initial_state="frozen", aggregate="Run")
    first = events[0]
    for event in events[1:]:
        if event.run != first.run:
            raise ValueError("Run lifecycle events must reference one exact Run")
    _require_legal_transitions(events, _RUN_TRANSITIONS, aggregate="Run")
    return events[-1].state


def append_study_event(
    events: Sequence[StudyLifecycleEvent], event: StudyLifecycleEvent
) -> tuple[StudyLifecycleEvent, ...]:
    """Idempotently append one event and validate the resulting Study history."""
    return _append_event(events, event, project_study_state)


def append_run_event(
    events: Sequence[RunLifecycleEvent], event: RunLifecycleEvent
) -> tuple[RunLifecycleEvent, ...]:
    """Idempotently append one event and validate the resulting Run history."""
    return _append_event(events, event, project_run_state)


def _require_history_shape(
    events: Sequence[StudyLifecycleEvent] | Sequence[RunLifecycleEvent],
    *,
    initial_state: str,
    aggregate: str,
) -> None:
    if not events:
        raise ValueError(f"a {aggregate} lifecycle history cannot be empty")
    if events[0].state != initial_state:
        raise ValueError(
            f"a {aggregate} lifecycle history must begin in the {initial_state} state"
        )

    expected_sequences = tuple(range(1, len(events) + 1))
    actual_sequences = tuple(event.sequence for event in events)
    if actual_sequences != expected_sequences:
        raise ValueError(
            f"{aggregate} lifecycle event sequences must be consecutive from 1"
        )

    keys = tuple(event.idempotency_key for event in events)
    if len(keys) != len(set(keys)):
        raise ValueError(f"{aggregate} lifecycle idempotency keys must be unique")

    for previous, current in zip(events, events[1:], strict=False):
        if current.occurred_at < previous.occurred_at:
            raise ValueError(f"{aggregate} lifecycle event times must be nondecreasing")


def _require_legal_transitions(
    events: Sequence[StudyLifecycleEvent] | Sequence[RunLifecycleEvent],
    transitions: dict[str, frozenset[str]],
    *,
    aggregate: str,
) -> None:
    for previous, current in zip(events, events[1:], strict=False):
        allowed = transitions.get(previous.state, frozenset())
        if current.state not in allowed:
            raise ValueError(
                f"invalid {aggregate} lifecycle transition: "
                f"{previous.state} -> {current.state}"
            )


EventT = TypeVar("EventT", StudyLifecycleEvent, RunLifecycleEvent)


def _append_event(
    events: Sequence[EventT],
    event: EventT,
    projector: Callable[[Sequence[EventT]], object],
) -> tuple[EventT, ...]:
    history = tuple(events)
    existing = next(
        (prior for prior in history if prior.idempotency_key == event.idempotency_key),
        None,
    )
    if existing is not None:
        if existing == event:
            return history
        raise ValueError("an idempotency key cannot identify different events")

    candidate = history + (event,)
    projector(candidate)
    return candidate


def _require_unique_refs(label: str, refs: Sequence[RecordRef]) -> None:
    identities = tuple((ref.kind, ref.id) for ref in refs)
    if len(identities) != len(set(identities)):
        raise ValueError(f"duplicate {label} references are not allowed")

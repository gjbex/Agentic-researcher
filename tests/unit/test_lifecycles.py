"""Table-driven tests for immutable Study and Run lifecycle projections."""

from __future__ import annotations

import json
from datetime import timedelta
from itertools import product
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    RecordRef,
    RunLifecycleEvent,
    RunState,
    StudyLifecycleEvent,
    StudySpecificationRef,
    StudyState,
    append_run_event,
    append_study_event,
    project_run_state,
    project_study_state,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
STUDY_EVENT_SCHEMA_PATH = (
    REPOSITORY_ROOT / "schemas" / "study-lifecycle-event-v1.schema.json"
)
RUN_EVENT_SCHEMA_PATH = (
    REPOSITORY_ROOT / "schemas" / "run-lifecycle-event-v1.schema.json"
)
OCCURRED_AT = DOMAIN_TEST_VALUES.utc_timestamp

STUDY_TRANSITIONS = {
    ("draft", "active"),
    ("active", "synthesis"),
    ("synthesis", "completed"),
    ("completed", "archived"),
}
RUN_TRANSITIONS = {
    ("frozen", "staged"),
    ("staged", "executing"),
    ("executing", "executed"),
    ("executing", "failed"),
    ("executed", "verified"),
    ("verified", "promoted"),
    ("promoted", "archived"),
}

STUDY_STATES = get_args(StudyState)
RUN_STATES = get_args(RunState)
ILLEGAL_STUDY_TRANSITIONS = tuple(
    edge for edge in product(STUDY_STATES, repeat=2) if edge not in STUDY_TRANSITIONS
)
ILLEGAL_RUN_TRANSITIONS = tuple(
    edge for edge in product(RUN_STATES, repeat=2) if edge not in RUN_TRANSITIONS
)


def _record_ref(kind: str, suffix: int, digest_digit: str = "0") -> RecordRef:
    return RecordRef.model_validate(
        {
            "kind": kind,
            "id": f"00000000-0000-4000-8000-{suffix:012d}",
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": "sha256:" + digest_digit * 64,
        }
    )


def _study_ref(study_id: str = "study-1") -> StudySpecificationRef:
    return StudySpecificationRef(
        kind="study",
        project_uid=DOMAIN_TEST_VALUES.project_uid,
        study_id=study_id,
        revision=1,
        schema_version=1,
        canonicalization="ar-jcs-v1",
        digest="sha256:" + "1" * 64,
    )


RUN_REF = _record_ref("run", 20)
SUCCEEDED_ATTEMPT_REF = _record_ref("execution-attempt", 30, "2")
FAILED_ATTEMPT_REF = _record_ref("execution-attempt", 31, "3")
VALIDATION_REFS = (
    _record_ref("validation-result", 50, "4"),
    _record_ref("validation-result", 51, "5"),
)
SYNTHESIS_REF = _record_ref("study-synthesis", 52, "6")
PROMOTION_REF = _record_ref("promotion", 53, "7")


def _study_event(
    sequence: int,
    state: StudyState,
    *,
    study_spec: StudySpecificationRef | None = None,
    idempotency_key: str | None = None,
    seconds: int | None = None,
) -> StudyLifecycleEvent:
    return StudyLifecycleEvent(
        schema_version=1,
        study_spec=study_spec or _study_ref(),
        sequence=sequence,
        state=state,
        occurred_at=OCCURRED_AT + timedelta(seconds=seconds or sequence),
        idempotency_key=idempotency_key or f"study:{sequence}:{state}",
        synthesis=SYNTHESIS_REF if state == "completed" else None,
    )


def _run_event(
    sequence: int,
    state: RunState,
    *,
    run: RecordRef = RUN_REF,
    idempotency_key: str | None = None,
    seconds: int | None = None,
) -> RunLifecycleEvent:
    return RunLifecycleEvent(
        schema_version=1,
        run=run,
        sequence=sequence,
        state=state,
        occurred_at=OCCURRED_AT + timedelta(seconds=seconds or sequence),
        idempotency_key=idempotency_key or f"run:{sequence}:{state}",
        successful_attempt=SUCCEEDED_ATTEMPT_REF if state == "executed" else None,
        failed_attempts=(FAILED_ATTEMPT_REF,) if state == "failed" else (),
        validation_results=VALIDATION_REFS if state == "verified" else (),
        selection=PROMOTION_REF if state == "promoted" else None,
    )


def _study_history_to(state: StudyState) -> tuple[StudyLifecycleEvent, ...]:
    path: tuple[StudyState, ...] = (
        "draft",
        "active",
        "synthesis",
        "completed",
        "archived",
    )
    return tuple(_study_event(index, item) for index, item in enumerate(path, 1))[
        : path.index(state) + 1
    ]


def _run_history_to(state: RunState) -> tuple[RunLifecycleEvent, ...]:
    path: tuple[RunState, ...]
    if state == "failed":
        path = ("frozen", "staged", "executing", "failed")
    else:
        path = (
            "frozen",
            "staged",
            "executing",
            "executed",
            "verified",
            "promoted",
            "archived",
        )
    return tuple(_run_event(index, item) for index, item in enumerate(path, 1))[
        : path.index(state) + 1
    ]


@pytest.mark.parametrize(("source", "target"), sorted(STUDY_TRANSITIONS))
def test_every_legal_study_transition_projects(
    source: StudyState, target: StudyState
) -> None:
    history = _study_history_to(source)
    updated = append_study_event(history, _study_event(len(history) + 1, target))

    assert project_study_state(updated) == target


@pytest.mark.parametrize(("source", "target"), sorted(RUN_TRANSITIONS))
def test_every_legal_run_transition_projects(
    source: RunState, target: RunState
) -> None:
    history = _run_history_to(source)
    updated = append_run_event(history, _run_event(len(history) + 1, target))

    assert project_run_state(updated) == target


@pytest.mark.parametrize(("source", "target"), ILLEGAL_STUDY_TRANSITIONS)
def test_every_illegal_study_transition_is_rejected(
    source: StudyState, target: StudyState
) -> None:
    history = _study_history_to(source)

    with pytest.raises(ValueError, match="invalid Study lifecycle transition"):
        append_study_event(history, _study_event(len(history) + 1, target))


@pytest.mark.parametrize(("source", "target"), ILLEGAL_RUN_TRANSITIONS)
def test_every_illegal_run_transition_is_rejected(
    source: RunState, target: RunState
) -> None:
    history = _run_history_to(source)

    with pytest.raises(ValueError, match="invalid Run lifecycle transition"):
        append_run_event(history, _run_event(len(history) + 1, target))


@pytest.mark.parametrize(
    ("projector", "event"),
    [
        (project_study_state, _study_event(1, "active")),
        (project_run_state, _run_event(1, "staged")),
    ],
)
def test_histories_must_begin_at_the_aggregate_initial_state(
    projector: object, event: object
) -> None:
    with pytest.raises(ValueError, match="must begin"):
        projector((event,))  # type: ignore[operator]


def test_study_completion_requires_exact_synthesis_evidence() -> None:
    with pytest.raises(ValidationError, match="exact StudySynthesis reference"):
        StudyLifecycleEvent(
            schema_version=1,
            study_spec=_study_ref(),
            sequence=4,
            state="completed",
            occurred_at=OCCURRED_AT,
            idempotency_key="study:complete",
        )

    with pytest.raises(ValidationError, match="exact StudySynthesis reference"):
        data = _study_event(4, "completed").model_dump(mode="python")
        data["synthesis"] = VALIDATION_REFS[0]
        StudyLifecycleEvent.model_validate(data)


def test_run_evidence_gates_require_exact_record_kinds() -> None:
    required_evidence = (
        ("executed", "successful-attempt reference"),
        ("failed", "exhausted-attempt references"),
        ("verified", "finalized validation evidence"),
        ("promoted", "deliberate selection record"),
    )
    for state, message in required_evidence:
        with pytest.raises(ValidationError, match=message):
            RunLifecycleEvent(
                schema_version=1,
                run=RUN_REF,
                sequence=5,
                state=state,
                occurred_at=OCCURRED_AT,
                idempotency_key=f"run:{state}",
            )

    with pytest.raises(ValidationError, match="promotion record"):
        RunLifecycleEvent(
            schema_version=1,
            run=RUN_REF,
            sequence=6,
            state="promoted",
            occurred_at=OCCURRED_AT,
            idempotency_key="run:promote",
            selection=VALIDATION_REFS[0],
        )


@pytest.mark.parametrize("model", [StudyLifecycleEvent, RunLifecycleEvent])
def test_lifecycle_events_reject_unsupported_schema_versions(model: type) -> None:
    event = (
        _study_event(1, "draft")
        if model is StudyLifecycleEvent
        else _run_event(1, "frozen")
    )
    data = event.model_dump(mode="python")
    data["schema_version"] = 2

    with pytest.raises(ValidationError):
        model.model_validate(data)


def test_attempt_outcomes_do_not_imply_run_verification_or_failure() -> None:
    executing = _run_history_to("executing")
    executed = append_run_event(executing, _run_event(4, "executed"))

    assert project_run_state(executed) == "executed"
    assert project_run_state(executing) == "executing"

    with pytest.raises(ValueError, match="executing -> verified"):
        append_run_event(executing, _run_event(4, "verified"))


@pytest.mark.parametrize(
    ("projector", "events"),
    [
        (
            project_study_state,
            (_study_event(1, "draft"), _study_event(3, "active")),
        ),
        (
            project_run_state,
            (_run_event(1, "frozen"), _run_event(3, "staged")),
        ),
    ],
)
def test_event_sequences_must_be_consecutive(projector: object, events: object) -> None:
    with pytest.raises(ValueError, match="consecutive from 1"):
        projector(events)  # type: ignore[operator]


@pytest.mark.parametrize(
    ("projector", "events"),
    [
        (
            project_study_state,
            (_study_event(1, "draft", seconds=2), _study_event(2, "active", seconds=1)),
        ),
        (
            project_run_state,
            (_run_event(1, "frozen", seconds=2), _run_event(2, "staged", seconds=1)),
        ),
    ],
)
def test_event_times_must_be_utc_and_nondecreasing(
    projector: object, events: object
) -> None:
    with pytest.raises(ValueError, match="nondecreasing"):
        projector(events)  # type: ignore[operator]

    data = events[0].model_dump(mode="python")  # type: ignore[index, union-attr]
    data["occurred_at"] = OCCURRED_AT.astimezone().replace(tzinfo=None)
    with pytest.raises(ValidationError, match="timezone"):
        type(events[0]).model_validate(data)  # type: ignore[index]


def test_append_is_idempotent_and_conflicting_key_reuse_is_rejected() -> None:
    initial = (_study_event(1, "draft"),)
    active = _study_event(2, "active", idempotency_key="activate")
    history = append_study_event(initial, active)

    assert append_study_event(history, active) == history
    with pytest.raises(ValueError, match="cannot identify different events"):
        append_study_event(
            history,
            _study_event(3, "synthesis", idempotency_key="activate"),
        )


def test_histories_reject_mixed_aggregate_identities() -> None:
    with pytest.raises(ValueError, match="one stable identity"):
        project_study_state(
            (
                _study_event(1, "draft"),
                _study_event(2, "active", study_spec=_study_ref("other-study")),
            )
        )

    other_run = RUN_REF.model_copy(update={"digest": "sha256:" + "f" * 64})
    with pytest.raises(ValueError, match="one exact Run"):
        project_run_state(
            (_run_event(1, "frozen"), _run_event(2, "staged", run=other_run))
        )


def test_events_are_immutable_and_round_trip() -> None:
    study_event = _study_event(1, "draft")
    run_event = _run_event(1, "frozen")

    assert StudyLifecycleEvent.model_validate_json(study_event.model_dump_json()) == (
        study_event
    )
    assert (
        RunLifecycleEvent.model_validate_json(run_event.model_dump_json()) == run_event
    )
    with pytest.raises(ValidationError, match="Instance is frozen"):
        study_event.state = "active"


@pytest.mark.parametrize(
    ("schema_path", "model"),
    [
        (STUDY_EVENT_SCHEMA_PATH, StudyLifecycleEvent),
        (RUN_EVENT_SCHEMA_PATH, RunLifecycleEvent),
    ],
)
def test_committed_lifecycle_schemas_match_models(
    schema_path: Path, model: type
) -> None:
    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))

    assert committed_schema == model.model_json_schema()

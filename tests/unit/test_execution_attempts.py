"""Tests for immutable, append-only ExecutionAttempt records."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArtifactRef,
    AttemptExecutionContext,
    ExecutionAttempt,
    ExecutorDescriptor,
    IdentityValue,
    NamedIdentity,
    Run,
    RunReference,
    TerminationReason,
    validate_attempt_sequence,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "execution-attempt-v1.schema.json"
RUN_PLAN_IDS = DOMAIN_TEST_VALUES.run_plan_ids
RUN_IDS = DOMAIN_TEST_VALUES.run_ids
ATTEMPT_IDS = DOMAIN_TEST_VALUES.attempt_ids
ARTIFACT_IDS = DOMAIN_TEST_VALUES.artifact_ids
STAGED_AT = DOMAIN_TEST_VALUES.utc_timestamp


@pytest.fixture
def run() -> Run:
    experiment_reference = {
        "kind": "experiment",
        "project_uid": DOMAIN_TEST_VALUES.project_uid,
        "study_id": "study-1",
        "experiment_id": "experiment-1",
        "revision": 1,
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": "sha256:" + "2" * 64,
    }
    origins = [
        {"category": "execution", "name": "kind", "source": "experiment"},
        {"category": "execution", "name": "argv", "source": "experiment"},
        {
            "category": "execution",
            "name": "working_directory",
            "source": "experiment",
        },
        {"category": "resource", "name": "cpu_cores", "source": "experiment"},
        {"category": "resource", "name": "gpu_count", "source": "experiment"},
        {"category": "resource", "name": "memory_mb", "source": "experiment"},
        {
            "category": "resource",
            "name": "wall_time_seconds",
            "source": "experiment",
        },
        {
            "category": "resource",
            "name": "scientifically_relevant",
            "source": "experiment",
        },
    ]
    origins = [
        {
            **origin,
            "field_path": f"/{origin['category']}/{origin['name']}",
            "explicit": True,
            "source_reference": experiment_reference,
        }
        for origin in origins
    ]
    return Run.model_validate(
        {
            "schema_version": 1,
            "id": RUN_IDS[0],
            "plan_id": RUN_PLAN_IDS[0],
            "project_spec": {
                "kind": "project",
                "project_uid": DOMAIN_TEST_VALUES.project_uid,
                "project_id": "project-1",
                "revision": 1,
                "schema_version": 1,
                "canonicalization": "ar-jcs-v1",
                "digest": "sha256:" + "0" * 64,
            },
            "study_spec": {
                "kind": "study",
                "project_uid": DOMAIN_TEST_VALUES.project_uid,
                "study_id": "study-1",
                "revision": 1,
                "schema_version": 1,
                "canonicalization": "ar-jcs-v1",
                "digest": "sha256:" + "1" * 64,
            },
            "experiment_spec": experiment_reference,
            "parameters": [],
            "inputs": [],
            "determinism": {
                "mode": "deterministic",
                "seeds": [],
                "expectation": "Repeated execution has the same outputs.",
                "variability_sources": [],
            },
            "execution": {
                "kind": "argv",
                "argv": ["python", "solve.py"],
                "working_directory": ".",
                "environment": [],
            },
            "resources": {
                "cpu_cores": 1,
                "gpu_count": 0,
                "memory_mb": 512,
                "wall_time_seconds": 60,
                "scientifically_relevant": [],
            },
            "value_origins": origins,
            "code_identity": {
                "repository": ".",
                "revision": "0123456789abcdef0123456789abcdef01234567",
                "dirty": False,
            },
            "dependency_identities": [
                {
                    "id": "python-environment",
                    "identity": {"kind": "lockfile-sha256", "value": "lock-digest"},
                }
            ],
            "environment_identities": [
                {
                    "id": "python",
                    "identity": {"kind": "interpreter", "value": "CPython 3.11"},
                }
            ],
            "site_profile": None,
            "expected_outputs": [
                {
                    "id": "result",
                    "description": "Computed result",
                    "kind": "artifact",
                    "path": "results/result.json",
                    "owning_backend": "local",
                    "observed_variable_ids": [],
                }
            ],
            "validation_checks": [
                {
                    "kind": "expected-exit-status",
                    "id": "process-succeeded",
                    "description": "The process exits successfully.",
                    "required_for_acceptance": True,
                    "expected_status": 0,
                }
            ],
            "frozen_at": STAGED_AT - timedelta(minutes=1),
        }
    )


@pytest.fixture
def executor() -> ExecutorDescriptor:
    return ExecutorDescriptor(kind="local", name="subprocess", version="3.11")


def _stage(
    run: Run,
    executor: ExecutorDescriptor,
    *,
    attempt_id: str = ATTEMPT_IDS[0],
    ordinal: int = 1,
    purpose: str = "initial",
) -> ExecutionAttempt:
    return ExecutionAttempt.stage(
        attempt_id=attempt_id,
        run=run,
        ordinal=ordinal,
        purpose=purpose,  # type: ignore[arg-type]
        executor=executor,
        assigned_resources=run.resources,
        occurred_at=STAGED_AT,
        idempotency_key=f"{attempt_id}:staged",
    )


def _artifact(identifier: str, role: str) -> ArtifactRef:
    return ArtifactRef.model_validate(
        {
            "schema_version": 1,
            "id": identifier,
            "uri": f"file:///results/{identifier}",
            "content_digest": "sha256:" + "a" * 64,
            "size_bytes": 12,
            "media_type": "application/octet-stream",
            "role": role,
            "owning_backend": "local",
        }
    )


def _execution_context(
    *, captured_at: datetime = STAGED_AT + timedelta(seconds=3)
) -> AttemptExecutionContext:
    return AttemptExecutionContext.model_validate(
        {
            "resolver": {
                "id": "local-path-resolver",
                "identity": {"kind": "implementation", "value": "ar-local-v1"},
            },
            "bindings": [
                {
                    "kind": "project-root",
                    "logical_root": ".",
                    "physical_root": "/work/project",
                    "identity": {"kind": "device-inode", "value": "1:2"},
                },
                {
                    "kind": "results-root",
                    "logical_root": "results",
                    "physical_root": "/work/project/results",
                },
            ],
            "capabilities": [
                {
                    "capability": capability,
                    "level": level,
                    "detail": detail,
                }
                for capability, level, detail in (
                    (
                        "framework-path-confinement",
                        "enforced",
                        "Anchored no-follow paths were used.",
                    ),
                    (
                        "process-filesystem-sandbox",
                        "unavailable",
                        "The child inherited launcher filesystem permissions.",
                    ),
                    ("wall-timeout", "enforced", "A wall-clock timeout was active."),
                    ("cancellation", "enforced", "Cancellation was available."),
                    ("cpu-limit", "monitored", "CPU use was observed."),
                    ("memory-limit", "monitored", "Memory use was observed."),
                    ("gpu-limit", "unavailable", "No GPU limiter was available."),
                    (
                        "atomic-output-registration",
                        "enforced",
                        "Final artifacts use atomic registration.",
                    ),
                )
            ],
            "child_filesystem_sandbox": "not-sandboxed",
            "process": {
                "pid": 1234,
                "executable": {"kind": "sha256", "value": "python-digest"},
            },
            "environment": [
                {
                    "id": "python",
                    "identity": {"kind": "interpreter", "value": "CPython 3.11"},
                }
            ],
            "resource_usage": {
                "wall_time_seconds": 0.25,
                "cpu_time_seconds": 0.1,
                "peak_memory_mb": 12.0,
                "gpu_count": 0,
            },
            "captured_at": captured_at,
        }
    )


def test_attempt_and_artifact_ids_must_be_uuidv4(
    run: Run, executor: ExecutorDescriptor
) -> None:
    with pytest.raises(ValidationError):
        _stage(run, executor, attempt_id="attempt-1")
    with pytest.raises(ValidationError):
        _artifact("artifact-1", "output")


def _run_to_failure(attempt: ExecutionAttempt) -> ExecutionAttempt:
    submitted = attempt.transition(
        "submitted",
        occurred_at=STAGED_AT + timedelta(seconds=1),
        idempotency_key=f"{attempt.id}:submitted",
        identities=(
            NamedIdentity(
                id="process",
                identity=IdentityValue(kind="pid", value="1234"),
            ),
        ),
    )
    running = submitted.transition(
        "running",
        occurred_at=STAGED_AT + timedelta(seconds=2),
        idempotency_key=f"{attempt.id}:running",
    )
    return running.transition(
        "failed",
        occurred_at=STAGED_AT + timedelta(seconds=3),
        idempotency_key=f"{attempt.id}:failed",
        exit_status=2,
        termination=TerminationReason(
            kind="exit-status", message="process returned status 2"
        ),
        execution_context=_execution_context(),
    )


def _run_to_success(attempt: ExecutionAttempt) -> ExecutionAttempt:
    submitted = attempt.transition(
        "submitted",
        occurred_at=STAGED_AT + timedelta(seconds=1),
        idempotency_key=f"{attempt.id}:submitted",
    )
    running = submitted.transition(
        "running",
        occurred_at=STAGED_AT + timedelta(seconds=2),
        idempotency_key=f"{attempt.id}:running",
    )
    return running.transition(
        "succeeded",
        occurred_at=STAGED_AT + timedelta(seconds=3),
        idempotency_key=f"{attempt.id}:succeeded",
        exit_status=0,
        artifacts=(
            _artifact(ARTIFACT_IDS["stdout"], "stdout"),
            _artifact(ARTIFACT_IDS["stderr"], "stderr"),
            _artifact(ARTIFACT_IDS["result"], "output"),
        ),
        execution_context=_execution_context(),
    )


def test_staging_binds_attempt_to_exact_frozen_run(
    run: Run, executor: ExecutorDescriptor
) -> None:
    attempt = _stage(run, executor)

    assert attempt.run == RunReference.from_run(run)
    assert attempt.state == "staged"
    assert attempt.submitted_at is None
    with pytest.raises(ValidationError, match="Instance is frozen"):
        attempt.ordinal = 2


def test_attempt_lifecycle_projects_times_identities_and_outputs(
    run: Run, executor: ExecutorDescriptor
) -> None:
    staged = _stage(run, executor)
    succeeded = _run_to_success(staged)

    assert staged.state == "staged"
    assert succeeded.state == "succeeded"
    assert succeeded.submitted_at == STAGED_AT + timedelta(seconds=1)
    assert succeeded.started_at == STAGED_AT + timedelta(seconds=2)
    assert succeeded.ended_at == STAGED_AT + timedelta(seconds=3)
    assert succeeded.exit_status == 0
    assert tuple(artifact.role for artifact in succeeded.artifacts) == (
        "stdout",
        "stderr",
        "output",
    )
    assert run.validation_checks[0].required_for_acceptance is True
    assert succeeded.execution_context is not None
    assert succeeded.execution_context.child_filesystem_sandbox == "not-sandboxed"
    enforcement = {
        report.capability: report.level
        for report in succeeded.execution_context.capabilities
    }
    assert enforcement["framework-path-confinement"] == "enforced"
    assert enforcement["process-filesystem-sandbox"] == "unavailable"
    assert enforcement["cpu-limit"] == "monitored"
    assert succeeded.execution_context.resource_usage.wall_time_seconds == 0.25


def test_finalized_attempt_requires_complete_runtime_context(
    run: Run, executor: ExecutorDescriptor
) -> None:
    running = (
        _stage(run, executor)
        .transition(
            "submitted",
            occurred_at=STAGED_AT + timedelta(seconds=1),
            idempotency_key="submitted",
        )
        .transition(
            "running",
            occurred_at=STAGED_AT + timedelta(seconds=2),
            idempotency_key="running",
        )
    )

    with pytest.raises(ValidationError, match="requires an execution context"):
        running.transition(
            "succeeded",
            occurred_at=STAGED_AT + timedelta(seconds=3),
            idempotency_key="terminal-without-context",
            exit_status=0,
        )

    incomplete = _execution_context().model_dump(mode="python")
    incomplete["capabilities"] = incomplete["capabilities"][:-1]
    with pytest.raises(ValidationError, match="missing capability reports"):
        AttemptExecutionContext.model_validate(incomplete)


def test_runtime_context_rejects_false_sandbox_and_binding_claims() -> None:
    contradictory = _execution_context().model_dump(mode="python")
    contradictory["child_filesystem_sandbox"] = "sandboxed"
    with pytest.raises(ValidationError, match="contradicts"):
        AttemptExecutionContext.model_validate(contradictory)

    duplicate = _execution_context().model_dump(mode="python")
    duplicate["bindings"] = (*duplicate["bindings"], duplicate["bindings"][0])
    with pytest.raises(ValidationError, match="duplicate attempt filesystem bindings"):
        AttemptExecutionContext.model_validate(duplicate)


def test_runtime_context_is_terminal_and_cannot_predate_outcome(
    run: Run, executor: ExecutorDescriptor
) -> None:
    staged = _stage(run, executor)
    data = staged.model_dump(mode="python")
    data["execution_context"] = _execution_context()
    with pytest.raises(ValidationError, match="only a finalized attempt"):
        ExecutionAttempt.model_validate(data)

    running = staged.transition(
        "submitted",
        occurred_at=STAGED_AT + timedelta(seconds=1),
        idempotency_key="submitted",
    ).transition(
        "running",
        occurred_at=STAGED_AT + timedelta(seconds=2),
        idempotency_key="running",
    )
    with pytest.raises(ValidationError, match="cannot predate"):
        running.transition(
            "succeeded",
            occurred_at=STAGED_AT + timedelta(seconds=3),
            idempotency_key="succeeded",
            exit_status=0,
            execution_context=_execution_context(
                captured_at=STAGED_AT + timedelta(seconds=2)
            ),
        )


def test_transition_is_idempotent_but_rejects_conflicting_reuse(
    run: Run, executor: ExecutorDescriptor
) -> None:
    staged = _stage(run, executor)
    occurred_at = STAGED_AT + timedelta(seconds=1)
    submitted = staged.transition(
        "submitted",
        occurred_at=occurred_at,
        idempotency_key="submit-request",
    )

    assert (
        submitted.transition(
            "submitted",
            occurred_at=occurred_at,
            idempotency_key="submit-request",
        )
        is submitted
    )
    with pytest.raises(ValueError, match="different events"):
        submitted.transition(
            "submitted",
            occurred_at=occurred_at,
            idempotency_key="submit-request",
            detail="conflicting detail",
        )


def test_attempt_rejects_illegal_or_non_monotonic_transitions(
    run: Run, executor: ExecutorDescriptor
) -> None:
    staged = _stage(run, executor)

    with pytest.raises(ValidationError, match="staged -> running"):
        staged.transition(
            "running",
            occurred_at=STAGED_AT + timedelta(seconds=1),
            idempotency_key="skip-submission",
        )
    with pytest.raises(ValidationError, match="nondecreasing"):
        staged.transition(
            "submitted",
            occurred_at=STAGED_AT - timedelta(seconds=1),
            idempotency_key="backdated",
        )


def test_submission_failure_can_finalize_without_a_running_process(
    run: Run, executor: ExecutorDescriptor
) -> None:
    submitted = _stage(run, executor).transition(
        "submitted",
        occurred_at=STAGED_AT + timedelta(seconds=1),
        idempotency_key="launch-submitted",
    )
    context = _execution_context(
        captured_at=STAGED_AT + timedelta(seconds=2)
    ).model_copy(update={"process": None})

    failed = submitted.transition(
        "failed",
        occurred_at=STAGED_AT + timedelta(seconds=2),
        idempotency_key="launch-failed",
        termination=TerminationReason(
            kind="executor-error", message="process creation failed"
        ),
        execution_context=context,
    )

    assert failed.state == "failed"
    assert failed.started_at is None
    assert failed.execution_context.process is None


def test_attempt_rejects_invalid_terminal_outcomes(
    run: Run, executor: ExecutorDescriptor
) -> None:
    staged = _stage(run, executor)
    submitted = staged.transition(
        "submitted",
        occurred_at=STAGED_AT,
        idempotency_key="submitted",
    )
    running = submitted.transition(
        "running", occurred_at=STAGED_AT, idempotency_key="running"
    )

    with pytest.raises(ValidationError, match="requires exit status 0"):
        running.transition(
            "succeeded",
            occurred_at=STAGED_AT,
            idempotency_key="bad-success",
            exit_status=1,
        )
    with pytest.raises(ValidationError, match="requires a termination reason"):
        running.transition(
            "failed",
            occurred_at=STAGED_AT,
            idempotency_key="bad-failure",
            exit_status=1,
        )


def test_attempt_times_must_be_utc(run: Run, executor: ExecutorDescriptor) -> None:
    non_utc = datetime(2026, 9, 2, 14, 0, tzinfo=timezone(timedelta(hours=2)))

    with pytest.raises(ValidationError, match="must use UTC"):
        ExecutionAttempt.stage(
            attempt_id=ATTEMPT_IDS[0],
            run=run,
            ordinal=1,
            purpose="initial",
            executor=executor,
            assigned_resources=run.resources,
            occurred_at=non_utc,
            idempotency_key="staged",
        )


def test_retry_sequence_references_same_run_contract(
    run: Run, executor: ExecutorDescriptor
) -> None:
    failed = _run_to_failure(_stage(run, executor))
    retry = _stage(
        run,
        executor,
        attempt_id=ATTEMPT_IDS[1],
        ordinal=2,
        purpose="retry",
    )

    validate_attempt_sequence(run, (failed, retry))

    changed_run = run.model_copy(update={"id": RUN_IDS[1]})
    wrong_attempt = _stage(changed_run, executor)
    with pytest.raises(ValueError, match="does not reference"):
        validate_attempt_sequence(run, (wrong_attempt,))


def test_retry_cannot_follow_success(run: Run, executor: ExecutorDescriptor) -> None:
    succeeded = _run_to_success(_stage(run, executor))
    retry = _stage(
        run,
        executor,
        attempt_id=ATTEMPT_IDS[1],
        ordinal=2,
        purpose="retry",
    )

    with pytest.raises(ValueError, match="retry must follow"):
        validate_attempt_sequence(run, (succeeded, retry))


def test_attempt_round_trips_and_committed_schema_matches(
    run: Run, executor: ExecutorDescriptor
) -> None:
    attempt = _run_to_success(_stage(run, executor))

    assert ExecutionAttempt.model_validate_json(attempt.model_dump_json()) == attempt
    assert json.loads(SCHEMA_PATH.read_text(encoding="utf-8")) == (
        ExecutionAttempt.model_json_schema()
    )


def test_attempt_rejects_unknown_fields(run: Run, executor: ExecutorDescriptor) -> None:
    data = _stage(run, executor).model_dump(mode="python")
    data["scientific_verdict"] = "passed"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ExecutionAttempt.model_validate(data)

"""Acceptance tests for strict observation extraction and validation checks."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArtifactRef,
    Run,
    raw_octets_digest,
    validate_observation_provenance,
    validate_validation_result,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from agentic_researcher.validation import (
    MetricJsonError,
    MonotonicDirection,
    ValidationEngine,
    monotonic,
    numerically_close,
    parse_metric_json,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import (
    _failed_attempt,
    _local_project,
    _local_run,
    _terminal_attempt,
)
from tests.unit.test_evidence_records import _uuid


def _context() -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000097",
        operation="validation.evaluate",
        idempotency_key="validation-request-1",
        reconciliation_operation="validation.reconcile",
    )


def _run(checks: Iterable[dict]) -> Run:
    project = _local_project()
    data = _local_run(project).model_dump(mode="json")
    data["validation_checks"] = list(checks)
    return Run.model_validate(data)


def _artifact(payload: bytes, *, recorded_payload: bytes | None = None) -> ArtifactRef:
    identity_payload = payload if recorded_payload is None else recorded_payload
    return ArtifactRef(
        schema_version=1,
        id=DOMAIN_TEST_VALUES.artifact_ids["result"],
        uri="memory:result",
        content_digest=raw_octets_digest(identity_payload),
        size_bytes=len(identity_payload),
        media_type="application/json",
        role="output",
        owning_backend="local-artifacts",
    )


class _MemoryStore:
    owner_id = "local-artifacts"

    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def read_bytes(self, _artifact: ArtifactRef, *, context: OperationContext) -> bytes:
        return self.payload


def _engine(payload: bytes) -> ValidationEngine:
    identifiers = iter(_uuid(value) for value in range(300, 400))
    return ValidationEngine(
        {"local-artifacts": _MemoryStore(payload)},
        uuid_factory=lambda: next(identifiers),
        clock=lambda: DOMAIN_TEST_VALUES.utc_timestamp,
    )


def _evaluate(checks: Iterable[dict], payload: bytes):
    run = _run(checks)
    artifact = _artifact(payload)
    attempt = _terminal_attempt(run, DOMAIN_TEST_VALUES.attempt_ids[0], (artifact,))
    batch = _engine(payload).evaluate(
        run,
        attempt,
        output_artifacts={"result": artifact},
        context=_context(),
    )
    return run, artifact, attempt, batch


def _check(kind: str, identifier: str, **fields: object) -> dict:
    return {
        "kind": kind,
        "id": identifier,
        "description": f"Evaluate {identifier}.",
        "required_for_acceptance": True,
        **fields,
    }


@pytest.mark.parametrize("selector", ["nested.value", "items[0]", "/pointer", "é"])
def test_metric_selectors_are_single_ascii_object_member_names(selector: str) -> None:
    with pytest.raises(ValidationError, match="string_pattern_mismatch"):
        _run(
            (
                _check(
                    "scalar-range",
                    "scalar",
                    output_id="result",
                    selector=selector,
                    minimum=0,
                ),
            )
        )


def test_metric_selector_accepts_one_plain_ascii_member() -> None:
    valid = _run(
        (
            _check(
                "scalar-range",
                "scalar",
                output_id="result",
                selector="_plain_member-1",
                minimum=0,
            ),
        )
    )
    assert valid.validation_checks[0].selector == "_plain_member-1"


@pytest.mark.parametrize(
    "payload",
    [
        b'{"value":1,"value":2}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b'{"value":9007199254740992}',
        b'{"value":1} trailing',
        b"[1, 2, 3]",
        b'{"value":"\xff"}',
        b'{"value":"\\ud800"}',
    ],
)
def test_metric_json_rejects_ambiguous_or_non_ijson_documents(payload: bytes) -> None:
    with pytest.raises(MetricJsonError):
        parse_metric_json(payload)


@pytest.mark.parametrize(
    ("actual", "reference", "atol", "rtol", "expected"),
    [
        (102.0, 100.0, 1.0, 0.01, True),
        (102.0000001, 100.0, 1.0, 0.01, False),
        (0.001, 0.0, 0.001, 0.0, True),
        (1e308, -1e308, 0.0, 1.9, False),
        (1e308, -1e308, 0.0, 2.0, True),
        (1e308, -1e308, 1e308, 0.9, False),
        (1e308, -1e308, 1e308, 1.0, True),
    ],
)
def test_numerical_comparison_uses_absolute_plus_relative_tolerance(
    actual: float,
    reference: float,
    atol: float,
    rtol: float,
    expected: bool,
) -> None:
    assert (
        numerically_close(
            actual,
            reference,
            absolute_tolerance=atol,
            relative_tolerance=rtol,
        )
        is expected
    )


def test_finite_overflow_does_not_falsely_accept_required_scientific_check() -> None:
    _, _, _, batch = _evaluate(
        (
            _check(
                "numerical-comparison",
                "overflow",
                output_id="result",
                selector="value",
                reference_value=-1e308,
                absolute_tolerance=0.0,
                relative_tolerance=1.9,
            ),
        ),
        b'{"value":1e308}',
    )
    assert batch.results[0].findings[0].status == "failed"
    assert not batch.all_required_passed


@pytest.mark.parametrize(
    ("values", "direction", "expected"),
    [
        ((1, 2, 3), "increasing", True),
        ((1, 1, 2), "increasing", False),
        ((1, 1, 2), "nondecreasing", True),
        ((3, 2, 1), "decreasing", True),
        ((3, 3, 1), "decreasing", False),
        ((3, 3, 1), "nonincreasing", True),
    ],
)
def test_monotonic_directions_preserve_declared_strictness(
    values: tuple[int, ...], direction: MonotonicDirection, expected: bool
) -> None:
    assert monotonic(values, direction) is expected


def test_all_eight_check_kinds_emit_graph_valid_exact_records_in_order() -> None:
    payload = (
        b'{"scalar":1,"approx":102.0,"values":[0,1.5],'
        b'"decreasing":[3,2,1],"orders":[1.8,2.0,2.2]}'
    )
    digest = raw_octets_digest(payload).removeprefix("sha256:")
    checks = (
        _check("artifact-exists", "artifact", output_id="result"),
        _check(
            "checksum-matches",
            "checksum",
            output_id="result",
            algorithm="sha256",
            expected_digest=digest,
        ),
        _check(
            "scalar-range",
            "scalar",
            output_id="result",
            selector="scalar",
            minimum=1,
            maximum=1,
        ),
        _check(
            "numerical-comparison",
            "comparison",
            output_id="result",
            selector="approx",
            reference_value=100.0,
            absolute_tolerance=1.0,
            relative_tolerance=0.01,
        ),
        _check(
            "finite-values",
            "finite",
            output_id="result",
            selector="values",
        ),
        _check("expected-exit-status", "exit", expected_status=0),
        _check(
            "monotonic-sequence",
            "monotonic",
            output_id="result",
            selector="decreasing",
            direction="decreasing",
        ),
        _check(
            "convergence-order-range",
            "convergence",
            output_id="result",
            selector="orders",
            minimum=1.8,
            maximum=2.2,
        ),
    )

    run, artifact, attempt, batch = _evaluate(checks, payload)

    assert tuple(result.check.member_id for result in batch.results) == tuple(
        check["id"] for check in checks
    )
    assert len(batch.observations) == 10
    assert all(result.findings[0].status == "passed" for result in batch.results)
    assert batch.all_required_passed is True
    assert batch.results[3].findings[0].tolerance.model_dump() == {
        "absolute": 1.0,
        "relative": 0.01,
        "unit": None,
    }
    for observation in batch.observations:
        validate_observation_provenance(
            run,
            observation,
            attempts=(attempt,),
            artifacts=(artifact,),
            related_observations=batch.observations,
        )
    evidence = (attempt, artifact, *batch.observations)
    for result in batch.results:
        validate_validation_result(run, result, evidence_records=evidence)


@pytest.mark.parametrize(
    ("check", "payload", "observed"),
    [
        (
            _check(
                "scalar-range",
                "scalar",
                output_id="result",
                selector="value",
                minimum=1.0,
                maximum=2.0,
            ),
            b'{"value":0.9}',
            0.9,
        ),
        (
            _check(
                "numerical-comparison",
                "comparison",
                output_id="result",
                selector="value",
                reference_value=100.0,
                absolute_tolerance=1.0,
                relative_tolerance=0.01,
            ),
            b'{"value":102.0001}',
            102.0001,
        ),
        (
            _check(
                "monotonic-sequence",
                "monotonic",
                output_id="result",
                selector="values",
                direction="decreasing",
            ),
            b'{"values":[3,3,1]}',
            False,
        ),
        (
            _check(
                "convergence-order-range",
                "convergence",
                output_id="result",
                selector="orders",
                minimum=1.8,
                maximum=2.2,
            ),
            b'{"orders":[2.0,1.7]}',
            1.7,
        ),
    ],
)
def test_false_scientific_conditions_are_failed_findings(
    check: dict, payload: bytes, observed: object
) -> None:
    _run_value, _artifact_value, _attempt_value, batch = _evaluate((check,), payload)

    finding = batch.results[0].findings[0]
    assert finding.status == "failed"
    assert finding.observed_value == observed
    assert batch.all_required_passed is False


def test_checksum_mismatch_is_a_failed_finding_after_exact_byte_verification() -> None:
    payload = b'{"value":1}\n'
    check = _check(
        "checksum-matches",
        "checksum",
        output_id="result",
        algorithm="sha256",
        expected_digest="0" * 64,
    )

    _run_value, _artifact_value, _attempt_value, batch = _evaluate((check,), payload)

    finding = batch.results[0].findings[0]
    assert finding.status == "failed"
    assert finding.observed_value == raw_octets_digest(payload).removeprefix("sha256:")


def test_failed_attempt_still_evaluates_exit_status_and_marks_metric_unavailable() -> (
    None
):
    checks = (
        _check("artifact-exists", "artifact", output_id="result"),
        _check(
            "checksum-matches",
            "checksum",
            output_id="result",
            algorithm="sha256",
            expected_digest="0" * 64,
        ),
        _check("expected-exit-status", "exit", expected_status=0),
        _check(
            "scalar-range",
            "scalar",
            output_id="result",
            selector="value",
            minimum=0.0,
        ),
    )
    run = _run(checks)
    attempt = _failed_attempt(run, DOMAIN_TEST_VALUES.attempt_ids[0], ())
    batch = _engine(b"").evaluate(
        run,
        attempt,
        output_artifacts={},
        context=_context(),
    )

    assert batch.observations == ()
    assert batch.results[0].findings[0].status == "failed"
    assert batch.results[0].findings[0].observed_value is False
    assert batch.results[1].findings[0].status == "unavailable"
    assert batch.results[1].findings[0].observed_value is None
    assert batch.results[1].findings[0].limitations
    assert batch.results[2].findings[0].status == "failed"
    assert batch.results[2].findings[0].observed_value == 2
    assert batch.results[3].findings[0].status == "unavailable"


def test_centered_difference_evidence_decreases_at_second_order() -> None:
    point = 0.4
    step_sizes = (0.2, 0.1, 0.05, 0.025)
    reference = math.cos(point)
    errors = tuple(
        abs(
            (math.sin(point + step) - math.sin(point - step)) / (2.0 * step) - reference
        )
        for step in step_sizes
    )
    orders = tuple(
        math.log(left / right, 2.0)
        for left, right in zip(errors, errors[1:], strict=False)
    )
    payload = json.dumps(
        {"absolute_errors": errors, "observed_orders": orders},
        separators=(",", ":"),
    ).encode("utf-8")
    checks = (
        _check(
            "monotonic-sequence",
            "errors-decrease",
            output_id="result",
            selector="absolute_errors",
            direction="decreasing",
        ),
        _check(
            "convergence-order-range",
            "second-order-range",
            output_id="result",
            selector="observed_orders",
            minimum=1.8,
            maximum=2.2,
        ),
    )

    _run_value, _artifact_value, _attempt_value, batch = _evaluate(checks, payload)

    assert errors == tuple(sorted(errors, reverse=True))
    assert orders == pytest.approx((1.996, 1.999, 2.0), abs=0.002)
    assert [result.findings[0].status for result in batch.results] == [
        "passed",
        "passed",
    ]


@pytest.mark.parametrize(
    "payload",
    [
        b'{"value":1,"value":2}',
        b'{"value":NaN}',
        b'{"other":1}',
        b'{"value":"not numeric"}',
    ],
)
def test_corrupt_or_incompatible_metric_evidence_is_not_downgraded(
    payload: bytes,
) -> None:
    check = _check(
        "scalar-range",
        "scalar",
        output_id="result",
        selector="value",
        minimum=0.0,
    )
    with pytest.raises(FrameworkFailure) as failure:
        _evaluate((check,), payload)

    assert failure.value.code == "integrity.corrupt-record"


def test_artifact_digest_drift_is_an_integrity_error() -> None:
    payload = b'{"value":1}'
    artifact = _artifact(payload, recorded_payload=b'{"value":2}')
    engine = _engine(payload)

    checksum = _check(
        "checksum-matches",
        "checksum",
        output_id="result",
        algorithm="sha256",
        expected_digest=artifact.content_digest.removeprefix("sha256:"),
    )
    run = _run((checksum,))
    attempt = _terminal_attempt(run, DOMAIN_TEST_VALUES.attempt_ids[0], (artifact,))
    with pytest.raises(FrameworkFailure) as failure:
        engine.evaluate(
            run,
            attempt,
            output_artifacts={"result": artifact},
            context=_context(),
        )

    assert failure.value.code == "integrity.digest-mismatch"


def test_succeeded_attempt_cannot_silently_omit_required_output() -> None:
    run = _run(
        (
            _check(
                "scalar-range",
                "scalar",
                output_id="result",
                selector="value",
                minimum=0.0,
            ),
        )
    )
    attempt = _terminal_attempt(run, DOMAIN_TEST_VALUES.attempt_ids[0], ())

    with pytest.raises(FrameworkFailure) as failure:
        _engine(b"").evaluate(
            run,
            attempt,
            output_artifacts={},
            context=_context(),
        )

    assert failure.value.code == "integrity.incomplete-inventory"

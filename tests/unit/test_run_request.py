"""Tests for the typed and idempotently identifiable M2 Run request."""

from __future__ import annotations

from datetime import timedelta, timezone

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import RunRequest
from tests.domain_test_values import DOMAIN_TEST_VALUES


def _run_request() -> RunRequest:
    return RunRequest.model_validate(
        {
            "schema_version": 1,
            "id": "00000000-0000-4000-8000-000000000091",
            "experiment_spec": {
                "kind": "experiment",
                "project_uid": DOMAIN_TEST_VALUES.project_uid,
                "study_id": "finite-difference-convergence",
                "experiment_id": "mesh-convergence",
                "revision": 1,
                "schema_version": 1,
                "canonicalization": "ar-jcs-v1",
                "digest": "sha256:" + "a" * 64,
            },
            "idempotency_key": "tiny-study:mesh-convergence:request-1",
            "actor": "researcher:test",
            "parameters": [{"id": "step-size", "value": 0.05}],
            "seeds": [],
            "resources": {"wall_time_seconds": 30},
            "created_at": DOMAIN_TEST_VALUES.utc_timestamp,
        }
    )


def test_run_request_round_trips_without_open_ended_overrides() -> None:
    request = _run_request()

    assert RunRequest.model_validate_json(request.model_dump_json()) == request
    assert request.resources is not None
    assert request.resources.wall_time_seconds == 30
    assert request.experiment_spec.experiment_id == "mesh-convergence"

    data = request.model_dump(mode="python")
    data["execution"] = {"kind": "argv", "argv": ["sh", "-c", "unsafe"]}
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        RunRequest.model_validate(data)


def test_run_request_rejects_duplicate_members_and_empty_resource_override() -> None:
    duplicate = _run_request().model_dump(mode="python")
    duplicate["parameters"] = (*duplicate["parameters"], duplicate["parameters"][0])
    with pytest.raises(ValidationError, match="duplicate RunRequest parameter"):
        RunRequest.model_validate(duplicate)

    empty = _run_request().model_dump(mode="python")
    empty["resources"] = {}
    with pytest.raises(ValidationError, match="requires at least one value"):
        RunRequest.model_validate(empty)


def test_run_request_requires_utc_and_bounded_idempotency_identity() -> None:
    non_utc = _run_request().model_dump(mode="python")
    non_utc["created_at"] = DOMAIN_TEST_VALUES.utc_timestamp.astimezone(
        timezone(timedelta(hours=2))
    )
    with pytest.raises(ValidationError, match="must use UTC"):
        RunRequest.model_validate(non_utc)

    too_long = _run_request().model_dump(mode="python")
    too_long["idempotency_key"] = "x" * 129
    with pytest.raises(ValidationError):
        RunRequest.model_validate(too_long)


__all__ = ["_run_request"]

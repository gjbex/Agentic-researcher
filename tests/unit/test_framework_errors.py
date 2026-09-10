"""Tests for the transport-neutral ADR 0007 error envelope."""

from __future__ import annotations

from copy import deepcopy

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import FrameworkError
from tests.domain_test_values import DOMAIN_TEST_VALUES


def _framework_error() -> FrameworkError:
    return FrameworkError.model_validate(
        {
            "kind": "error",
            "error": {
                "schema_version": 1,
                "code": "capability.unavailable",
                "category": "capability",
                "message": "The local sandbox is unavailable.",
                "operation": "run.execute",
                "retry": "after-change",
                "effect": "none",
                "correlation_id": "00000000-0000-4000-8000-000000000090",
                "related": {
                    "plan_id": DOMAIN_TEST_VALUES.run_plan_ids[0],
                },
                "details": {"capability": "process-filesystem-sandbox"},
            },
        }
    )


def test_framework_error_is_strict_versioned_and_deterministic() -> None:
    error = _framework_error()

    assert FrameworkError.model_validate_json(error.model_dump_json()) == error
    assert error.kind == "error"
    assert error.error.code == "capability.unavailable"
    with pytest.raises(ValidationError, match="frozen"):
        error.error.effect = "unknown"

    data = error.model_dump(mode="python")
    data["error"]["schema_version"] = 2
    with pytest.raises(ValidationError):
        FrameworkError.model_validate(data)


def test_error_code_category_and_related_reference_kinds_must_agree() -> None:
    data = _framework_error().model_dump(mode="python")
    data["error"]["category"] = "storage"
    with pytest.raises(ValidationError, match="code and category"):
        FrameworkError.model_validate(data)

    wrong_related = _framework_error().model_dump(mode="python")
    wrong_related["error"]["related"]["run"] = {
        "kind": "artifact-ref",
        "id": DOMAIN_TEST_VALUES.artifact_ids["result"],
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": DOMAIN_TEST_VALUES.qualified_sha256,
    }
    with pytest.raises(ValidationError, match="related run"):
        FrameworkError.model_validate(wrong_related)


@pytest.mark.parametrize("effect", ["partial", "unknown"])
def test_uncertain_effects_require_idempotent_reconciliation(effect: str) -> None:
    data = _framework_error().model_dump(mode="python")
    data["error"]["effect"] = effect
    with pytest.raises(ValidationError, match="require details"):
        FrameworkError.model_validate(data)

    reconciled = deepcopy(data)
    reconciled["error"]["details"].update(
        {
            "idempotency_key": "request-1",
            "reconciliation_operation": "run.status",
        }
    )
    assert FrameworkError.model_validate(reconciled).error.effect == effect


def test_framework_error_rejects_unknown_fields_and_unbounded_detail_shapes() -> None:
    unknown = _framework_error().model_dump(mode="python")
    unknown["error"]["native_traceback"] = "secret"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        FrameworkError.model_validate(unknown)

    nested = _framework_error().model_dump(mode="python")
    nested["error"]["details"]["native"] = {"arbitrary": "tree"}
    with pytest.raises(ValidationError):
        FrameworkError.model_validate(nested)


__all__ = ["_framework_error"]

"""Tests for durable policy decisions without enforcement behavior.

Compact schema sketch:

- PolicyDecision binds one exact ProjectSpec, an exact subject, and one
  schema-versioned canonical request identity.
- The outcome is closed to allow, require-approval, or deny; reasons are
  mandatory, while applicable constraints and capability checks are explicit.
- A correction may supersede only the same Project/action/subject/request scope.
  The record describes admission and never acts as an approval token.
"""

from __future__ import annotations

import json
import tomllib
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    PolicyDecision,
    ProjectSpec,
    canonical_digest,
    specification_ref,
    validate_policy_decision,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_evidence_records import (
    _artifact,
    _run,
    _successful_attempt,
    _uuid,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PROJECT_PATH = REPOSITORY_ROOT / "examples" / "tiny-study" / "project.toml"
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "policy-decision-v1.schema.json"
DECIDED_AT = DOMAIN_TEST_VALUES.utc_timestamp + timedelta(minutes=3)


def _project() -> ProjectSpec:
    with PROJECT_PATH.open("rb") as stream:
        return ProjectSpec.model_validate(tomllib.load(stream))


def _request(*, suffix: int = 110, digit: str = "a") -> dict[str, object]:
    return {
        "id": _uuid(suffix),
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": "sha256:" + digit * 64,
    }


def _decision(
    project: ProjectSpec,
    *,
    subject=None,
    suffix: int = 111,
    outcome: str = "allow",
    request: dict[str, object] | None = None,
    supersedes=None,
    decided_at=DECIDED_AT,
) -> PolicyDecision:
    return PolicyDecision(
        schema_version=1,
        id=_uuid(suffix),
        project=specification_ref(project),
        action="execute",
        subject=subject or specification_ref(project),
        request=request or _request(),
        outcome=outcome,
        reasons=(
            {
                "code": "within-project-limits",
                "detail": "The request remains within declared project limits.",
            },
        ),
        constraints=(
            {
                "id": "resource-limits",
                "satisfied": True,
                "detail": "Requested resources do not exceed Project policy.",
            },
        ),
        capabilities=(
            {
                "id": "local-execution",
                "available": True,
                "detail": "A compatible local executor was observed.",
            },
        ),
        actor="policy-service:test",
        decided_at=decided_at,
        supersedes=supersedes,
    )


def test_policy_decision_is_immutable_citable_schema_backed_and_auditable() -> None:
    project = _project()
    decision = _decision(project)

    validate_policy_decision(project, decision)

    assert decision.exact_ref().kind == "policy-decision"
    assert decision.exact_ref().digest == canonical_digest(decision)
    assert decision.request.canonicalization == "ar-jcs-v1"
    assert decision.outcome == "allow"
    assert not hasattr(decision, "authorize")
    assert "approval_token" not in PolicyDecision.model_fields
    with pytest.raises(ValidationError, match="frozen"):
        decision.outcome = "deny"
    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert committed_schema == PolicyDecision.model_json_schema()


def test_policy_decision_resolves_an_exact_record_subject_and_project_scope() -> None:
    project = _project()
    run = _run(ordinal=1, parameter=0.1).model_copy(
        update={"project_spec": specification_ref(project)}
    )
    decision = _decision(project, subject=run.exact_ref())

    validate_policy_decision(project, decision, subject_records=(run,))

    with pytest.raises(ValueError, match="subject is absent"):
        validate_policy_decision(project, decision)
    changed_run = run.model_copy(update={"plan_id": _uuid(119)})
    with pytest.raises(ValueError, match="does not match its exact reference"):
        validate_policy_decision(
            project,
            decision,
            subject_records=(changed_run,),
        )


def test_policy_attempt_subject_resolves_transitively_to_its_project() -> None:
    project = _project()
    run = _run(ordinal=1, parameter=0.1).model_copy(
        update={"project_spec": specification_ref(project)}
    )
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    decision = _decision(project, subject=attempt.exact_ref())

    validate_policy_decision(
        project,
        decision,
        subject_records=(attempt, run),
    )
    with pytest.raises(ValueError, match="subject Run is absent"):
        validate_policy_decision(
            project,
            decision,
            subject_records=(attempt,),
        )


def test_policy_decision_rejects_wrong_project_and_cross_project_subject() -> None:
    project = _project()
    other_project = project.model_copy(
        update={"id": "other-project", "project_uid": _uuid(118)}
    )
    decision = _decision(project)
    with pytest.raises(ValueError, match="wrong ProjectSpec revision"):
        validate_policy_decision(other_project, decision)

    other_run = _run(ordinal=1, parameter=0.1).model_copy(
        update={"project_spec": specification_ref(other_project)}
    )
    scoped = _decision(project, subject=other_run.exact_ref())
    with pytest.raises(ValueError, match="subject belongs to the wrong Project"):
        validate_policy_decision(project, scoped, subject_records=(other_run,))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            {"constraints": ({"id": "limit", "satisfied": False, "detail": "No"},)},
            "unsatisfied constraints",
        ),
        (
            {
                "capabilities": (
                    {"id": "sandbox", "available": False, "detail": "Missing"},
                )
            },
            "unavailable capabilities",
        ),
    ],
)
def test_allow_decision_cannot_contradict_recorded_admission_facts(
    change: dict[str, object],
    message: str,
) -> None:
    data = _decision(_project()).model_dump(mode="python")
    with pytest.raises(ValidationError, match=message):
        PolicyDecision.model_validate({**data, **change})


def test_non_allow_outcomes_remain_auditable_without_granting_authority() -> None:
    project = _project()
    data = _decision(project).model_dump(mode="python")
    data["action"] = "artifact-promotion"
    data["outcome"] = "require-approval"
    data["constraints"] = (
        {"id": "approval", "satisfied": False, "detail": "Approval is absent."},
    )
    data["capabilities"] = (
        {"id": "durable-store", "available": False, "detail": "Not checked."},
    )
    decision = PolicyDecision.model_validate(data)

    validate_policy_decision(project, decision)
    assert decision.outcome == "require-approval"
    assert not hasattr(decision, "execute")


def test_policy_correction_preserves_request_scope_and_chronology() -> None:
    project = _project()
    original = _decision(project)
    corrected = _decision(
        project,
        suffix=112,
        outcome="deny",
        supersedes=original.exact_ref(),
        decided_at=DECIDED_AT + timedelta(seconds=1),
    )
    validate_policy_decision(
        project,
        corrected,
        prior_decisions=(original,),
    )

    changed_request = _decision(
        project,
        suffix=113,
        outcome="deny",
        request=_request(suffix=114, digit="b"),
        supersedes=original.exact_ref(),
        decided_at=DECIDED_AT + timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="different request scope"):
        validate_policy_decision(
            project,
            changed_request,
            prior_decisions=(original,),
        )

    backdated = corrected.model_copy(
        update={"decided_at": DECIDED_AT - timedelta(seconds=1)}
    )
    with pytest.raises(ValueError, match="cannot predate"):
        validate_policy_decision(
            project,
            backdated,
            prior_decisions=(original,),
        )


def test_policy_decision_rejects_invalid_local_contract_values() -> None:
    data = _decision(_project()).model_dump(mode="python")
    with pytest.raises(ValidationError):
        PolicyDecision.model_validate({**data, "outcome": "approved"})
    with pytest.raises(ValidationError):
        PolicyDecision.model_validate({**data, "reasons": ()})
    with pytest.raises(ValidationError, match="timezone info"):
        PolicyDecision.model_validate(
            {**data, "decided_at": DECIDED_AT.replace(tzinfo=None)}
        )
    with pytest.raises(ValidationError):
        PolicyDecision.model_validate({**data, "schema_version": 2})
    with pytest.raises(ValidationError, match="policy reason codes"):
        PolicyDecision.model_validate(
            {**data, "reasons": (data["reasons"][0], data["reasons"][0])}
        )

"""Tests for local execution policy admission and its audit evidence."""

from __future__ import annotations

from agentic_researcher.adapters.local import LocalProcessExecutor
from agentic_researcher.domain import (
    PolicyDecision,
    ProjectSpec,
    Run,
    SiteProfile,
    canonical_digest,
    validate_policy_decision,
)
from agentic_researcher.policy import ProjectPolicyAdmission
from agentic_researcher.ports import OperationContext
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import _local_project, _local_run


def _context() -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000501",
        operation="policy.evaluate",
    )


def _evaluate(
    project: ProjectSpec,
    run: Run,
    *,
    executable_available: bool = True,
    capabilities=None,
    owners: tuple[str, ...] = ("local-artifacts",),
    records_owner: str | None = None,
    site_profile: SiteProfile | None = None,
) -> PolicyDecision:
    return ProjectPolicyAdmission().evaluate(
        project,
        run=run,
        action="execute",
        subject=run.exact_ref(),
        request_digest=canonical_digest({"request": "policy-test"}),
        executor_id="local",
        executable_available=executable_available,
        capabilities=(
            LocalProcessExecutor().inspect() if capabilities is None else capabilities
        ),
        generated_records_owner=(
            project.storage.generated_records_backend
            if records_owner is None
            else records_owner
        ),
        available_storage_owners=owners,
        site_profile=site_profile,
        actor="researcher:test",
        decision_id="00000000-0000-4000-8000-000000000502",
        request_id="00000000-0000-4000-8000-000000000503",
        decided_at=DOMAIN_TEST_VALUES.utc_timestamp,
        context=_context(),
    )


def test_admission_records_all_satisfied_local_constraints() -> None:
    project = _local_project()
    run = _local_run(project)

    decision = _evaluate(project, run)

    validate_policy_decision(project, decision, subject_records=(run,))
    assert decision.outcome == "allow"
    assert all(constraint.satisfied for constraint in decision.constraints)
    assert all(capability.available for capability in decision.capabilities)


def test_missing_executable_storage_or_required_capability_is_denied() -> None:
    project = _local_project()
    run = _local_run(project)
    retry_restricted_site = SiteProfile(
        schema_version=1,
        profile_id="retry-restricted-site",
        projects=(
            {
                "project_uid": project.project_uid,
                "executables": (),
                "resource_limits": {"automatic_retries": 0},
                "approval_rules": (),
            },
        ),
    )

    decisions = (
        _evaluate(project, run, executable_available=False),
        _evaluate(project, run, owners=()),
        _evaluate(project, run, records_owner="wrong-owner"),
        _evaluate(project, run, site_profile=retry_restricted_site),
        _evaluate(project, run, capabilities=()),
    )

    assert all(decision.outcome == "deny" for decision in decisions)
    assert any(not capability.available for capability in decisions[-1].capabilities)


def test_site_approval_can_only_make_project_admission_more_restrictive() -> None:
    project = _local_project()
    run = _local_run(project)
    site = SiteProfile(
        schema_version=1,
        profile_id="restrictive-site",
        projects=(
            {
                "project_uid": project.project_uid,
                "executables": (),
                "resource_limits": None,
                "approval_rules": (
                    {
                        "action": "execute",
                        "decision": "require-approval",
                        "reason": "A site operator must approve execution.",
                    },
                ),
            },
        ),
    )

    decision = _evaluate(project, run, site_profile=site)

    assert decision.outcome == "require-approval"
    assert decision.constraints[0].satisfied is False

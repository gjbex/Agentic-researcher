"""Deterministic admission evidence for one bounded execution."""

from __future__ import annotations

from datetime import datetime

from agentic_researcher.domain import (
    ApprovalAction,
    ApprovalDecision,
    CapabilityEnforcement,
    ExactOwnerRef,
    PolicyDecision,
    ProjectSiteProfile,
    ProjectSpec,
    QualifiedSHA256,
    Run,
    SiteProfile,
    specification_ref,
    validate_policy_decision,
)
from agentic_researcher.ports.errors import OperationContext

_DECISION_RANK: dict[ApprovalDecision, int] = {
    "allow": 0,
    "require-approval": 1,
    "deny": 2,
}
_MAX_AUTOMATIC_RETRIES = 7


class ProjectPolicyAdmission:
    """Evaluate Project, site, executor, storage, resource, and capability policy."""

    def evaluate(
        self,
        project: ProjectSpec,
        *,
        run: Run,
        action: ApprovalAction,
        subject: ExactOwnerRef,
        request_digest: QualifiedSHA256,
        executor_id: str,
        executable_available: bool,
        capabilities: tuple[CapabilityEnforcement, ...],
        generated_records_owner: str,
        available_storage_owners: tuple[str, ...],
        site_profile: SiteProfile | None,
        actor: str,
        decision_id: str,
        request_id: str,
        decided_at: datetime,
        context: OperationContext,
    ) -> PolicyDecision:
        """Return an immutable audit record; callers enforce its outcome."""
        del context
        adapters = {adapter.id: adapter for adapter in project.adapters}
        executor = next(
            (
                candidate
                for candidate in project.executors
                if candidate.id == executor_id
            ),
            None,
        )
        selected_kind = "dvc" if run.execution.kind == "dvc-stage" else "local"
        executor_ok = bool(
            executor is not None
            and executor.enabled
            and executor.kind == selected_kind
            and adapters[executor.adapter_id].enabled
            and "execution" in adapters[executor.adapter_id].capabilities
            and executable_available
        )

        selected_owners = {
            project.storage.generated_records_backend,
            *(
                rule.owning_backend
                for rule in project.storage.rules
                if rule.role in {"stdout", "stderr", "diagnostic"}
            ),
            *(output.owning_backend for output in run.expected_outputs),
        }
        backends = {backend.id: backend for backend in project.storage.backends}
        available = set(available_storage_owners)
        storage_ok = all(
            owner in available
            and owner in backends
            and adapters[backends[owner].adapter_id].enabled
            and "artifact-store" in adapters[backends[owner].adapter_id].capabilities
            for owner in selected_owners
        )
        records_backend = backends.get(project.storage.generated_records_backend)
        storage_ok = bool(
            storage_ok
            and records_backend is not None
            and records_backend.durability == "durable"
            and generated_records_owner == project.storage.generated_records_backend
        )

        resource_fields = (
            "cpu_cores",
            "gpu_count",
            "memory_mb",
            "wall_time_seconds",
        )
        resources_ok = all(
            getattr(run.resources, name) <= getattr(project.resources.limits, name)
            for name in resource_fields
        )
        site_project = _site_project(site_profile, project.project_uid)
        if site_project is not None and site_project.resource_limits is not None:
            resources_ok = resources_ok and all(
                getattr(site_project.resource_limits, name) is None
                or getattr(run.resources, name)
                <= getattr(site_project.resource_limits, name)
                for name in resource_fields
            )
        site_retry_limit = (
            None
            if site_project is None or site_project.resource_limits is None
            else site_project.resource_limits.automatic_retries
        )
        recovery_ok = (
            project.resources.limits.automatic_retries <= _MAX_AUTOMATIC_RETRIES
            and (
                site_retry_limit is None
                or project.resources.limits.automatic_retries <= site_retry_limit
            )
        )

        enforcement = {item.capability: item for item in capabilities}
        required = () if executor is None else executor.required_capabilities
        capability_checks = tuple(
            {
                "id": name,
                "available": name in enforcement
                and enforcement[name].level != "unavailable",
                "detail": (
                    enforcement[name].detail
                    if name in enforcement
                    else "The selected executor did not report this required capability."
                ),
            }
            for name in required
        )
        capabilities_ok = all(item["available"] for item in capability_checks)

        project_rule = next(
            (rule for rule in project.approvals.rules if rule.action == action), None
        )
        project_decision = project.approvals.decision_for(action)
        project_reason = (
            project_rule.reason
            if project_rule is not None
            else "The Project approval fallback applies."
        )
        site_rule = (
            None
            if site_project is None
            else next(
                (rule for rule in site_project.approval_rules if rule.action == action),
                None,
            )
        )
        approval_decision = project_decision
        approval_reason = project_reason
        if site_rule is not None and (
            _DECISION_RANK[site_rule.decision] > _DECISION_RANK[approval_decision]
        ):
            approval_decision = site_rule.decision
            approval_reason = site_rule.reason

        technical_ok = (
            executor_ok
            and storage_ok
            and resources_ok
            and recovery_ok
            and capabilities_ok
        )
        outcome: ApprovalDecision = approval_decision if technical_ok else "deny"
        reason_code = (
            "policy-allow"
            if outcome == "allow"
            else "approval-required"
            if outcome == "require-approval"
            else "policy-denied"
        )
        reason_detail = (
            approval_reason
            if technical_ok
            else "Admission failed one or more technical execution constraints."
        )
        decision = PolicyDecision.model_validate(
            {
                "schema_version": 1,
                "id": decision_id,
                "project": specification_ref(project),
                "action": action,
                "subject": subject,
                "request": {
                    "id": request_id,
                    "schema_version": 1,
                    "canonicalization": "ar-jcs-v1",
                    "digest": request_digest,
                },
                "outcome": outcome,
                "reasons": ({"code": reason_code, "detail": reason_detail},),
                "constraints": (
                    {
                        "id": "approval-policy",
                        "satisfied": approval_decision == "allow",
                        "detail": approval_reason,
                    },
                    {
                        "id": f"{selected_kind}-executor",
                        "satisfied": executor_ok,
                        "detail": (
                            "The selected enabled adapter and executable binding provide local execution."
                            if selected_kind == "local"
                            else "The selected enabled DVC adapter and admitted executable provide synchronous stage execution."
                        ),
                    },
                    {
                        "id": "storage-ownership",
                        "satisfied": storage_ok,
                        "detail": "Every selected owner is available and records are durable.",
                    },
                    {
                        "id": "resource-ceilings",
                        "satisfied": resources_ok,
                        "detail": "Requested resources remain within Project and site ceilings.",
                    },
                    {
                        "id": "recovery-bounds",
                        "satisfied": recovery_ok,
                        "detail": "Automatic retries fit the bounded orchestration journal.",
                    },
                ),
                "capabilities": capability_checks,
                "actor": actor,
                "decided_at": decided_at,
                "supersedes": None,
            }
        )
        validate_policy_decision(project, decision, subject_records=(run,))
        return decision


def _site_project(
    profile: SiteProfile | None, project_uid: str
) -> ProjectSiteProfile | None:
    if profile is None:
        return None
    return next(
        (project for project in profile.projects if project.project_uid == project_uid),
        None,
    )


__all__ = ["ProjectPolicyAdmission"]

"""Backend-independent policy admission boundary."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from agentic_researcher.domain import (
    ApprovalAction,
    CapabilityEnforcement,
    ExactOwnerRef,
    PolicyDecision,
    ProjectSpec,
    QualifiedSHA256,
    Run,
    SiteProfile,
)
from agentic_researcher.ports.errors import OperationContext


class PolicyAdmissionPort(Protocol):
    """Evaluate one identified action against Project policy."""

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
    ) -> PolicyDecision: ...


__all__ = ["PolicyAdmissionPort"]

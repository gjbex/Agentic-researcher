"""Backend-neutral planning and verification of promotion retention effects."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from agentic_researcher.domain import (
    ArtifactRef,
    ExecutionAttempt,
    NamedIdentity,
    PolicyDecision,
    QualifiedSHA256,
    Run,
    RunEvidenceManifest,
)
from agentic_researcher.ports.errors import OperationContext


@dataclass(frozen=True, slots=True)
class PromotionProtectionDestination:
    backend_id: str
    repository_identity: QualifiedSHA256
    reference_name: str
    expected_revision: str


@dataclass(frozen=True, slots=True)
class PromotionProtectionPlan:
    promotion_id: str
    artifacts: tuple[ArtifactRef, ...]
    input_artifacts: tuple[ArtifactRef, ...]
    destinations: tuple[PromotionProtectionDestination, ...]
    authorization_digest: QualifiedSHA256


@dataclass(frozen=True, slots=True)
class PromotionProtectionResult:
    artifacts: tuple[ArtifactRef, ...]
    native_evidence: tuple[NamedIdentity, ...]


class PromotionProtectionPort(Protocol):
    """Plan read-only, then create or verify the exact approved local roots."""

    def plan(
        self,
        promotion_id: str,
        run: Run,
        manifest: RunEvidenceManifest,
        attempt: ExecutionAttempt,
        artifacts: tuple[ArtifactRef, ...],
        *,
        context: OperationContext,
    ) -> PromotionProtectionPlan: ...

    def protect(
        self,
        plan: PromotionProtectionPlan,
        authorization: PolicyDecision,
        *,
        context: OperationContext,
    ) -> PromotionProtectionResult: ...

    def verify(
        self,
        plan: PromotionProtectionPlan,
        authorization: PolicyDecision,
        *,
        context: OperationContext,
    ) -> PromotionProtectionResult: ...


__all__ = [
    "PromotionProtectionDestination",
    "PromotionProtectionPlan",
    "PromotionProtectionPort",
    "PromotionProtectionResult",
]

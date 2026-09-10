"""Backend-independent policy admission boundary."""

from __future__ import annotations

from typing import Protocol

from agentic_researcher.domain import (
    CapabilityCheck,
    PolicyDecision,
    ProjectSpec,
    QualifiedSHA256,
)
from agentic_researcher.ports.errors import OperationContext


class PolicyAdmissionPort(Protocol):
    """Evaluate one identified action against Project policy."""

    def evaluate(
        self,
        project: ProjectSpec,
        *,
        action: str,
        subject: str,
        request_digest: QualifiedSHA256,
        capabilities: tuple[CapabilityCheck, ...],
        actor: str,
        context: OperationContext,
    ) -> PolicyDecision: ...


__all__ = ["PolicyAdmissionPort"]

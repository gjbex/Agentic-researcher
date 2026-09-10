"""Backend-independent artifact registration boundary."""

from __future__ import annotations

from typing import Protocol

from agentic_researcher.domain import ArtifactRef, RecordRef
from agentic_researcher.ports.errors import OperationContext


class ArtifactRegistrationPort(Protocol):
    """Register an already materialized, content-addressed artifact record."""

    def register(
        self, artifact: ArtifactRef, *, context: OperationContext
    ) -> RecordRef: ...


__all__ = ["ArtifactRegistrationPort"]

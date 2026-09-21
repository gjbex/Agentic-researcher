"""Backend-independent artifact capture and registration boundaries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from agentic_researcher.domain import (
    ArtifactRef,
    ArtifactRole,
    QualifiedSHA256,
    RecordRef,
)
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.paths import AnchoredPath, FileContentIdentity


@dataclass(frozen=True, slots=True)
class ArtifactCaptureRequest:
    """Exact metadata for capturing one already materialized file."""

    source: AnchoredPath
    artifact_id: str
    media_type: str
    role: ArtifactRole
    expected_digest: QualifiedSHA256
    expected_size_bytes: int


@dataclass(frozen=True, slots=True)
class BoundArtifactCaptureRequest:
    """Exact metadata for bytes already held by a revision-bound owner."""

    logical_path: str
    artifact_id: str
    media_type: str
    role: ArtifactRole
    expected_digest: QualifiedSHA256
    expected_size_bytes: int


class ArtifactStorePort(Protocol):
    """Capture and verify exact bytes in one authoritative artifact owner."""

    owner_id: str

    def capture(
        self, request: ArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef: ...

    def read_bytes(
        self, artifact: ArtifactRef, *, context: OperationContext
    ) -> bytes: ...

    def verify(self, artifact: ArtifactRef, *, context: OperationContext) -> None: ...


class BoundArtifactStorePort(ArtifactStorePort, Protocol):
    """Read and register a path through an already bound immutable revision."""

    def bound_identity(
        self, logical_path: str, *, context: OperationContext
    ) -> FileContentIdentity: ...

    def capture_bound(
        self, request: BoundArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef: ...


class ArtifactRegistrationPort(Protocol):
    """Register an already materialized, content-addressed artifact record."""

    def register(
        self, artifact: ArtifactRef, *, context: OperationContext
    ) -> RecordRef: ...


__all__ = [
    "ArtifactCaptureRequest",
    "BoundArtifactCaptureRequest",
    "BoundArtifactStorePort",
    "ArtifactRegistrationPort",
    "ArtifactStorePort",
]

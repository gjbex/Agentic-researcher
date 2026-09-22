"""Application-facing contracts for the bounded DVC adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Literal, Protocol, TypeAlias

from agentic_researcher.domain import (
    ArtifactRef,
    ExecutionAttempt,
    NamedIdentity,
    QualifiedSHA256,
    RecordRef,
    Run,
)
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.paths import AnchoredPath

DvcScalar: TypeAlias = bool | int | float | str | None
DvcEffect: TypeAlias = Literal["none", "partial", "complete", "unknown"]


@dataclass(frozen=True, slots=True)
class DvcRepositoryLocation:
    """Authorized repository root and operation working directory."""

    repository: AnchoredPath
    working_directory: AnchoredPath


class DvcLogStreamsPort(Protocol):
    """Framework-owned bounded DVC diagnostic destinations and references."""

    stdout: BinaryIO
    stderr: BinaryIO
    stdout_ref: str
    stderr_ref: str

    def close(self, *, context: OperationContext) -> None: ...


@dataclass(frozen=True, slots=True)
class DvcOperationEvidence:
    """Exact process evidence shared by DVC operation results."""

    argv: tuple[str, ...]
    started_at: datetime
    finished_at: datetime
    exit_status: int | None
    stdout_ref: str
    stderr_ref: str
    output_version: str
    effect: DvcEffect
    reconciliation_required: bool


@dataclass(frozen=True, slots=True)
class DvcCapabilityInspectionRequest:
    """Select one executable without permitting ambient fallback."""

    explicit_executable: str | None
    expected_digest: QualifiedSHA256 | None = None


@dataclass(frozen=True, slots=True)
class DvcCapabilityInspectionResult:
    """Portable toolchain identities and operation capability identifiers."""

    toolchain: tuple[NamedIdentity, ...]
    capabilities: tuple[str, ...]
    diagnostic_paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DvcRepositorySnapshotRequest:
    location: DvcRepositoryLocation


@dataclass(frozen=True, slots=True)
class DvcRepositorySnapshotResult:
    git_root: str
    dvc_root: str
    baseline_oid: str
    object_format: str
    dirty: bool
    identities: tuple[NamedIdentity, ...]
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcParameterDependency:
    parameter_file: str
    key: str


@dataclass(frozen=True, slots=True)
class DvcStageBindingRequest:
    location: DvcRepositoryLocation
    target: str


@dataclass(frozen=True, slots=True)
class DvcStageBindingResult:
    target: str
    parameter_dependencies: tuple[DvcParameterDependency, ...]
    identities: tuple[NamedIdentity, ...]
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcArtifactIdentity:
    path: str
    dvc_object_id: str | None
    content_digest: QualifiedSHA256
    size_bytes: int


@dataclass(frozen=True, slots=True)
class DvcArtifactLocator:
    """Verified public projection of one exact DVC artifact locator."""

    path: str
    metadata_path: str
    stage: str | None
    revision_oid: str


@dataclass(frozen=True, slots=True)
class DvcInputMaterializationRequest:
    location: DvcRepositoryLocation
    target: str
    remote: str | None = None
    expected_artifacts: tuple[DvcArtifactIdentity, ...] = ()


@dataclass(frozen=True, slots=True)
class DvcInputMaterializationResult:
    source: Literal["workspace", "cache", "remote", "unavailable"]
    artifacts: tuple[DvcArtifactIdentity, ...]
    evidence: DvcOperationEvidence
    sources: tuple[tuple[str, Literal["workspace", "cache", "remote"]], ...] = ()


@dataclass(frozen=True, slots=True)
class DvcStatusRequest:
    location: DvcRepositoryLocation
    target: str | None = None


@dataclass(frozen=True, slots=True)
class DvcStatusEntry:
    path: str
    state: str


@dataclass(frozen=True, slots=True)
class DvcStatusResult:
    entries: tuple[DvcStatusEntry, ...]
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcParameterAssignment:
    parameter_file: str | None
    key: str
    value: DvcScalar


@dataclass(frozen=True, slots=True)
class DvcExperimentExecutionRequest:
    location: DvcRepositoryLocation
    target: str
    attempt_name: str
    parameters: tuple[DvcParameterAssignment, ...]
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class DvcExperimentExecutionResult:
    state: Literal["succeeded", "failed", "cancelled", "timed-out", "lost"]
    baseline_oid: str
    experiment_oid: str | None
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcExperimentLookupRequest:
    location: DvcRepositoryLocation
    baseline_oid: str
    expected_attempt_name: str | None = None


@dataclass(frozen=True, slots=True)
class DvcExperimentLookupResult:
    revisions: tuple[str, ...]
    identities: tuple[NamedIdentity, ...]
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcMetricRetrievalRequest:
    location: DvcRepositoryLocation
    baseline_oid: str
    revision_oid: str
    metric_paths: tuple[str, ...]
    run: Run | None = None
    attempt: ExecutionAttempt | None = None


@dataclass(frozen=True, slots=True)
class DvcMetricValue:
    path: str
    key: str
    value: DvcScalar


@dataclass(frozen=True, slots=True)
class DvcMetricRetrievalResult:
    revision_oid: str
    metrics: tuple[DvcMetricValue, ...]
    artifacts: tuple[ArtifactRef, ...]
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcComparisonRequest:
    location: DvcRepositoryLocation
    left_oid: str
    right_oid: str
    left_run: Run | None = None
    left_attempt: ExecutionAttempt | None = None
    right_run: Run | None = None
    right_attempt: ExecutionAttempt | None = None


@dataclass(frozen=True, slots=True)
class DvcComparisonValue:
    category: Literal["parameter", "metric", "artifact"]
    path: str
    key: str | None
    before: DvcScalar
    after: DvcScalar


@dataclass(frozen=True, slots=True)
class DvcComparisonResult:
    left_oid: str
    right_oid: str
    values: tuple[DvcComparisonValue, ...]
    evidence: tuple[DvcOperationEvidence, ...]


@dataclass(frozen=True, slots=True)
class DvcArtifactVerificationRequest:
    location: DvcRepositoryLocation
    revision_oid: str
    artifact: ArtifactRef


@dataclass(frozen=True, slots=True)
class DvcArtifactVerificationResult:
    artifact: ArtifactRef
    observed: DvcArtifactIdentity | None
    available: bool
    evidence: DvcOperationEvidence


@dataclass(frozen=True, slots=True)
class DvcRetentionSelection:
    """An allocated promotion ID and exact caller-authorized evidence scope.

    Authorization may be absent only while computing the policy request digest;
    the concrete primitive requires the exact allowed PolicyDecision record.
    """

    promotion_id: str
    run: RecordRef
    manifest: RecordRef
    attempt: RecordRef
    authorization: RecordRef | None = None


@dataclass(frozen=True, slots=True)
class DvcRetentionRootRequest:
    location: DvcRepositoryLocation
    experiment_oid: str
    branch_name: str
    protected_artifacts: tuple[ArtifactRef, ...]
    selection: DvcRetentionSelection | None = None


@dataclass(frozen=True, slots=True)
class DvcRetainedObject:
    artifact: RecordRef
    revision_oid: str
    metadata_path: str
    metadata_digest: QualifiedSHA256
    stage: str | None
    identity: DvcArtifactIdentity


@dataclass(frozen=True, slots=True)
class DvcRetentionReceipt:
    """Immutable local proof, suitable for a later promotion record.

    This backend receipt is not a promotion decision or remote durability claim.
    """

    schema_version: Literal[1]
    full_ref: str
    project_uid: str
    promotion_id: str
    baseline_identity: str
    experiment_identity: str
    object_format: Literal["sha1", "sha256"]
    selection: DvcRetentionSelection
    protected_objects: tuple[DvcRetainedObject, ...]
    request_digest: QualifiedSHA256
    creation: Literal["created", "existing", "reconciled"]
    verified_at: datetime
    command_evidence: DvcOperationEvidence | None = None


@dataclass(frozen=True, slots=True)
class DvcRetentionRootResult:
    branch_name: str
    experiment_oid: str
    verified: bool
    evidence: DvcOperationEvidence | None
    receipt: DvcRetentionReceipt | None = None


class DvcPort(Protocol):
    """Typed DVC operations; implementations expose no raw CLI options."""

    def inspect_capabilities(
        self, request: DvcCapabilityInspectionRequest, *, context: OperationContext
    ) -> DvcCapabilityInspectionResult: ...

    def snapshot_repository(
        self, request: DvcRepositorySnapshotRequest, *, context: OperationContext
    ) -> DvcRepositorySnapshotResult: ...

    def resolve_stage(
        self, request: DvcStageBindingRequest, *, context: OperationContext
    ) -> DvcStageBindingResult: ...

    def materialize_input(
        self, request: DvcInputMaterializationRequest, *, context: OperationContext
    ) -> DvcInputMaterializationResult: ...

    def status(
        self, request: DvcStatusRequest, *, context: OperationContext
    ) -> DvcStatusResult: ...

    def run_experiment(
        self, request: DvcExperimentExecutionRequest, *, context: OperationContext
    ) -> DvcExperimentExecutionResult: ...

    def lookup_experiment(
        self, request: DvcExperimentLookupRequest, *, context: OperationContext
    ) -> DvcExperimentLookupResult: ...

    def retrieve_metrics(
        self, request: DvcMetricRetrievalRequest, *, context: OperationContext
    ) -> DvcMetricRetrievalResult: ...

    def compare(
        self, request: DvcComparisonRequest, *, context: OperationContext
    ) -> DvcComparisonResult: ...

    def verify_artifact(
        self, request: DvcArtifactVerificationRequest, *, context: OperationContext
    ) -> DvcArtifactVerificationResult: ...

    def create_retention_root(
        self, request: DvcRetentionRootRequest, *, context: OperationContext
    ) -> DvcRetentionRootResult: ...

    def verify_retention_root(
        self, request: DvcRetentionRootRequest, *, context: OperationContext
    ) -> DvcRetentionRootResult: ...


__all__ = [
    "DvcArtifactIdentity",
    "DvcArtifactLocator",
    "DvcArtifactVerificationRequest",
    "DvcArtifactVerificationResult",
    "DvcCapabilityInspectionRequest",
    "DvcCapabilityInspectionResult",
    "DvcComparisonRequest",
    "DvcComparisonResult",
    "DvcComparisonValue",
    "DvcEffect",
    "DvcExperimentExecutionRequest",
    "DvcExperimentExecutionResult",
    "DvcExperimentLookupRequest",
    "DvcExperimentLookupResult",
    "DvcInputMaterializationRequest",
    "DvcInputMaterializationResult",
    "DvcLogStreamsPort",
    "DvcMetricRetrievalRequest",
    "DvcMetricRetrievalResult",
    "DvcMetricValue",
    "DvcOperationEvidence",
    "DvcParameterAssignment",
    "DvcParameterDependency",
    "DvcPort",
    "DvcRepositoryLocation",
    "DvcRepositorySnapshotRequest",
    "DvcRepositorySnapshotResult",
    "DvcRetentionRootRequest",
    "DvcRetentionRootResult",
    "DvcRetentionSelection",
    "DvcRetainedObject",
    "DvcRetentionReceipt",
    "DvcScalar",
    "DvcStageBindingRequest",
    "DvcStageBindingResult",
    "DvcStatusEntry",
    "DvcStatusRequest",
    "DvcStatusResult",
]

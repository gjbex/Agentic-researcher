"""Interfaces for persistence, artifacts, pipelines, executors, and policy."""

from agentic_researcher.ports.artifacts import (
    ArtifactCaptureRequest,
    ArtifactRegistrationPort,
    ArtifactStorePort,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.executors import ExecutorPort
from agentic_researcher.ports.paths import (
    AnchoredPath,
    EntryKind,
    FileContentIdentity,
    FilesystemIdentity,
    LogicalPathAuthorization,
    PathEntry,
    PathOperation,
    PathResolverPort,
    PinnedRoot,
    ReplacementPolicy,
    RootKind,
)
from agentic_researcher.ports.policies import PolicyAdmissionPort
from agentic_researcher.ports.repositories import (
    AttemptOrdinalRepository,
    AttemptOrdinalReservation,
    FinalizationJournal,
    IdempotencyRepository,
    IdempotencyReservation,
    ImmutableRecordRepository,
    LifecycleJournal,
    SpecificationRepository,
)

__all__ = [
    "ArtifactRegistrationPort",
    "ArtifactCaptureRequest",
    "ArtifactStorePort",
    "AnchoredPath",
    "AttemptOrdinalRepository",
    "AttemptOrdinalReservation",
    "ExecutorPort",
    "EntryKind",
    "FileContentIdentity",
    "FinalizationJournal",
    "FilesystemIdentity",
    "FrameworkFailure",
    "IdempotencyRepository",
    "IdempotencyReservation",
    "ImmutableRecordRepository",
    "LifecycleJournal",
    "LogicalPathAuthorization",
    "OperationContext",
    "PathEntry",
    "PathOperation",
    "PathResolverPort",
    "PolicyAdmissionPort",
    "PinnedRoot",
    "ReplacementPolicy",
    "RootKind",
    "SpecificationRepository",
    "framework_failure",
]

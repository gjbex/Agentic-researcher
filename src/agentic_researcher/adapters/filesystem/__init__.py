"""Filesystem configuration and persistence adapters."""

from agentic_researcher.adapters.filesystem.artifacts import LocalArtifactStore
from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.deliveries import FileDeliveryRepository
from agentic_researcher.adapters.filesystem.environment_onboarding import (
    FilesystemEnvironmentInspector,
    FilesystemEnvironmentVerifier,
    UvEnvironmentEffectExecutor,
)
from agentic_researcher.adapters.filesystem.inputs import FileInputVerifier
from agentic_researcher.adapters.filesystem.paths import AnchoredPathResolver
from agentic_researcher.adapters.filesystem.project_onboarding import (
    FileProjectManifestPublisher,
    FilesystemProjectDestinationInspector,
    FilesystemProjectDoctor,
    ProjectFilesystemEffectExecutor,
)
from agentic_researcher.adapters.filesystem.repositories import (
    FileAttemptOrdinalRepository,
    FileEvidenceQueryRepository,
    FileFinalizationJournal,
    FileIdempotencyRepository,
    FileLifecycleJournal,
    FileRecordRepository,
    FileSpecificationRepository,
)
from agentic_researcher.adapters.filesystem.site_onboarding import (
    FilesystemSiteInspector,
    FilesystemSiteVerifier,
    SiteFilesystemEffectExecutor,
)
from agentic_researcher.adapters.filesystem.specification_onboarding import (
    FilesystemSpecificationInspector,
    SpecificationFilesystemEffectExecutor,
)
from agentic_researcher.adapters.filesystem.specifications import (
    FileSpecificationSnapshotRepository,
)

__all__ = [
    "AnchoredPathResolver",
    "FileAttemptOrdinalRepository",
    "FileDeliveryRepository",
    "FileFinalizationJournal",
    "FileEvidenceQueryRepository",
    "FileIdempotencyRepository",
    "FileInputVerifier",
    "FileLifecycleJournal",
    "FileProjectManifestPublisher",
    "FileRecordRepository",
    "FileSpecificationRepository",
    "FileSpecificationSnapshotRepository",
    "FilesystemConfigurationLoader",
    "FilesystemEnvironmentInspector",
    "FilesystemEnvironmentVerifier",
    "FilesystemProjectDestinationInspector",
    "FilesystemProjectDoctor",
    "FilesystemSiteInspector",
    "FilesystemSiteVerifier",
    "FilesystemSpecificationInspector",
    "LocalArtifactStore",
    "ProjectFilesystemEffectExecutor",
    "SiteFilesystemEffectExecutor",
    "SpecificationFilesystemEffectExecutor",
    "UvEnvironmentEffectExecutor",
]

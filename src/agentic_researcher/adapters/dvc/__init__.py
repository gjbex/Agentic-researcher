"""DVC experiment, artifact, metric, and pipeline adapter."""

from agentic_researcher.adapters.dvc.admission import (
    DVC_ADAPTER_VERSION,
    DVC_REFERENCE_VERSION,
    REQUIRED_DVC_CAPABILITIES,
    DvcAdmissionReport,
    DvcCapabilityReport,
    DvcExecutableIdentity,
    DvcVersion,
    DvcVersionAssessment,
    assess_dvc_version,
    inspect_dvc_executable,
    require_dvc_mutation,
)
from agentic_researcher.adapters.dvc.artifacts import (
    DvcArtifactStore,
    DvcAttemptArtifactStore,
)
from agentic_researcher.adapters.dvc.commands import (
    DVC_CAPABILITY_SPECS,
    DvcCapabilitySpec,
    DvcCommand,
    DvcCommandFactory,
    DvcCommandOperation,
    DvcOutputContract,
    DvcParameterOverride,
)
from agentic_researcher.adapters.dvc.comparison import DvcEvidenceQueries
from agentic_researcher.adapters.dvc.executor import DvcProcessExecutor
from agentic_researcher.adapters.dvc.inputs import DvcInputVerifier
from agentic_researcher.adapters.dvc.materialization import DvcInputMaterializer
from agentic_researcher.adapters.dvc.output import (
    DvcJsonArray,
    DvcJsonObject,
    DvcJsonScalar,
    DvcJsonValue,
    DvcOutputError,
    decode_bounded_text,
    decode_json_array,
    decode_json_object,
    decode_version_line,
)
from agentic_researcher.adapters.dvc.planning import (
    DvcPlanningIdentityResolver,
    DvcPlanningInput,
    bind_parameter_overrides,
)
from agentic_researcher.adapters.dvc.repository import DvcRepositoryInspector
from agentic_researcher.adapters.dvc.retention import (
    DvcRetentionRoots,
    retention_request_digest,
)
from agentic_researcher.adapters.dvc.runner import (
    DvcBoundaryErrorCode,
    DvcCommandResult,
    DvcCommandRunner,
    DvcCommandState,
    DvcExecutable,
    DvcMachineOutput,
    DvcProcessHandle,
    DvcProcessLauncher,
    SubprocessDvcLauncher,
)
from agentic_researcher.adapters.dvc.workspaces import (
    DvcWorkspaceAllocator,
    GitWorkspaceRunner,
    IsolatedDvcExecutor,
)

__all__ = [
    "DVC_ADAPTER_VERSION",
    "DVC_CAPABILITY_SPECS",
    "DVC_REFERENCE_VERSION",
    "DvcAdmissionReport",
    "DvcArtifactStore",
    "DvcAttemptArtifactStore",
    "DvcProcessExecutor",
    "DvcEvidenceQueries",
    "DvcRetentionRoots",
    "retention_request_digest",
    "DvcInputMaterializer",
    "DvcInputVerifier",
    "DvcCapabilitySpec",
    "DvcCapabilityReport",
    "DvcBoundaryErrorCode",
    "DvcCommand",
    "DvcCommandFactory",
    "DvcCommandOperation",
    "DvcCommandResult",
    "DvcCommandRunner",
    "DvcCommandState",
    "DvcExecutable",
    "DvcExecutableIdentity",
    "DvcJsonArray",
    "DvcJsonObject",
    "DvcJsonScalar",
    "DvcJsonValue",
    "DvcMachineOutput",
    "DvcOutputContract",
    "DvcOutputError",
    "DvcParameterOverride",
    "DvcPlanningIdentityResolver",
    "DvcPlanningInput",
    "DvcRepositoryInspector",
    "DvcProcessHandle",
    "DvcProcessLauncher",
    "DvcVersion",
    "DvcVersionAssessment",
    "DvcWorkspaceAllocator",
    "GitWorkspaceRunner",
    "IsolatedDvcExecutor",
    "REQUIRED_DVC_CAPABILITIES",
    "SubprocessDvcLauncher",
    "assess_dvc_version",
    "bind_parameter_overrides",
    "decode_bounded_text",
    "decode_json_array",
    "decode_json_object",
    "decode_version_line",
    "inspect_dvc_executable",
    "require_dvc_mutation",
]

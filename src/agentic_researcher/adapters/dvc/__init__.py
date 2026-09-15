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

__all__ = [
    "DVC_ADAPTER_VERSION",
    "DVC_REFERENCE_VERSION",
    "DvcAdmissionReport",
    "DvcCapabilityReport",
    "DvcExecutableIdentity",
    "DvcVersion",
    "DvcVersionAssessment",
    "REQUIRED_DVC_CAPABILITIES",
    "assess_dvc_version",
    "inspect_dvc_executable",
    "require_dvc_mutation",
]

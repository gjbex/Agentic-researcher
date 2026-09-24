"""Complete registry of implemented public JSON Schema roots."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter
from pydantic.json_schema import JsonSchemaValue

from agentic_researcher.application.contracts import PUBLIC_BOUNDARY_MODELS
from agentic_researcher.application.onboarding import PUBLIC_ONBOARDING_MODELS
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    ExperimentSpec,
    FrameworkError,
    Observation,
    PolicyDecision,
    ProjectSpec,
    Promotion,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunPlan,
    RunRequest,
    SiteProfile,
    SpecificationMemberRef,
    SpecificationRef,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    ValidationResult,
)
from agentic_researcher.domain.input_bindings import (
    InputContentContract,
    PortableInputBinding,
)
from agentic_researcher.domain.selections import EvidenceSelection
from agentic_researcher.domain.specification_snapshots import SpecificationSnapshot
from agentic_researcher.domain.versions import (
    ExperimentSpecV2,
    RunPlanV2,
    RunV2,
    StudySpecV2,
)


@dataclass(frozen=True, slots=True)
class PublicSchema:
    """One stable schema filename and its canonical public root type."""

    filename: str
    root_type: Any

    def json_schema(self) -> JsonSchemaValue:
        """Build the current Pydantic JSON Schema for this public root."""
        return TypeAdapter(self.root_type).json_schema()

    def rendered(self) -> str:
        """Render the deterministic, reviewable committed representation."""
        return json.dumps(self.json_schema(), indent=2, sort_keys=True) + "\n"


PUBLIC_M2_SCHEMAS: tuple[PublicSchema, ...] = (
    PublicSchema("artifact-ref-v1.schema.json", ArtifactRef),
    PublicSchema("comparison-v1.schema.json", Comparison),
    PublicSchema("execution-attempt-v1.schema.json", ExecutionAttempt),
    PublicSchema("experiment-spec-v1.schema.json", ExperimentSpec),
    PublicSchema("framework-error-v1.schema.json", FrameworkError),
    PublicSchema("observation-v1.schema.json", Observation),
    PublicSchema("policy-decision-v1.schema.json", PolicyDecision),
    PublicSchema("project-spec-v1.schema.json", ProjectSpec),
    PublicSchema("record-ref-v1.schema.json", RecordRef),
    PublicSchema("run-evidence-manifest-v1.schema.json", RunEvidenceManifest),
    PublicSchema("run-lifecycle-event-v1.schema.json", RunLifecycleEvent),
    PublicSchema("run-plan-v1.schema.json", RunPlan),
    PublicSchema("run-request-v1.schema.json", RunRequest),
    PublicSchema("run-v1.schema.json", Run),
    PublicSchema("site-profile-v1.schema.json", SiteProfile),
    PublicSchema("specification-member-ref-v1.schema.json", SpecificationMemberRef),
    PublicSchema("specification-ref-v1.schema.json", SpecificationRef),
    PublicSchema("study-lifecycle-event-v1.schema.json", StudyLifecycleEvent),
    PublicSchema("study-spec-v1.schema.json", StudySpec),
    PublicSchema("study-synthesis-v1.schema.json", StudySynthesis),
    PublicSchema("validation-result-v1.schema.json", ValidationResult),
)

PUBLIC_M3_SCHEMAS = (
    PublicSchema("evidence-selection-v1.schema.json", EvidenceSelection),
    PublicSchema("input-content-contract-v1.schema.json", InputContentContract),
    PublicSchema("portable-input-binding-v1.schema.json", PortableInputBinding),
    PublicSchema("promotion-v1.schema.json", Promotion),
    PublicSchema("specification-snapshot-v1.schema.json", SpecificationSnapshot),
    PublicSchema("experiment-spec-v2.schema.json", ExperimentSpecV2),
    PublicSchema("study-spec-v2.schema.json", StudySpecV2),
    PublicSchema("run-plan-v2.schema.json", RunPlanV2),
    PublicSchema("run-v2.schema.json", RunV2),
) + tuple(
    PublicSchema(
        re.sub(r"(?<!^)(?=[A-Z])", "-", model.__name__).lower() + "-v1.schema.json",
        model,
    )
    for model in PUBLIC_BOUNDARY_MODELS
)

PUBLIC_M4_SCHEMAS = tuple(
    PublicSchema(
        re.sub(r"(?<!^)(?=[A-Z])", "-", model.__name__).lower() + "-v1.schema.json",
        model,
    )
    for model in PUBLIC_ONBOARDING_MODELS
)

PUBLIC_SCHEMAS = tuple(
    sorted(
        PUBLIC_M2_SCHEMAS + PUBLIC_M3_SCHEMAS + PUBLIC_M4_SCHEMAS,
        key=lambda item: item.filename,
    )
)


# Compatibility view for callers of the completed 18-root Milestone 1 registry.
_M2_SCHEMA_FILENAMES = frozenset(
    {
        "framework-error-v1.schema.json",
        "run-request-v1.schema.json",
        "site-profile-v1.schema.json",
    }
)
PUBLIC_M1_SCHEMAS = tuple(
    registration
    for registration in PUBLIC_M2_SCHEMAS
    if registration.filename not in _M2_SCHEMA_FILENAMES
)

__all__ = [
    "PUBLIC_M1_SCHEMAS",
    "PUBLIC_M2_SCHEMAS",
    "PUBLIC_M3_SCHEMAS",
    "PUBLIC_M4_SCHEMAS",
    "PUBLIC_SCHEMAS",
    "PublicSchema",
]

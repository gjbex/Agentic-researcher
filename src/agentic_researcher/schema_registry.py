"""Complete registry of public Milestone 1 JSON Schema roots."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter
from pydantic.json_schema import JsonSchemaValue

from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    ExperimentSpec,
    Observation,
    PolicyDecision,
    ProjectSpec,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunPlan,
    SpecificationMemberRef,
    SpecificationRef,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    ValidationResult,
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


PUBLIC_M1_SCHEMAS: tuple[PublicSchema, ...] = (
    PublicSchema("artifact-ref-v1.schema.json", ArtifactRef),
    PublicSchema("comparison-v1.schema.json", Comparison),
    PublicSchema("execution-attempt-v1.schema.json", ExecutionAttempt),
    PublicSchema("experiment-spec-v1.schema.json", ExperimentSpec),
    PublicSchema("observation-v1.schema.json", Observation),
    PublicSchema("policy-decision-v1.schema.json", PolicyDecision),
    PublicSchema("project-spec-v1.schema.json", ProjectSpec),
    PublicSchema("record-ref-v1.schema.json", RecordRef),
    PublicSchema("run-evidence-manifest-v1.schema.json", RunEvidenceManifest),
    PublicSchema("run-lifecycle-event-v1.schema.json", RunLifecycleEvent),
    PublicSchema("run-plan-v1.schema.json", RunPlan),
    PublicSchema("run-v1.schema.json", Run),
    PublicSchema("specification-member-ref-v1.schema.json", SpecificationMemberRef),
    PublicSchema("specification-ref-v1.schema.json", SpecificationRef),
    PublicSchema("study-lifecycle-event-v1.schema.json", StudyLifecycleEvent),
    PublicSchema("study-spec-v1.schema.json", StudySpec),
    PublicSchema("study-synthesis-v1.schema.json", StudySynthesis),
    PublicSchema("validation-result-v1.schema.json", ValidationResult),
)


__all__ = ["PUBLIC_M1_SCHEMAS", "PublicSchema"]

"""Generate reviewable JSON Schemas from the canonical domain models."""

from __future__ import annotations

import json
from pathlib import Path

from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    ExperimentSpec,
    Observation,
    PolicyDecision,
    ProjectSpec,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunPlan,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    ValidationResult,
)


def main() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    schemas = {
        "artifact-ref-v1.schema.json": ArtifactRef,
        "comparison-v1.schema.json": Comparison,
        "execution-attempt-v1.schema.json": ExecutionAttempt,
        "experiment-spec-v1.schema.json": ExperimentSpec,
        "observation-v1.schema.json": Observation,
        "policy-decision-v1.schema.json": PolicyDecision,
        "project-spec-v1.schema.json": ProjectSpec,
        "run-plan-v1.schema.json": RunPlan,
        "run-v1.schema.json": Run,
        "run-evidence-manifest-v1.schema.json": RunEvidenceManifest,
        "run-lifecycle-event-v1.schema.json": RunLifecycleEvent,
        "study-lifecycle-event-v1.schema.json": StudyLifecycleEvent,
        "study-spec-v1.schema.json": StudySpec,
        "study-synthesis-v1.schema.json": StudySynthesis,
        "validation-result-v1.schema.json": ValidationResult,
    }
    for filename, model in schemas.items():
        schema_path = repository_root / "schemas" / filename
        schema_path.write_text(
            json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()

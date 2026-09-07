"""Generate reviewable JSON Schemas from the canonical domain models."""

from __future__ import annotations

import json
from pathlib import Path

from agentic_researcher.domain import (
    ExecutionAttempt,
    ExperimentSpec,
    ProjectSpec,
    Run,
    RunLifecycleEvent,
    RunPlan,
    StudyLifecycleEvent,
    StudySpec,
)


def main() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    schemas = {
        "execution-attempt-v1.schema.json": ExecutionAttempt,
        "experiment-spec-v1.schema.json": ExperimentSpec,
        "project-spec-v1.schema.json": ProjectSpec,
        "run-plan-v1.schema.json": RunPlan,
        "run-v1.schema.json": Run,
        "run-lifecycle-event-v1.schema.json": RunLifecycleEvent,
        "study-lifecycle-event-v1.schema.json": StudyLifecycleEvent,
        "study-spec-v1.schema.json": StudySpec,
    }
    for filename, model in schemas.items():
        schema_path = repository_root / "schemas" / filename
        schema_path.write_text(
            json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()

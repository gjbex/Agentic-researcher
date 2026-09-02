"""Generate reviewable JSON Schemas from the canonical domain models."""

from __future__ import annotations

import json
from pathlib import Path

from agentic_researcher.domain import StudySpec


def main() -> None:
    repository_root = Path(__file__).resolve().parents[1]
    schema_path = repository_root / "schemas" / "study-spec-v1.schema.json"
    schema = StudySpec.model_json_schema()
    schema_path.write_text(
        json.dumps(schema, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

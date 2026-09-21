"""Portable exact evidence selections, separate from resolved evidence graphs."""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from agentic_researcher.domain.identifiers import SchemaVersion1
from agentic_researcher.domain.references import RecordRef


class EvidenceSelection(BaseModel):
    """Three exact references; their membership must also be verified on read."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: SchemaVersion1
    run: RecordRef
    manifest: RecordRef
    attempt: RecordRef

    @model_validator(mode="after")
    def require_reference_kinds(self) -> Self:
        for name, kind in (
            ("run", "run"),
            ("manifest", "run-evidence-manifest"),
            ("attempt", "execution-attempt"),
        ):
            if getattr(self, name).kind != kind:
                raise ValueError(f"{name} must reference {kind}")
        return self

"""Verified immutable semantic replicas of Git-owned editable specifications."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from agentic_researcher.domain.identifiers import QualifiedSHA256, SchemaVersion1
from agentic_researcher.domain.input_bindings import PortableFilePath
from agentic_researcher.domain.models import ProjectSpec
from agentic_researcher.domain.references import SpecificationRef, specification_ref
from agentic_researcher.domain.versions import (
    ExperimentSpecification,
    StudySpecification,
)


class SpecificationSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    logical_path: PortableFilePath
    source_digest: QualifiedSHA256
    git_revision: (
        Annotated[
            str,
            StringConstraints(strict=True, pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"),
        ]
        | None
    ) = None


class SpecificationSnapshot(BaseModel):
    """Not a new configuration owner or an independently citable domain record."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: SchemaVersion1
    reference: SpecificationRef
    value: ProjectSpec | StudySpecification | ExperimentSpecification
    source: SpecificationSource

    @model_validator(mode="after")
    def require_exact_content(self) -> Self:
        actual = specification_ref(self.value, project_uid=self.reference.project_uid)
        if actual != self.reference:
            raise ValueError("snapshot content does not match its exact Spec reference")
        return self

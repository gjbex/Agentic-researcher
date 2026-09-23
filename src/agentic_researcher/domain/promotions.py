"""Immutable, policy-authorized selections of complete Run evidence."""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.identifiers import (
    QualifiedSHA256,
    SchemaVersion1,
    UUIDv4String,
)
from agentic_researcher.domain.lifecycles import RunLifecycleEvent, project_run_state
from agentic_researcher.domain.models import NamedIdentity, NonEmptyString
from agentic_researcher.domain.references import (
    ProjectSpecificationRef,
    RecordRef,
    SpecificationRef,
    record_ref,
)
from agentic_researcher.domain.selections import EvidenceSelection


class _PromotionModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PromotionValidationSummary(_PromotionModel):
    """Lossless index of the detailed validation results selected for promotion."""

    results: tuple[RecordRef, ...] = Field(min_length=1)
    passed: int = Field(strict=True, ge=0)
    failed: int = Field(strict=True, ge=0)
    unavailable: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def require_exact_result_inventory(self) -> Self:
        if any(item.kind != "validation-result" for item in self.results):
            raise ValueError("promotion validation summary requires validation results")
        if len(set(self.results)) != len(self.results):
            raise ValueError("promotion validation results must be unique")
        if self.passed + self.failed + self.unavailable < len(self.results):
            raise ValueError("promotion validation counts omit a recorded result")
        return self


class PromotionClosure(_PromotionModel):
    """The authoritative framework closure rooted by one promotion."""

    specifications: tuple[SpecificationRef, ...] = Field(min_length=3)
    records: tuple[RecordRef, ...] = Field(min_length=3)
    artifacts: tuple[RecordRef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_closed_exact_sets(self) -> Self:
        if any(item.kind != "artifact-ref" for item in self.artifacts):
            raise ValueError("promotion artifacts must reference ArtifactRef records")
        for name in ("specifications", "records", "artifacts"):
            values = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError(f"promotion {name} must be unique")
        kinds = {item.kind for item in self.records}
        required = {"run", "run-evidence-manifest", "execution-attempt"}
        if not required.issubset(kinds):
            raise ValueError("promotion closure omits its selected evidence records")
        return self


class Promotion(_PromotionModel):
    """One deliberate, approved local retention decision."""

    record_kind: ClassVar[Literal["promotion"]] = "promotion"

    schema_version: SchemaVersion1
    id: UUIDv4String
    selection: EvidenceSelection
    actor: NonEmptyString
    promoted_at: AwareDatetime
    rationale: NonEmptyString
    intended_use: NonEmptyString
    validation: PromotionValidationSummary
    run_lifecycle: tuple[RunLifecycleEvent, ...] = Field(min_length=1)
    closure: PromotionClosure
    project: ProjectSpecificationRef
    policy_decision: RecordRef
    approved_plan: QualifiedSHA256
    backend_references: tuple[NamedIdentity, ...]
    related: tuple[SpecificationRef | RecordRef, ...] = ()

    @field_validator("promoted_at")
    @classmethod
    def require_utc_promoted_at(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("promoted_at must use UTC")
        return value

    @model_validator(mode="after")
    def require_exact_authorized_selection(self) -> Self:
        if self.policy_decision.kind != "policy-decision":
            raise ValueError("promotion requires an exact PolicyDecision")
        records = set(self.closure.records)
        if not {
            self.selection.run,
            self.selection.manifest,
            self.selection.attempt,
            self.policy_decision,
            *self.validation.results,
        }.issubset(records):
            raise ValueError("promotion closure omits selected or authorizing records")
        if not set(self.closure.artifacts).issubset(records):
            raise ValueError("promotion artifact records must be in the record closure")
        if self.project not in self.closure.specifications:
            raise ValueError("promotion closure omits its governing ProjectSpec")
        if project_run_state(self.run_lifecycle) != "verified" or any(
            item.run != self.selection.run for item in self.run_lifecycle
        ):
            raise ValueError("promotion must snapshot the exact VERIFIED Run history")
        ids = tuple(item.id for item in self.backend_references)
        if len(ids) != len(set(ids)):
            raise ValueError(
                "promotion backend references must have unique identifiers"
            )
        if len(set(self.related)) != len(self.related):
            raise ValueError("promotion related references must be unique")
        return self

    def exact_ref(self) -> RecordRef:
        return record_ref(self)


__all__ = [
    "Promotion",
    "PromotionClosure",
    "PromotionValidationSummary",
]

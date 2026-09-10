"""Transport-neutral framework error contracts from ADR 0007."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self, TypeAlias

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

from agentic_researcher.domain.identifiers import (
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.references import (
    ExperimentSpecificationRef,
    ProjectSpecificationRef,
    RecordRef,
    StudySpecificationRef,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
OperationName = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9-]*)+$", strict=True),
]
DetailName = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9]*(?:[_-][a-z0-9]+)*$", strict=True),
]
FiniteFloat = Annotated[StrictFloat, Field(allow_inf_nan=False)]
ErrorDetailValue: TypeAlias = StrictBool | StrictInt | FiniteFloat | StrictStr
ErrorCategory: TypeAlias = Literal[
    "input",
    "reference",
    "conflict",
    "state",
    "policy",
    "capability",
    "integrity",
    "storage",
    "execution",
    "internal",
]
ErrorCode: TypeAlias = Literal[
    "input.invalid",
    "input.unknown-field",
    "input.path-invalid",
    "reference.not-found",
    "reference.ambiguous",
    "reference.stale",
    "conflict.already-exists",
    "conflict.idempotency",
    "conflict.revision",
    "conflict.concurrent-change",
    "state.precondition-failed",
    "state.invalid-transition",
    "state.not-ready",
    "state.dirty-repository",
    "state.path-changed",
    "policy.denied",
    "policy.approval-required",
    "policy.limit-exceeded",
    "policy.path-denied",
    "capability.unavailable",
    "capability.incompatible",
    "capability.unsupported",
    "integrity.digest-mismatch",
    "integrity.corrupt-record",
    "integrity.ambiguous-owner",
    "integrity.incomplete-inventory",
    "storage.unavailable",
    "storage.materialization-failed",
    "storage.write-failed",
    "storage.finalization-failed",
    "storage.quota-exceeded",
    "execution.submit-failed",
    "execution.failed",
    "execution.timeout",
    "execution.cancelled",
    "execution.lost",
    "internal.unexpected",
]
RetryAdvice: TypeAlias = Literal["safe", "after-change", "never", "unknown"]
EffectState: TypeAlias = Literal["none", "partial", "complete", "unknown"]


class _ErrorModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FrameworkErrorRelated(_ErrorModel):
    """Exact references and generated identifiers relevant to one error."""

    project_spec: ProjectSpecificationRef | None = None
    study_spec: StudySpecificationRef | None = None
    experiment_spec: ExperimentSpecificationRef | None = None
    run: RecordRef | None = None
    attempt: RecordRef | None = None
    artifact: RecordRef | None = None
    plan_id: UUIDv4String | None = None
    job_id: UUIDv4String | None = None

    @model_validator(mode="after")
    def require_typed_record_references(self) -> Self:
        for name, reference, kind in (
            ("run", self.run, "run"),
            ("attempt", self.attempt, "execution-attempt"),
            ("artifact", self.artifact, "artifact-ref"),
        ):
            if reference is not None and reference.kind != kind:
                raise ValueError(f"FrameworkError related {name} must reference {kind}")
        return self


class FrameworkErrorBody(_ErrorModel):
    """Stable semantic failure independent of CLI, MCP, or Python transport."""

    schema_version: SupportedSchemaVersion
    code: ErrorCode
    category: ErrorCategory
    message: NonEmptyString
    operation: OperationName
    retry: RetryAdvice
    effect: EffectState
    correlation_id: UUIDv4String
    related: FrameworkErrorRelated = FrameworkErrorRelated()
    details: dict[DetailName, ErrorDetailValue] = Field(
        default_factory=dict, max_length=16
    )

    @model_validator(mode="after")
    def require_consistent_semantics(self) -> Self:
        expected_category = self.code.partition(".")[0]
        if self.category != expected_category:
            raise ValueError("framework error code and category do not agree")
        if self.effect in {"partial", "unknown"}:
            required = {"idempotency_key", "reconciliation_operation"}
            missing = required - self.details.keys()
            if missing:
                raise ValueError(
                    "partial or unknown effects require details: "
                    + ", ".join(sorted(missing))
                )
        return self


class FrameworkError(_ErrorModel):
    """Versioned transport-neutral error envelope."""

    schema_kind: ClassVar[Literal["framework-error"]] = "framework-error"

    kind: Literal["error"] = "error"
    error: FrameworkErrorBody


__all__ = [
    "EffectState",
    "ErrorCategory",
    "ErrorCode",
    "ErrorDetailValue",
    "FrameworkError",
    "FrameworkErrorBody",
    "FrameworkErrorRelated",
    "RetryAdvice",
]

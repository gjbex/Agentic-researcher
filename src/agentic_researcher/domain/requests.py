"""Typed application requests consumed when a Run is planned and frozen."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.identifiers import (
    HumanSlug,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.models import (
    NonEmptyString,
    NonNegativeInt,
    ParameterValue,
    PositiveInt,
)
from agentic_researcher.domain.references import ExperimentSpecificationRef

IdempotencyKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=128, strict=True),
]


class _RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RunParameterSelection(_RequestModel):
    """One explicit value selected for a declared Experiment parameter."""

    id: HumanSlug
    value: ParameterValue


class RunSeedSelection(_RequestModel):
    """One explicit seed selected for a declared Experiment seed."""

    id: HumanSlug
    value: NonNegativeInt


class RunResourceOverride(_RequestModel):
    """Typed resource requests that remain subject to Project and site ceilings."""

    cpu_cores: PositiveInt | None = None
    gpu_count: NonNegativeInt | None = None
    memory_mb: PositiveInt | None = None
    wall_time_seconds: PositiveInt | None = None
    scientifically_relevant: tuple[NonEmptyString, ...] | None = None

    @model_validator(mode="after")
    def require_at_least_one_value(self) -> Self:
        values = (
            self.cpu_cores,
            self.gpu_count,
            self.memory_mb,
            self.wall_time_seconds,
            self.scientifically_relevant,
        )
        if all(value is None for value in values):
            raise ValueError("a resource override requires at least one value")
        if self.scientifically_relevant is not None and len(
            self.scientifically_relevant
        ) != len(set(self.scientifically_relevant)):
            raise ValueError("duplicate scientifically relevant resource names")
        return self


class RunRequest(_RequestModel):
    """One immutable, idempotently identifiable request to create a Run."""

    schema_kind: ClassVar[Literal["run-request"]] = "run-request"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    experiment_spec: ExperimentSpecificationRef
    idempotency_key: IdempotencyKey
    actor: NonEmptyString
    parameters: tuple[RunParameterSelection, ...]
    seeds: tuple[RunSeedSelection, ...]
    resources: RunResourceOverride | None = None
    created_at: AwareDatetime

    @field_validator("created_at")
    @classmethod
    def require_utc_created_at(cls, value: datetime) -> datetime:
        if value.utcoffset() != timedelta(0):
            raise ValueError("created_at must use UTC")
        return value

    @model_validator(mode="after")
    def require_unique_member_selections(self) -> Self:
        for label, identifiers in (
            ("parameter", tuple(item.id for item in self.parameters)),
            ("seed", tuple(item.id for item in self.seeds)),
        ):
            if len(identifiers) != len(set(identifiers)):
                raise ValueError(f"duplicate RunRequest {label} identifiers")
        return self


__all__ = [
    "IdempotencyKey",
    "RunParameterSelection",
    "RunRequest",
    "RunResourceOverride",
    "RunSeedSelection",
]

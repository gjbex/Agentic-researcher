"""Explicit v2 opt-in; v1 models and their canonical content remain unchanged."""

from __future__ import annotations

from typing import Annotated, Self, TypeAlias

from pydantic import BaseModel, Field, model_validator

from agentic_researcher.domain.identifiers import SchemaVersion2
from agentic_researcher.domain.input_bindings import (
    InputContentContract,
    PortableInputBinding,
)
from agentic_researcher.domain.models import (
    DatasetSpec,
    ExperimentSpec,
    FrozenRunInput,
    InputSpec,
    Run,
    RunInput,
    RunPlan,
    StudySpec,
)
from agentic_researcher.domain.references import (
    ExperimentSpecificationRef,
    StudySpecificationRef,
)
from agentic_researcher.domain.selections import EvidenceSelection


class DatasetSpecV2(DatasetSpec):
    binding: InputContentContract | None = None


class InputSpecV2(InputSpec):
    binding: InputContentContract | None = None

    @model_validator(mode="after")
    def require_supported_bound_kind(self) -> Self:
        if self.binding is not None:
            if self.kind != "path":
                raise ValueError("only path inputs may declare a direct file binding")
            if self.reference != self.binding.logical_path:
                raise ValueError("input reference must match its bound logical file")
        return self


class _VersionTwo(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def require_integer_version(cls, value: object) -> object:
        if isinstance(value, dict) and type(value.get("schema_version")) is not int:
            raise ValueError("schema_version must be an integer")
        return value


class StudySpecV2(StudySpec, _VersionTwo):
    schema_version: SchemaVersion2
    datasets: tuple[DatasetSpecV2, ...]


class ExperimentSpecV2(ExperimentSpec, _VersionTwo):
    schema_version: SchemaVersion2
    inputs: tuple[InputSpecV2, ...]


class RunInputV2(RunInput):
    binding: PortableInputBinding | None = None


class FrozenRunInputV2(FrozenRunInput):
    binding: PortableInputBinding

    @model_validator(mode="after")
    def require_verified_content_identity(self) -> Self:
        if (
            self.resolved_identity.kind != "sha256"
            or self.resolved_identity.value != self.binding.content.sha256
        ):
            raise ValueError("frozen input must carry its bound raw-octet SHA-256")
        return self


class RunV2(Run, _VersionTwo):
    schema_version: SchemaVersion2
    inputs: tuple[FrozenRunInputV2, ...]
    reproduction_source: EvidenceSelection | None = None

    @model_validator(mode="after")
    def require_distinct_reproduction(self) -> Self:
        if self.reproduction_source is not None and (
            self.reproduction_source.run.id == self.id
        ):
            raise ValueError("reproduction must create a distinct Run")
        _validate_binding_owners(self)
        return self


class RunPlanV2(RunPlan, _VersionTwo):
    schema_version: SchemaVersion2
    inputs: tuple[RunInputV2, ...]
    reproduction_source: EvidenceSelection | None = None

    @model_validator(mode="after")
    def require_exact_binding_owners(self) -> Self:
        _validate_binding_owners(self)
        return self

    def validate_for(self, study: StudySpec, experiment: ExperimentSpec) -> Self:
        # Check bindings before closing draft mutation, including dataset reuse.
        for item in self.inputs:
            expected = resolved_input_binding(
                item.id, study, experiment, self.study_spec, self.experiment_spec
            )
            if item.binding != expected:
                raise ValueError("Run input binding does not match selected Specs")
        return super().validate_for(study, experiment)

    def _freeze_input(self, input_value: RunInputV2) -> FrozenRunInputV2:
        if input_value.binding is None:
            raise ValueError("freezing requires an executable input binding")
        return FrozenRunInputV2.model_validate(input_value.model_dump(mode="python"))

    def _freeze_contract(self, **fields: object) -> RunV2:
        return RunV2(
            schema_version=2, reproduction_source=self.reproduction_source, **fields
        )

    def resolve_identities(self, **updates: object) -> Self:
        inputs = updates.get("inputs")
        if inputs is not None and tuple(item.binding for item in inputs) != tuple(
            item.binding for item in self.inputs
        ):
            raise ValueError("identity resolution cannot change input bindings")
        return super().resolve_identities(**updates)


def _validate_binding_owners(run: Run | RunPlan) -> None:
    for item in run.inputs:
        binding = item.binding
        if binding is None:
            continue
        member = binding.member
        if member.kind == "input":
            if member.owner != run.experiment_spec or member.member_id != item.id:
                raise ValueError("input binding must name its exact Experiment input")
        elif member.owner != run.study_spec:
            raise ValueError("dataset binding must name the exact selected Study")


def resolved_input_binding(
    input_id: str,
    study: StudySpec,
    experiment: ExperimentSpec,
    study_ref: StudySpecificationRef,
    experiment_ref: ExperimentSpecificationRef,
) -> PortableInputBinding | None:
    """Resolve explicit declarations; descriptive identities never become hashes."""
    item = next(item for item in experiment.inputs if item.id == input_id)
    if item.kind == "study-dataset":
        dataset = next(
            dataset for dataset in study.datasets if dataset.id == item.reference
        )
        content = getattr(dataset, "binding", None)
        owner, kind, member_id = study_ref, "dataset", dataset.id
    else:
        content = getattr(item, "binding", None)
        owner, kind, member_id = experiment_ref, "input", item.id
    if content is None:
        return None
    return PortableInputBinding(
        schema_version=1,
        member={"owner": owner, "kind": kind, "member_id": member_id},
        content=content,
    )


StudySpecification: TypeAlias = Annotated[
    StudySpec | StudySpecV2, Field(discriminator="schema_version")
]
ExperimentSpecification: TypeAlias = Annotated[
    ExperimentSpec | ExperimentSpecV2, Field(discriminator="schema_version")
]
RunContract: TypeAlias = Annotated[Run | RunV2, Field(discriminator="schema_version")]
RunPreparation: TypeAlias = Annotated[
    RunPlan | RunPlanV2, Field(discriminator="schema_version")
]

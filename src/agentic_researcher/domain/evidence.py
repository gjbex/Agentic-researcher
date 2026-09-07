"""Immutable atomic evidence records and pure cross-record validators."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Annotated, ClassVar, Literal, Self, TypeAlias

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.identifiers import (
    HumanSlug,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.models import ArtifactRef, ExecutionAttempt, Run
from agentic_researcher.domain.references import (
    RecordRef,
    SpecificationMemberRef,
    record_ref,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
SafeInt = Annotated[
    StrictInt,
    Field(ge=-9_007_199_254_740_991, le=9_007_199_254_740_991),
]
FiniteFloat = Annotated[StrictFloat, Field(allow_inf_nan=False)]
NonNegativeFloat = Annotated[StrictFloat, Field(ge=0.0, allow_inf_nan=False)]
Probability = Annotated[StrictFloat, Field(gt=0.0, le=1.0, allow_inf_nan=False)]
EvidenceValue: TypeAlias = StrictBool | SafeInt | FiniteFloat | StrictStr
FindingStatus: TypeAlias = Literal["passed", "failed", "unavailable"]
FindingSeverity: TypeAlias = Literal["info", "warning", "error"]
_FINDING_EVIDENCE_KINDS = frozenset(
    {
        "run",
        "execution-attempt",
        "artifact-ref",
        "observation",
        "validation-result",
        "comparison",
        "run-evidence-manifest",
    }
)


class _EvidenceModel(BaseModel):
    """Common closed and immutable behavior for durable evidence values."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ObservationUncertainty(_EvidenceModel):
    """A typed uncertainty attached to one observed value."""

    kind: Literal[
        "absolute",
        "relative",
        "standard-deviation",
        "standard-error",
        "confidence-interval",
    ]
    value: NonNegativeFloat
    unit: NonEmptyString | None = None
    confidence_level: Probability | None = None

    @model_validator(mode="after")
    def require_confidence_level_only_for_interval(self) -> Self:
        if self.kind == "confidence-interval" and self.confidence_level is None:
            raise ValueError("a confidence interval requires a confidence level")
        if self.kind != "confidence-interval" and self.confidence_level is not None:
            raise ValueError(
                "only a confidence interval may declare a confidence level"
            )
        return self


class ObservationContext(_EvidenceModel):
    """Optional coordinates that identify where or how a value was observed."""

    step: SafeInt | None = None
    aggregation: NonEmptyString | None = None
    dataset: NonEmptyString | None = None
    case: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_context_value(self) -> Self:
        if all(
            value is None
            for value in (self.step, self.aggregation, self.dataset, self.case)
        ):
            raise ValueError("observation context must contain at least one value")
        return self


class Observation(_EvidenceModel):
    """One measured or calculated quantity with exact Run provenance."""

    record_kind: ClassVar[Literal["observation"]] = "observation"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    run: RecordRef
    output: SpecificationMemberRef
    quantity: NonEmptyString
    value: EvidenceValue
    unit: NonEmptyString | None = None
    uncertainty: ObservationUncertainty | None = None
    context: ObservationContext | None = None
    method: NonEmptyString
    source_attempt: RecordRef
    source_artifact: RecordRef
    derived_from: tuple[RecordRef, ...] = ()
    limitations: tuple[NonEmptyString, ...]
    recorded_at: AwareDatetime
    supersedes: RecordRef | None = None

    @field_validator("recorded_at")
    @classmethod
    def require_utc_recorded_at(cls, value: datetime) -> datetime:
        return _require_utc("recorded_at", value)

    @model_validator(mode="after")
    def require_exact_provenance(self) -> Self:
        _require_kind("Observation.run", self.run, "run")
        _require_member("Observation.output", self.output, self.run, "output")
        _require_kind(
            "Observation.source_attempt", self.source_attempt, "execution-attempt"
        )
        _require_kind(
            "Observation.source_artifact", self.source_artifact, "artifact-ref"
        )
        _require_ref_kinds("Observation.derived_from", self.derived_from, "observation")
        _require_unique_refs("Observation.derived_from", self.derived_from)
        _require_supersedes(self.id, self.supersedes, "observation")
        return self

    def exact_ref(self) -> RecordRef:
        """Return this immutable Observation's exact content reference."""
        return record_ref(self)


class ValidationTolerance(_EvidenceModel):
    """Absolute and/or relative tolerance used by a validation method."""

    absolute: NonNegativeFloat | None = None
    relative: NonNegativeFloat | None = None
    unit: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_tolerance_value(self) -> Self:
        if self.absolute is None and self.relative is None:
            raise ValueError("a validation tolerance requires a value")
        return self


class ScientificFinding(_EvidenceModel):
    """One stable scientific or verification finding."""

    id: HumanSlug
    severity: FindingSeverity
    status: FindingStatus
    observed_value: EvidenceValue | None = None
    expected_condition: NonEmptyString
    evidence: tuple[RecordRef, ...]
    method: NonEmptyString
    tolerance: ValidationTolerance | None = None
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def require_status_evidence(self) -> Self:
        _require_unique_refs(f"finding {self.id!r} evidence", self.evidence)
        if any(ref.kind not in _FINDING_EVIDENCE_KINDS for ref in self.evidence):
            raise ValueError(
                f"finding {self.id!r} contains a non-evidence record reference"
            )
        if self.status in {"passed", "failed"}:
            if self.observed_value is None:
                raise ValueError(f"a {self.status} finding requires an observed value")
            if not self.evidence:
                raise ValueError(f"a {self.status} finding requires exact evidence")
        elif self.status == "unavailable":
            if self.observed_value is not None:
                raise ValueError(
                    "an unavailable finding cannot claim an observed value"
                )
            if not self.limitations:
                raise ValueError(
                    "an unavailable finding requires an explicit limitation"
                )
        return self


class ValidationResult(_EvidenceModel):
    """Immutable findings produced by evaluating one exact frozen Run check."""

    record_kind: ClassVar[Literal["validation-result"]] = "validation-result"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    run: RecordRef
    check: SpecificationMemberRef
    condition: NonEmptyString
    findings: tuple[ScientificFinding, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]
    evaluated_at: AwareDatetime
    supersedes: RecordRef | None = None

    @field_validator("evaluated_at")
    @classmethod
    def require_utc_evaluated_at(cls, value: datetime) -> datetime:
        return _require_utc("evaluated_at", value)

    @model_validator(mode="after")
    def require_exact_check(self) -> Self:
        _require_kind("ValidationResult.run", self.run, "run")
        _require_member(
            "ValidationResult.check", self.check, self.run, "validation-check"
        )
        _require_unique_ids("ValidationResult findings", self.findings)
        _require_supersedes(self.id, self.supersedes, "validation-result")
        return self

    def exact_ref(self) -> RecordRef:
        """Return this immutable ValidationResult's exact content reference."""
        return record_ref(self)


class ComparisonInput(_EvidenceModel):
    """One exact Run and evidence snapshot participating in a comparison."""

    id: HumanSlug
    run: RecordRef
    evidence_manifest: RecordRef

    @model_validator(mode="after")
    def require_input_kinds(self) -> Self:
        _require_kind("ComparisonInput.run", self.run, "run")
        _require_kind(
            "ComparisonInput.evidence_manifest",
            self.evidence_manifest,
            "run-evidence-manifest",
        )
        return self


class CompatibilityFinding(ScientificFinding):
    """A typed finding about one compatibility dimension."""

    dimension: HumanSlug


class ComparedValue(_EvidenceModel):
    """One frozen member value associated with a comparison input."""

    input_id: HumanSlug
    member: SpecificationMemberRef
    value: EvidenceValue

    @model_validator(mode="after")
    def require_frozen_run_member(self) -> Self:
        if self.member.owner.kind != "run" or self.member.kind not in {
            "input",
            "parameter",
            "seed",
        }:
            raise ValueError(
                "a compared value must reference an input, parameter, or seed "
                "of an exact Run"
            )
        return self


class ChangedVariable(_EvidenceModel):
    """One intentionally changed frozen value across comparison inputs."""

    id: HumanSlug
    description: NonEmptyString
    values: tuple[ComparedValue, ...] = Field(min_length=2)

    @model_validator(mode="after")
    def require_distinct_values(self) -> Self:
        input_ids = tuple(item.input_id for item in self.values)
        if len(input_ids) != len(set(input_ids)):
            raise ValueError(
                f"duplicate changed variable {self.id!r} input identifiers "
                "are not allowed"
            )
        values = {(type(item.value), item.value) for item in self.values}
        if len(values) < 2:
            raise ValueError("a changed variable must contain distinct values")
        return self


class ObservedDifference(_EvidenceModel):
    """A described difference derived from exact Observation records."""

    id: HumanSlug
    quantity: NonEmptyString
    observations: tuple[RecordRef, ...] = Field(min_length=2)
    description: NonEmptyString
    magnitude: EvidenceValue | None = None
    unit: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_observation_refs(self) -> Self:
        _require_ref_kinds(
            f"observed difference {self.id!r}", self.observations, "observation"
        )
        _require_unique_refs(f"observed difference {self.id!r}", self.observations)
        return self


class Comparison(_EvidenceModel):
    """A reproducible interpretation of differences between exact Run evidence."""

    record_kind: ClassVar[Literal["comparison"]] = "comparison"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    inputs: tuple[ComparisonInput, ...] = Field(min_length=2)
    compatibility_findings: tuple[CompatibilityFinding, ...] = Field(min_length=1)
    changed_variables: tuple[ChangedVariable, ...]
    observed_differences: tuple[ObservedDifference, ...] = Field(min_length=1)
    interpretation_criteria: tuple[NonEmptyString, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]
    compared_at: AwareDatetime
    supersedes: RecordRef | None = None

    @field_validator("compared_at")
    @classmethod
    def require_utc_compared_at(cls, value: datetime) -> datetime:
        return _require_utc("compared_at", value)

    @model_validator(mode="after")
    def require_distinct_inputs(self) -> Self:
        _require_unique_ids("Comparison inputs", self.inputs)
        _require_unique_refs(
            "Comparison Run inputs", tuple(item.run for item in self.inputs)
        )
        _require_unique_refs(
            "Comparison manifest inputs",
            tuple(item.evidence_manifest for item in self.inputs),
        )
        _require_unique_ids(
            "Comparison compatibility findings", self.compatibility_findings
        )
        _require_unique_ids("Comparison changed variables", self.changed_variables)
        _require_unique_ids(
            "Comparison observed differences", self.observed_differences
        )
        _require_supersedes(self.id, self.supersedes, "comparison")
        return self

    def exact_ref(self) -> RecordRef:
        """Return this immutable Comparison's exact content reference."""
        return record_ref(self)


def validate_observation_provenance(
    run: Run,
    observation: Observation,
    *,
    attempts: Sequence[ExecutionAttempt],
    artifacts: Sequence[ArtifactRef],
    related_observations: Sequence[Observation] = (),
) -> None:
    """Resolve and validate one Observation's exact Run and source provenance."""
    expected_run = record_ref(run)
    if observation.run != expected_run:
        raise ValueError("Observation is attributed to the wrong Run")
    if observation.output.owner != expected_run:
        raise ValueError("Observation output belongs to the wrong Run")

    outputs = {output.id: output for output in run.expected_outputs}
    if observation.output.member_id not in outputs:
        raise ValueError("Observation cites an output outside the frozen Run")

    attempt = _resolve_exact(
        observation.source_attempt,
        attempts,
        label="Observation source attempt",
    )
    if not isinstance(attempt, ExecutionAttempt):
        raise ValueError("Observation source attempt resolved to the wrong record type")
    if attempt.run != expected_run:
        raise ValueError("Observation source attempt belongs to the wrong Run")
    if attempt.state != "succeeded":
        raise ValueError("Observation source attempt must have succeeded")

    artifact = _resolve_exact(
        observation.source_artifact,
        artifacts,
        label="Observation source artifact",
    )
    if not isinstance(artifact, ArtifactRef):
        raise ValueError(
            "Observation source artifact resolved to the wrong record type"
        )
    attempt_artifacts = {record_ref(item) for item in attempt.artifacts}
    if observation.source_artifact not in attempt_artifacts:
        raise ValueError("Observation source artifact is absent from its attempt")
    if artifact.role != "output":
        raise ValueError("Observation source artifact must have the output role")
    expected_output = outputs[observation.output.member_id]
    if artifact.owning_backend != expected_output.owning_backend:
        raise ValueError("Observation source artifact has an incompatible owner")

    _validate_related_observations(observation, related_observations)


def validate_artifact_supersession(current: ArtifactRef, previous: ArtifactRef) -> None:
    """Resolve the exact predecessor of a transferred or corrected artifact ref."""
    if current.supersedes is None:
        raise ValueError("ArtifactRef does not declare a superseded record")
    if current.supersedes != record_ref(previous):
        raise ValueError("ArtifactRef supersedes does not match the supplied record")


def validate_validation_result(
    run: Run,
    result: ValidationResult,
    *,
    evidence_records: Sequence[BaseModel],
    prior_results: Sequence[ValidationResult] = (),
) -> None:
    """Resolve a result's check, evidence, and optional correction chain."""
    expected_run = record_ref(run)
    if result.run != expected_run or result.check.owner != expected_run:
        raise ValueError("ValidationResult is attributed to the wrong Run")
    if result.check.member_id not in {check.id for check in run.validation_checks}:
        raise ValueError("ValidationResult cites a check outside the frozen Run")

    evidence_refs = tuple(
        reference for finding in result.findings for reference in finding.evidence
    )
    resolved = _exact_record_map((*evidence_records, *prior_results))
    for reference in evidence_refs:
        record = _require_resolved(reference, resolved, "ValidationResult evidence")
        attributed_run = getattr(record, "run", None)
        if attributed_run is not None and attributed_run != expected_run:
            raise ValueError("ValidationResult evidence belongs to the wrong Run")

    if result.supersedes is not None:
        prior = _require_resolved(
            result.supersedes,
            resolved,
            "ValidationResult supersedes",
        )
        if not isinstance(prior, ValidationResult):
            raise ValueError(
                "ValidationResult supersedes resolved to the wrong record type"
            )
        if prior.run != result.run or prior.check != result.check:
            raise ValueError(
                "ValidationResult cannot supersede a different Run or check"
            )


def validate_comparison(
    comparison: Comparison,
    *,
    runs: Sequence[Run],
    observations: Sequence[Observation],
    evidence_records: Sequence[BaseModel] = (),
    prior_comparisons: Sequence[Comparison] = (),
) -> None:
    """Resolve the available atomic graph supporting one Comparison record."""
    resolved_runs = _exact_record_map(runs)
    inputs = {item.id: item for item in comparison.inputs}
    for item in comparison.inputs:
        _require_resolved(item.run, resolved_runs, "Comparison Run input")

    for variable in comparison.changed_variables:
        value_inputs = {value.input_id for value in variable.values}
        if value_inputs != inputs.keys():
            raise ValueError(
                f"changed variable {variable.id!r} must cover every Comparison input"
            )
        for value in variable.values:
            comparison_input = inputs[value.input_id]
            if value.member.owner != comparison_input.run:
                raise ValueError(
                    f"changed variable {variable.id!r} belongs to the wrong Run"
                )
            run = _require_resolved(
                comparison_input.run,
                resolved_runs,
                "changed-variable Run",
            )
            if not isinstance(run, Run):
                raise ValueError(
                    "changed-variable Run resolved to the wrong record type"
                )
            actual_value = _run_member_value(run, value.member)
            if (type(value.value), value.value) != (
                type(actual_value),
                actual_value,
            ):
                raise ValueError(
                    f"changed variable {variable.id!r} does not match its frozen Run"
                )

    resolved_observations = _exact_record_map(observations)
    compared_runs = {item.run for item in comparison.inputs}
    for difference in comparison.observed_differences:
        difference_runs: set[RecordRef] = set()
        for reference in difference.observations:
            observation = _require_resolved(
                reference,
                resolved_observations,
                "Comparison observation",
            )
            if not isinstance(observation, Observation):
                raise ValueError(
                    "Comparison observation resolved to the wrong record type"
                )
            difference_runs.add(observation.run)
        if difference_runs != compared_runs:
            raise ValueError(
                f"observed difference {difference.id!r} must cover every compared Run"
            )

    all_resolved = _exact_record_map(
        (*runs, *observations, *evidence_records, *prior_comparisons)
    )
    for finding in comparison.compatibility_findings:
        for reference in finding.evidence:
            _require_resolved(reference, all_resolved, "Comparison finding evidence")

    if comparison.supersedes is not None:
        prior = _require_resolved(
            comparison.supersedes,
            all_resolved,
            "Comparison supersedes",
        )
        if not isinstance(prior, Comparison):
            raise ValueError("Comparison supersedes resolved to the wrong record type")
        if {item.run for item in prior.inputs} != compared_runs:
            raise ValueError("Comparison cannot supersede a different Run set")


def _validate_related_observations(
    observation: Observation, related: Sequence[Observation]
) -> None:
    resolved = _exact_record_map(related)
    for reference in observation.derived_from:
        prior = _require_resolved(reference, resolved, "Observation derived_from")
        if not isinstance(prior, Observation):
            raise ValueError(
                "Observation derived_from resolved to the wrong record type"
            )
        if prior.run != observation.run:
            raise ValueError("Observation cannot derive from a different Run")
    if observation.supersedes is not None:
        prior = _require_resolved(
            observation.supersedes,
            resolved,
            "Observation supersedes",
        )
        if not isinstance(prior, Observation):
            raise ValueError("Observation supersedes resolved to the wrong record type")
        if prior.run != observation.run or prior.output != observation.output:
            raise ValueError("Observation cannot supersede a different Run or output")


def _run_member_value(run: Run, member: SpecificationMemberRef) -> EvidenceValue:
    values: dict[str, EvidenceValue]
    if member.kind == "input":
        values = {item.id: item.resolved_identity.value for item in run.inputs}
    elif member.kind == "parameter":
        values = {item.id: item.value for item in run.parameters}
    elif member.kind == "seed":
        values = {item.id: item.value for item in run.determinism.seeds}
    else:
        raise ValueError("Comparison changed variable has an incompatible member kind")
    if member.member_id not in values:
        raise ValueError("Comparison changed variable is outside the frozen Run")
    return values[member.member_id]


def _exact_record_map(records: Iterable[BaseModel]) -> dict[tuple[str, str], BaseModel]:
    resolved: dict[tuple[str, str], BaseModel] = {}
    references: dict[tuple[str, str], RecordRef] = {}
    for record in records:
        reference = record_ref(record)
        key = (reference.kind, reference.id)
        if key in references and references[key] != reference:
            raise ValueError("resolved records contain conflicting exact identities")
        references[key] = reference
        resolved[key] = record
    return resolved


def _resolve_exact(
    reference: RecordRef, records: Iterable[BaseModel], *, label: str
) -> BaseModel:
    return _require_resolved(reference, _exact_record_map(records), label)


def _require_resolved(
    reference: RecordRef,
    resolved: dict[tuple[str, str], BaseModel],
    label: str,
) -> BaseModel:
    record = resolved.get((reference.kind, reference.id))
    if record is None:
        raise ValueError(f"{label} is absent from the supplied records")
    if record_ref(record) != reference:
        raise ValueError(f"{label} does not match its exact reference")
    return record


def _require_utc(name: str, value: datetime) -> datetime:
    if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
        raise ValueError(f"{name} must use UTC")
    return value


def _require_kind(label: str, reference: RecordRef, kind: str) -> None:
    if reference.kind != kind:
        raise ValueError(f"{label} must reference a {kind} record")


def _require_ref_kinds(label: str, references: Sequence[RecordRef], kind: str) -> None:
    if any(reference.kind != kind for reference in references):
        raise ValueError(f"{label} must contain only {kind} references")


def _require_member(
    label: str,
    member: SpecificationMemberRef,
    owner: RecordRef,
    kind: str,
) -> None:
    if member.owner != owner or member.kind != kind:
        raise ValueError(f"{label} must reference an exact {kind} member of its Run")


def _require_unique_ids(label: str, values: Sequence[object]) -> None:
    identifiers = tuple(getattr(value, "id") for value in values)
    if len(identifiers) != len(set(identifiers)):
        raise ValueError(f"duplicate {label} identifiers are not allowed")


def _require_unique_refs(label: str, references: Sequence[RecordRef]) -> None:
    identities = tuple((reference.kind, reference.id) for reference in references)
    if len(identities) != len(set(identities)):
        raise ValueError(f"duplicate {label} references are not allowed")


def _require_supersedes(
    record_id: str, supersedes: RecordRef | None, expected_kind: str
) -> None:
    if supersedes is None:
        return
    _require_kind("supersedes", supersedes, expected_kind)
    if supersedes.id == record_id:
        raise ValueError("a record cannot supersede itself")


__all__ = [
    "ChangedVariable",
    "ComparedValue",
    "Comparison",
    "ComparisonInput",
    "CompatibilityFinding",
    "EvidenceValue",
    "FindingSeverity",
    "FindingStatus",
    "Observation",
    "ObservationContext",
    "ObservationUncertainty",
    "ObservedDifference",
    "ScientificFinding",
    "ValidationResult",
    "ValidationTolerance",
    "validate_artifact_supersession",
    "validate_comparison",
    "validate_observation_provenance",
    "validate_validation_result",
]

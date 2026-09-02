"""Typed, backend-independent domain specifications."""

from __future__ import annotations

from typing import Annotated, Literal, Self, TypeAlias

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
PositiveRevision = Annotated[int, Field(strict=True, ge=1)]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
FiniteFloat = Annotated[float, Field(strict=True, allow_inf_nan=False)]
NonNegativeFloat = Annotated[
    float,
    Field(strict=True, ge=0.0, allow_inf_nan=False),
]
DigestString = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9a-f]{64}$", strict=True),
]
EnvironmentName = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", strict=True),
]
NumericValue: TypeAlias = StrictInt | FiniteFloat
ParameterValue: TypeAlias = StrictBool | StrictInt | FiniteFloat | StrictStr


class _SpecModel(BaseModel):
    """Common behavior for immutable, human-authored specification values."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ClaimSpec(_SpecModel):
    """A claim whose disposition will be assessed during study synthesis."""

    id: NonEmptyString
    statement: NonEmptyString
    role: Literal["primary", "secondary", "exploratory"]


class DatasetSpec(_SpecModel):
    """A shared dataset named by the study design."""

    id: NonEmptyString
    description: NonEmptyString
    identity: NonEmptyString


class TermDefinition(_SpecModel):
    """A study-specific term and its agreed meaning."""

    term: NonEmptyString
    definition: NonEmptyString


class PlannedExperiment(_SpecModel):
    """An experiment identity and its relationship to other planned work."""

    id: NonEmptyString
    revision: PositiveRevision
    description: NonEmptyString
    depends_on: tuple[NonEmptyString, ...]


class StudyLink(_SpecModel):
    """A stable link to context outside this StudySpec revision."""

    id: NonEmptyString
    relationship: Literal[
        "prior-study", "protocol", "registration", "publication", "other"
    ]
    target: NonEmptyString
    citation: NonEmptyString | None = None


class EvidenceRequirement(_SpecModel):
    """Evidence and decision rules required to assess one claim."""

    id: NonEmptyString
    claim_id: NonEmptyString
    description: NonEmptyString
    experiment_ids: tuple[NonEmptyString, ...]
    reference_ids: tuple[NonEmptyString, ...]
    supports_when: tuple[NonEmptyString, ...] = Field(min_length=1)
    rejects_when: tuple[NonEmptyString, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def require_evidence_source(self) -> Self:
        """Require evidence to come from an experiment or external reference."""
        if not self.experiment_ids and not self.reference_ids:
            raise ValueError(
                "an evidence requirement must name an experiment or reference"
            )
        return self


class SynthesisPlan(_SpecModel):
    """The comparison and synthesis methods chosen before results are known."""

    experiment_ids: tuple[NonEmptyString, ...] = Field(min_length=1)
    comparison_methods: tuple[NonEmptyString, ...] = Field(min_length=1)
    synthesis_method: NonEmptyString
    conflict_handling: NonEmptyString
    limitations: tuple[NonEmptyString, ...]


class StoppingCriteria(_SpecModel):
    """Conditions under which further planned evidence collection may stop."""

    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class CompletionCriteria(_SpecModel):
    """Conditions required before a synthesis may complete the study."""

    required_claim_ids: tuple[NonEmptyString, ...] = Field(min_length=1)
    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class StudySpec(_SpecModel):
    """An immutable revision of a coherent scientific study design.

    Lifecycle status deliberately does not belong here. Study state is projected
    from lifecycle events, while completed evidence keeps referencing this exact
    specification revision.
    """

    schema_version: Literal[1]
    id: NonEmptyString
    revision: PositiveRevision
    project_id: NonEmptyString
    title: NonEmptyString
    owners: tuple[NonEmptyString, ...] = Field(min_length=1)
    research_questions: tuple[NonEmptyString, ...] = Field(min_length=1)
    claims: tuple[ClaimSpec, ...] = Field(min_length=1)
    scope: tuple[NonEmptyString, ...] = Field(min_length=1)
    out_of_scope: tuple[NonEmptyString, ...]
    datasets: tuple[DatasetSpec, ...]
    terminology: tuple[TermDefinition, ...]
    assumptions: tuple[NonEmptyString, ...]
    constraints: tuple[NonEmptyString, ...]
    planned_experiments: tuple[PlannedExperiment, ...] = Field(min_length=1)
    evidence_requirements: tuple[EvidenceRequirement, ...] = Field(min_length=1)
    synthesis: SynthesisPlan
    stopping: StoppingCriteria
    completion: CompletionCriteria
    publication_criteria: tuple[NonEmptyString, ...]
    links: tuple[StudyLink, ...]

    @model_validator(mode="after")
    def validate_relationships(self) -> Self:
        """Reject ambiguous identities and dangling or cyclic relationships."""
        claim_ids = _unique_ids("claim", self.claims)
        _unique_ids("dataset", self.datasets)
        _unique_terms(self.terminology)
        experiment_ids = _unique_ids("planned experiment", self.planned_experiments)
        _unique_ids("evidence requirement", self.evidence_requirements)
        link_ids = _unique_ids("link", self.links)

        for experiment in self.planned_experiments:
            _reject_duplicates(
                f"dependencies for experiment {experiment.id!r}",
                experiment.depends_on,
            )
            _require_known(
                f"dependencies for experiment {experiment.id!r}",
                experiment.depends_on,
                experiment_ids,
            )
            if experiment.id in experiment.depends_on:
                raise ValueError(
                    f"experiment {experiment.id!r} cannot depend on itself"
                )
        _require_acyclic_experiments(self.planned_experiments)

        covered_claims: set[str] = set()
        for requirement in self.evidence_requirements:
            _require_known("evidence claim", (requirement.claim_id,), claim_ids)
            covered_claims.add(requirement.claim_id)
            _reject_duplicates(
                f"experiments for evidence requirement {requirement.id!r}",
                requirement.experiment_ids,
            )
            _require_known(
                f"experiments for evidence requirement {requirement.id!r}",
                requirement.experiment_ids,
                experiment_ids,
            )
            _reject_duplicates(
                f"references for evidence requirement {requirement.id!r}",
                requirement.reference_ids,
            )
            _require_known(
                f"references for evidence requirement {requirement.id!r}",
                requirement.reference_ids,
                link_ids,
            )

        missing_evidence = claim_ids - covered_claims
        if missing_evidence:
            missing = ", ".join(sorted(missing_evidence))
            raise ValueError(f"claims without evidence requirements: {missing}")

        _reject_duplicates("synthesis experiments", self.synthesis.experiment_ids)
        _require_known(
            "synthesis experiments", self.synthesis.experiment_ids, experiment_ids
        )
        _reject_duplicates("completion claims", self.completion.required_claim_ids)
        _require_known(
            "completion claims", self.completion.required_claim_ids, claim_ids
        )
        return self


class InputSpec(_SpecModel):
    """An input and the identity expected when a run is frozen."""

    id: NonEmptyString
    description: NonEmptyString
    kind: Literal["study-dataset", "path", "uri", "generated"]
    reference: NonEmptyString
    expected_identity: NonEmptyString


class VariableSpec(_SpecModel):
    """A scientific variable and its role in the experiment design."""

    id: NonEmptyString
    description: NonEmptyString
    role: Literal["controlled", "independent", "observed"]
    unit: NonEmptyString | None = None


class NumericRange(_SpecModel):
    """An inclusive or exclusive numeric parameter range."""

    kind: Literal["range"]
    minimum: NumericValue
    maximum: NumericValue
    inclusive_minimum: StrictBool
    inclusive_maximum: StrictBool

    @model_validator(mode="after")
    def require_ordered_bounds(self) -> Self:
        if self.minimum >= self.maximum:
            raise ValueError("numeric range minimum must be less than maximum")
        return self

    def allows(self, value: ParameterValue) -> bool:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        minimum_ok = (
            value >= self.minimum if self.inclusive_minimum else value > self.minimum
        )
        maximum_ok = (
            value <= self.maximum if self.inclusive_maximum else value < self.maximum
        )
        return minimum_ok and maximum_ok


class ChoiceSet(_SpecModel):
    """A finite set of allowed parameter values."""

    kind: Literal["choices"]
    values: tuple[ParameterValue, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_consistent_unique_values(self) -> Self:
        categories = {_parameter_category(value) for value in self.values}
        if len(categories) != 1:
            raise ValueError("parameter choices must all have the same value type")
        typed_values = tuple(
            (_parameter_category(value), value) for value in self.values
        )
        _reject_duplicates("parameter choices", typed_values)
        return self

    def allows(self, value: ParameterValue) -> bool:
        category = _parameter_category(value)
        return any(
            category == _parameter_category(candidate) and value == candidate
            for candidate in self.values
        )


ParameterDomain: TypeAlias = Annotated[
    NumericRange | ChoiceSet,
    Field(discriminator="kind"),
]


class ParameterSpec(_SpecModel):
    """A run parameter, its default value, and its allowed domain."""

    id: NonEmptyString
    description: NonEmptyString
    variable_id: NonEmptyString
    default: ParameterValue
    domain: ParameterDomain
    unit: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_allowed_default(self) -> Self:
        if not self.domain.allows(self.default):
            raise ValueError(f"default value for parameter {self.id!r} is not allowed")
        return self


class SeedSpec(_SpecModel):
    """A named random stream seed."""

    id: NonEmptyString
    value: NonNegativeInt


class DeterminismSpec(_SpecModel):
    """The intended reproducibility level and all known randomness controls."""

    mode: Literal["deterministic", "seeded", "bounded-variability", "nondeterministic"]
    seeds: tuple[SeedSpec, ...]
    expectation: NonEmptyString
    variability_sources: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        _unique_ids("seed", self.seeds)
        if self.mode == "deterministic" and self.seeds:
            raise ValueError("deterministic mode cannot declare random seeds")
        if self.mode == "seeded" and not self.seeds:
            raise ValueError("seeded mode requires at least one random seed")
        if self.mode in {"bounded-variability", "nondeterministic"} and not (
            self.variability_sources
        ):
            raise ValueError(f"{self.mode} mode requires a variability source")
        return self


class RuntimeEnvironmentSetting(_SpecModel):
    """An explicitly declared environment setting used during execution."""

    name: EnvironmentName
    value: StrictStr
    impact: Literal["correctness", "performance", "operations"]


class ParameterOverride(_SpecModel):
    """Values supplied to a parameterized DVC-stage execution."""

    parameter_id: NonEmptyString
    values: tuple[ParameterValue, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_values(self) -> Self:
        typed_values = tuple(
            (_parameter_category(value), value) for value in self.values
        )
        _reject_duplicates(
            f"override values for parameter {self.parameter_id!r}", typed_values
        )
        return self


class DvcStageExecution(_SpecModel):
    """Execution through a named DVC stage without duplicating its command."""

    kind: Literal["dvc-stage"]
    target: NonEmptyString
    working_directory: NonEmptyString
    parameter_overrides: tuple[ParameterOverride, ...]
    environment: tuple[RuntimeEnvironmentSetting, ...]


class ArgvExecution(_SpecModel):
    """Direct execution as an argument vector, never as a shell command."""

    kind: Literal["argv"]
    argv: tuple[NonEmptyString, ...] = Field(min_length=1)
    working_directory: NonEmptyString
    environment: tuple[RuntimeEnvironmentSetting, ...]


ExecutionSpec: TypeAlias = Annotated[
    DvcStageExecution | ArgvExecution,
    Field(discriminator="kind"),
]


class ResourceRequest(_SpecModel):
    """Bounded resources requested for each execution attempt."""

    cpu_cores: PositiveInt
    gpu_count: NonNegativeInt
    memory_mb: PositiveInt
    wall_time_seconds: PositiveInt
    scientifically_relevant: tuple[NonEmptyString, ...]


class OutputSpec(_SpecModel):
    """An expected output and the single backend that will own it."""

    id: NonEmptyString
    description: NonEmptyString
    kind: Literal["artifact", "metric", "plot"]
    path: NonEmptyString
    owning_backend: NonEmptyString
    observed_variable_ids: tuple[NonEmptyString, ...]


class _ValidationCheck(_SpecModel):
    """Fields shared by all structured validation checks."""

    id: NonEmptyString
    description: NonEmptyString
    required_for_acceptance: StrictBool


class ArtifactExistsCheck(_ValidationCheck):
    kind: Literal["artifact-exists"]
    output_id: NonEmptyString


class ChecksumMatchesCheck(_ValidationCheck):
    kind: Literal["checksum-matches"]
    output_id: NonEmptyString
    algorithm: Literal["sha256"]
    expected_digest: DigestString


class ScalarRangeCheck(_ValidationCheck):
    kind: Literal["scalar-range"]
    output_id: NonEmptyString
    selector: NonEmptyString
    minimum: NumericValue | None = None
    maximum: NumericValue | None = None

    @model_validator(mode="after")
    def require_valid_bound(self) -> Self:
        if self.minimum is None and self.maximum is None:
            raise ValueError("scalar range requires a minimum or maximum")
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ValueError("scalar range minimum cannot exceed maximum")
        return self


class NumericalComparisonCheck(_ValidationCheck):
    kind: Literal["numerical-comparison"]
    output_id: NonEmptyString
    selector: NonEmptyString
    reference_value: NumericValue
    absolute_tolerance: NonNegativeFloat
    relative_tolerance: NonNegativeFloat

    @model_validator(mode="after")
    def require_nonzero_tolerance(self) -> Self:
        if self.absolute_tolerance == 0.0 and self.relative_tolerance == 0.0:
            raise ValueError("numerical comparison requires a nonzero tolerance")
        return self


class FiniteValuesCheck(_ValidationCheck):
    kind: Literal["finite-values"]
    output_id: NonEmptyString
    selector: NonEmptyString


class ExpectedExitStatusCheck(_ValidationCheck):
    kind: Literal["expected-exit-status"]
    expected_status: NonNegativeInt


class MonotonicSequenceCheck(_ValidationCheck):
    kind: Literal["monotonic-sequence"]
    output_id: NonEmptyString
    selector: NonEmptyString
    direction: Literal["increasing", "decreasing", "nondecreasing", "nonincreasing"]


class ConvergenceOrderRangeCheck(_ValidationCheck):
    kind: Literal["convergence-order-range"]
    output_id: NonEmptyString
    selector: NonEmptyString
    minimum: NumericValue
    maximum: NumericValue

    @model_validator(mode="after")
    def require_ordered_bounds(self) -> Self:
        if self.minimum > self.maximum:
            raise ValueError("convergence-order minimum cannot exceed maximum")
        return self


ValidationCheck: TypeAlias = Annotated[
    ArtifactExistsCheck
    | ChecksumMatchesCheck
    | ScalarRangeCheck
    | NumericalComparisonCheck
    | FiniteValuesCheck
    | ExpectedExitStatusCheck
    | MonotonicSequenceCheck
    | ConvergenceOrderRangeCheck,
    Field(discriminator="kind"),
]


class ExperimentSpec(_SpecModel):
    """An immutable revision of one designed scientific experiment."""

    schema_version: Literal[1]
    id: NonEmptyString
    revision: PositiveRevision
    study_id: NonEmptyString
    description: NonEmptyString
    hypothesis: NonEmptyString
    claim_ids: tuple[NonEmptyString, ...] = Field(min_length=1)
    inputs: tuple[InputSpec, ...]
    variables: tuple[VariableSpec, ...] = Field(min_length=1)
    parameters: tuple[ParameterSpec, ...]
    determinism: DeterminismSpec
    execution: ExecutionSpec
    resources: ResourceRequest
    expected_outputs: tuple[OutputSpec, ...] = Field(min_length=1)
    validation_checks: tuple[ValidationCheck, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def validate_relationships(self) -> Self:
        _reject_duplicates("experiment claim identifiers", self.claim_ids)
        _unique_ids("input", self.inputs)
        variable_ids = _unique_ids("variable", self.variables)
        parameter_ids = _unique_ids("parameter", self.parameters)
        output_ids = _unique_ids("output", self.expected_outputs)
        _unique_ids("validation check", self.validation_checks)

        variables_by_id = {variable.id: variable for variable in self.variables}
        observed_ids = {
            variable.id for variable in self.variables if variable.role == "observed"
        }
        if not observed_ids:
            raise ValueError("an experiment requires at least one observed variable")

        for parameter in self.parameters:
            _require_known(
                f"variable for parameter {parameter.id!r}",
                (parameter.variable_id,),
                variable_ids,
            )
            if variables_by_id[parameter.variable_id].role == "observed":
                raise ValueError(
                    f"parameter {parameter.id!r} cannot set observed variable "
                    f"{parameter.variable_id!r}"
                )

        environment = self.execution.environment
        _reject_duplicates(
            "execution environment names",
            tuple(setting.name for setting in environment),
        )
        if isinstance(self.execution, DvcStageExecution):
            override_ids = tuple(
                override.parameter_id for override in self.execution.parameter_overrides
            )
            _reject_duplicates("execution parameter overrides", override_ids)
            _require_known("execution parameter overrides", override_ids, parameter_ids)
            parameters_by_id = {
                parameter.id: parameter for parameter in self.parameters
            }
            for override in self.execution.parameter_overrides:
                parameter = parameters_by_id[override.parameter_id]
                disallowed = [
                    value
                    for value in override.values
                    if not parameter.domain.allows(value)
                ]
                if disallowed:
                    raise ValueError(
                        f"execution override for parameter {override.parameter_id!r} "
                        "contains a value outside its domain"
                    )

        covered_observations: set[str] = set()
        outputs_by_id = {output.id: output for output in self.expected_outputs}
        for output in self.expected_outputs:
            _reject_duplicates(
                f"observed variables for output {output.id!r}",
                output.observed_variable_ids,
            )
            _require_known(
                f"observed variables for output {output.id!r}",
                output.observed_variable_ids,
                observed_ids,
            )
            covered_observations.update(output.observed_variable_ids)
        missing_observations = observed_ids - covered_observations
        if missing_observations:
            missing = ", ".join(sorted(missing_observations))
            raise ValueError(f"observed variables without expected outputs: {missing}")

        if not any(check.required_for_acceptance for check in self.validation_checks):
            raise ValueError("an experiment requires an acceptance validation check")
        for check in self.validation_checks:
            if isinstance(check, ExpectedExitStatusCheck):
                continue
            _require_known(
                f"output for validation check {check.id!r}",
                (check.output_id,),
                output_ids,
            )
            if (
                isinstance(
                    check,
                    (
                        ScalarRangeCheck,
                        NumericalComparisonCheck,
                        FiniteValuesCheck,
                        MonotonicSequenceCheck,
                        ConvergenceOrderRangeCheck,
                    ),
                )
                and outputs_by_id[check.output_id].kind != "metric"
            ):
                raise ValueError(
                    f"validation check {check.id!r} requires a metric output"
                )
        return self


def validate_experiment_membership(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    """Validate references that cross the StudySpec/ExperimentSpec boundary."""
    if experiment.study_id != study.id:
        raise ValueError(
            f"experiment belongs to study {experiment.study_id!r}, not {study.id!r}"
        )

    planned_revisions = {
        planned.id: planned.revision for planned in study.planned_experiments
    }
    if experiment.id not in planned_revisions:
        raise ValueError(f"experiment {experiment.id!r} is not planned by the study")
    if experiment.revision != planned_revisions[experiment.id]:
        raise ValueError(
            f"experiment {experiment.id!r} revision {experiment.revision} does not "
            f"match planned revision {planned_revisions[experiment.id]}"
        )

    _require_known(
        "experiment claim references",
        experiment.claim_ids,
        {claim.id for claim in study.claims},
    )
    study_dataset_ids = {dataset.id for dataset in study.datasets}
    dataset_references = tuple(
        input_spec.reference
        for input_spec in experiment.inputs
        if input_spec.kind == "study-dataset"
    )
    _require_known(
        "experiment study-dataset references",
        dataset_references,
        study_dataset_ids,
    )


def _unique_ids(label: str, values: tuple[object, ...]) -> set[str]:
    identifiers = tuple(getattr(value, "id") for value in values)
    _reject_duplicates(f"{label} identifiers", identifiers)
    return set(identifiers)


def _unique_terms(values: tuple[TermDefinition, ...]) -> None:
    _reject_duplicates("terminology entries", tuple(value.term for value in values))


def _reject_duplicates(label: str, values: tuple[object, ...]) -> None:
    seen: set[object] = set()
    duplicates: set[object] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    if duplicates:
        duplicate_list = ", ".join(sorted(str(value) for value in duplicates))
        raise ValueError(f"duplicate {label}: {duplicate_list}")


def _require_known(label: str, references: tuple[str, ...], known: set[str]) -> None:
    unknown = set(references) - known
    if unknown:
        unknown_list = ", ".join(sorted(unknown))
        raise ValueError(f"unknown {label}: {unknown_list}")


def _require_acyclic_experiments(experiments: tuple[PlannedExperiment, ...]) -> None:
    dependencies = {
        experiment.id: set(experiment.depends_on) for experiment in experiments
    }
    remaining = set(dependencies)
    while remaining:
        ready = {identifier for identifier in remaining if not dependencies[identifier]}
        if not ready:
            cycle = ", ".join(sorted(remaining))
            raise ValueError(f"cyclic experiment dependencies: {cycle}")
        remaining -= ready
        for identifier in remaining:
            dependencies[identifier] -= ready


def _parameter_category(value: ParameterValue) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    return "string"

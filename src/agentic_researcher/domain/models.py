"""Typed, backend-independent domain specifications."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Annotated, ClassVar, Literal, Self, TypeAlias

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.identifiers import (
    CanonicalizationProfile,
    HumanSlug,
    PositiveRevision,
    QualifiedSHA256,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.references import (
    ExperimentSpecificationRef,
    ProjectSpecificationRef,
    RecordRef,
    SpecificationRef,
    StudySpecificationRef,
    record_ref,
    specification_ref,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
MetricSelector = Annotated[
    str,
    StringConstraints(
        pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,62}$",
        strict=True,
    ),
]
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
ArtifactRole: TypeAlias = Literal["input", "output", "stdout", "stderr", "diagnostic"]
ExecutorKind: TypeAlias = Literal["local", "dvc", "scheduler", "workflow"]
ExecutorCapability: TypeAlias = Literal[
    "framework-path-confinement",
    "process-filesystem-sandbox",
    "wall-timeout",
    "cancellation",
    "cpu-limit",
    "memory-limit",
    "gpu-limit",
    "atomic-output-registration",
]
EnforcementLevel: TypeAlias = Literal["enforced", "monitored", "unavailable"]


class _SpecModel(BaseModel):
    """Common behavior for immutable, human-authored specification values."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class _PlanModel(BaseModel):
    """Common behavior for mutable plans with validated assignments."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ClaimSpec(_SpecModel):
    """A claim whose disposition will be assessed during study synthesis."""

    id: HumanSlug
    statement: NonEmptyString
    role: Literal["primary", "secondary", "exploratory"]


class DatasetSpec(_SpecModel):
    """A shared dataset named by the study design."""

    id: HumanSlug
    description: NonEmptyString
    identity: NonEmptyString


class TermDefinition(_SpecModel):
    """A study-specific term and its agreed meaning."""

    term: NonEmptyString
    definition: NonEmptyString


class PlannedExperiment(_SpecModel):
    """An experiment identity and its relationship to other planned work."""

    id: HumanSlug
    revision: PositiveRevision
    description: NonEmptyString
    depends_on: tuple[HumanSlug, ...]


class StudyLink(_SpecModel):
    """A stable link to context outside this StudySpec revision."""

    id: HumanSlug
    relationship: Literal[
        "prior-study", "protocol", "registration", "publication", "other"
    ]
    target: NonEmptyString
    citation: NonEmptyString | None = None


class EvidenceRequirement(_SpecModel):
    """Evidence and decision rules required to assess one claim."""

    id: HumanSlug
    claim_id: HumanSlug
    description: NonEmptyString
    experiment_ids: tuple[HumanSlug, ...]
    reference_ids: tuple[HumanSlug, ...]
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

    experiment_ids: tuple[HumanSlug, ...] = Field(min_length=1)
    comparison_methods: tuple[NonEmptyString, ...] = Field(min_length=1)
    synthesis_method: NonEmptyString
    conflict_handling: NonEmptyString
    limitations: tuple[NonEmptyString, ...]


class StoppingCriteria(_SpecModel):
    """Conditions under which further planned evidence collection may stop."""

    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class CompletionCriteria(_SpecModel):
    """Conditions required before a synthesis may complete the study."""

    required_claim_ids: tuple[HumanSlug, ...] = Field(min_length=1)
    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class StudySpec(_SpecModel):
    """An immutable revision of a coherent scientific study design.

    Lifecycle status deliberately does not belong here. Study state is projected
    from lifecycle events, while completed evidence keeps referencing this exact
    specification revision.
    """

    specification_kind: ClassVar[Literal["study"]] = "study"

    schema_version: SupportedSchemaVersion
    id: HumanSlug
    revision: PositiveRevision
    project_id: HumanSlug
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

    id: HumanSlug
    description: NonEmptyString
    kind: Literal["study-dataset", "path", "uri", "generated"]
    reference: NonEmptyString
    expected_identity: NonEmptyString

    @model_validator(mode="after")
    def validate_path_reference(self) -> Self:
        if self.kind == "path":
            _require_portable_project_path(self.reference)
        return self


class VariableSpec(_SpecModel):
    """A scientific variable and its role in the experiment design."""

    id: HumanSlug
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

    id: HumanSlug
    description: NonEmptyString
    variable_id: HumanSlug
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

    id: HumanSlug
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

    parameter_id: HumanSlug
    values: tuple[ParameterValue, ...] = Field(min_length=1)
    parameter_file: NonEmptyString | None = None
    key: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_unique_values(self) -> Self:
        if (self.parameter_file is None) != (self.key is None):
            raise ValueError("a DVC parameter mapping requires both file and key")
        if self.parameter_file is not None:
            _require_portable_project_path(self.parameter_file)
            if self.parameter_file == ".":
                raise ValueError("a DVC parameter file cannot be a directory")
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

    @field_validator("working_directory")
    @classmethod
    def validate_working_directory(cls, value: str) -> str:
        _require_portable_project_path(value)
        return value


class ArgvExecution(_SpecModel):
    """Direct execution as an argument vector, never as a shell command."""

    kind: Literal["argv"]
    argv: tuple[NonEmptyString, ...] = Field(min_length=1)
    working_directory: NonEmptyString
    environment: tuple[RuntimeEnvironmentSetting, ...]

    @field_validator("working_directory")
    @classmethod
    def validate_working_directory(cls, value: str) -> str:
        _require_portable_project_path(value)
        return value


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


class ProjectPaths(_SpecModel):
    """Portable, repository-relative boundaries for project file access."""

    repository_root: NonEmptyString
    readable_roots: tuple[NonEmptyString, ...] = Field(min_length=1)
    writable_roots: tuple[NonEmptyString, ...] = Field(min_length=1)
    generated_state_root: NonEmptyString
    results_root: NonEmptyString

    @model_validator(mode="after")
    def validate_boundaries(self) -> Self:
        values = (
            self.repository_root,
            *self.readable_roots,
            *self.writable_roots,
            self.generated_state_root,
            self.results_root,
        )
        for value in values:
            _require_portable_project_path(value)
        _reject_duplicates("readable project roots", self.readable_roots)
        _reject_duplicates("writable project roots", self.writable_roots)

        for writable_root in self.writable_roots:
            if not _path_is_within_any(writable_root, self.readable_roots):
                raise ValueError(
                    f"writable root {writable_root!r} is outside readable roots"
                )
        for label, path in (
            ("generated state root", self.generated_state_root),
            ("results root", self.results_root),
        ):
            if not _path_is_within_any(path, self.writable_roots):
                raise ValueError(f"{label} {path!r} is outside writable roots")
        return self


class AdapterSpec(_SpecModel):
    """A named backend adapter and the capabilities it may provide."""

    id: HumanSlug
    kind: NonEmptyString
    enabled: StrictBool
    capabilities: tuple[
        Literal[
            "version-control",
            "artifact-store",
            "execution",
            "pipeline",
            "metrics",
        ],
        ...,
    ] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_capabilities(self) -> Self:
        _reject_duplicates(f"capabilities for adapter {self.id!r}", self.capabilities)
        return self


class StorageBackendSpec(_SpecModel):
    """A named artifact location served by one configured adapter."""

    id: HumanSlug
    adapter_id: HumanSlug
    uri: NonEmptyString
    durability: Literal["transient", "durable"]


class ArtifactStorageRule(_SpecModel):
    """The single default owning backend for one artifact role."""

    role: ArtifactRole
    owning_backend: HumanSlug


class StoragePolicy(_SpecModel):
    """Configured artifact stores and unambiguous default role ownership."""

    generated_records_backend: HumanSlug
    backends: tuple[StorageBackendSpec, ...] = Field(min_length=1)
    rules: tuple[ArtifactStorageRule, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_ownership(self) -> Self:
        backend_ids = _unique_ids("storage backend", self.backends)
        roles = tuple(rule.role for rule in self.rules)
        _reject_duplicates("artifact storage roles", roles)
        required_roles = {"input", "output", "stdout", "stderr", "diagnostic"}
        missing_roles = required_roles - set(roles)
        if missing_roles:
            raise ValueError(
                "missing artifact storage roles: " + ", ".join(sorted(missing_roles))
            )
        _require_known(
            "artifact storage backends",
            tuple(rule.owning_backend for rule in self.rules),
            backend_ids,
        )
        _require_known(
            "generated record storage backend",
            (self.generated_records_backend,),
            backend_ids,
        )
        backends = {backend.id: backend for backend in self.backends}
        if backends[self.generated_records_backend].durability != "durable":
            raise ValueError("generated records require a durable storage backend")
        return self


class ExecutorPolicy(_SpecModel):
    """One executor that project policy may enable or explicitly disable."""

    id: HumanSlug
    kind: ExecutorKind
    adapter_id: HumanSlug
    enabled: StrictBool
    required_capabilities: tuple[ExecutorCapability, ...]

    @model_validator(mode="after")
    def require_unique_capabilities(self) -> Self:
        _reject_duplicates(
            f"required capabilities for executor {self.id!r}",
            self.required_capabilities,
        )
        return self


class ResourceLimits(_SpecModel):
    """Hard per-attempt and project-wide resource ceilings."""

    cpu_cores: PositiveInt
    gpu_count: NonNegativeInt
    memory_mb: PositiveInt
    wall_time_seconds: PositiveInt
    storage_mb: PositiveInt
    concurrent_attempts: PositiveInt
    automatic_retries: NonNegativeInt


class ProjectResourcePolicy(_SpecModel):
    """Inherited execution defaults bounded by hard project limits."""

    defaults: ResourceRequest
    limits: ResourceLimits

    @model_validator(mode="after")
    def require_defaults_within_limits(self) -> Self:
        for field_name in (
            "cpu_cores",
            "gpu_count",
            "memory_mb",
            "wall_time_seconds",
        ):
            default = getattr(self.defaults, field_name)
            maximum = getattr(self.limits, field_name)
            if default > maximum:
                raise ValueError(
                    f"default {field_name} cannot exceed its project limit"
                )
        return self


ApprovalAction: TypeAlias = Literal[
    "inspect",
    "plan",
    "execute",
    "network-access",
    "artifact-promotion",
    "data-replacement",
    "destructive-cleanup",
    "budget-increase",
    "study-completion",
    "publication",
]
ApprovalDecision: TypeAlias = Literal["allow", "require-approval", "deny"]


class ApprovalRule(_SpecModel):
    """A project-specific decision for one class of action."""

    action: ApprovalAction
    decision: ApprovalDecision
    reason: NonEmptyString


class ApprovalPolicy(_SpecModel):
    """A complete policy through explicit rules and a declared fallback."""

    default_decision: ApprovalDecision
    rules: tuple[ApprovalRule, ...]

    @model_validator(mode="after")
    def require_unique_actions(self) -> Self:
        _reject_duplicates(
            "approval actions", tuple(rule.action for rule in self.rules)
        )
        return self

    def decision_for(self, action: ApprovalAction) -> ApprovalDecision:
        """Return the explicit decision for an action or the declared fallback."""
        return next(
            (rule.decision for rule in self.rules if rule.action == action),
            self.default_decision,
        )


class ProjectSpec(_SpecModel):
    """An immutable revision of a project's operational boundaries and policy."""

    specification_kind: ClassVar[Literal["project"]] = "project"

    schema_version: SupportedSchemaVersion
    id: HumanSlug
    project_uid: UUIDv4String
    revision: PositiveRevision
    title: NonEmptyString
    owners: tuple[NonEmptyString, ...] = Field(min_length=1)
    paths: ProjectPaths
    adapters: tuple[AdapterSpec, ...] = Field(min_length=1)
    executors: tuple[ExecutorPolicy, ...] = Field(min_length=1)
    default_executor_id: HumanSlug
    allow_dirty_dvc_execution: StrictBool = False
    storage: StoragePolicy
    resources: ProjectResourcePolicy
    approvals: ApprovalPolicy

    @model_validator(mode="after")
    def validate_policy_references(self) -> Self:
        _reject_duplicates("project owners", self.owners)
        adapter_ids = _unique_ids("project adapter", self.adapters)
        executor_ids = _unique_ids("project executor", self.executors)
        adapters = {adapter.id: adapter for adapter in self.adapters}

        enabled_version_control = [
            adapter
            for adapter in self.adapters
            if adapter.enabled and "version-control" in adapter.capabilities
        ]
        if not enabled_version_control:
            raise ValueError("a project requires an enabled version-control adapter")

        _require_known(
            "executor adapter references",
            tuple(executor.adapter_id for executor in self.executors),
            adapter_ids,
        )
        for executor in self.executors:
            adapter = adapters[executor.adapter_id]
            if executor.enabled and not adapter.enabled:
                raise ValueError(
                    f"enabled executor {executor.id!r} uses a disabled adapter"
                )
            if "execution" not in adapter.capabilities:
                raise ValueError(
                    f"executor {executor.id!r} adapter lacks execution capability"
                )
            if executor.kind in {"dvc", "workflow"} and (
                "pipeline" not in adapter.capabilities
            ):
                raise ValueError(
                    f"executor {executor.id!r} adapter lacks pipeline capability"
                )

        _require_known(
            "default executor",
            (self.default_executor_id,),
            executor_ids,
        )
        executors = {executor.id: executor for executor in self.executors}
        if not executors[self.default_executor_id].enabled:
            raise ValueError("the default executor must be enabled")

        _require_known(
            "storage adapter references",
            tuple(backend.adapter_id for backend in self.storage.backends),
            adapter_ids,
        )
        for backend in self.storage.backends:
            adapter = adapters[backend.adapter_id]
            if not adapter.enabled:
                raise ValueError(
                    f"storage backend {backend.id!r} uses a disabled adapter"
                )
            if "artifact-store" not in adapter.capabilities:
                raise ValueError(
                    f"storage backend {backend.id!r} adapter lacks "
                    "artifact-store capability"
                )
        return self


class OutputSpec(_SpecModel):
    """An expected output and the single backend that will own it."""

    id: HumanSlug
    description: NonEmptyString
    kind: Literal["artifact", "metric", "plot"]
    path: NonEmptyString
    owning_backend: HumanSlug
    observed_variable_ids: tuple[HumanSlug, ...]

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        _require_portable_project_path(value)
        return value


class _ValidationCheck(_SpecModel):
    """Fields shared by all structured validation checks."""

    id: HumanSlug
    description: NonEmptyString
    required_for_acceptance: StrictBool


class ArtifactExistsCheck(_ValidationCheck):
    kind: Literal["artifact-exists"]
    output_id: HumanSlug


class ChecksumMatchesCheck(_ValidationCheck):
    kind: Literal["checksum-matches"]
    output_id: HumanSlug
    algorithm: Literal["sha256"]
    expected_digest: DigestString


class ScalarRangeCheck(_ValidationCheck):
    kind: Literal["scalar-range"]
    output_id: HumanSlug
    selector: MetricSelector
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
    output_id: HumanSlug
    selector: MetricSelector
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
    output_id: HumanSlug
    selector: MetricSelector


class ExpectedExitStatusCheck(_ValidationCheck):
    kind: Literal["expected-exit-status"]
    expected_status: NonNegativeInt


class MonotonicSequenceCheck(_ValidationCheck):
    kind: Literal["monotonic-sequence"]
    output_id: HumanSlug
    selector: MetricSelector
    direction: Literal["increasing", "decreasing", "nondecreasing", "nonincreasing"]


class ConvergenceOrderRangeCheck(_ValidationCheck):
    kind: Literal["convergence-order-range"]
    output_id: HumanSlug
    selector: MetricSelector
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

    specification_kind: ClassVar[Literal["experiment"]] = "experiment"

    schema_version: SupportedSchemaVersion
    id: HumanSlug
    revision: PositiveRevision
    study_id: HumanSlug
    description: NonEmptyString
    hypothesis: NonEmptyString
    claim_ids: tuple[HumanSlug, ...] = Field(min_length=1)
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
        _unique_ids("output", self.expected_outputs)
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

        _validate_checks_against_outputs(
            self.expected_outputs,
            self.validation_checks,
            acceptance_label="experiment",
        )
        return self


class IdentityValue(_SpecModel):
    """A resolved identity in the namespace declared by ``kind``."""

    kind: NonEmptyString
    value: NonEmptyString


class RunInput(_SpecModel):
    """An experiment input as prepared by a run plan."""

    id: HumanSlug
    reference: NonEmptyString
    expected_identity: NonEmptyString
    resolved_identity: IdentityValue | None = None


class FrozenRunInput(_SpecModel):
    """An input whose concrete identity is part of a frozen run contract."""

    id: HumanSlug
    reference: NonEmptyString
    expected_identity: NonEmptyString
    resolved_identity: IdentityValue


class ParameterAssignment(_SpecModel):
    """One concrete value selected for an experiment parameter."""

    id: HumanSlug
    value: ParameterValue


class SeedAssignment(_SpecModel):
    """One resolved random seed used by a run."""

    id: HumanSlug
    value: NonNegativeInt


class ValueOrigin(_SpecModel):
    """Exact provenance for one value entering a frozen Run contract."""

    category: Literal[
        "parameter", "input", "seed", "execution", "resource", "environment"
    ]
    name: NonEmptyString
    source: Literal[
        "built-in-default",
        "project-default",
        "study-default",
        "experiment",
        "run-override",
    ]
    field_path: NonEmptyString
    explicit: StrictBool
    source_reference: SpecificationRef | None = None
    request_id: UUIDv4String | None = None
    request_idempotency_key: NonEmptyString | None = None
    framework_version: NonEmptyString | None = None
    detail: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_source_specific_identity(self) -> Self:
        portable_sources = {
            "project-default": "project",
            "study-default": "study",
            "experiment": "experiment",
        }
        expected_kind = portable_sources.get(self.source)
        if expected_kind is not None:
            if self.source_reference is None:
                raise ValueError(
                    f"{self.source} value origin requires an exact source reference"
                )
            if self.source_reference.kind != expected_kind:
                raise ValueError(
                    f"{self.source} value origin requires a {expected_kind} reference"
                )
            if not self.explicit:
                raise ValueError("portable specification values are explicit")
            if any(
                value is not None
                for value in (
                    self.request_id,
                    self.request_idempotency_key,
                    self.framework_version,
                )
            ):
                raise ValueError(
                    "portable specification origins cannot carry request or "
                    "framework-default identity"
                )
            return self

        if self.source == "run-override":
            if self.request_id is None or self.request_idempotency_key is None:
                raise ValueError("run-override value origin requires request identity")
            if not self.explicit:
                raise ValueError("Run overrides are explicit")
            if self.source_reference is not None or self.framework_version is not None:
                raise ValueError(
                    "Run override origins cannot carry specification or "
                    "framework-default identity"
                )
            return self

        if self.source != "built-in-default":
            raise ValueError(f"unsupported value-origin source: {self.source!r}")
        if self.framework_version is None:
            raise ValueError(
                "built-in-default value origin requires a framework version"
            )
        if self.explicit:
            raise ValueError("built-in defaults are not explicit")
        if any(
            value is not None
            for value in (
                self.source_reference,
                self.request_id,
                self.request_idempotency_key,
            )
        ):
            raise ValueError(
                "built-in default origins cannot carry specification or request identity"
            )
        return self


class CapabilityCheck(_SpecModel):
    """A recorded availability check performed while validating a plan."""

    id: HumanSlug
    available: StrictBool
    detail: NonEmptyString


class CodeIdentity(_SpecModel):
    """The exact source revision and any recorded dirty-tree content."""

    repository: NonEmptyString
    revision: NonEmptyString
    dirty: StrictBool
    dirty_tree_digest: DigestString | None = None

    @model_validator(mode="after")
    def require_dirty_tree_identity(self) -> Self:
        if self.dirty and self.dirty_tree_digest is None:
            raise ValueError("dirty code requires a dirty-tree digest")
        if not self.dirty and self.dirty_tree_digest is not None:
            raise ValueError("clean code cannot declare a dirty-tree digest")
        return self


class NamedIdentity(_SpecModel):
    """A named dependency, toolchain, environment, or hardware identity."""

    id: HumanSlug
    identity: IdentityValue


class SiteProfileProvenance(_SpecModel):
    """Redacted identity of the selected trusted site profile."""

    profile_id: HumanSlug
    projection: Literal["site-provenance-v1"]
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


class RunPlan(_PlanModel):
    """A mutable preparation object that can be validated and frozen once."""

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    state: Literal["draft", "validated", "frozen"]
    project_spec: ProjectSpecificationRef
    study_spec: StudySpecificationRef
    experiment_spec: ExperimentSpecificationRef
    parameters: tuple[ParameterAssignment, ...]
    inputs: tuple[RunInput, ...]
    seeds: tuple[SeedAssignment, ...]
    execution: ExecutionSpec | None = None
    resources: ResourceRequest | None = None
    value_origins: tuple[ValueOrigin, ...]
    capabilities: tuple[CapabilityCheck, ...]
    code_identity: CodeIdentity | None = None
    dependency_identities: tuple[NamedIdentity, ...]
    environment_identities: tuple[NamedIdentity, ...]
    site_profile: SiteProfileProvenance | None
    created_at: AwareDatetime

    @field_validator("created_at")
    @classmethod
    def require_utc_created_at(cls, value: datetime) -> datetime:
        return _require_utc("created_at", value)

    @model_validator(mode="after")
    def validate_local_invariants(self) -> Self:
        _unique_ids("run-plan parameter", self.parameters)
        _unique_ids("run-plan input", self.inputs)
        _unique_ids("run-plan seed", self.seeds)
        _unique_ids("capability", self.capabilities)
        _unique_ids("dependency identity", self.dependency_identities)
        _unique_ids("environment identity", self.environment_identities)
        _unique_origins(self.value_origins)
        _validate_specification_ancestry(
            self.project_spec,
            self.study_spec,
            self.experiment_spec,
        )
        if self.state != "draft":
            _require_ready_plan_structure(self)
        if self.state == "frozen":
            _require_freeze_identities(self)
        return self

    def __setattr__(self, name: str, value: object) -> None:
        current_state = self.__dict__.get("state")
        model_fields = type(self).model_fields
        if current_state is not None and name == "state":
            raise ValueError("run-plan state changes require a lifecycle operation")
        if current_state == "validated" and name in model_fields:
            raise ValueError(
                "cannot change scientific values in a validated run plan; "
                "use identity resolution"
            )
        if current_state == "frozen" and name in model_fields:
            raise ValueError(f"cannot change a {current_state} run plan")
        super().__setattr__(name, value)

    def validate_for(self, study: StudySpec, experiment: ExperimentSpec) -> Self:
        """Validate the draft against its exact study and experiment revisions."""
        if self.state != "draft":
            raise ValueError(f"cannot validate run plan from state {self.state!r}")
        _validate_plan_against(self, study, experiment)
        _require_ready_plan_structure(self)
        object.__setattr__(self, "state", "validated")
        return self

    def resolve_identities(
        self,
        *,
        inputs: tuple[RunInput, ...] | None = None,
        code_identity: CodeIdentity | None = None,
        dependency_identities: tuple[NamedIdentity, ...] | None = None,
        environment_identities: tuple[NamedIdentity, ...] | None = None,
    ) -> Self:
        """Fill freeze-time identities without changing validated intent."""
        if self.state != "validated":
            raise ValueError(
                f"cannot resolve run-plan identities from state {self.state!r}"
            )

        updates = {
            name: value
            for name, value in {
                "inputs": inputs,
                "code_identity": code_identity,
                "dependency_identities": dependency_identities,
                "environment_identities": environment_identities,
            }.items()
            if value is not None
        }
        data = self.model_dump(mode="python")
        data.update(updates)
        candidate = type(self).model_validate(data)
        _require_identity_resolution_only(self, candidate)
        for name in updates:
            object.__setattr__(self, name, getattr(candidate, name))
        return self

    def freeze(
        self,
        study: StudySpec,
        experiment: ExperimentSpec,
        *,
        run_id: str,
        frozen_at: datetime,
    ) -> Run:
        """Create an immutable run contract and close this validated plan."""
        if self.state != "validated":
            raise ValueError(f"cannot freeze run plan from state {self.state!r}")
        _validate_plan_against(self, study, experiment)
        _require_ready_plan_structure(self)
        _require_freeze_identities(self)
        frozen_at = _require_utc("frozen_at", frozen_at)
        if frozen_at < self.created_at:
            raise ValueError("frozen_at cannot precede run-plan creation")

        execution = self.execution
        resources = self.resources
        code_identity = self.code_identity
        assert execution is not None
        assert resources is not None
        assert code_identity is not None
        frozen_inputs = tuple(
            self._freeze_input(input_value)
            for input_value in self.inputs
            if input_value.resolved_identity is not None
        )
        determinism = DeterminismSpec(
            mode=experiment.determinism.mode,
            seeds=tuple(SeedSpec(id=seed.id, value=seed.value) for seed in self.seeds),
            expectation=experiment.determinism.expectation,
            variability_sources=experiment.determinism.variability_sources,
        )
        run = self._freeze_contract(
            id=run_id,
            plan_id=self.id,
            project_spec=self.project_spec,
            study_spec=self.study_spec,
            experiment_spec=self.experiment_spec,
            parameters=self.parameters,
            inputs=frozen_inputs,
            determinism=determinism,
            execution=execution,
            resources=resources,
            value_origins=self.value_origins,
            code_identity=code_identity,
            dependency_identities=self.dependency_identities,
            environment_identities=self.environment_identities,
            site_profile=self.site_profile,
            expected_outputs=experiment.expected_outputs,
            validation_checks=experiment.validation_checks,
            frozen_at=frozen_at,
        )
        object.__setattr__(self, "state", "frozen")
        return run

    def _freeze_input(self, input_value: RunInput) -> FrozenRunInput:
        return FrozenRunInput(
            id=input_value.id,
            reference=input_value.reference,
            expected_identity=input_value.expected_identity,
            resolved_identity=input_value.resolved_identity,
        )

    def _freeze_contract(self, **fields: object) -> Run:
        return Run(schema_version=1, **fields)


class Run(_SpecModel):
    """An immutable scientific execution contract produced by freezing a plan.

    Runtime and evidence status deliberately live in append-only events rather
    than this contract.
    """

    record_kind: ClassVar[Literal["run"]] = "run"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    plan_id: UUIDv4String
    project_spec: ProjectSpecificationRef
    study_spec: StudySpecificationRef
    experiment_spec: ExperimentSpecificationRef
    parameters: tuple[ParameterAssignment, ...]
    inputs: tuple[FrozenRunInput, ...]
    determinism: DeterminismSpec
    execution: ExecutionSpec
    resources: ResourceRequest
    value_origins: tuple[ValueOrigin, ...]
    code_identity: CodeIdentity
    dependency_identities: tuple[NamedIdentity, ...] = Field(min_length=1)
    environment_identities: tuple[NamedIdentity, ...] = Field(min_length=1)
    site_profile: SiteProfileProvenance | None
    expected_outputs: tuple[OutputSpec, ...] = Field(min_length=1)
    validation_checks: tuple[ValidationCheck, ...] = Field(min_length=1)
    frozen_at: AwareDatetime

    @field_validator("frozen_at")
    @classmethod
    def require_utc_frozen_at(cls, value: datetime) -> datetime:
        return _require_utc("frozen_at", value)

    @model_validator(mode="after")
    def validate_contract(self) -> Self:
        _unique_ids("run parameter", self.parameters)
        _unique_ids("run input", self.inputs)
        _unique_ids("dependency identity", self.dependency_identities)
        _unique_ids("environment identity", self.environment_identities)
        _unique_ids("run output", self.expected_outputs)
        _unique_ids("run validation check", self.validation_checks)
        _unique_origins(self.value_origins)
        _validate_specification_ancestry(
            self.project_spec,
            self.study_spec,
            self.experiment_spec,
        )
        _validate_frozen_execution(self.execution, self.parameters)
        _validate_checks_against_outputs(
            self.expected_outputs,
            self.validation_checks,
            acceptance_label="run",
        )
        _require_exact_origins(
            self.parameters,
            self.inputs,
            self.determinism.seeds,
            self.execution,
            self.resources,
            self.value_origins,
        )
        return self

    def exact_ref(self) -> RecordRef:
        """Return this immutable Run's exact content reference."""
        return record_ref(self)


class ExecutorDescriptor(_SpecModel):
    """Backend-neutral identity of the executor handling an attempt."""

    kind: ExecutorKind
    name: NonEmptyString
    version: NonEmptyString | None = None


class CapabilityEnforcement(_SpecModel):
    """How one executor capability was enforced for an attempt."""

    capability: ExecutorCapability
    level: EnforcementLevel
    detail: NonEmptyString


class FilesystemBinding(_SpecModel):
    """One logical root bound to a host path for an attempt."""

    kind: Literal[
        "project-root",
        "readable-root",
        "writable-root",
        "generated-state-root",
        "results-root",
        "log-root",
        "temporary-root",
    ]
    logical_root: NonEmptyString
    physical_root: NonEmptyString
    identity: IdentityValue | None = None


class ProcessIdentity(_SpecModel):
    """Diagnostic identity of a launched local process."""

    pid: PositiveInt
    executable: IdentityValue


class RuntimeResourceUsage(_SpecModel):
    """Observed attempt resource usage, distinct from assigned resources."""

    wall_time_seconds: NonNegativeFloat
    cpu_time_seconds: NonNegativeFloat | None = None
    peak_memory_mb: NonNegativeFloat | None = None
    gpu_count: NonNegativeInt | None = None


class AttemptExecutionContext(_SpecModel):
    """Structured host bindings, enforcement, and runtime attempt provenance."""

    resolver: NamedIdentity
    bindings: tuple[FilesystemBinding, ...] = Field(min_length=1)
    capabilities: tuple[CapabilityEnforcement, ...] = Field(min_length=1)
    child_filesystem_sandbox: Literal["sandboxed", "not-sandboxed"]
    process: ProcessIdentity | None = None
    environment: tuple[NamedIdentity, ...]
    resource_usage: RuntimeResourceUsage
    captured_at: AwareDatetime

    @field_validator("captured_at")
    @classmethod
    def require_utc_captured_at(cls, value: datetime) -> datetime:
        return _require_utc("captured_at", value)

    @model_validator(mode="after")
    def validate_runtime_context(self) -> Self:
        binding_keys = tuple(
            (binding.kind, binding.logical_root) for binding in self.bindings
        )
        _reject_duplicates("attempt filesystem bindings", binding_keys)
        _unique_ids("attempt environment identity", self.environment)
        _reject_duplicates(
            "attempt capability reports",
            tuple(report.capability for report in self.capabilities),
        )

        reported = {report.capability: report.level for report in self.capabilities}
        required_reports = {
            "framework-path-confinement",
            "process-filesystem-sandbox",
            "wall-timeout",
            "cancellation",
            "cpu-limit",
            "memory-limit",
            "gpu-limit",
            "atomic-output-registration",
        }
        missing = required_reports - reported.keys()
        if missing:
            raise ValueError(
                "attempt context is missing capability reports: "
                + ", ".join(sorted(missing))
            )

        sandbox_enforced = reported["process-filesystem-sandbox"] == "enforced"
        if sandbox_enforced != (self.child_filesystem_sandbox == "sandboxed"):
            raise ValueError(
                "child filesystem sandbox status contradicts its capability report"
            )
        return self


class ArtifactRef(_SpecModel):
    """A content-identified artifact owned by exactly one storage backend."""

    record_kind: ClassVar[Literal["artifact-ref"]] = "artifact-ref"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    uri: NonEmptyString
    content_digest: QualifiedSHA256
    size_bytes: NonNegativeInt
    media_type: NonEmptyString
    role: ArtifactRole
    owning_backend: HumanSlug
    supersedes: RecordRef | None = None

    @model_validator(mode="after")
    def require_artifact_supersession(self) -> Self:
        if self.supersedes is not None:
            if self.supersedes.kind != "artifact-ref":
                raise ValueError("ArtifactRef supersedes must reference an ArtifactRef")
            if self.supersedes.id == self.id:
                raise ValueError("an ArtifactRef cannot supersede itself")
        return self

    def exact_ref(self) -> RecordRef:
        """Return the record digest separately from the payload digest."""
        return record_ref(self)


class TerminationReason(_SpecModel):
    """Structured explanation for an attempt that did not succeed."""

    kind: Literal[
        "exit-status",
        "signal",
        "timeout",
        "cancelled",
        "executor-error",
        "lost",
        "unknown",
    ]
    message: NonEmptyString


AttemptState: TypeAlias = Literal[
    "staged", "submitted", "running", "succeeded", "failed", "cancelled", "lost"
]
AttemptPurpose: TypeAlias = Literal["initial", "retry", "reproduction"]
_TERMINAL_ATTEMPT_STATES = frozenset({"succeeded", "failed", "cancelled", "lost"})
_UNSUCCESSFUL_ATTEMPT_STATES = frozenset({"failed", "cancelled", "lost"})
_ATTEMPT_TRANSITIONS = {
    "staged": frozenset({"submitted"}),
    # Submission can fail or be cancelled before a child obtains a PID.
    "submitted": frozenset({"running", "failed", "cancelled", "lost"}),
    "running": _TERMINAL_ATTEMPT_STATES,
}


class AttemptEvent(_SpecModel):
    """One append-only, idempotently identifiable attempt transition."""

    sequence: PositiveInt
    state: AttemptState
    occurred_at: AwareDatetime
    idempotency_key: NonEmptyString
    detail: NonEmptyString | None = None
    identities: tuple[NamedIdentity, ...]
    exit_status: StrictInt | None = None
    termination: TerminationReason | None = None
    artifacts: tuple[ArtifactRef, ...]

    @field_validator("occurred_at")
    @classmethod
    def require_utc_occurred_at(cls, value: datetime) -> datetime:
        return _require_utc("occurred_at", value)

    @model_validator(mode="after")
    def validate_transition_payload(self) -> Self:
        _unique_ids("attempt-event identity", self.identities)
        _unique_ids("attempt-event artifact", self.artifacts)

        if any(artifact.role == "input" for artifact in self.artifacts):
            raise ValueError("attempt events cannot produce input artifacts")
        for role in ("stdout", "stderr"):
            matching = [
                artifact for artifact in self.artifacts if artifact.role == role
            ]
            if len(matching) > 1:
                raise ValueError(f"an attempt event can reference at most one {role}")

        terminal = self.state in _TERMINAL_ATTEMPT_STATES
        if not terminal and (
            self.exit_status is not None
            or self.termination is not None
            or self.artifacts
        ):
            raise ValueError("only terminal attempt events may record outcomes")

        if self.state == "succeeded":
            if self.exit_status != 0:
                raise ValueError("a succeeded attempt requires exit status 0")
            if self.termination is not None:
                raise ValueError("a succeeded attempt cannot have a termination reason")
        elif self.state in _UNSUCCESSFUL_ATTEMPT_STATES:
            if self.termination is None:
                raise ValueError(
                    f"a {self.state} attempt requires a termination reason"
                )
            if self.exit_status == 0:
                raise ValueError(f"a {self.state} attempt cannot record exit status 0")
        return self


class ExecutionAttempt(_SpecModel):
    """One invocation of an exact frozen run, represented by its event history."""

    record_kind: ClassVar[Literal["execution-attempt"]] = "execution-attempt"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    run: RecordRef
    ordinal: PositiveInt
    purpose: AttemptPurpose
    executor: ExecutorDescriptor
    assigned_resources: ResourceRequest
    events: tuple[AttemptEvent, ...] = Field(min_length=1)
    execution_context: AttemptExecutionContext | None = None

    @model_validator(mode="after")
    def validate_history(self) -> Self:
        if self.run.kind != "run":
            raise ValueError("an ExecutionAttempt must reference a Run record")
        if self.ordinal == 1 and self.purpose != "initial":
            raise ValueError("attempt ordinal 1 must have purpose 'initial'")
        if self.ordinal > 1 and self.purpose == "initial":
            raise ValueError("only attempt ordinal 1 may have purpose 'initial'")

        expected_sequences = tuple(range(1, len(self.events) + 1))
        actual_sequences = tuple(event.sequence for event in self.events)
        if actual_sequences != expected_sequences:
            raise ValueError("attempt event sequences must be consecutive from 1")
        if self.events[0].state != "staged":
            raise ValueError("an attempt history must begin in the staged state")

        _reject_duplicates(
            "attempt event idempotency keys",
            tuple(event.idempotency_key for event in self.events),
        )
        _reject_duplicates(
            "attempt identity identifiers",
            tuple(
                identity.id for event in self.events for identity in event.identities
            ),
        )
        _reject_duplicates(
            "attempt artifact identifiers",
            tuple(artifact.id for event in self.events for artifact in event.artifacts),
        )

        for previous, current in zip(self.events, self.events[1:], strict=False):
            if current.occurred_at < previous.occurred_at:
                raise ValueError("attempt event times must be nondecreasing")
            allowed = _ATTEMPT_TRANSITIONS.get(previous.state, frozenset())
            if current.state not in allowed:
                raise ValueError(
                    f"invalid attempt transition: {previous.state} -> {current.state}"
                )
        terminal = self.events[-1].state in _TERMINAL_ATTEMPT_STATES
        if terminal and self.execution_context is None:
            raise ValueError("a finalized attempt requires an execution context")
        if not terminal and self.execution_context is not None:
            raise ValueError("only a finalized attempt may record execution context")
        if (
            self.execution_context is not None
            and self.execution_context.captured_at < self.events[-1].occurred_at
        ):
            raise ValueError("execution context cannot predate the terminal event")
        return self

    @classmethod
    def stage(
        cls,
        *,
        attempt_id: str,
        run: Run,
        ordinal: int,
        purpose: AttemptPurpose,
        executor: ExecutorDescriptor,
        assigned_resources: ResourceRequest,
        occurred_at: datetime,
        idempotency_key: str,
        detail: str | None = None,
    ) -> Self:
        """Create the first immutable snapshot of an invocation."""
        return cls(
            schema_version=1,
            id=attempt_id,
            run=record_ref(run),
            ordinal=ordinal,
            purpose=purpose,
            executor=executor,
            assigned_resources=assigned_resources,
            events=(
                AttemptEvent(
                    sequence=1,
                    state="staged",
                    occurred_at=occurred_at,
                    idempotency_key=idempotency_key,
                    detail=detail,
                    identities=(),
                    artifacts=(),
                ),
            ),
        )

    def transition(
        self,
        state: AttemptState,
        *,
        occurred_at: datetime,
        idempotency_key: str,
        detail: str | None = None,
        identities: tuple[NamedIdentity, ...] = (),
        exit_status: int | None = None,
        termination: TerminationReason | None = None,
        artifacts: tuple[ArtifactRef, ...] = (),
        execution_context: AttemptExecutionContext | None = None,
    ) -> Self:
        """Return a validated snapshot with one event appended.

        Repeating exactly the same request with an existing idempotency key is
        a no-op. Reusing that key for different facts is rejected.
        """
        existing = next(
            (
                event
                for event in self.events
                if event.idempotency_key == idempotency_key
            ),
            None,
        )
        sequence = existing.sequence if existing is not None else len(self.events) + 1
        event = AttemptEvent(
            sequence=sequence,
            state=state,
            occurred_at=occurred_at,
            idempotency_key=idempotency_key,
            detail=detail,
            identities=identities,
            exit_status=exit_status,
            termination=termination,
            artifacts=artifacts,
        )
        if existing is not None:
            if event == existing and (
                execution_context is None or execution_context == self.execution_context
            ):
                return self
            raise ValueError("an idempotency key cannot identify different events")

        data = self.model_dump(mode="python")
        data["events"] = self.events + (event,)
        if execution_context is not None:
            data["execution_context"] = execution_context
        return type(self).model_validate(data)

    @property
    def state(self) -> AttemptState:
        """Return the current operational state projected from the event log."""
        return self.events[-1].state

    @property
    def submitted_at(self) -> datetime | None:
        return self._time_for("submitted")

    @property
    def started_at(self) -> datetime | None:
        return self._time_for("running")

    @property
    def ended_at(self) -> datetime | None:
        event = self.events[-1]
        return event.occurred_at if event.state in _TERMINAL_ATTEMPT_STATES else None

    @property
    def exit_status(self) -> int | None:
        return self.events[-1].exit_status

    @property
    def termination(self) -> TerminationReason | None:
        return self.events[-1].termination

    @property
    def artifacts(self) -> tuple[ArtifactRef, ...]:
        return tuple(artifact for event in self.events for artifact in event.artifacts)

    @property
    def identities(self) -> tuple[NamedIdentity, ...]:
        return tuple(identity for event in self.events for identity in event.identities)

    @property
    def is_finalized(self) -> bool:
        """Whether the append-only event history has reached a terminal state."""
        return self.state in _TERMINAL_ATTEMPT_STATES

    def exact_ref(self) -> RecordRef:
        """Return an exact reference only after the attempt has finalized."""
        return record_ref(self)

    def _time_for(self, state: AttemptState) -> datetime | None:
        return next(
            (event.occurred_at for event in self.events if event.state == state),
            None,
        )


def validate_attempt_sequence(run: Run, attempts: tuple[ExecutionAttempt, ...]) -> None:
    """Validate a complete ordinal sequence of attempts for one frozen run."""
    if not attempts:
        raise ValueError("an attempt sequence cannot be empty")

    expected_run = record_ref(run)
    _reject_duplicates("execution attempt identifiers", tuple(a.id for a in attempts))
    by_ordinal = sorted(attempts, key=lambda attempt: attempt.ordinal)
    ordinals = tuple(attempt.ordinal for attempt in by_ordinal)
    if ordinals != tuple(range(1, len(by_ordinal) + 1)):
        raise ValueError("attempt ordinals must be consecutive from 1")

    for attempt in by_ordinal:
        if attempt.run != expected_run:
            raise ValueError(
                f"attempt {attempt.id!r} does not reference the supplied frozen run"
            )

    for previous, current in zip(by_ordinal, by_ordinal[1:], strict=False):
        if previous.state not in _TERMINAL_ATTEMPT_STATES:
            raise ValueError("a later attempt requires the previous attempt to end")
        if (
            current.purpose == "retry"
            and previous.state not in _UNSUCCESSFUL_ATTEMPT_STATES
        ):
            raise ValueError("a retry must follow an unsuccessful attempt")


def validate_study_membership(project: ProjectSpec, study: StudySpec) -> None:
    """Validate the first-release one-project ownership rule for a study."""
    if study.project_id != project.id:
        raise ValueError(
            f"study belongs to project {study.project_id!r}, not {project.id!r}"
        )


def validate_experiment_policy(
    project: ProjectSpec, experiment: ExperimentSpec
) -> None:
    """Validate an experiment against its project's operational policy."""
    required_executor_kind = (
        "dvc" if isinstance(experiment.execution, DvcStageExecution) else "local"
    )
    if not any(
        executor.enabled and executor.kind == required_executor_kind
        for executor in project.executors
    ):
        raise ValueError(
            f"project does not enable a {required_executor_kind!r} executor"
        )

    for field_name in (
        "cpu_cores",
        "gpu_count",
        "memory_mb",
        "wall_time_seconds",
    ):
        requested = getattr(experiment.resources, field_name)
        maximum = getattr(project.resources.limits, field_name)
        if requested > maximum:
            raise ValueError(
                f"experiment {field_name} request exceeds the project limit"
            )

    backend_ids = {backend.id for backend in project.storage.backends}
    _require_known(
        "experiment output storage backends",
        tuple(output.owning_backend for output in experiment.expected_outputs),
        backend_ids,
    )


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


def _same_parameter_value(left: ParameterValue, right: ParameterValue) -> bool:
    return _parameter_category(left) == _parameter_category(right) and left == right


def _unique_origins(origins: tuple[ValueOrigin, ...]) -> None:
    keys = tuple((origin.category, origin.name) for origin in origins)
    _reject_duplicates("value origins", keys)


def _expected_origin_keys(
    parameters: tuple[ParameterAssignment, ...],
    inputs: tuple[RunInput | FrozenRunInput, ...],
    seeds: tuple[SeedAssignment | SeedSpec, ...],
    execution: ExecutionSpec,
    resources: ResourceRequest,
) -> set[tuple[str, str]]:
    keys = {("parameter", parameter.id) for parameter in parameters}
    keys.update(("input", input_value.id) for input_value in inputs)
    keys.update(("seed", seed.id) for seed in seeds)
    keys.update(
        {
            ("execution", "kind"),
            ("execution", "working_directory"),
            ("resource", "cpu_cores"),
            ("resource", "gpu_count"),
            ("resource", "memory_mb"),
            ("resource", "wall_time_seconds"),
            ("resource", "scientifically_relevant"),
        }
    )
    if isinstance(execution, DvcStageExecution):
        keys.add(("execution", "target"))
    else:
        keys.add(("execution", "argv"))
    keys.update(("environment", setting.name) for setting in execution.environment)
    return keys


def _require_exact_origins(
    parameters: tuple[ParameterAssignment, ...],
    inputs: tuple[RunInput | FrozenRunInput, ...],
    seeds: tuple[SeedAssignment | SeedSpec, ...],
    execution: ExecutionSpec,
    resources: ResourceRequest,
    origins: tuple[ValueOrigin, ...],
) -> None:
    expected = _expected_origin_keys(parameters, inputs, seeds, execution, resources)
    actual = {(origin.category, origin.name) for origin in origins}
    missing = expected - actual
    unexpected = actual - expected
    if missing:
        formatted = ", ".join(
            f"{category}.{name}" for category, name in sorted(missing)
        )
        raise ValueError(f"missing value origins: {formatted}")
    if unexpected:
        formatted = ", ".join(
            f"{category}.{name}" for category, name in sorted(unexpected)
        )
        raise ValueError(f"unexpected value origins: {formatted}")


def _require_ready_plan_structure(plan: RunPlan) -> None:
    if plan.execution is None:
        raise ValueError("a validated run plan requires resolved execution")
    if plan.resources is None:
        raise ValueError("a validated run plan requires resolved resources")

    required_capability = (
        "dvc" if isinstance(plan.execution, DvcStageExecution) else "local-executor"
    )
    capabilities = {capability.id: capability for capability in plan.capabilities}
    if required_capability not in capabilities:
        raise ValueError(f"missing required capability check: {required_capability}")
    if not capabilities[required_capability].available:
        raise ValueError(f"required capability is unavailable: {required_capability}")

    _require_exact_origins(
        plan.parameters,
        plan.inputs,
        plan.seeds,
        plan.execution,
        plan.resources,
        plan.value_origins,
    )


def _require_identity_resolution_only(original: RunPlan, candidate: RunPlan) -> None:
    if len(original.inputs) != len(candidate.inputs):
        raise ValueError("identity resolution cannot change validated inputs")
    for original_input, candidate_input in zip(
        original.inputs, candidate.inputs, strict=True
    ):
        if (
            candidate_input.id != original_input.id
            or candidate_input.reference != original_input.reference
            or candidate_input.expected_identity != original_input.expected_identity
        ):
            raise ValueError("identity resolution cannot change validated inputs")
        if (
            original_input.resolved_identity is not None
            and candidate_input.resolved_identity != original_input.resolved_identity
        ):
            raise ValueError("identity resolution cannot replace a resolved input")

    if original.code_identity is not None and (
        candidate.code_identity != original.code_identity
    ):
        raise ValueError("identity resolution cannot replace resolved code")
    if original.dependency_identities and (
        candidate.dependency_identities != original.dependency_identities
    ):
        raise ValueError("identity resolution cannot replace resolved dependencies")
    if original.environment_identities and (
        candidate.environment_identities != original.environment_identities
    ):
        raise ValueError("identity resolution cannot replace resolved environment")


def _require_freeze_identities(plan: RunPlan) -> None:
    unresolved = sorted(
        input_value.id
        for input_value in plan.inputs
        if input_value.resolved_identity is None
    )
    if unresolved:
        raise ValueError(f"unresolved input identities: {', '.join(unresolved)}")
    if plan.code_identity is None:
        raise ValueError("freezing a run requires a code identity")
    if not plan.dependency_identities:
        raise ValueError("freezing a run requires a dependency identity")
    if not plan.environment_identities:
        raise ValueError("freezing a run requires an environment identity")


def _validate_plan_against(
    plan: RunPlan, study: StudySpec, experiment: ExperimentSpec
) -> None:
    validate_experiment_membership(study, experiment)
    if study.project_id != plan.project_spec.project_id:
        raise ValueError("run plan StudySpec belongs to a different Project")
    expected_study = specification_ref(
        study,
        project_uid=plan.project_spec.project_uid,
    )
    if plan.study_spec != expected_study:
        raise ValueError("run plan does not reference the supplied StudySpec revision")
    expected_experiment = specification_ref(
        experiment,
        project_uid=plan.project_spec.project_uid,
    )
    if plan.experiment_spec != expected_experiment:
        raise ValueError(
            "run plan does not reference the supplied ExperimentSpec revision"
        )

    experiment_parameters = {
        parameter.id: parameter for parameter in experiment.parameters
    }
    plan_parameters = {parameter.id: parameter for parameter in plan.parameters}
    _require_exact_ids("run-plan parameters", plan_parameters, experiment_parameters)
    for identifier, assignment in plan_parameters.items():
        if not experiment_parameters[identifier].domain.allows(assignment.value):
            raise ValueError(f"run-plan parameter {identifier!r} is outside its domain")

    experiment_inputs = {input_spec.id: input_spec for input_spec in experiment.inputs}
    plan_inputs = {input_value.id: input_value for input_value in plan.inputs}
    _require_exact_ids("run-plan inputs", plan_inputs, experiment_inputs)
    for identifier, input_value in plan_inputs.items():
        expected = experiment_inputs[identifier]
        if (
            input_value.reference != expected.reference
            or input_value.expected_identity != expected.expected_identity
        ):
            raise ValueError(
                f"run-plan input {identifier!r} does not match the ExperimentSpec"
            )

    experiment_seeds = {seed.id: seed for seed in experiment.determinism.seeds}
    plan_seeds = {seed.id: seed for seed in plan.seeds}
    _require_exact_ids("run-plan seeds", plan_seeds, experiment_seeds)

    if plan.execution is None:
        raise ValueError("run plan has no resolved execution")
    _validate_run_execution(plan.execution, experiment.execution, plan_parameters)


def _require_exact_ids(
    label: str, actual: dict[str, object], expected: dict[str, object]
) -> None:
    missing = set(expected) - set(actual)
    unexpected = set(actual) - set(expected)
    if missing:
        raise ValueError(f"missing {label}: {', '.join(sorted(missing))}")
    if unexpected:
        raise ValueError(f"unexpected {label}: {', '.join(sorted(unexpected))}")


def _validate_run_execution(
    execution: ExecutionSpec,
    experiment_execution: ExecutionSpec,
    parameters: dict[str, ParameterAssignment],
) -> None:
    if isinstance(experiment_execution, ArgvExecution):
        if execution != experiment_execution:
            raise ValueError(
                "run-plan argv execution does not match the ExperimentSpec"
            )
        return
    if not isinstance(execution, DvcStageExecution):
        raise ValueError("run-plan execution kind does not match the ExperimentSpec")
    if (
        execution.target != experiment_execution.target
        or execution.working_directory != experiment_execution.working_directory
        or execution.environment != experiment_execution.environment
    ):
        raise ValueError("run-plan DVC execution does not match the ExperimentSpec")

    allowed_overrides = {
        override.parameter_id: override
        for override in experiment_execution.parameter_overrides
    }
    selected_overrides = {
        override.parameter_id: override for override in execution.parameter_overrides
    }
    _require_exact_ids(
        "run-plan execution overrides", selected_overrides, allowed_overrides
    )
    for identifier, selected in selected_overrides.items():
        declared = allowed_overrides[identifier]
        if (selected.parameter_file, selected.key) != (
            declared.parameter_file,
            declared.key,
        ):
            raise ValueError(
                "run-plan DVC parameter mapping differs from ExperimentSpec"
            )
        if len(selected.values) != 1:
            raise ValueError(
                f"run-plan execution override {identifier!r} must select one value"
            )
        value = selected.values[0]
        if not any(
            _same_parameter_value(value, allowed)
            for allowed in allowed_overrides[identifier].values
        ):
            raise ValueError(
                f"run-plan execution override {identifier!r} was not planned"
            )
        if identifier not in parameters or not _same_parameter_value(
            value, parameters[identifier].value
        ):
            raise ValueError(
                f"run-plan execution override {identifier!r} does not match its parameter"
            )


def _validate_frozen_execution(
    execution: ExecutionSpec, parameters: tuple[ParameterAssignment, ...]
) -> None:
    _reject_duplicates(
        "run execution environment names",
        tuple(setting.name for setting in execution.environment),
    )
    if not isinstance(execution, DvcStageExecution):
        return
    overrides = {
        override.parameter_id: override for override in execution.parameter_overrides
    }
    if len(overrides) != len(execution.parameter_overrides):
        raise ValueError("duplicate run execution parameter overrides")
    parameter_values = {parameter.id: parameter.value for parameter in parameters}
    _require_known(
        "run execution parameter overrides",
        tuple(overrides),
        set(parameter_values),
    )
    for identifier, override in overrides.items():
        if len(override.values) != 1:
            raise ValueError(
                f"run execution override {identifier!r} must select one value"
            )
        if not _same_parameter_value(override.values[0], parameter_values[identifier]):
            raise ValueError(
                f"run execution override {identifier!r} does not match its parameter"
            )


def _validate_checks_against_outputs(
    outputs: tuple[OutputSpec, ...],
    checks: tuple[ValidationCheck, ...],
    *,
    acceptance_label: str,
) -> None:
    if not any(check.required_for_acceptance for check in checks):
        article = "an" if acceptance_label[0].lower() in "aeiou" else "a"
        raise ValueError(
            f"{article} {acceptance_label} requires an acceptance validation check"
        )
    outputs_by_id = {output.id: output for output in outputs}
    for check in checks:
        if isinstance(check, ExpectedExitStatusCheck):
            continue
        _require_known(
            f"output for validation check {check.id!r}",
            (check.output_id,),
            set(outputs_by_id),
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
            raise ValueError(f"validation check {check.id!r} requires a metric output")


def _validate_specification_ancestry(
    project: ProjectSpecificationRef,
    study: StudySpecificationRef,
    experiment: ExperimentSpecificationRef,
) -> None:
    if study.project_uid != project.project_uid:
        raise ValueError("StudySpec reference belongs to a different Project")
    if experiment.project_uid != project.project_uid:
        raise ValueError("ExperimentSpec reference belongs to a different Project")
    if experiment.study_id != study.study_id:
        raise ValueError("ExperimentSpec reference belongs to a different Study")


def _require_portable_project_path(value: str) -> None:
    path = PurePosixPath(value)
    expansion_characters = frozenset("~$*?[]{}%")
    first_component = value.partition("/")[0]
    if path.is_absolute() or ":" in first_component:
        raise ValueError(f"project path {value!r} must be repository-relative")
    if (
        "\\" in value
        or "\0" in value
        or value.endswith("/")
        or "//" in value
        or any(character in value for character in expansion_characters)
    ):
        raise ValueError(f"project path {value!r} must use canonical POSIX syntax")
    parts = tuple(value.split("/"))
    if value != "." and any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"project path {value!r} contains a forbidden component")


def _path_is_within_any(path: str, roots: tuple[str, ...]) -> bool:
    path_parts = PurePosixPath(path).parts
    return any(
        root == "."
        or path_parts[: len(PurePosixPath(root).parts)] == PurePosixPath(root).parts
        for root in roots
    )


def _require_utc(field_name: str, value: datetime) -> datetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must use UTC")
    return value

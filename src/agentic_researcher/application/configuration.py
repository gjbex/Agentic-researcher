"""Configuration loading contracts and deterministic RunPlan resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Generic, Literal, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel, ValidationError

from agentic_researcher.application.input_bindings import verify_declared_inputs
from agentic_researcher.domain import (
    ArgvExecution,
    CapabilityCheck,
    CodeIdentity,
    DvcStageExecution,
    ErrorCode,
    EvidenceSelection,
    ExperimentSpec,
    FrameworkErrorRelated,
    IdentityValue,
    NamedIdentity,
    ParameterAssignment,
    ParameterOverride,
    ProjectSiteProfile,
    ProjectSpec,
    QualifiedSHA256,
    ResourceRequest,
    Run,
    RunInput,
    RunPlan,
    RunRequest,
    SeedAssignment,
    SiteProfile,
    SpecificationRef,
    StudySpec,
    ValueOrigin,
    site_profile_provenance,
    specification_ref,
    validate_experiment_membership,
    validate_experiment_policy,
    validate_study_membership,
)
from agentic_researcher.domain.specification_snapshots import SpecificationSnapshot
from agentic_researcher.domain.versions import (
    RunInputV2,
    RunPlanV2,
    resolved_input_binding,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.inputs import InputVerificationPort
from agentic_researcher.ports.specifications import SpecificationSnapshotRepository

ModelT = TypeVar("ModelT", bound=BaseModel)


class ConfigurationIssue(ValueError):
    """Typed adapter or resolution failure before transport wrapping."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        details: dict[str, bool | int | float | str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class ProjectAnchor:
    """Pinned adapter-owned Project root selected at bootstrap."""

    location: str
    verification_token: object = field(repr=False, compare=True)


@dataclass(frozen=True, slots=True)
class LoadedDocument(Generic[ModelT]):
    """Validated document with separate source and semantic identities."""

    location: str
    source_digest: QualifiedSHA256
    model_digest: QualifiedSHA256
    present_fields: frozenset[str]
    value: ModelT
    verification_token: object = field(repr=False, compare=True)


@dataclass(frozen=True, slots=True)
class PortableConfiguration:
    """The complete conventional Project/Study/Experiment input set."""

    anchor: ProjectAnchor
    project: LoadedDocument[ProjectSpec]
    study: LoadedDocument[StudySpec]
    experiment: LoadedDocument[ExperimentSpec]


@dataclass(frozen=True, slots=True)
class LoadedStudy:
    """One validated Study and all of its declared Experiments."""

    study: LoadedDocument[StudySpec]
    experiments: tuple[LoadedDocument[ExperimentSpec], ...]


@dataclass(frozen=True, slots=True)
class PortableProjectGraph:
    """The complete validated configuration graph below one Project marker."""

    anchor: ProjectAnchor
    project: LoadedDocument[ProjectSpec]
    studies: tuple[LoadedStudy, ...]


@dataclass(frozen=True, slots=True)
class SiteConfiguration:
    """One validated, explicitly selected site document."""

    profile: LoadedDocument[SiteProfile]


class ConfigurationLoader(Protocol):
    """Read-only boundary implemented by the local filesystem adapter."""

    def discover_project(self, selection: str | Path | None) -> ProjectAnchor: ...

    def load_project(self, anchor: ProjectAnchor) -> LoadedDocument[ProjectSpec]: ...

    def load_study(
        self, anchor: ProjectAnchor, *, study_id: str
    ) -> LoadedDocument[StudySpec]: ...

    def load_experiment(
        self, anchor: ProjectAnchor, *, study_id: str, experiment_id: str
    ) -> LoadedDocument[ExperimentSpec]: ...

    def load_graph(self, anchor: ProjectAnchor) -> PortableProjectGraph: ...

    def load_portable(
        self,
        anchor: ProjectAnchor,
        *,
        study_id: str,
        experiment_id: str,
    ) -> PortableConfiguration: ...

    def load_site(self, selection: str | Path | None) -> SiteConfiguration | None: ...

    def verify_portable(self, configuration: PortableConfiguration) -> None: ...

    def verify_site(self, configuration: SiteConfiguration | None) -> None: ...


@dataclass(frozen=True, slots=True)
class ResolvedInputIdentity:
    """Identity resolved for one declared Experiment input."""

    input_id: str
    identity: IdentityValue


@dataclass(frozen=True, slots=True)
class PlanningIdentitySnapshot:
    """All mutable identities and capabilities observed for planning."""

    inputs: tuple[ResolvedInputIdentity, ...]
    code: CodeIdentity
    control_plane: NamedIdentity
    program: NamedIdentity
    dependencies: tuple[NamedIdentity, ...]
    environment: tuple[NamedIdentity, ...]
    capabilities: tuple[CapabilityCheck, ...]
    control_plane_details: tuple[NamedIdentity, ...] = ()


@dataclass(frozen=True, slots=True)
class PlanningContext:
    """Validated context supplied to an injected identity resolver."""

    project_root: str
    project: ProjectSpec
    study: StudySpec
    experiment: ExperimentSpec
    site_profile: SiteProfile | None


class PlanningIdentityResolver(Protocol):
    """Capture mutable input, code, environment, and capability identities."""

    def capture(self, context: PlanningContext) -> PlanningIdentitySnapshot: ...


@runtime_checkable
class PlanningExecutionValidator(Protocol):
    """Optional backend validation of the resolved concrete execution values."""

    def validate_execution(
        self, context: PlanningContext, execution: ArgvExecution | DvcStageExecution
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class LayerPresence:
    """Whether one declared precedence layer could supply a resolved field."""

    layer: Literal[
        "run-override",
        "experiment",
        "study-default",
        "project-default",
        "built-in-default",
    ]
    status: Literal["present", "absent", "not-applicable"]
    field_path: str | None = None
    source_reference: SpecificationRef | None = None


@dataclass(frozen=True, slots=True)
class ResolutionTrace:
    """Inspectable precedence trace, including absent and inapplicable layers."""

    category: str
    name: str
    selected_source: str
    layers: tuple[LayerPresence, ...]


@dataclass(frozen=True, slots=True)
class PreparedRunPlan:
    """A validated plan retaining the exact inputs needed for a safe freeze."""

    plan: RunPlan
    configuration: PortableConfiguration
    site_configuration: SiteConfiguration | None
    context: PlanningContext
    identities: PlanningIdentitySnapshot
    resolution_traces: tuple[ResolutionTrace, ...]
    loader: ConfigurationLoader = field(repr=False)
    identity_resolver: PlanningIdentityResolver = field(repr=False)
    correlation_id: str = field(repr=False)
    snapshots: SpecificationSnapshotRepository | None = field(default=None, repr=False)
    input_verifier: InputVerificationPort | None = field(default=None, repr=False)

    def freeze(self, *, run_id: str, frozen_at: datetime) -> Run:
        """Revalidate all mutable identities and freeze one immutable Run."""
        self._verify_current_sources()

        operation = OperationContext(
            operation="run.freeze",
            correlation_id=self.correlation_id,
            idempotency_key=f"freeze:{run_id}",
            reconciliation_operation="run.freeze",
        )
        if self.plan.schema_version == 2 and self.plan.inputs:
            if self.input_verifier is None:
                raise framework_failure(
                    "capability.unsupported",
                    "Freeze requires a configured input verifier.",
                    context=operation,
                    retry="after-change",
                    effect="none",
                )
            verify_declared_inputs(
                self.context.project,
                self.context.study,
                self.context.experiment,
                self.input_verifier,
                context=operation,
            )
        if self.snapshots is not None:
            for document in (
                self.configuration.project,
                self.configuration.study,
                self.configuration.experiment,
            ):
                reference = specification_ref(
                    document.value, project_uid=self.context.project.project_uid
                )
                snapshot = SpecificationSnapshot(
                    schema_version=1,
                    reference=reference,
                    value=document.value,
                    source={
                        "logical_path": document.location,
                        "source_digest": document.source_digest,
                    },
                )
                self.snapshots.create(snapshot, context=operation)
            # Publication can take time. Recheck the selected sources at the
            # closing boundary, rather than treating snapshot I/O as a lock on
            # researcher files or input payloads.
            try:
                self._verify_current_sources()
                if self.plan.schema_version == 2 and self.plan.inputs:
                    verify_declared_inputs(
                        self.context.project,
                        self.context.study,
                        self.context.experiment,
                        self.input_verifier,
                        context=operation,
                    )
            except FrameworkFailure as failure:
                raise framework_failure(
                    failure.code,
                    str(failure),
                    context=operation,
                    retry=failure.error.error.retry,
                    effect="unknown",
                    details={"phase": "after-spec-snapshots"},
                ) from failure

        try:
            return self.plan.freeze(
                self.context.study,
                self.context.experiment,
                run_id=run_id,
                frozen_at=frozen_at,
            )
        except (ValidationError, ValueError) as error:
            issue = ConfigurationIssue(
                "input.invalid",
                f"The validated RunPlan could not be frozen: {error}",
                details={"phase": "freeze"},
            )
            raise _framework_failure(issue, self.correlation_id) from error

    def _verify_current_sources(self) -> None:
        try:
            self.loader.verify_portable(self.configuration)
            self.loader.verify_site(self.site_configuration)
            current_identities = self.identity_resolver.capture(self.context)
        except ConfigurationIssue as issue:
            raise _framework_failure(issue, self.correlation_id) from issue
        if current_identities != self.identities:
            issue = ConfigurationIssue(
                "conflict.concurrent-change",
                "Planning identities changed before the Run could be frozen.",
                details={"phase": "freeze"},
            )
            raise _framework_failure(issue, self.correlation_id)


class RunConfigurationService:
    """Load exact declarations and resolve a typed request into a RunPlan."""

    def __init__(
        self,
        loader: ConfigurationLoader,
        identity_resolver: PlanningIdentityResolver,
        *,
        snapshots: SpecificationSnapshotRepository | None = None,
        input_verifier: InputVerificationPort | None = None,
    ) -> None:
        self._loader = loader
        self._identity_resolver = identity_resolver
        self._snapshots = snapshots
        self._input_verifier = input_verifier

    def prepare(
        self,
        request: RunRequest,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        plan_id: str,
        created_at: datetime,
        reproduction_source: EvidenceSelection | None = None,
    ) -> PreparedRunPlan:
        """Return a validated plan without writing source or generated state."""
        try:
            anchor = self._loader.discover_project(project_selection)
            configuration = self._loader.load_portable(
                anchor,
                study_id=request.experiment_spec.study_id,
                experiment_id=request.experiment_spec.experiment_id,
            )
            site_configuration = self._loader.load_site(site_selection)
            self._validate_loaded_contract(configuration, request)
            context = PlanningContext(
                project_root=anchor.location,
                project=configuration.project.value,
                study=configuration.study.value,
                experiment=configuration.experiment.value,
                site_profile=(
                    None
                    if site_configuration is None
                    else site_configuration.profile.value
                ),
            )
            identities = self._identity_resolver.capture(context)
            plan = self._resolve_plan(
                request,
                configuration,
                site_configuration,
                identities,
                plan_id=plan_id,
                created_at=created_at,
            )
            if reproduction_source is not None:
                if not isinstance(plan, RunPlanV2):
                    raise ConfigurationIssue(
                        "capability.unsupported",
                        "Linked reproduction requires version-two exact specifications.",
                    )
                plan = plan.model_copy(
                    update={"reproduction_source": reproduction_source}
                )
            plan.validate_for(context.study, context.experiment)
            self._loader.verify_portable(configuration)
            self._loader.verify_site(site_configuration)
            if self._identity_resolver.capture(context) != identities:
                raise ConfigurationIssue(
                    "conflict.concurrent-change",
                    "Planning identities changed while the RunPlan was validated.",
                    details={"phase": "validation"},
                )
        except FrameworkFailure:
            raise
        except ConfigurationIssue as issue:
            raise _framework_failure(issue, request.id) from issue
        except (ValidationError, ValueError) as error:
            issue = ConfigurationIssue(
                "input.invalid",
                f"The Run request could not be resolved: {error}",
                details={"phase": "resolution"},
            )
            raise _framework_failure(issue, request.id) from error

        return PreparedRunPlan(
            plan=plan,
            configuration=configuration,
            site_configuration=site_configuration,
            context=context,
            identities=identities,
            resolution_traces=_resolution_traces(plan, request),
            loader=self._loader,
            identity_resolver=self._identity_resolver,
            correlation_id=request.id,
            snapshots=self._snapshots,
            input_verifier=self._input_verifier,
        )

    @staticmethod
    def _validate_loaded_contract(
        configuration: PortableConfiguration,
        request: RunRequest,
    ) -> None:
        project = configuration.project.value
        study = configuration.study.value
        experiment = configuration.experiment.value
        validate_study_membership(project, study)
        validate_experiment_membership(study, experiment)
        validate_experiment_policy(project, experiment)
        expected = specification_ref(experiment, project_uid=project.project_uid)
        if request.experiment_spec != expected:
            raise ConfigurationIssue(
                "reference.stale",
                "The Run request does not reference the loaded Experiment revision.",
                details={
                    "experiment_id": experiment.id,
                    "expected_digest": expected.digest,
                    "requested_digest": request.experiment_spec.digest,
                },
            )

    def _resolve_plan(
        self,
        request: RunRequest,
        configuration: PortableConfiguration,
        site_configuration: SiteConfiguration | None,
        identities: PlanningIdentitySnapshot,
        *,
        plan_id: str,
        created_at: datetime,
    ) -> RunPlan:
        project = configuration.project.value
        study = configuration.study.value
        experiment = configuration.experiment.value
        project_ref = specification_ref(project)
        study_ref = specification_ref(study, project_uid=project.project_uid)
        experiment_ref = specification_ref(experiment, project_uid=project.project_uid)

        request_parameters = {item.id: item.value for item in request.parameters}
        declared_parameters = {item.id: item for item in experiment.parameters}
        _reject_unknown(
            "RunRequest parameters", request_parameters, declared_parameters
        )
        parameters = tuple(
            ParameterAssignment(
                id=parameter.id,
                value=request_parameters.get(parameter.id, parameter.default),
            )
            for parameter in experiment.parameters
        )

        request_seeds = {item.id: item.value for item in request.seeds}
        declared_seeds = {item.id: item for item in experiment.determinism.seeds}
        _reject_unknown("RunRequest seeds", request_seeds, declared_seeds)
        seeds = tuple(
            SeedAssignment(id=seed.id, value=request_seeds.get(seed.id, seed.value))
            for seed in experiment.determinism.seeds
        )

        resolved_inputs = {item.input_id: item.identity for item in identities.inputs}
        declared_inputs = {item.id: item for item in experiment.inputs}
        _require_exact("resolved input identities", resolved_inputs, declared_inputs)
        version = (
            2 if study.schema_version == 2 or experiment.schema_version == 2 else 1
        )
        bindings = {
            item.id: resolved_input_binding(
                item.id, study, experiment, study_ref, experiment_ref
            )
            for item in experiment.inputs
        }
        if version == 2 and experiment.inputs:
            if self._input_verifier is None:
                raise ConfigurationIssue(
                    "capability.unsupported",
                    "Planning requires a configured content verifier.",
                )
            verified = verify_declared_inputs(
                project,
                study,
                experiment,
                self._input_verifier,
                context=OperationContext(
                    operation="run.plan", correlation_id=request.id
                ),
            )
            resolved_inputs = {
                item.id: IdentityValue(kind="sha256", value=result.identity.digest)
                for item, result in zip(experiment.inputs, verified, strict=True)
            }
        input_type = RunInputV2 if version == 2 else RunInput
        inputs = tuple(
            input_type(
                id=input_spec.id,
                reference=input_spec.reference,
                expected_identity=input_spec.expected_identity,
                resolved_identity=resolved_inputs[input_spec.id],
                **({"binding": bindings[input_spec.id]} if version == 2 else {}),
            )
            for input_spec in experiment.inputs
        )
        for input_spec, input_value in zip(experiment.inputs, inputs, strict=True):
            assert input_value.resolved_identity is not None
            expected_identity = (
                bindings[input_spec.id].content.sha256
                if version == 2
                else input_spec.expected_identity
            )
            if input_value.resolved_identity.value != expected_identity:
                raise ConfigurationIssue(
                    "integrity.digest-mismatch",
                    f"Resolved identity for input {input_spec.id!r} does not match "
                    "the Experiment expectation.",
                    details={"input_id": input_spec.id},
                )

        resources, resource_origins = _resolve_resources(
            request,
            project,
            experiment,
            None if site_configuration is None else site_configuration.profile.value,
            experiment_ref,
        )
        execution = _resolve_execution(experiment, parameters)
        if isinstance(self._identity_resolver, PlanningExecutionValidator):
            self._identity_resolver.validate_execution(
                PlanningContext(
                    project_root=configuration.anchor.location,
                    project=project,
                    study=study,
                    experiment=experiment,
                    site_profile=None
                    if site_configuration is None
                    else site_configuration.profile.value,
                ),
                execution,
            )
        origins = (
            *_parameter_origins(request, experiment, experiment_ref),
            *(
                _specification_origin(
                    category="input",
                    name=input_spec.id,
                    field_path=f"/inputs/{input_spec.id}",
                    reference=experiment_ref,
                )
                for input_spec in experiment.inputs
            ),
            *_seed_origins(request, experiment, experiment_ref),
            *_execution_origins(experiment, experiment_ref),
            *resource_origins,
        )

        _validate_executor_capabilities(project, experiment, identities.capabilities)
        site_provenance = (
            None
            if site_configuration is None
            else site_profile_provenance(
                site_configuration.profile.value,
                project_uid=project.project_uid,
            )
        )
        plan_type = RunPlanV2 if version == 2 else RunPlan
        return plan_type(
            schema_version=version,
            id=plan_id,
            state="draft",
            project_spec=project_ref,
            study_spec=study_ref,
            experiment_spec=experiment_ref,
            parameters=parameters,
            inputs=inputs,
            seeds=seeds,
            execution=execution,
            resources=resources,
            value_origins=tuple(origins),
            capabilities=identities.capabilities,
            code_identity=identities.code,
            dependency_identities=(
                identities.control_plane,
                *identities.control_plane_details,
                identities.program,
                *identities.dependencies,
            ),
            environment_identities=identities.environment,
            site_profile=site_provenance,
            created_at=created_at,
        )


def _resolve_execution(
    experiment: ExperimentSpec,
    parameters: tuple[ParameterAssignment, ...],
) -> ArgvExecution | DvcStageExecution:
    execution = experiment.execution
    if isinstance(execution, ArgvExecution):
        return execution
    selected = {parameter.id: parameter.value for parameter in parameters}
    return execution.model_copy(
        update={
            "parameter_overrides": tuple(
                ParameterOverride(
                    parameter_id=override.parameter_id,
                    values=(selected[override.parameter_id],),
                    parameter_file=override.parameter_file,
                    key=override.key,
                )
                for override in execution.parameter_overrides
            )
        }
    )


def _resolve_resources(
    request: RunRequest,
    project: ProjectSpec,
    experiment: ExperimentSpec,
    site_profile: SiteProfile | None,
    experiment_ref: object,
) -> tuple[ResourceRequest, tuple[ValueOrigin, ...]]:
    override = request.resources
    values: dict[str, object] = {}
    origins: list[ValueOrigin] = []
    fields = (
        "cpu_cores",
        "gpu_count",
        "memory_mb",
        "wall_time_seconds",
        "scientifically_relevant",
    )
    for name in fields:
        requested = None if override is None else getattr(override, name)
        if requested is None:
            values[name] = getattr(experiment.resources, name)
            origins.append(
                _specification_origin(
                    category="resource",
                    name=name,
                    field_path=f"/resources/{name}",
                    reference=experiment_ref,
                )
            )
        else:
            values[name] = requested
            origins.append(
                _request_origin(
                    category="resource",
                    name=name,
                    field_path=f"/resources/{name}",
                    request=request,
                )
            )

    resources = ResourceRequest.model_validate(values)
    for name in ("cpu_cores", "gpu_count", "memory_mb", "wall_time_seconds"):
        value = getattr(resources, name)
        project_limit = getattr(project.resources.limits, name)
        if value > project_limit:
            raise ConfigurationIssue(
                "policy.limit-exceeded",
                f"Requested {name} exceeds the Project limit.",
                details={"field": name, "requested": value, "limit": project_limit},
            )

    site_project = _site_project(site_profile, project.project_uid)
    if site_project is not None and site_project.resource_limits is not None:
        for name in ("cpu_cores", "gpu_count", "memory_mb", "wall_time_seconds"):
            site_limit = getattr(site_project.resource_limits, name)
            if site_limit is not None and getattr(resources, name) > site_limit:
                raise ConfigurationIssue(
                    "policy.limit-exceeded",
                    f"Requested {name} exceeds the site limit.",
                    details={
                        "field": name,
                        "requested": getattr(resources, name),
                        "limit": site_limit,
                    },
                )
    return resources, tuple(origins)


def _parameter_origins(
    request: RunRequest,
    experiment: ExperimentSpec,
    experiment_ref: object,
) -> tuple[ValueOrigin, ...]:
    overridden = {item.id for item in request.parameters}
    return tuple(
        (
            _request_origin(
                category="parameter",
                name=parameter.id,
                field_path=f"/parameters/{parameter.id}",
                request=request,
            )
            if parameter.id in overridden
            else _specification_origin(
                category="parameter",
                name=parameter.id,
                field_path=f"/parameters/{parameter.id}/default",
                reference=experiment_ref,
            )
        )
        for parameter in experiment.parameters
    )


def _seed_origins(
    request: RunRequest,
    experiment: ExperimentSpec,
    experiment_ref: object,
) -> tuple[ValueOrigin, ...]:
    overridden = {item.id for item in request.seeds}
    return tuple(
        (
            _request_origin(
                category="seed",
                name=seed.id,
                field_path=f"/seeds/{seed.id}",
                request=request,
            )
            if seed.id in overridden
            else _specification_origin(
                category="seed",
                name=seed.id,
                field_path=f"/determinism/seeds/{seed.id}",
                reference=experiment_ref,
            )
        )
        for seed in experiment.determinism.seeds
    )


def _execution_origins(
    experiment: ExperimentSpec,
    experiment_ref: object,
) -> tuple[ValueOrigin, ...]:
    names = ["kind", "working_directory"]
    names.append(
        "argv" if isinstance(experiment.execution, ArgvExecution) else "target"
    )
    names.extend(setting.name for setting in experiment.execution.environment)
    return tuple(
        _specification_origin(
            category=(
                "environment"
                if name not in {"kind", "working_directory", "argv", "target"}
                else "execution"
            ),
            name=name,
            field_path=(
                f"/execution/environment/{name}"
                if name not in {"kind", "working_directory", "argv", "target"}
                else f"/execution/{name}"
            ),
            reference=experiment_ref,
        )
        for name in names
    )


def _specification_origin(
    *,
    category: str,
    name: str,
    field_path: str,
    reference: object,
) -> ValueOrigin:
    return ValueOrigin.model_validate(
        {
            "category": category,
            "name": name,
            "source": "experiment",
            "field_path": field_path,
            "explicit": True,
            "source_reference": reference,
        }
    )


def _request_origin(
    *,
    category: str,
    name: str,
    field_path: str,
    request: RunRequest,
) -> ValueOrigin:
    return ValueOrigin.model_validate(
        {
            "category": category,
            "name": name,
            "source": "run-override",
            "field_path": field_path,
            "explicit": True,
            "request_id": request.id,
            "request_idempotency_key": request.idempotency_key,
        }
    )


def _validate_executor_capabilities(
    project: ProjectSpec,
    experiment: ExperimentSpec,
    reports: tuple[CapabilityCheck, ...],
) -> None:
    required_kind = (
        "dvc" if isinstance(experiment.execution, DvcStageExecution) else "local"
    )
    selected = select_executor_policy(project, required_kind)

    by_id = {report.id: report for report in reports}
    generic = "dvc" if required_kind == "dvc" else "local-executor"
    for capability in (generic, *selected.required_capabilities):
        report = by_id.get(capability)
        if report is None or not report.available:
            raise ConfigurationIssue(
                "capability.unavailable",
                f"Required planning capability {capability!r} is unavailable.",
                details={"capability": capability, "executor_id": selected.id},
            )


def select_executor_policy(project: ProjectSpec, kind: str):
    """Select the one Project executor used by planning and composition."""
    candidates = tuple(
        executor
        for executor in project.executors
        if executor.enabled and executor.kind == kind
    )
    if not candidates:
        raise ConfigurationIssue(
            "policy.denied",
            f"The Project does not enable a {kind} executor.",
            details={"executor_kind": kind},
        )
    default = next(
        (item for item in candidates if item.id == project.default_executor_id),
        None,
    )
    if default is not None:
        return default
    if len(candidates) == 1:
        return candidates[0]
    raise ConfigurationIssue(
        "reference.ambiguous",
        f"More than one enabled {kind} executor could satisfy the Run.",
        details={"executor_kind": kind},
    )


def _site_project(
    profile: SiteProfile | None,
    project_uid: str,
) -> ProjectSiteProfile | None:
    if profile is None:
        return None
    return next(
        (project for project in profile.projects if project.project_uid == project_uid),
        None,
    )


def _resolution_traces(
    plan: RunPlan,
    request: RunRequest,
) -> tuple[ResolutionTrace, ...]:
    request_keys = {
        *(("parameter", item.id) for item in request.parameters),
        *(("seed", item.id) for item in request.seeds),
    }
    if request.resources is not None:
        request_keys.update(
            ("resource", name)
            for name in (
                "cpu_cores",
                "gpu_count",
                "memory_mb",
                "wall_time_seconds",
                "scientifically_relevant",
            )
            if getattr(request.resources, name) is not None
        )

    traces: list[ResolutionTrace] = []
    for origin in plan.value_origins:
        key = (origin.category, origin.name)
        run_applicable = origin.category in {"parameter", "seed", "resource"}
        project_applicable = origin.category == "resource"
        traces.append(
            ResolutionTrace(
                category=origin.category,
                name=origin.name,
                selected_source=origin.source,
                layers=(
                    LayerPresence(
                        layer="run-override",
                        status=(
                            "present"
                            if key in request_keys
                            else "absent"
                            if run_applicable
                            else "not-applicable"
                        ),
                        field_path=(origin.field_path if key in request_keys else None),
                    ),
                    LayerPresence(
                        layer="experiment",
                        status="present",
                        field_path=(
                            origin.field_path
                            if origin.source == "experiment"
                            else _experiment_field_path(origin.category, origin.name)
                        ),
                        source_reference=plan.experiment_spec,
                    ),
                    LayerPresence(layer="study-default", status="not-applicable"),
                    LayerPresence(
                        layer="project-default",
                        status="present" if project_applicable else "not-applicable",
                        field_path=(
                            f"/resources/defaults/{origin.name}"
                            if project_applicable
                            else None
                        ),
                        source_reference=(
                            plan.project_spec if project_applicable else None
                        ),
                    ),
                    LayerPresence(layer="built-in-default", status="not-applicable"),
                ),
            )
        )
    return tuple(traces)


def _experiment_field_path(category: str, name: str) -> str:
    if category == "parameter":
        return f"/parameters/{name}/default"
    if category == "seed":
        return f"/determinism/seeds/{name}"
    if category == "environment":
        return f"/execution/environment/{name}"
    if category == "execution":
        return f"/execution/{name}"
    return f"/{category}s/{name}"


def _reject_unknown(
    label: str, actual: dict[str, object], expected: dict[str, object]
) -> None:
    unknown = set(actual) - set(expected)
    if unknown:
        raise ConfigurationIssue(
            "input.invalid",
            f"Unknown {label}: {', '.join(sorted(unknown))}.",
            details={"unknown": ",".join(sorted(unknown))},
        )


def _require_exact(
    label: str, actual: dict[str, object], expected: dict[str, object]
) -> None:
    _reject_unknown(label, actual, expected)
    missing = set(expected) - set(actual)
    if missing:
        raise ConfigurationIssue(
            "capability.unavailable",
            f"Missing {label}: {', '.join(sorted(missing))}.",
            details={"missing": ",".join(sorted(missing))},
        )


def _framework_failure(
    issue: ConfigurationIssue, correlation_id: str
) -> FrameworkFailure:
    return framework_failure(
        issue.code,
        str(issue),
        context=OperationContext(
            correlation_id=correlation_id,
            operation="experiment.plan",
            related=FrameworkErrorRelated(),
        ),
        retry=(
            "after-change"
            if issue.code
            not in {"input.invalid", "input.unknown-field", "input.path-invalid"}
            else "never"
        ),
        effect="none",
        details=issue.details,
    )


__all__ = [
    "ConfigurationIssue",
    "ConfigurationLoader",
    "FrameworkFailure",
    "LayerPresence",
    "LoadedDocument",
    "PlanningContext",
    "PlanningIdentityResolver",
    "PlanningIdentitySnapshot",
    "PortableConfiguration",
    "PreparedRunPlan",
    "ProjectAnchor",
    "ResolvedInputIdentity",
    "ResolutionTrace",
    "RunConfigurationService",
    "SiteConfiguration",
    "select_executor_policy",
]

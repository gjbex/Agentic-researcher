"""Read-only discovery, validation, planning-preview, and evidence services."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from agentic_researcher.application.configuration import (
    ConfigurationIssue,
    ConfigurationLoader,
    RunConfigurationService,
)
from agentic_researcher.application.contracts import (
    ActiveAttemptView,
    CapabilityLimit,
    CurrentExperimentSelector,
    CurrentRunSelector,
    CurrentStudySelector,
    ExperimentPlanRequest,
    ExperimentReadiness,
    ExperimentValidateRequest,
    OwnerSummary,
    PlannedInput,
    ProjectedRunSummary,
    ProjectInspection,
    ProjectInspectRequest,
    ProposedEffect,
    ReadinessFinding,
    RunPlanPreview,
    RunStatusRequest,
    RunStatusView,
    SourceLayer,
    SourceTrace,
    SpecificationValidationReport,
    StudyEvidenceView,
    StudyGetRequest,
    StudyPlanPreview,
    StudyPlanRequest,
    StudyValidateRequest,
)
from agentic_researcher.application.evidence_selection import (
    validate_evidence_selection,
)
from agentic_researcher.domain import (
    ArtifactRef,
    EvidenceSelection,
    ExecutionAttempt,
    ExperimentSpec,
    FrameworkErrorRelated,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunRequest,
    SpecificationMemberRef,
    StudySpec,
    project_run_state,
    specification_ref,
    validate_experiment_membership,
    validate_experiment_policy,
    validate_study_membership,
)
from agentic_researcher.ports.artifacts import ArtifactStorePort
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.queries import (
    ImmutableRecordQueryRepository,
    RunLifecycleQueryRepository,
)
from agentic_researcher.ports.repositories import SpecificationRepository

RecordT = TypeVar("RecordT", bound=BaseModel)


class ConfigurationQueryService:
    """Read and validate a complete Project configuration without side effects."""

    def __init__(
        self,
        loader: ConfigurationLoader,
        *,
        project_selection: str | Path | None,
        exact_specifications: SpecificationRepository | None = None,
        owners: tuple[OwnerSummary, ...] | None = None,
        capabilities: tuple[CapabilityLimit, ...] | None = None,
    ) -> None:
        self._loader = loader
        self._project_selection = project_selection
        self._exact = exact_specifications
        self._owners = owners
        self._capabilities = capabilities

    def inspect(
        self, request: ProjectInspectRequest, *, context: OperationContext
    ) -> ProjectInspection:
        del request
        try:
            anchor = self._loader.discover_project(self._project_selection)
            graph = self._loader.load_graph(anchor)
        except ConfigurationIssue as issue:
            raise _configuration_failure(issue, context) from issue
        project = graph.project.value
        capabilities = self._capabilities or _declared_capabilities(project)
        owners = self._owners or _declared_owners(project)
        readiness = tuple(
            ReadinessFinding(
                code=f"capability.{item.capability}",
                status="ready" if item.admitted else "unavailable",
                message=(
                    f"Capability {item.capability!r} is admitted."
                    if item.admitted
                    else item.limitation
                    or f"Capability {item.capability!r} is unavailable."
                ),
            )
            for item in capabilities
        )
        return ProjectInspection(
            schema_version=1,
            project=specification_ref(project),
            studies=tuple(
                specification_ref(item.study.value, project_uid=project.project_uid)
                for item in graph.studies
            ),
            owners=owners,
            capabilities=capabilities,
            readiness=readiness,
        )

    def validate_study(
        self, request: StudyValidateRequest, *, context: OperationContext
    ) -> SpecificationValidationReport:
        try:
            project, study = self.resolve_study(request.study, context=context)
            validate_study_membership(project, study)
        except ConfigurationIssue as issue:
            if issue.code not in {
                "input.invalid",
                "input.unknown-field",
                "input.path-invalid",
            }:
                raise _configuration_failure(issue, context) from issue
            return SpecificationValidationReport(
                schema_version=1,
                target=request.study,
                valid=False,
                specification=None,
                findings=(_issue_finding(issue),),
            )
        except ValueError as error:
            return SpecificationValidationReport(
                schema_version=1,
                target=request.study,
                valid=False,
                specification=None,
                findings=(_invalid_finding(str(error)),),
            )
        return SpecificationValidationReport(
            schema_version=1,
            target=request.study,
            valid=True,
            specification=specification_ref(study, project_uid=project.project_uid),
            findings=(),
        )

    def validate_experiment(
        self, request: ExperimentValidateRequest, *, context: OperationContext
    ) -> SpecificationValidationReport:
        try:
            project, study, experiment = self.resolve_experiment(
                request.experiment, context=context
            )
            validate_study_membership(project, study)
            validate_experiment_membership(study, experiment)
            validate_experiment_policy(project, experiment)
        except ConfigurationIssue as issue:
            if issue.code not in {
                "input.invalid",
                "input.unknown-field",
                "input.path-invalid",
            }:
                raise _configuration_failure(issue, context) from issue
            return SpecificationValidationReport(
                schema_version=1,
                target=request.experiment,
                valid=False,
                specification=None,
                findings=(_issue_finding(issue),),
            )
        except ValueError as error:
            return SpecificationValidationReport(
                schema_version=1,
                target=request.experiment,
                valid=False,
                specification=None,
                findings=(_invalid_finding(str(error)),),
            )
        return SpecificationValidationReport(
            schema_version=1,
            target=request.experiment,
            valid=True,
            specification=specification_ref(
                experiment, project_uid=project.project_uid
            ),
            findings=(),
        )

    def plan_study(
        self, request: StudyPlanRequest, *, context: OperationContext
    ) -> StudyPlanPreview:
        project, study = self.resolve_study(request.study, context=context)
        study_ref = specification_ref(study, project_uid=project.project_uid)
        dependency_order = _dependency_order(study)
        experiments: list[ExperimentReadiness] = []
        findings: list[ReadinessFinding] = []
        for experiment_id in dependency_order:
            try:
                document = self._loader.load_experiment(
                    self._loader.discover_project(self._project_selection),
                    study_id=study.id,
                    experiment_id=experiment_id,
                )
                experiment = document.value
                validate_experiment_membership(study, experiment)
                validate_experiment_policy(project, experiment)
                experiments.append(
                    ExperimentReadiness(
                        experiment_id=experiment_id,
                        specification=specification_ref(
                            experiment, project_uid=project.project_uid
                        ),
                        findings=(),
                    )
                )
            except (ConfigurationIssue, ValueError) as error:
                finding = _invalid_finding(str(error), code="experiment.invalid")
                experiments.append(
                    ExperimentReadiness(
                        experiment_id=experiment_id,
                        specification=None,
                        findings=(finding,),
                    )
                )
                findings.append(finding)
        requirements = tuple(
            SpecificationMemberRef(
                owner=study_ref,
                kind="evidence-requirement",
                member_id=item.id,
            )
            for item in study.evidence_requirements
        )
        return StudyPlanPreview(
            schema_version=1,
            study=study_ref,
            dependency_order=dependency_order,
            claim_requirements=requirements,
            experiments=tuple(experiments),
            findings=tuple(findings),
        )

    def resolve_study(self, selector, *, context: OperationContext):
        anchor = self._loader.discover_project(self._project_selection)
        project = self._loader.load_project(anchor).value
        if isinstance(selector, CurrentStudySelector):
            study = self._loader.load_study(anchor, study_id=selector.study_id).value
        else:
            _require_project(
                selector.reference.project_uid, project.project_uid, context
            )
            try:
                current = self._loader.load_study(
                    anchor, study_id=selector.reference.study_id
                ).value
            except ConfigurationIssue as issue:
                if issue.code != "reference.not-found":
                    raise
                current = None
            study = (
                current
                if current is not None
                and specification_ref(current, project_uid=project.project_uid)
                == selector.reference
                else self._read_exact(selector.reference, StudySpec, context)
            )
        if study.id != (
            selector.study_id
            if isinstance(selector, CurrentStudySelector)
            else selector.reference.study_id
        ):
            raise _failure(
                "reference.stale",
                "The selected Study identity does not match its content.",
                context,
            )
        return project, study

    def resolve_experiment(self, selector, *, context: OperationContext):
        anchor = self._loader.discover_project(self._project_selection)
        project = self._loader.load_project(anchor).value
        if isinstance(selector, CurrentExperimentSelector):
            study = self._loader.load_study(anchor, study_id=selector.study_id).value
            experiment = self._loader.load_experiment(
                anchor,
                study_id=selector.study_id,
                experiment_id=selector.experiment_id,
            ).value
        else:
            reference = selector.reference
            _require_project(reference.project_uid, project.project_uid, context)
            study = self._loader.load_study(anchor, study_id=reference.study_id).value
            try:
                current = self._loader.load_experiment(
                    anchor,
                    study_id=reference.study_id,
                    experiment_id=reference.experiment_id,
                ).value
            except ConfigurationIssue as issue:
                if issue.code != "reference.not-found":
                    raise
                current = None
            experiment = (
                current
                if current is not None
                and specification_ref(current, project_uid=project.project_uid)
                == reference
                else self._read_exact(reference, ExperimentSpec, context)
            )
        return project, study, experiment

    def _read_exact(self, reference, model_type, context: OperationContext):
        if self._exact is None:
            raise _failure(
                "capability.unavailable",
                "Exact historical specification storage is not configured.",
                context,
            )
        value = self._exact.read(reference, context=context)
        if not isinstance(value, model_type):
            raise _failure(
                "integrity.corrupt-record",
                "The exact specification has an incompatible type.",
                context,
            )
        return value


class ExperimentPlanningService:
    """Project an existing Run resolution path into the public preview DTO."""

    def __init__(
        self,
        configuration: RunConfigurationService,
        loader: ConfigurationLoader,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        capabilities: tuple[CapabilityLimit, ...] = (),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._configuration = configuration
        self._loader = loader
        self._project_selection = project_selection
        self._site_selection = site_selection
        self._capabilities = capabilities
        self._now = now

    def plan(
        self, request: ExperimentPlanRequest, *, context: OperationContext
    ) -> RunPlanPreview:
        if isinstance(request.experiment, CurrentExperimentSelector):
            anchor = self._loader.discover_project(self._project_selection)
            portable = self._loader.load_portable(
                anchor,
                study_id=request.experiment.study_id,
                experiment_id=request.experiment.experiment_id,
            )
            experiment_ref = specification_ref(
                portable.experiment.value,
                project_uid=portable.project.value.project_uid,
            )
        else:
            experiment_ref = request.experiment.reference
        run_request = RunRequest(
            schema_version=1,
            id=context.correlation_id,
            experiment_spec=experiment_ref,
            idempotency_key=f"preview:{context.correlation_id}",
            actor="framework:preview",
            parameters=request.parameters,
            seeds=request.seeds,
            resources=request.resources,
            created_at=self._now(),
        )
        prepared = self._configuration.prepare(
            run_request,
            project_selection=self._project_selection,
            site_selection=self._site_selection,
            plan_id=context.correlation_id,
            created_at=run_request.created_at,
        )
        plan = prepared.plan
        experiment = prepared.context.experiment
        traces = (
            tuple(
                SourceTrace(
                    category=item.category,
                    name=item.name,
                    selected_source=item.selected_source,
                    layers=tuple(
                        SourceLayer(
                            layer=layer.layer,
                            status=layer.status,
                            field_path=layer.field_path,
                            source_reference=layer.source_reference,
                        )
                        for layer in item.layers
                    ),
                )
                for item in prepared.resolution_traces
            )
            if request.source_traces
            else ()
        )
        if plan.execution is None or plan.resources is None:
            raise _failure(
                "state.not-ready",
                "The resolved preview is missing execution or resource values.",
                context,
            )
        capabilities = self._capabilities or tuple(
            CapabilityLimit(
                capability=item.id,
                declared=True,
                admitted=item.available,
                limitation=None if item.available else item.detail,
            )
            for item in plan.capabilities
        )
        approval, approval_reason = _execution_approval(
            prepared.context.project, prepared.context.site_profile
        )
        readiness_items = [
            ReadinessFinding(
                code=(
                    "policy.execute-allowed"
                    if approval == "allow"
                    else "policy.approval-required"
                    if approval == "require-approval"
                    else "policy.denied"
                ),
                status="ready" if approval == "allow" else "blocked",
                message=approval_reason,
                reference=plan.project_spec,
            )
        ]
        if request.record_dirty:
            dirty_supported = (
                experiment.execution.kind == "dvc-stage"
                and prepared.context.project.allow_dirty_dvc_execution
            )
            readiness_items.append(
                ReadinessFinding(
                    code=(
                        "record-dirty.allowed"
                        if dirty_supported
                        else "record-dirty.unsupported"
                    ),
                    status="ready" if dirty_supported else "blocked",
                    message=(
                        "Project policy permits recording the dirty DVC checkout."
                        if dirty_supported
                        else "The selected execution and Project policy do not permit recording a dirty source checkout."
                    ),
                    reference=plan.experiment_spec,
                )
            )
        readiness = tuple(readiness_items)
        return RunPlanPreview(
            schema_version=1,
            project=plan.project_spec,
            study=plan.study_spec,
            experiment=plan.experiment_spec,
            parameters=plan.parameters,
            inputs=tuple(
                PlannedInput(
                    id=item.id,
                    binding=getattr(item, "binding", None),
                    verified=getattr(item, "binding", None) is not None,
                )
                for item in plan.inputs
            ),
            seeds=plan.seeds,
            determinism=experiment.determinism,
            execution=plan.execution,
            resources=plan.resources,
            value_origins=plan.value_origins,
            source_traces=traces,
            code_identity=plan.code_identity,
            dependency_identities=plan.dependency_identities,
            environment_identities=plan.environment_identities,
            expected_outputs=experiment.expected_outputs,
            validation_checks=experiment.validation_checks,
            readiness=readiness,
            capabilities=capabilities,
            proposed_effects=(
                ProposedEffect(
                    kind="delivery-create",
                    owner=prepared.context.project.storage.generated_records_backend,
                    description="Submit durably records the caller intent and generated request before effects.",
                ),
                ProposedEffect(
                    kind="spec-snapshot",
                    owner=prepared.context.project.storage.generated_records_backend,
                    description="Submit freezes exact Project, Study, and Experiment specifications.",
                    references=(
                        plan.project_spec,
                        plan.study_spec,
                        plan.experiment_spec,
                    ),
                ),
                ProposedEffect(
                    kind="record-create",
                    owner=prepared.context.project.storage.generated_records_backend,
                    description="Submit may create immutable Run and evidence records.",
                ),
                ProposedEffect(
                    kind="execute",
                    owner=prepared.context.project.storage.generated_records_backend,
                    description="A later submit may execute this resolved scientific contract.",
                ),
            ),
        )


def _execution_approval(project, site_profile):
    decision = project.approvals.decision_for("execute")
    rule = next(
        (item for item in project.approvals.rules if item.action == "execute"), None
    )
    reason = (
        rule.reason if rule is not None else "The Project approval fallback applies."
    )
    site_project = next(
        (
            item
            for item in (() if site_profile is None else site_profile.projects)
            if item.project_uid == project.project_uid
        ),
        None,
    )
    site_rule = (
        None
        if site_project is None
        else next(
            (item for item in site_project.approval_rules if item.action == "execute"),
            None,
        )
    )
    rank = {"allow": 0, "require-approval": 1, "deny": 2}
    if site_rule is not None and rank[site_rule.decision] > rank[decision]:
        return site_rule.decision, site_rule.reason
    return decision, reason


class EvidenceQueryService:
    """Retrieve Study and Run evidence by exact, verified references."""

    def __init__(
        self,
        records: ImmutableRecordQueryRepository,
        lifecycles: RunLifecycleQueryRepository,
        *,
        project_uid: str,
        artifact_stores: Mapping[str, ArtifactStorePort] | None = None,
    ) -> None:
        self._records = records
        self._lifecycles = lifecycles
        self._project_uid = project_uid
        self._artifact_stores = dict(artifact_stores or {})

    def run_status(
        self, request: RunStatusRequest, *, context: OperationContext
    ) -> RunStatusView:
        run_ref, run = self._resolve_run(request, context)
        _require_project(run.project_spec.project_uid, self._project_uid, context)
        attempts = self._for_run(
            "execution-attempt", ExecutionAttempt, run_ref, context
        )
        manifests = self._for_run(
            "run-evidence-manifest", RunEvidenceManifest, run_ref, context
        )
        events = self._lifecycles.read(run.id, context=context)
        if events and events[0].run != run_ref:
            raise _failure(
                "integrity.corrupt-record",
                "The Run lifecycle names a different exact Run.",
                context,
            )
        state = project_run_state(events) if events else "frozen"
        finalized = tuple(
            (reference, attempt)
            for reference, attempt in attempts
            if attempt.is_finalized
        )
        active = tuple(attempt for _, attempt in attempts if not attempt.is_finalized)
        if events:
            by_reference = dict(attempts)
            final_event = events[-1]
            if state == "failed" and any(
                reference not in by_reference
                or by_reference[reference].state not in {"failed", "cancelled", "lost"}
                for reference in final_event.failed_attempts
            ):
                raise _failure(
                    "integrity.incomplete-inventory",
                    "The failed Run lifecycle does not resolve to unsuccessful finalized attempts.",
                    context,
                )
            if state == "executed" and (
                final_event.successful_attempt not in by_reference
                or by_reference[final_event.successful_attempt].state != "succeeded"
            ):
                raise _failure(
                    "integrity.incomplete-inventory",
                    "The executed Run lifecycle does not resolve to a successful finalized attempt.",
                    context,
                )
        selected = self._selected_snapshot(request, run_ref, run, context)
        findings = list(self._payload_findings(manifests, context))
        if not events:
            findings.append(
                ReadinessFinding(
                    code="lifecycle.missing",
                    status="missing",
                    message="No durable Run lifecycle was available; the immutable Run remains frozen.",
                    reference=run_ref,
                )
            )
        current_attempt = max(active, key=lambda item: item.ordinal) if active else None
        return RunStatusView(
            schema_version=1,
            run=run_ref,
            selection=request.run,
            projected_state=ProjectedRunSummary(run=run_ref, state=state),
            active_attempt=(
                None
                if current_attempt is None
                else ActiveAttemptView(
                    id=current_attempt.id,
                    ordinal=current_attempt.ordinal,
                    state=current_attempt.state,
                )
            ),
            finalized_attempts=tuple(
                reference
                for reference, _ in sorted(finalized, key=lambda item: item[1].ordinal)
            ),
            manifests=tuple(reference for reference, _ in manifests),
            selected_snapshot=selected,
            findings=tuple(findings),
        )

    def study_get(
        self,
        request: StudyGetRequest,
        *,
        study: StudySpec,
        project_uid: str,
        context: OperationContext,
    ) -> StudyEvidenceView:
        study_ref = specification_ref(study, project_uid=project_uid)
        declarations = _study_declarations(study_ref, study)
        run_items = tuple(
            item
            for item in self._records.find("run", Run, context=context)
            if item[1].study_spec == study_ref
        )
        projected: list[ProjectedRunSummary] = []
        available: list[EvidenceSelection] = []
        findings: list[ReadinessFinding] = []
        for run_ref, run in run_items:
            events = self._lifecycles.read(run.id, context=context)
            state = project_run_state(events) if events else "frozen"
            projected.append(ProjectedRunSummary(run=run_ref, state=state))
            attempts = self._for_run(
                "execution-attempt", ExecutionAttempt, run_ref, context
            )
            manifests = self._for_run(
                "run-evidence-manifest", RunEvidenceManifest, run_ref, context
            )
            attempt_by_ref = dict(attempts)
            for manifest_ref, manifest in manifests:
                for attempt_ref in manifest.attempts:
                    if attempt_ref in attempt_by_ref:
                        available.append(
                            EvidenceSelection(
                                schema_version=1,
                                run=run_ref,
                                attempt=attempt_ref,
                                manifest=manifest_ref,
                            )
                        )
            findings.extend(self._payload_findings(manifests, context))
        selected = tuple(request.evidence) if request.evidence else tuple(available)
        for selection in selected:
            if selection.run not in {item[0] for item in run_items}:
                raise _failure(
                    "reference.stale",
                    "Selected evidence does not belong to the selected exact Study.",
                    context,
                )
            self._verify_selection(selection, context)
        run_experiments = {item[1].experiment_spec.experiment_id for item in run_items}
        for planned in study.planned_experiments:
            if planned.id not in run_experiments:
                findings.append(
                    ReadinessFinding(
                        code="evidence.missing",
                        status="missing",
                        message=f"No Run evidence exists for planned Experiment {planned.id!r}.",
                        reference=SpecificationMemberRef(
                            owner=study_ref,
                            kind="planned-experiment",
                            member_id=planned.id,
                        ),
                    )
                )
        return StudyEvidenceView(
            schema_version=1,
            study=study_ref,
            declarations=declarations,
            evidence=selected,
            projected_runs=tuple(projected),
            missing=tuple(findings),
        )

    def _resolve_run(self, request: RunStatusRequest, context: OperationContext):
        if isinstance(request.run, CurrentRunSelector):
            matches = self._records.find(
                "run", Run, record_id=request.run.run_id, context=context
            )
            if not matches:
                raise _failure(
                    "reference.not-found", "The requested Run does not exist.", context
                )
            if len(matches) != 1:
                raise _failure(
                    "reference.ambiguous", "The Run selector is ambiguous.", context
                )
            return matches[0]
        return request.run.reference, self._read_exact(
            request.run.reference, Run, context
        )

    def _read_exact(self, reference: RecordRef, model_type, context):
        matches = self._records.find(
            reference.kind, model_type, record_id=reference.id, context=context
        )
        if not matches:
            raise _failure(
                "reference.not-found", "The exact record does not exist.", context
            )
        actual_ref, record = matches[0]
        if actual_ref != reference:
            raise _failure(
                "reference.stale", "The exact record reference is stale.", context
            )
        return record

    def _for_run(self, kind, model_type, run_ref, context):
        return tuple(
            item
            for item in self._records.find(kind, model_type, context=context)
            if item[1].run == run_ref
        )

    def _selected_snapshot(self, request, run_ref, run, context):
        if (request.attempt is None) != (request.manifest is None):
            raise _failure(
                "input.invalid",
                "Exact status selection requires both attempt and manifest references.",
                context,
            )
        if request.attempt is None:
            return None
        selection = EvidenceSelection(
            schema_version=1,
            run=run_ref,
            attempt=request.attempt,
            manifest=request.manifest,
        )
        attempt = self._read_exact(request.attempt, ExecutionAttempt, context)
        manifest = self._read_exact(request.manifest, RunEvidenceManifest, context)
        try:
            validate_evidence_selection(
                selection, run=run, manifest=manifest, attempt=attempt
            )
        except ValueError as error:
            raise _failure(
                "integrity.incomplete-inventory",
                f"The selected evidence is incompatible: {error}",
                context,
            ) from error
        return selection

    def _verify_selection(self, selection, context):
        run = self._read_exact(selection.run, Run, context)
        attempt = self._read_exact(selection.attempt, ExecutionAttempt, context)
        manifest = self._read_exact(selection.manifest, RunEvidenceManifest, context)
        try:
            validate_evidence_selection(
                selection, run=run, manifest=manifest, attempt=attempt
            )
        except ValueError as error:
            raise _failure(
                "integrity.incomplete-inventory",
                f"The selected evidence is incompatible: {error}",
                context,
            ) from error

    def _payload_findings(self, manifests, context):
        findings: list[ReadinessFinding] = []
        seen: set[RecordRef] = set()
        for _, manifest in manifests:
            for reference in manifest.artifacts:
                if reference in seen:
                    continue
                seen.add(reference)
                try:
                    artifact = self._read_exact(reference, ArtifactRef, context)
                except FrameworkFailure as error:
                    if error.code not in {"reference.not-found", "reference.stale"}:
                        raise
                    findings.append(
                        ReadinessFinding(
                            code="payload.record-missing",
                            status="missing",
                            message="An artifact record named by the manifest is unavailable.",
                            reference=reference,
                        )
                    )
                    continue
                store = self._artifact_stores.get(artifact.owning_backend)
                if store is None:
                    findings.append(
                        ReadinessFinding(
                            code="payload.owner-unavailable",
                            status="unavailable",
                            message=f"Artifact owner {artifact.owning_backend!r} is not available for payload verification.",
                            reference=reference,
                        )
                    )
                    continue
                try:
                    store.verify(artifact, context=context)
                except FrameworkFailure as error:
                    if error.code not in {
                        "reference.not-found",
                        "storage.unavailable",
                    }:
                        raise
                    findings.append(
                        ReadinessFinding(
                            code="payload.unavailable",
                            status="unavailable",
                            message="The exact artifact payload is currently unavailable.",
                            reference=reference,
                        )
                    )
        return tuple(findings)


class StudyQueryService:
    """Resolve a Study selector and return its declaration/evidence view."""

    def __init__(
        self,
        configuration: ConfigurationQueryService,
        evidence: EvidenceQueryService,
    ) -> None:
        self._configuration = configuration
        self._evidence = evidence

    def get(
        self, request: StudyGetRequest, *, context: OperationContext
    ) -> StudyEvidenceView:
        project, study = self._configuration.resolve_study(
            request.study, context=context
        )
        validate_study_membership(project, study)
        return self._evidence.study_get(
            request,
            study=study,
            project_uid=project.project_uid,
            context=context,
        )


def _dependency_order(study: StudySpec) -> tuple[str, ...]:
    dependencies = {item.id: set(item.depends_on) for item in study.planned_experiments}
    order: list[str] = []
    while dependencies:
        ready = sorted(name for name, needed in dependencies.items() if not needed)
        if not ready:
            raise ValueError("Study Experiment dependencies contain a cycle")
        for name in ready:
            order.append(name)
            del dependencies[name]
        for needed in dependencies.values():
            needed.difference_update(ready)
    return tuple(order)


def _study_declarations(study_ref, study: StudySpec):
    groups = (
        ("claim", study.claims),
        ("dataset", study.datasets),
        ("planned-experiment", study.planned_experiments),
        ("evidence-requirement", study.evidence_requirements),
        ("study-link", study.links),
    )
    return tuple(
        SpecificationMemberRef(owner=study_ref, kind=kind, member_id=item.id)
        for kind, values in groups
        for item in values
    )


def _declared_capabilities(project) -> tuple[CapabilityLimit, ...]:
    declared = sorted(
        {
            capability
            for adapter in project.adapters
            for capability in adapter.capabilities
        }
    )
    return tuple(
        CapabilityLimit(
            capability=capability,
            declared=True,
            admitted=False,
            limitation="Declared by Project configuration; runtime admission was not requested.",
        )
        for capability in declared
    )


def _declared_owners(project) -> tuple[OwnerSummary, ...]:
    adapters = {item.id: item for item in project.adapters}
    records = project.storage.generated_records_backend
    values = [
        OwnerSummary(role="specifications", backend_id=records, writable=True),
        OwnerSummary(role="generated-records", backend_id=records, writable=True),
    ]
    values.extend(
        OwnerSummary(
            role="artifacts",
            backend_id=backend.id,
            writable=adapters[backend.adapter_id].enabled,
        )
        for backend in project.storage.backends
    )
    values.extend(
        OwnerSummary(
            role="native-evidence",
            backend_id=backend.id,
            writable=adapters[backend.adapter_id].enabled,
        )
        for backend in project.storage.backends
        if "pipeline" in adapters[backend.adapter_id].capabilities
    )
    return tuple(values)


def _issue_finding(issue: ConfigurationIssue) -> ReadinessFinding:
    return ReadinessFinding(code=issue.code, status="invalid", message=str(issue))


def _invalid_finding(message: str, *, code: str = "input.invalid") -> ReadinessFinding:
    return ReadinessFinding(code=code, status="invalid", message=message)


def _configuration_failure(issue: ConfigurationIssue, context: OperationContext):
    return framework_failure(
        issue.code,
        str(issue),
        context=context,
        retry="after-change",
        effect="none",
        details=issue.details,
    )


def _failure(code, message, context):
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change"
        if code.startswith(("reference.", "capability."))
        else "never",
        effect="none",
    )


def _require_project(actual: str, expected: str, context: OperationContext) -> None:
    if actual != expected:
        raise framework_failure(
            "reference.stale",
            "The selector belongs to a different Project.",
            context=OperationContext(
                operation=context.operation,
                correlation_id=context.correlation_id,
                related=FrameworkErrorRelated(),
            ),
            retry="never",
            effect="none",
        )


__all__ = [
    "ConfigurationQueryService",
    "EvidenceQueryService",
    "ExperimentPlanningService",
    "StudyQueryService",
]

"""Exact-source preview and durable orchestration for linked reproductions."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from agentic_researcher.application.contracts import (
    ExperimentPlanRequest,
    ProposedEffect,
    ReadinessFinding,
    ReproductionPreview,
    RunCompareRequest,
    RunComparisonResult,
    RunPlanPreview,
    RunReproduceRequest,
    RunReproductionResult,
    RunSubmissionResult,
    semantic_intent_projection,
)
from agentic_researcher.application.evidence_selection import (
    validate_evidence_selection,
    validate_reproduction_source,
)
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    EvidenceSelection,
    ExecutionAttempt,
    ExperimentSpec,
    Observation,
    ProjectSpec,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunParameterSelection,
    RunRequest,
    RunResourceOverride,
    RunSeedSelection,
    SiteProfileProvenance,
    StudySpec,
    ValidationResult,
    canonical_bytes,
    canonical_digest,
    validate_run_evidence_manifest,
)
from agentic_researcher.ports.artifacts import ArtifactStorePort
from agentic_researcher.ports.deliveries import DeliveryDescriptor, DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.repositories import (
    ImmutableRecordRepository,
    SpecificationRepository,
)


class ReproductionPlanningService(Protocol):
    def plan(
        self, request: ExperimentPlanRequest, *, context: OperationContext
    ) -> RunPlanPreview: ...


class ReproductionExecutionService(Protocol):
    def execute_reproduction(
        self,
        request: RunRequest,
        *,
        reproduction_source: EvidenceSelection,
        project_selection: str | Path | None,
        site_selection: str | Path | None,
    ): ...


class ReproductionComparisonService(Protocol):
    def compare(
        self, request: RunCompareRequest, *, context: OperationContext
    ) -> RunComparisonResult: ...


class RunReproductionService:
    """Create one distinct linked Run from verified immutable source evidence."""

    def __init__(
        self,
        *,
        planning: ReproductionPlanningService,
        runs: ReproductionExecutionService,
        comparisons: ReproductionComparisonService,
        records: ImmutableRecordRepository,
        specifications: SpecificationRepository,
        artifact_stores: Mapping[str, ArtifactStorePort],
        deliveries: DeliveryRepository,
        project_uid: str,
        project_selection: str | Path | None,
        site_selection: str | Path | None,
        site_profile: SiteProfileProvenance | None,
        generated_records_owner: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        uuid_factory: Callable[[], object] = uuid.uuid4,
    ) -> None:
        self._planning = planning
        self._runs = runs
        self._comparisons = comparisons
        self._records = records
        self._specifications = specifications
        self._artifact_stores = dict(artifact_stores)
        self._deliveries = deliveries
        self._project_uid = project_uid
        self._project_selection = project_selection
        self._site_selection = site_selection
        self._site_profile = site_profile
        self._generated_records_owner = generated_records_owner
        self._clock = clock
        self._uuid_factory = uuid_factory

    def preview(
        self, request: RunReproduceRequest, *, context: OperationContext
    ) -> ReproductionPreview:
        """Verify exact source readiness without reserving or executing anything."""
        source, _manifest, _attempt = self._source(request.source, context)
        plan = self._plan(source, context)
        findings = self._identity_findings(
            source,
            plan,
            allow_environment_change=request.allow_environment_change,
        )
        return ReproductionPreview(
            schema_version=1,
            source=request.source,
            plan=self._reproduction_effects(plan, request.source),
            allow_environment_change=request.allow_environment_change,
            identity_findings=findings,
        )

    def reproduce(
        self, request: RunReproduceRequest, *, context: OperationContext
    ) -> RunReproductionResult:
        """Execute, compare, and durably replay one semantic reproduction request."""
        if request.preview:
            raise framework_failure(
                "input.invalid",
                "A reproduction preview cannot be submitted for execution.",
                context=context,
                retry="never",
                effect="none",
            )
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation=RunReproduceRequest.operation,
            idempotency_key=request.idempotency_key,
            reconciliation_operation=RunReproduceRequest.operation,
        )
        projection = semantic_intent_projection(request)
        intent_payload = canonical_bytes(projection).decode()
        intent_digest = canonical_digest(projection)
        with self._deliveries.hold(context=delivery_context):
            descriptor = self._deliveries.read(context=delivery_context)
            if descriptor is not None:
                self._require_same_intent(
                    descriptor,
                    intent_digest=intent_digest,
                    intent_payload=intent_payload,
                    context=delivery_context,
                )

            source, manifest, attempt = self._source(request.source, delivery_context)
            plan = self._plan(source, delivery_context)
            findings = self._identity_findings(
                source,
                plan,
                allow_environment_change=request.allow_environment_change,
            )
            self._require_ready(findings, delivery_context)

            if descriptor is None:
                run_request = self._run_request(
                    request, source, intent_digest=intent_digest
                )
                descriptor = self._create_delivery(
                    request,
                    source,
                    run_request,
                    intent_digest=intent_digest,
                    intent_payload=intent_payload,
                    context=delivery_context,
                )
            else:
                run_request = self._stored_request(descriptor, delivery_context)

            executed = self._runs.execute_reproduction(
                run_request,
                reproduction_source=request.source,
                project_selection=self._project_selection,
                site_selection=self._site_selection,
            )
            reproduced = _submission_result(executed)
            reproduced_run = self._records.read(
                reproduced.selection.run, Run, context=delivery_context
            )
            try:
                validate_reproduction_source(reproduced_run, source, manifest, attempt)
            except ValueError as error:
                raise framework_failure(
                    "integrity.corrupt-record",
                    f"The reproduced Run has invalid source linkage: {error}",
                    context=delivery_context,
                    retry="never",
                    effect="partial",
                ) from error
            self._require_reproduced_contract(
                source,
                reproduced_run,
                allow_environment_change=request.allow_environment_change,
                context=delivery_context,
            )

            comparison = None
            if reproduced.outcome != "invocation-unsuccessful":
                comparison = self._comparisons.compare(
                    RunCompareRequest(
                        schema_version=1,
                        left=request.source,
                        right=reproduced.selection,
                        actor=request.actor,
                        idempotency_key=_child_key(intent_digest, "comparison"),
                    ),
                    context=delivery_context,
                )
            result = RunReproductionResult(
                schema_version=1,
                source=request.source,
                reproduced=reproduced,
                comparison=comparison,
                environment_changes=_environment_changes(source, reproduced_run),
            )
            if descriptor.state == "completed":
                stored = self._stored_result(descriptor, delivery_context)
                if stored != result:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "Replayed reproduction evidence differs from the durable result.",
                        context=delivery_context,
                        retry="never",
                        effect="none",
                    )
                return stored
            self._deliveries.complete(
                descriptor,
                result_digest=canonical_digest(result),
                result_payload=canonical_bytes(result).decode(),
                context=delivery_context,
            )
            return result

    def _source(self, selection: EvidenceSelection, context: OperationContext):
        run = self._records.read(selection.run, Run, context=context)
        manifest = self._records.read(
            selection.manifest, RunEvidenceManifest, context=context
        )
        attempt = self._records.read(
            selection.attempt, ExecutionAttempt, context=context
        )
        try:
            validate_evidence_selection(
                selection,
                run=run,
                manifest=manifest,
                attempt=attempt,
                require_succeeded=True,
            )
            attempts = tuple(
                self._records.read(ref, ExecutionAttempt, context=context)
                for ref in manifest.attempts
            )
            observations = tuple(
                self._records.read(ref, Observation, context=context)
                for ref in manifest.observations
            )
            results = tuple(
                self._records.read(ref, ValidationResult, context=context)
                for ref in manifest.validation_results
            )
            comparisons = tuple(
                self._records.read(ref, Comparison, context=context)
                for ref in manifest.comparisons
            )
            artifacts = tuple(
                self._records.read(ref, ArtifactRef, context=context)
                for ref in manifest.artifacts
            )
            predecessor = (
                None
                if manifest.predecessor is None
                else self._records.read(
                    manifest.predecessor, RunEvidenceManifest, context=context
                )
            )
            validate_run_evidence_manifest(
                run,
                manifest,
                attempts=attempts,
                observations=observations,
                validation_results=results,
                comparisons=comparisons,
                artifacts=artifacts,
                predecessor=predecessor,
            )
        except ValueError as error:
            raise framework_failure(
                "integrity.incomplete-inventory",
                f"The reproduction source evidence is invalid: {error}",
                context=context,
                retry="never",
                effect="none",
            ) from error
        for artifact in artifacts:
            store = self._artifact_stores.get(artifact.owning_backend)
            if store is None:
                raise framework_failure(
                    "capability.unavailable",
                    "A source artifact owner is unavailable for reproduction.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"backend_id": artifact.owning_backend},
                )
            store.verify(artifact, context=context)
        self._historical_specs(run, context)
        return run, manifest, attempt

    def _historical_specs(self, source: Run, context: OperationContext) -> None:
        expected = (
            (source.project_spec, ProjectSpec),
            (source.study_spec, StudySpec),
            (source.experiment_spec, ExperimentSpec),
        )
        for reference, model_type in expected:
            value = self._specifications.read(reference, context=context)
            if not isinstance(value, model_type):
                raise framework_failure(
                    "integrity.corrupt-record",
                    "Historical reproduction specification has the wrong type.",
                    context=context,
                    retry="never",
                    effect="none",
                )

    def _plan(self, source: Run, context: OperationContext) -> RunPlanPreview:
        request = ExperimentPlanRequest(
            schema_version=1,
            experiment={"kind": "exact", "reference": source.experiment_spec},
            parameters=tuple(
                RunParameterSelection(id=item.id, value=item.value)
                for item in source.parameters
            ),
            seeds=tuple(
                RunSeedSelection(id=item.id, value=item.value)
                for item in source.determinism.seeds
            ),
            resources=RunResourceOverride.model_validate(
                source.resources.model_dump(mode="python")
            ),
            record_dirty=source.code_identity.dirty,
        )
        plan = self._planning.plan(request, context=context)
        if (
            plan.project != source.project_spec
            or plan.study != source.study_spec
            or plan.experiment != source.experiment_spec
        ):
            raise framework_failure(
                "reference.stale",
                "The prepared baseline does not match the source Run specifications.",
                context=context,
                retry="after-change",
                effect="none",
            )
        return plan

    def _identity_findings(
        self,
        source: Run,
        plan: RunPlanPreview,
        *,
        allow_environment_change: bool,
    ) -> tuple[ReadinessFinding, ...]:
        scientific_equal = (
            plan.parameters == source.parameters
            and tuple(item.id for item in plan.inputs)
            == tuple(item.id for item in source.inputs)
            and tuple(item.binding for item in plan.inputs)
            == tuple(getattr(item, "binding", None) for item in source.inputs)
            and all(item.verified for item in plan.inputs)
            and plan.seeds == source.determinism.seeds
            and plan.determinism == source.determinism
            and plan.execution == source.execution
            and plan.resources == source.resources
            and plan.expected_outputs == source.expected_outputs
            and plan.validation_checks == source.validation_checks
        )
        environment_equal = plan.environment_identities == source.environment_identities
        # The preview exposes all executor limits in plan.capabilities. The
        # required subset is a Project/Site admission concern re-evaluated by
        # RunApplication before launch; optional unavailable limits are not an
        # identity mismatch.
        capability_ready = True
        return (
            _finding(
                "reproduction.exact-source",
                True,
                "Exact source evidence, historical specifications, and payloads verified.",
                source.exact_ref(),
            ),
            _finding(
                "reproduction.scientific-contract",
                scientific_equal,
                "Scientific values, inputs, execution, resources, outputs, and checks match the source Run.",
                source.exact_ref(),
            ),
            _finding(
                "reproduction.code",
                plan.code_identity == source.code_identity,
                "Prepared code identity matches the source Run.",
                source.exact_ref(),
            ),
            _finding(
                "reproduction.executable-dependencies",
                plan.dependency_identities == source.dependency_identities,
                "Control-plane, executable, and dependency identities match the source Run.",
                source.exact_ref(),
            ),
            _finding(
                "reproduction.site-profile",
                self._site_profile == source.site_profile,
                "Prepared redacted Site-profile identity matches the source Run.",
                source.exact_ref(),
            ),
            ReadinessFinding(
                code=(
                    "reproduction.environment"
                    if environment_equal
                    else "reproduction.environment-change-approved"
                    if allow_environment_change
                    else "reproduction.environment-change"
                ),
                status="ready"
                if environment_equal or allow_environment_change
                else "blocked",
                message=(
                    "Runtime environment identities match the source Run."
                    if environment_equal
                    else "The requested opt-in permits the observed runtime environment identity change."
                    if allow_environment_change
                    else "Runtime environment identities differ; execution requires --allow-environment-change."
                ),
                reference=source.exact_ref(),
            ),
            _finding(
                "reproduction.capabilities",
                capability_ready,
                "Capability limits were resolved; required-capability admission is re-evaluated before launch.",
                source.exact_ref(),
            ),
        )

    @staticmethod
    def _require_ready(
        findings: tuple[ReadinessFinding, ...], context: OperationContext
    ) -> None:
        blocked = tuple(item.code for item in findings if item.status != "ready")
        if blocked:
            raise framework_failure(
                "capability.incompatible",
                "The prepared baseline cannot reproduce the exact source Run.",
                context=context,
                retry="after-change",
                effect="none",
                details={"blocked": ",".join(blocked)},
            )

    def _run_request(
        self,
        request: RunReproduceRequest,
        source: Run,
        *,
        intent_digest: str,
    ) -> RunRequest:
        return RunRequest(
            schema_version=1,
            id=str(self._uuid_factory()),
            experiment_spec=source.experiment_spec,
            idempotency_key=_child_key(intent_digest, "execution"),
            actor=request.actor,
            parameters=tuple(
                RunParameterSelection(id=item.id, value=item.value)
                for item in source.parameters
            ),
            seeds=tuple(
                RunSeedSelection(id=item.id, value=item.value)
                for item in source.determinism.seeds
            ),
            resources=RunResourceOverride.model_validate(
                source.resources.model_dump(mode="python")
            ),
            created_at=self._clock(),
        )

    def _create_delivery(
        self,
        request: RunReproduceRequest,
        source: Run,
        run_request: RunRequest,
        *,
        intent_digest: str,
        intent_payload: str,
        context: OperationContext,
    ) -> DeliveryDescriptor:
        descriptor = DeliveryDescriptor(
            schema_version=1,
            project_uid=self._project_uid,
            operation=RunReproduceRequest.operation,
            idempotency_key=request.idempotency_key,
            intent_digest=intent_digest,
            intent_payload=intent_payload,
            resolved_targets=(
                request.source.run,
                request.source.manifest,
                request.source.attempt,
                source.project_spec,
                source.study_spec,
                source.experiment_spec,
            ),
            request_digest=canonical_digest(run_request),
            request_payload=canonical_bytes(run_request).decode(),
            state="in-progress",
            revision=1,
        )
        return self._deliveries.create(descriptor, context=context)

    def _require_same_intent(
        self,
        descriptor: DeliveryDescriptor,
        *,
        intent_digest: str,
        intent_payload: str,
        context: OperationContext,
    ) -> None:
        if descriptor.project_uid != self._project_uid or (
            descriptor.intent_digest != intent_digest
            or descriptor.intent_payload != intent_payload
        ):
            raise framework_failure(
                "conflict.idempotency",
                "This reproduction delivery key is already bound to different caller intent.",
                context=context,
                retry="never",
                effect="none",
            )

    @staticmethod
    def _stored_request(
        descriptor: DeliveryDescriptor, context: OperationContext
    ) -> RunRequest:
        try:
            request = RunRequest.model_validate_json(descriptor.request_payload)
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable reproduction Run request is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if (
            canonical_digest(request) != descriptor.request_digest
            or request.experiment_spec not in descriptor.resolved_targets
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The durable reproduction request differs from its exact targets.",
                context=context,
                retry="never",
                effect="none",
            )
        return request

    @staticmethod
    def _stored_result(
        descriptor: DeliveryDescriptor, context: OperationContext
    ) -> RunReproductionResult:
        assert descriptor.result_payload is not None
        assert descriptor.result_digest is not None
        try:
            result = RunReproductionResult.model_validate_json(
                descriptor.result_payload
            )
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable reproduction result is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if canonical_digest(result) != descriptor.result_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The durable reproduction result digest does not match its payload.",
                context=context,
                retry="never",
                effect="none",
            )
        return result

    def _reproduction_effects(
        self, plan: RunPlanPreview, source: EvidenceSelection
    ) -> RunPlanPreview:
        references = (source.run, source.manifest, source.attempt)
        return plan.model_copy(
            update={
                "proposed_effects": (
                    ProposedEffect(
                        kind="delivery-create",
                        owner=self._generated_records_owner,
                        description="Reproduction records caller intent and the derived exact Run request.",
                        references=references,
                    ),
                    ProposedEffect(
                        kind="spec-snapshot",
                        owner=self._generated_records_owner,
                        description="Reproduction re-verifies the source Run's immutable specification snapshots.",
                        references=(plan.project, plan.study, plan.experiment),
                    ),
                    ProposedEffect(
                        kind="record-create",
                        owner=self._generated_records_owner,
                        description="Reproduction creates a distinct linked Run, evidence, Comparison, and successor manifests.",
                        references=references,
                    ),
                    ProposedEffect(
                        kind="execute",
                        owner=self._generated_records_owner,
                        description="Reproduction executes the unchanged scientific contract on the admitted prepared baseline.",
                        references=references,
                    ),
                )
            }
        )

    @staticmethod
    def _require_reproduced_contract(
        source: Run,
        reproduced: Run,
        *,
        allow_environment_change: bool,
        context: OperationContext,
    ) -> None:
        fields = (
            "project_spec",
            "study_spec",
            "experiment_spec",
            "parameters",
            "inputs",
            "determinism",
            "execution",
            "resources",
            "code_identity",
            "dependency_identities",
            "site_profile",
            "expected_outputs",
            "validation_checks",
        )
        if any(getattr(source, name) != getattr(reproduced, name) for name in fields):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The reproduced Run changed the source scientific or executable contract.",
                context=context,
                retry="never",
                effect="partial",
            )
        if (
            not allow_environment_change
            and source.environment_identities != reproduced.environment_identities
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The reproduced Run changed environment identity without approval.",
                context=context,
                retry="never",
                effect="partial",
            )


def _finding(
    code: str, ready: bool, message: str, reference: RecordRef
) -> ReadinessFinding:
    return ReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        reference=reference,
    )


def _child_key(intent_digest: str, effect: str) -> str:
    digest = canonical_digest(("run-reproduction-v1", intent_digest, effect))
    return f"reproduction-{effect}-{digest.removeprefix('sha256:')}"


def _submission_result(result) -> RunSubmissionResult:
    if result.attempt_state != "succeeded":
        outcome = "invocation-unsuccessful"
    elif result.validation.all_required_passed:
        outcome = "satisfied"
    else:
        outcome = "checks-unsatisfied"
    attempt = result.attempts[-1]
    return RunSubmissionResult(
        schema_version=1,
        selection=EvidenceSelection(
            schema_version=1,
            run=result.run,
            manifest=result.evidence_manifest,
            attempt=attempt,
        ),
        outcome=outcome,
        run_state=result.run_state,
        findings=tuple(
            ReadinessFinding(
                code="execution.warning",
                status=(
                    "unavailable" if outcome == "invocation-unsuccessful" else "invalid"
                ),
                message=warning,
                reference=attempt,
            )
            for warning in result.warnings
        ),
    )


def _environment_changes(source: Run, reproduced: Run) -> tuple[ReadinessFinding, ...]:
    if source.environment_identities == reproduced.environment_identities:
        return ()
    return (
        ReadinessFinding(
            code="reproduction.environment-changed",
            status="ready",
            message="The reproduced Run records an explicitly approved runtime environment identity change.",
            reference=reproduced.exact_ref(),
        ),
    )


__all__ = [
    "ReproductionComparisonService",
    "ReproductionExecutionService",
    "ReproductionPlanningService",
    "RunReproductionService",
]

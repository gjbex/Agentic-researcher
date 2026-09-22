"""Semantic preview and durable delivery for Run submission."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.contracts import (
    ExperimentPlanRequest,
    ReadinessFinding,
    RunPlanPreview,
    RunSubmissionResult,
    RunSubmitIntent,
    semantic_intent_projection,
)
from agentic_researcher.application.discovery import (
    ConfigurationQueryService,
    ExperimentPlanningService,
)
from agentic_researcher.application.runs import RunResult
from agentic_researcher.domain import (
    EvidenceSelection,
    ExperimentSpecificationRef,
    RunRequest,
    canonical_bytes,
    canonical_digest,
    specification_ref,
    validate_experiment_membership,
    validate_experiment_policy,
    validate_study_membership,
)
from agentic_researcher.ports.deliveries import (
    DeliveryDescriptor,
    DeliveryRepository,
)
from agentic_researcher.ports.errors import (
    OperationContext,
    framework_failure,
)


class RunExecutionService(Protocol):
    """The existing durable Run executor used after delivery admission."""

    def execute_run(self, request: RunRequest, **selections: object) -> RunResult: ...


class RunSubmissionService:
    """Prepare previews and deliver semantically idempotent Run submissions."""

    def __init__(
        self,
        *,
        configuration: ConfigurationQueryService,
        planning: ExperimentPlanningService,
        runs: RunExecutionService,
        deliveries: DeliveryRepository,
        project_uid: str,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        expected_experiment: ExperimentSpecificationRef | None = None,
        record_dirty: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        uuid_factory: Callable[[], object] = uuid.uuid4,
    ) -> None:
        self._configuration = configuration
        self._planning = planning
        self._runs = runs
        self._deliveries = deliveries
        self._project_uid = project_uid
        self._project_selection = project_selection
        self._site_selection = site_selection
        self._expected_experiment = expected_experiment
        self._record_dirty = record_dirty
        self._clock = clock
        self._uuid_factory = uuid_factory

    def preview(
        self, intent: RunSubmitIntent, *, context: OperationContext
    ) -> RunPlanPreview:
        """Resolve a read-only plan without reserving a delivery or execution."""
        request = ExperimentPlanRequest.model_validate(
            intent.model_dump(
                mode="python",
                include={
                    "schema_version",
                    "experiment",
                    "parameters",
                    "seeds",
                    "resources",
                    "record_dirty",
                    "source_traces",
                },
            )
        )
        return self._planning.plan(request, context=context)

    def submit(
        self, intent: RunSubmitIntent, *, context: OperationContext
    ) -> RunSubmissionResult:
        """Create or reconcile one durable semantic delivery."""
        if intent.preview:
            raise framework_failure(
                "input.invalid",
                "A preview intent cannot be submitted for execution.",
                context=context,
                retry="never",
                effect="none",
            )
        if intent.record_dirty != self._record_dirty:
            raise framework_failure(
                "input.invalid",
                "The submission record-dirty intent differs from the composed runtime.",
                context=context,
                retry="after-change",
                effect="none",
            )
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation=RunSubmitIntent.operation,
            idempotency_key=intent.idempotency_key,
            reconciliation_operation=RunSubmitIntent.operation,
        )
        projection = semantic_intent_projection(intent)
        intent_payload = canonical_bytes(projection).decode()
        intent_digest = canonical_digest(projection)
        with self._deliveries.hold(context=delivery_context):
            descriptor = self._deliveries.read(context=delivery_context)
            if descriptor is None:
                descriptor, request = self._create_delivery(
                    intent,
                    intent_digest=intent_digest,
                    intent_payload=intent_payload,
                    context=delivery_context,
                )
            else:
                self._require_same_intent(
                    descriptor,
                    intent_digest=intent_digest,
                    intent_payload=intent_payload,
                    context=delivery_context,
                )
                request = self._stored_request(descriptor, delivery_context)

            executed = self._runs.execute_run(
                request,
                project_selection=self._project_selection,
                site_selection=self._site_selection,
            )
            result = _submission_result(executed)
            result_payload = canonical_bytes(result).decode()
            result_digest = canonical_digest(result)
            if descriptor.state == "completed":
                stored = _stored_result(descriptor, delivery_context)
                if stored != result:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "Replayed execution evidence differs from the durable delivery result.",
                        context=delivery_context,
                        retry="never",
                        effect="none",
                    )
                return stored
            self._deliveries.complete(
                descriptor,
                result_digest=result_digest,
                result_payload=result_payload,
                context=delivery_context,
            )
            return result

    def _create_delivery(
        self,
        intent: RunSubmitIntent,
        *,
        intent_digest: str,
        intent_payload: str,
        context: OperationContext,
    ) -> tuple[DeliveryDescriptor, RunRequest]:
        try:
            project, study, experiment = self._configuration.resolve_experiment(
                intent.experiment, context=context
            )
            validate_study_membership(project, study)
            validate_experiment_membership(study, experiment)
            validate_experiment_policy(project, experiment)
        except ConfigurationIssue as issue:
            raise framework_failure(
                issue.code,
                str(issue),
                context=context,
                retry="after-change",
                effect="none",
                details=issue.details,
            ) from issue
        except ValueError as error:
            raise framework_failure(
                "input.invalid",
                str(error),
                context=context,
                retry="after-change",
                effect="none",
            ) from error

        project_ref = specification_ref(project)
        study_ref = specification_ref(study, project_uid=project.project_uid)
        experiment_ref = specification_ref(experiment, project_uid=project.project_uid)
        if (
            self._expected_experiment is not None
            and experiment_ref != self._expected_experiment
        ):
            raise framework_failure(
                "reference.stale",
                "The selected Experiment changed after this runtime was composed.",
                context=context,
                retry="after-change",
                effect="none",
            )
        request = RunRequest(
            schema_version=experiment.schema_version,
            id=str(self._uuid_factory()),
            experiment_spec=experiment_ref,
            idempotency_key=intent.idempotency_key,
            actor=intent.actor,
            parameters=intent.parameters,
            seeds=intent.seeds,
            resources=intent.resources,
            created_at=self._clock(),
        )
        request_payload = canonical_bytes(request).decode()
        descriptor = DeliveryDescriptor(
            schema_version=1,
            project_uid=project.project_uid,
            operation=RunSubmitIntent.operation,
            idempotency_key=intent.idempotency_key,
            intent_digest=intent_digest,
            intent_payload=intent_payload,
            resolved_targets=(project_ref, study_ref, experiment_ref),
            request_digest=canonical_digest(request),
            request_payload=request_payload,
            state="in-progress",
            revision=1,
        )
        return self._deliveries.create(descriptor, context=context), request

    def _require_same_intent(
        self,
        descriptor: DeliveryDescriptor,
        *,
        intent_digest: str,
        intent_payload: str,
        context: OperationContext,
    ) -> None:
        if descriptor.project_uid != self._project_uid:
            raise framework_failure(
                "conflict.idempotency",
                "The durable delivery belongs to a different Project.",
                context=context,
                retry="never",
                effect="none",
            )
        if (
            descriptor.intent_digest != intent_digest
            or descriptor.intent_payload != intent_payload
        ):
            raise framework_failure(
                "conflict.idempotency",
                "This delivery key is already bound to different caller intent.",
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
                "The durable delivery request is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if canonical_digest(request) != descriptor.request_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The durable delivery request digest does not match its payload.",
                context=context,
                retry="never",
                effect="none",
            )
        if request.experiment_spec not in descriptor.resolved_targets:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable request is not bound to its resolved Experiment target.",
                context=context,
                retry="never",
                effect="none",
            )
        return request


def _submission_result(result: RunResult) -> RunSubmissionResult:
    if result.attempt_state != "succeeded":
        outcome = "invocation-unsuccessful"
    elif result.validation.all_required_passed:
        outcome = "satisfied"
    else:
        outcome = "checks-unsatisfied"
    attempt = result.attempts[-1]
    findings = tuple(
        ReadinessFinding(
            code="execution.warning",
            status="unavailable" if outcome == "invocation-unsuccessful" else "invalid",
            message=warning,
            reference=attempt,
        )
        for warning in result.warnings
    )
    return RunSubmissionResult(
        schema_version=1,
        selection=EvidenceSelection(
            schema_version=1,
            run=result.run,
            manifest=result.evidence_manifest,
            attempt=attempt,
        ),
        outcome=outcome,
        run_state="verified" if outcome == "satisfied" else "failed",
        findings=findings,
    )


def _stored_result(
    descriptor: DeliveryDescriptor, context: OperationContext
) -> RunSubmissionResult:
    assert descriptor.result_payload is not None
    assert descriptor.result_digest is not None
    try:
        result = RunSubmissionResult.model_validate_json(descriptor.result_payload)
    except ValueError as error:
        raise framework_failure(
            "integrity.corrupt-record",
            "The durable delivery result is invalid.",
            context=context,
            retry="never",
            effect="none",
        ) from error
    if canonical_digest(result) != descriptor.result_digest:
        raise framework_failure(
            "integrity.digest-mismatch",
            "The durable delivery result digest does not match its payload.",
            context=context,
            retry="never",
            effect="none",
        )
    return result


__all__ = ["RunExecutionService", "RunSubmissionService"]

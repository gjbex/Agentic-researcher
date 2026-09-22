"""Public preview and durable delivery for exact evidence comparisons."""

from __future__ import annotations

from typing import Protocol

from agentic_researcher.application.comparisons import (
    ComparisonResult,
    ComparisonSelection,
)
from agentic_researcher.application.contracts import (
    ComparisonPreview,
    ProposedEffect,
    ReadinessFinding,
    RunCompareRequest,
    RunComparisonResult,
    semantic_intent_projection,
)
from agentic_researcher.domain import (
    Comparison,
    RecordRef,
    canonical_bytes,
    canonical_digest,
)
from agentic_researcher.ports.comparisons import NativeComparisonEvidence
from agentic_researcher.ports.deliveries import (
    DeliveryDescriptor,
    DeliveryRepository,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.repositories import ImmutableRecordRepository


class ExactComparisonService(Protocol):
    """Existing comparison engine with public read-only verification."""

    def verify_runs(
        self,
        left: ComparisonSelection,
        right: ComparisonSelection,
        *,
        context: OperationContext,
    ) -> NativeComparisonEvidence: ...

    def compare_runs(
        self,
        left: ComparisonSelection,
        right: ComparisonSelection,
        *,
        context: OperationContext,
    ) -> ComparisonResult: ...


class RunComparisonService:
    """Expose exact comparison preview, replay, and typed public results."""

    def __init__(
        self,
        *,
        comparison: ExactComparisonService,
        records: ImmutableRecordRepository,
        deliveries: DeliveryRepository,
        project_uid: str,
        generated_records_owner: str,
    ) -> None:
        self._comparison = comparison
        self._records = records
        self._deliveries = deliveries
        self._project_uid = project_uid
        self._generated_records_owner = generated_records_owner

    def preview(
        self, request: RunCompareRequest, *, context: OperationContext
    ) -> ComparisonPreview:
        """Verify exact inputs and disclose effects without reserving anything."""
        findings: list[ReadinessFinding] = []
        try:
            native = self._comparison.verify_runs(
                _selection(request.left),
                _selection(request.right),
                context=context,
            )
        except FrameworkFailure as error:
            if error.code not in {
                "capability.incompatible",
                "capability.unavailable",
                "capability.unsupported",
            }:
                raise
            findings.append(
                ReadinessFinding(
                    code=error.code,
                    status=(
                        "invalid"
                        if error.code == "capability.incompatible"
                        else "unavailable"
                    ),
                    message=str(error),
                )
            )
        else:
            findings.extend(
                (
                    ReadinessFinding(
                        code="comparison.exact-evidence",
                        status="ready",
                        message="Both exact evidence selections and artifact payloads verified.",
                    ),
                    ReadinessFinding(
                        code="comparison.native-query",
                        status="ready" if native.queries else "unavailable",
                        message=(
                            "Backend-native metric and difference projections verified."
                            if native.queries
                            else (
                                native.limitations[0]
                                if native.limitations
                                else "Backend-native comparison is unavailable."
                            )
                        ),
                    ),
                )
            )
        return ComparisonPreview(
            schema_version=1,
            left=request.left,
            right=request.right,
            findings=tuple(findings),
            proposed_effects=self._effects(request),
        )

    def compare(
        self, request: RunCompareRequest, *, context: OperationContext
    ) -> RunComparisonResult:
        """Create or reconcile one semantically idempotent exact comparison."""
        if request.preview:
            raise framework_failure(
                "input.invalid",
                "A comparison preview cannot be submitted for publication.",
                context=context,
                retry="never",
                effect="none",
            )
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation=RunCompareRequest.operation,
            idempotency_key=request.idempotency_key,
            reconciliation_operation=RunCompareRequest.operation,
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
                request = self._stored_request(descriptor, delivery_context)

            # Exact membership, compatibility, native projection, and artifact
            # bytes are verified before a new durable mutation is admitted and
            # again before a completed result is returned.
            self._comparison.verify_runs(
                _selection(request.left),
                _selection(request.right),
                context=delivery_context,
            )
            if descriptor is None:
                descriptor = self._create_delivery(
                    request,
                    intent_digest=intent_digest,
                    intent_payload=intent_payload,
                    context=delivery_context,
                )

            compared = self._comparison.compare_runs(
                _selection(request.left),
                _selection(request.right),
                context=delivery_context,
            )
            result = self._result(compared, delivery_context)
            if descriptor.state == "completed":
                stored = self._stored_result(descriptor, delivery_context)
                if stored != result:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "Replayed comparison evidence differs from the durable delivery result.",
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

    def _create_delivery(
        self,
        request: RunCompareRequest,
        *,
        intent_digest: str,
        intent_payload: str,
        context: OperationContext,
    ) -> DeliveryDescriptor:
        request_payload = canonical_bytes(request).decode()
        descriptor = DeliveryDescriptor(
            schema_version=1,
            project_uid=self._project_uid,
            operation=RunCompareRequest.operation,
            idempotency_key=request.idempotency_key,
            intent_digest=intent_digest,
            intent_payload=intent_payload,
            resolved_targets=_targets(request),
            request_digest=canonical_digest(request),
            request_payload=request_payload,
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
                "This comparison delivery key is already bound to different caller intent.",
                context=context,
                retry="never",
                effect="none",
            )

    @staticmethod
    def _stored_request(
        descriptor: DeliveryDescriptor, context: OperationContext
    ) -> RunCompareRequest:
        try:
            request = RunCompareRequest.model_validate_json(descriptor.request_payload)
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable comparison request is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if (
            canonical_digest(request) != descriptor.request_digest
            or _targets(request) != descriptor.resolved_targets
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The durable comparison request differs from its exact targets.",
                context=context,
                retry="never",
                effect="none",
            )
        return request

    def _stored_result(
        self, descriptor: DeliveryDescriptor, context: OperationContext
    ) -> RunComparisonResult:
        assert descriptor.result_payload is not None
        assert descriptor.result_digest is not None
        try:
            result = RunComparisonResult.model_validate_json(descriptor.result_payload)
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable comparison result is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if canonical_digest(result) != descriptor.result_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The durable comparison result digest does not match its payload.",
                context=context,
                retry="never",
                effect="none",
            )
        return result

    def _result(
        self, compared: ComparisonResult, context: OperationContext
    ) -> RunComparisonResult:
        record = self._records.read(compared.comparison, Comparison, context=context)
        findings = tuple(
            ReadinessFinding(
                code=f"comparison.{finding.dimension}",
                status={
                    "passed": "ready",
                    "failed": "invalid",
                    "unavailable": "unavailable",
                }[finding.status],
                message=finding.expected_condition,
                reference=(finding.evidence[0] if finding.evidence else None),
            )
            for finding in record.compatibility_findings
        )
        return RunComparisonResult(
            schema_version=1,
            comparison=record.exact_ref(),
            manifests=compared.manifests,
            findings=findings,
        )

    def _effects(self, request: RunCompareRequest) -> tuple[ProposedEffect, ...]:
        references = _targets(request)
        return (
            ProposedEffect(
                kind="delivery-create",
                owner=self._generated_records_owner,
                description="Create one durable comparison delivery descriptor.",
                references=references,
            ),
            ProposedEffect(
                kind="record-create",
                owner=self._generated_records_owner,
                description=(
                    "Create verified observations and validation results, one "
                    "Comparison, and two successor evidence manifests."
                ),
                references=references,
            ),
        )


def _selection(value) -> ComparisonSelection:
    return ComparisonSelection(value.run, value.manifest, value.attempt)


def _targets(request: RunCompareRequest) -> tuple[RecordRef, ...]:
    return (
        request.left.run,
        request.left.manifest,
        request.left.attempt,
        request.right.run,
        request.right.manifest,
        request.right.attempt,
    )


__all__ = ["ExactComparisonService", "RunComparisonService"]

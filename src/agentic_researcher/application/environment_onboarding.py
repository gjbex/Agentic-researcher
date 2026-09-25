"""Locked Python/uv environment planning, delivery, and verification."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from agentic_researcher.application.onboarding import (
    EnvironmentPreparationPlan,
    EnvironmentPreparationResult,
    EnvironmentPrepareExecutionRequest,
    EnvironmentPreparePreviewRequest,
    EnvironmentVerificationReport,
    EnvironmentVerifyRequest,
    ProvisioningCompletion,
    ProvisioningDeliveryService,
    ProvisioningEffect,
    ProvisioningEffectExecutor,
    ProvisioningInputIdentity,
    ProvisioningManifest,
    ProvisioningPlanDocument,
    ProvisioningPolicyAssertion,
    ProvisioningReadinessFinding,
    ProvisioningToolIdentity,
    environment_sync_arguments,
)
from agentic_researcher.domain import ExactOwnerRef, canonical_digest
from agentic_researcher.ports.deliveries import DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure


@dataclass(frozen=True, slots=True)
class EnvironmentInspection:
    """Read-only facts needed to construct one exact environment plan."""

    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    network_mode: Literal["offline", "configured"]
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    findings: tuple[ProvisioningReadinessFinding, ...]


class EnvironmentInspector(Protocol):
    def inspect(
        self, request: EnvironmentPreparePreviewRequest, *, context: OperationContext
    ) -> EnvironmentInspection: ...


class EnvironmentVerifier(Protocol):
    def verify(
        self, request: EnvironmentVerifyRequest, *, context: OperationContext
    ) -> EnvironmentVerificationReport: ...


class EnvironmentManifestPublisher(Protocol):
    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None: ...


class EnvironmentPreparationService:
    """Approve and deliver one closed, lock-backed uv synchronization profile."""

    _LIMITATIONS = (
        "The profile prepares Python dependencies only; system libraries and accelerators remain external.",
        "Package availability depends on configured caches or indexes and is not promised by uv.lock.",
        "The Project package itself is not installed, so Project build hooks are never executed.",
    )

    def __init__(
        self,
        *,
        inspector: EnvironmentInspector,
        delivery: ProvisioningDeliveryService | None = None,
        deliveries: DeliveryRepository | None = None,
        executor_factory: Callable[
            [EnvironmentPreparationPlan, bool, OperationContext],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        manifest_publisher_factory: Callable[
            [EnvironmentPreparationPlan], EnvironmentManifestPublisher
        ]
        | None = None,
        verifier_factory: Callable[[Path], EnvironmentVerifier] | None = None,
    ) -> None:
        self._inspector = inspector
        self._delivery = delivery
        self._deliveries = deliveries
        self._executor_factory = executor_factory
        self._manifest_publisher_factory = manifest_publisher_factory
        self._verifier_factory = verifier_factory

    def preview(
        self, request: EnvironmentPreparePreviewRequest, *, context: OperationContext
    ) -> ProvisioningPlanDocument:
        inspection = self._inspector.inspect(request, context=context)
        return ProvisioningPlanDocument.from_plan(
            _plan_from_inspection(request, inspection)
        )

    def prepare(
        self, request: EnvironmentPrepareExecutionRequest, *, context: OperationContext
    ) -> EnvironmentPreparationResult:
        if not isinstance(request.plan.plan, EnvironmentPreparationPlan):
            raise framework_failure(
                "input.invalid",
                "Environment preparation requires an EnvironmentPreparationPlan.",
                context=context,
                retry="never",
                effect="none",
            )
        if (
            self._delivery is None
            or self._deliveries is None
            or self._executor_factory is None
            or self._manifest_publisher_factory is None
            or self._verifier_factory is None
        ):
            raise RuntimeError("environment preparation execution is not configured")

        plan = request.plan.plan
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation="environment.prepare",
            idempotency_key=request.idempotency_key,
            reconciliation_operation="environment.prepare",
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        current = self._inspector.inspect(plan.request, context=context)
        _require_supported_plan(plan, current, context)
        executor = self._executor_factory(plan, replay, delivery_context)
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=(current.project_reference,),
            completion=ProvisioningCompletion(
                local_bindings=(plan.request.environment,),
                generated_records_owner=current.generated_records_owner,
                limitations=plan.limitations,
            ),
            context=delivery_context,
        )
        self._manifest_publisher_factory(plan).publish(
            manifest, context=delivery_context
        )
        report = self._verifier_factory(current.project_root).verify(
            EnvironmentVerifyRequest(
                schema_version=1, environment=plan.request.environment
            ),
            context=context,
        )
        interpreter = _reported_identity(report, "environment-interpreter", context)
        inventory = _reported_identity(report, "installed-distributions", context)
        return EnvironmentPreparationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=report.findings,
            interpreter_identity=interpreter,
            inventory_identity=inventory,
        )


class EnvironmentOnboardingCommands:
    """Thin command surface shared by the CLI and future interfaces."""

    def __init__(
        self,
        preparation: EnvironmentPreparationService | None,
        verifier: EnvironmentVerifier | None,
    ) -> None:
        self._preparation = preparation
        self._verifier = verifier

    def environment_prepare(self, request, *, context: OperationContext):
        if self._preparation is None:
            raise RuntimeError("environment preparation is not configured")
        if isinstance(request, EnvironmentPreparePreviewRequest):
            return self._preparation.preview(request, context=context)
        return self._preparation.prepare(request, context=context)

    def environment_verify(
        self, request: EnvironmentVerifyRequest, *, context: OperationContext
    ) -> EnvironmentVerificationReport:
        if self._verifier is None:
            raise RuntimeError("environment verification is not configured")
        return self._verifier.verify(request, context=context)


def _plan_from_inspection(
    request: EnvironmentPreparePreviewRequest,
    inspection: EnvironmentInspection,
) -> EnvironmentPreparationPlan:
    root = str(inspection.project_root)
    arguments = environment_sync_arguments(
        request,
        project_root=root,
        network_mode=inspection.network_mode,
    )
    contract = {
        "profile": request.profile,
        "project_uid": inspection.project_uid,
        "environment": request.environment,
        "inputs": inspection.inputs,
        "tools": inspection.tools,
        "sync_arguments": arguments,
    }
    environment_identity = ProvisioningInputIdentity(
        kind="directory",
        owner="environment-local",
        logical_target=request.environment,
        source_token=f"environment-contract:{canonical_digest(contract)}",
    )
    ready = all(item.status == "ready" for item in inspection.findings)
    effect = ProvisioningEffect(
        effect_id="environment.sync",
        ownership="environment-local",
        kind="invoke-uv",
        logical_target=request.environment,
        required_before="absent",
        proposed_identity=environment_identity,
        reversible=False,
        recovery="reconcile-tool",
    )
    return EnvironmentPreparationPlan(
        schema_version=1,
        actor=request.actor,
        project_uid=inspection.project_uid,
        destination_binding=root,
        request=request,
        inputs=inspection.inputs,
        tools=inspection.tools,
        policy=(
            ProvisioningPolicyAssertion(
                policy_id="python-uv-profile",
                status="admitted" if ready else "denied",
                detail=(
                    "The exact sources, tools, interpreter, and destination admit python-uv-v1."
                    if ready
                    else "One or more python-uv-v1 preparation prerequisites are blocked."
                ),
            ),
        ),
        effects=(effect,),
        readiness=inspection.findings,
        limitations=EnvironmentPreparationService._LIMITATIONS,
        environment_identity=environment_identity,
        network_mode=inspection.network_mode,
        sync_arguments=arguments,
    )


def _require_supported_plan(
    plan: EnvironmentPreparationPlan,
    current: EnvironmentInspection,
    context: OperationContext,
) -> None:
    expected = _plan_from_inspection(plan.request, current)
    # Destination occupancy may change after preview and is checked atomically by
    # the executor. Every source/tool/command and every immutable plan field must
    # still be the exact supported projection.
    if (
        plan.destination_binding != expected.destination_binding
        or plan.project_uid != expected.project_uid
        or plan.inputs != expected.inputs
        or plan.tools != expected.tools
        or plan.effects != expected.effects
        or plan.environment_identity != expected.environment_identity
        or plan.network_mode != expected.network_mode
        or plan.sync_arguments != expected.sync_arguments
        or plan.limitations != expected.limitations
        or tuple(item.code for item in plan.readiness)
        != tuple(item.code for item in expected.readiness)
        or any(item.status != "ready" for item in plan.readiness)
        or any(
            item.status != "ready"
            for item in current.findings
            if item.code != "environment.destination"
        )
        or len(plan.policy) != 1
        or plan.policy[0].policy_id != "python-uv-profile"
        or plan.policy[0].status != "admitted"
        or plan.policy[0].detail
        != "The exact sources, tools, interpreter, and destination admit python-uv-v1."
    ):
        raise framework_failure(
            "reference.stale",
            "The environment plan no longer matches its exact Project, lock, tool, or interpreter inputs.",
            context=context,
            retry="never",
            effect="none",
        )


def _reported_identity(
    report: EnvironmentVerificationReport,
    logical_target: str,
    context: OperationContext,
) -> ProvisioningInputIdentity:
    identity = next(
        (item for item in report.inputs if item.logical_target == logical_target), None
    )
    if identity is None:
        raise framework_failure(
            "integrity.incomplete-inventory",
            "Environment verification omitted a required exact identity.",
            context=context,
            retry="never",
            effect="none",
            details={"logical_target": logical_target},
        )
    return identity


__all__ = [
    "EnvironmentInspection",
    "EnvironmentInspector",
    "EnvironmentManifestPublisher",
    "EnvironmentOnboardingCommands",
    "EnvironmentPreparationService",
    "EnvironmentVerifier",
]

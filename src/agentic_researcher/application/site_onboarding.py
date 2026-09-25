"""Local Site profile planning, delivery, and verification."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agentic_researcher.application.onboarding import (
    ProvisioningCompletion,
    ProvisioningDeliveryService,
    ProvisioningDocumentProjection,
    ProvisioningEffect,
    ProvisioningEffectExecutor,
    ProvisioningInputIdentity,
    ProvisioningManifest,
    ProvisioningPlanDocument,
    ProvisioningPolicyAssertion,
    ProvisioningReadinessFinding,
    ProvisioningToolIdentity,
    SiteInitExecutionRequest,
    SiteInitializationPlan,
    SiteInitializationResult,
    SiteInitPreviewRequest,
    SiteVerificationReport,
    SiteVerifyRequest,
)
from agentic_researcher.domain import ExactOwnerRef, canonical_digest
from agentic_researcher.ports.deliveries import DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure


@dataclass(frozen=True, slots=True)
class SiteInspection:
    """Read-only facts needed for one exact local Site plan."""

    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    document: ProvisioningDocumentProjection
    findings: tuple[ProvisioningReadinessFinding, ...]


class SiteInspector(Protocol):
    def inspect(
        self, request: SiteInitPreviewRequest, *, context: OperationContext
    ) -> SiteInspection: ...


class SiteVerifier(Protocol):
    def verify(
        self, request: SiteVerifyRequest, *, context: OperationContext
    ) -> SiteVerificationReport: ...


class SiteManifestPublisher(Protocol):
    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None: ...


class SiteInitializationService:
    """Create one reviewed, single-Project SiteProfile without merging."""

    _LIMITATIONS = (
        "SiteProfile v1 contains no credentials, secret providers, external-data roots, or scheduler bindings.",
        "This operation creates a new single-Project Site file and never edits or merges an occupied profile.",
        "Executable admission records exact file bytes; version and backend-specific capability probes remain operation-specific.",
    )

    def __init__(
        self,
        *,
        inspector: SiteInspector,
        delivery: ProvisioningDeliveryService | None = None,
        deliveries: DeliveryRepository | None = None,
        executor_factory: Callable[
            [SiteInitializationPlan, bool, OperationContext],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        manifest_publisher_factory: Callable[
            [SiteInitializationPlan], SiteManifestPublisher
        ]
        | None = None,
        verifier_factory: Callable[[Path, Path], SiteVerifier] | None = None,
    ) -> None:
        self._inspector = inspector
        self._delivery = delivery
        self._deliveries = deliveries
        self._executor_factory = executor_factory
        self._manifest_publisher_factory = manifest_publisher_factory
        self._verifier_factory = verifier_factory

    def preview(
        self, request: SiteInitPreviewRequest, *, context: OperationContext
    ) -> ProvisioningPlanDocument:
        inspection = self._inspector.inspect(request, context=context)
        return ProvisioningPlanDocument.from_plan(
            _plan_from_inspection(request, inspection)
        )

    def initialize(
        self, request: SiteInitExecutionRequest, *, context: OperationContext
    ) -> SiteInitializationResult:
        if not isinstance(request.plan.plan, SiteInitializationPlan):
            raise framework_failure(
                "input.invalid",
                "Site initialization requires a SiteInitializationPlan.",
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
            raise RuntimeError("Site initialization execution is not configured")

        plan = request.plan.plan
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation="site.init",
            idempotency_key=request.idempotency_key,
            reconciliation_operation="site.init",
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        current = self._inspector.inspect(plan.request, context=context)
        _require_supported_plan(plan, current, context)
        executor = self._executor_factory(plan, replay, delivery_context)
        local_bindings = (plan.request.output,) + tuple(
            item
            for item in (
                plan.request.allocation_root,
                plan.request.object_remote_root,
            )
            if item is not None
        )
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=(current.project_reference,),
            completion=ProvisioningCompletion(
                local_bindings=local_bindings,
                generated_records_owner=current.generated_records_owner,
                limitations=plan.limitations,
            ),
            context=delivery_context,
        )
        self._manifest_publisher_factory(plan).publish(
            manifest, context=delivery_context
        )
        report = self._verifier_factory(
            current.project_root, Path(plan.request.output)
        ).verify(SiteVerifyRequest(schema_version=1), context=context)
        return SiteInitializationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=report.findings,
        )


class SiteOnboardingCommands:
    """Thin Site command surface shared by CLI and future interfaces."""

    def __init__(
        self,
        initialization: SiteInitializationService | None,
        verifier: SiteVerifier | None,
    ) -> None:
        self._initialization = initialization
        self._verifier = verifier

    def site_init(self, request, *, context: OperationContext):
        if self._initialization is None:
            raise RuntimeError("Site initialization is not configured")
        if isinstance(request, SiteInitPreviewRequest):
            return self._initialization.preview(request, context=context)
        return self._initialization.initialize(request, context=context)

    def site_verify(
        self, request: SiteVerifyRequest, *, context: OperationContext
    ) -> SiteVerificationReport:
        if self._verifier is None:
            raise RuntimeError("Site verification is not configured")
        return self._verifier.verify(request, context=context)


def _plan_from_inspection(
    request: SiteInitPreviewRequest, inspection: SiteInspection
) -> SiteInitializationPlan:
    effects: list[ProvisioningEffect] = []
    for effect_id, target in (
        ("site.allocation-root", request.allocation_root),
        ("site.object-remote-root", request.object_remote_root),
    ):
        if target is None:
            continue
        identity = ProvisioningInputIdentity(
            kind="directory",
            owner="site-local",
            logical_target=target,
            source_token=f"site-root:{canonical_digest({'path': target, 'mode': '0700'})}",
        )
        effects.append(
            ProvisioningEffect(
                effect_id=effect_id,
                ownership="site-local",
                kind="create-directory",
                logical_target=target,
                required_before="absent",
                proposed_identity=identity,
                reversible=True,
                recovery="verify-and-reuse",
            )
        )
    document = inspection.document
    effects.append(
        ProvisioningEffect(
            effect_id="site.profile",
            ownership="site-local",
            kind="create-file",
            logical_target=document.logical_target,
            required_before="absent",
            proposed_identity=ProvisioningInputIdentity(
                kind="document",
                owner="site-local",
                logical_target=document.logical_target,
                sha256=document.sha256,
                size_bytes=document.size_bytes,
                source_token=f"site-profile:{document.sha256}",
            ),
            reversible=True,
            recovery="verify-and-reuse",
        )
    )
    ready = all(item.status == "ready" for item in inspection.findings)
    return SiteInitializationPlan(
        schema_version=1,
        actor=request.actor,
        project_uid=inspection.project_uid,
        destination_binding=str(inspection.project_root),
        request=request,
        inputs=inspection.inputs,
        tools=inspection.tools,
        policy=(
            ProvisioningPolicyAssertion(
                policy_id="site-profile-v1",
                status="admitted" if ready else "denied",
                detail=(
                    "The exact Project, executables, output, and optional roots admit a new SiteProfile v1."
                    if ready
                    else "One or more SiteProfile v1 prerequisites are blocked."
                ),
            ),
        ),
        effects=tuple(effects),
        readiness=inspection.findings,
        limitations=SiteInitializationService._LIMITATIONS,
        site_document=document,
    )


def _require_supported_plan(
    plan: SiteInitializationPlan,
    current: SiteInspection,
    context: OperationContext,
) -> None:
    expected = _plan_from_inspection(plan.request, current)
    if (
        plan.destination_binding != expected.destination_binding
        or plan.project_uid != expected.project_uid
        or plan.inputs != expected.inputs
        or plan.tools != expected.tools
        or plan.effects != expected.effects
        or plan.site_document != expected.site_document
        or plan.limitations != expected.limitations
        or tuple(item.code for item in plan.readiness)
        != tuple(item.code for item in expected.readiness)
        or any(item.status != "ready" for item in plan.readiness)
        or any(
            item.status != "ready"
            for item in current.findings
            if item.code not in {"site.output", "site.roots"}
        )
        or len(plan.policy) != 1
        or plan.policy[0].policy_id != "site-profile-v1"
        or plan.policy[0].status != "admitted"
        or plan.policy[0].detail
        != "The exact Project, executables, output, and optional roots admit a new SiteProfile v1."
    ):
        raise framework_failure(
            "reference.stale",
            "The Site plan no longer matches its exact Project, executable, or document inputs.",
            context=context,
            retry="after-change",
            effect="none",
        )


__all__ = [
    "SiteInitializationService",
    "SiteInspection",
    "SiteOnboardingCommands",
]

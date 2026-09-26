"""Exact local-input registration and declared-input materialization."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from agentic_researcher.application.onboarding import (
    DataMaterializationPlan,
    DataMaterializationResult,
    DataMaterializeRequest,
    DataRegisterExecutionRequest,
    DataRegisterPreviewRequest,
    DataRegistrationPlan,
    DataRegistrationResult,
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
)
from agentic_researcher.domain import (
    ExactOwnerRef,
    InputContentContract,
    PortableInputBinding,
    canonical_digest,
)
from agentic_researcher.domain.input_bindings import DvcInputLocator
from agentic_researcher.ports.deliveries import DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure


@dataclass(frozen=True, slots=True)
class DataRegistrationInspection:
    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    content: InputContentContract
    proposed_toml_fragment: str
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    findings: tuple[ProvisioningReadinessFinding, ...]
    backend_kind: Literal["file", "dvc"]
    remote_name: str | None = None
    remote_path: str | None = None


@dataclass(frozen=True, slots=True)
class DataMaterializationInspection:
    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    binding: PortableInputBinding
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    findings: tuple[ProvisioningReadinessFinding, ...]
    backend_kind: Literal["file", "dvc"]
    remote_name: str | None = None
    remote_path: str | None = None


class DataInspector(Protocol):
    def inspect_registration(
        self, request: DataRegisterPreviewRequest, *, context: OperationContext
    ) -> DataRegistrationInspection: ...

    def inspect_materialization(
        self, request: DataMaterializeRequest, *, context: OperationContext
    ) -> DataMaterializationInspection: ...


class DataManifestPublisher(Protocol):
    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None: ...


class DataOnboardingService:
    """Plan and deliver one explicitly selected regular-file input."""

    _REGISTRATION_LIMITATIONS = (
        "Registration proposes a binding fragment; it never edits or fabricates a scientific specification.",
        "The external source remains researcher-owned and is never moved, edited, or deleted.",
        "Only a Site-bound local filesystem DVC remote is supported; network remotes and credentials are excluded.",
    )
    _MATERIALIZATION_LIMITATIONS = (
        "Materialization restores or verifies only the exact reviewed binding selected from a v2 specification.",
        "An occupied target with different bytes is a conflict and is never overwritten.",
    )

    def __init__(
        self,
        *,
        inspector: DataInspector,
        delivery: ProvisioningDeliveryService | None = None,
        deliveries: DeliveryRepository | None = None,
        registration_executor_factory: Callable[
            [DataRegistrationPlan, DataRegistrationInspection, bool, OperationContext],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        materialization_executor_factory: Callable[
            [
                DataMaterializationPlan,
                DataMaterializationInspection,
                bool,
                OperationContext,
            ],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        manifest_publisher_factory: Callable[[Path, str, str], DataManifestPublisher]
        | None = None,
    ) -> None:
        self._inspector = inspector
        self._delivery = delivery
        self._deliveries = deliveries
        self._registration_executor_factory = registration_executor_factory
        self._materialization_executor_factory = materialization_executor_factory
        self._manifest_publisher_factory = manifest_publisher_factory

    def data_register(self, request, *, context: OperationContext):
        if isinstance(request, DataRegisterPreviewRequest):
            inspection = self._inspector.inspect_registration(request, context=context)
            return ProvisioningPlanDocument.from_plan(
                _registration_plan(request, inspection, self._REGISTRATION_LIMITATIONS)
            )
        return self._register(request, context=context)

    def data_materialize(self, request: DataMaterializeRequest, *, context):
        if request.preview:
            inspection = self._inspector.inspect_materialization(
                request, context=context
            )
            return ProvisioningPlanDocument.from_plan(
                _materialization_plan(
                    request, inspection, self._MATERIALIZATION_LIMITATIONS
                )
            )
        return self._materialize(request, context=context)

    def _register(self, request, *, context: OperationContext):
        if not isinstance(request, DataRegisterExecutionRequest) or not isinstance(
            request.plan.plan, DataRegistrationPlan
        ):
            raise framework_failure(
                "input.invalid",
                "Data registration requires a DataRegistrationPlan.",
                context=context,
                retry="never",
                effect="none",
            )
        self._require_execution()
        plan = request.plan.plan
        delivery_context = _delivery_context(
            context, "data.register", request.idempotency_key
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        inspection = self._inspector.inspect_registration(plan.request, context=context)
        expected = _registration_plan(
            plan.request, inspection, self._REGISTRATION_LIMITATIONS
        )
        _require_same_plan(plan, expected, context)
        executor = self._registration_executor_factory(
            plan, inspection, replay, delivery_context
        )
        metadata = (
            plan.content_contract.locator.metadata_path
            if isinstance(plan.content_contract.locator, DvcInputLocator)
            else None
        )
        portable = tuple(
            item for item in (plan.content_contract.logical_path, metadata) if item
        )
        local = tuple(
            item
            for item in (".dvc/config.local" if inspection.remote_name else None,)
            if item
        )
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=(inspection.project_reference,),
            completion=ProvisioningCompletion(
                created_portable_paths=portable,
                local_bindings=local,
                generated_records_owner=inspection.generated_records_owner,
                limitations=plan.limitations,
            ),
            context=delivery_context,
        )
        self._publish(inspection, manifest, delivery_context)
        return DataRegistrationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=inspection.findings,
            content_contract=plan.content_contract,
            proposed_toml_fragment=plan.proposed_toml_fragment,
        )

    def _materialize(self, request: DataMaterializeRequest, *, context):
        self._require_execution()
        preview = request.model_copy(update={"preview": True, "idempotency_key": None})
        inspection = self._inspector.inspect_materialization(preview, context=context)
        plan_document = ProvisioningPlanDocument.from_plan(
            _materialization_plan(
                preview, inspection, self._MATERIALIZATION_LIMITATIONS
            )
        )
        plan = plan_document.plan
        delivery_context = _delivery_context(
            context, "data.materialize", request.idempotency_key
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        executor = self._materialization_executor_factory(
            plan, inspection, replay, delivery_context
        )
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=(
                inspection.project_reference,
                inspection.binding.member.owner,
            ),
            completion=ProvisioningCompletion(
                created_portable_paths=(inspection.binding.content.logical_path,),
                local_bindings=(
                    (".dvc/config.local",) if inspection.remote_name else ()
                ),
                generated_records_owner=inspection.generated_records_owner,
                limitations=plan.limitations,
            ),
            materialization_plan=plan_document,
            context=delivery_context,
        )
        self._publish(inspection, manifest, delivery_context)
        return DataMaterializationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=inspection.findings,
            binding=inspection.binding,
        )

    def _require_execution(self) -> None:
        if (
            self._delivery is None
            or self._deliveries is None
            or self._registration_executor_factory is None
            or self._materialization_executor_factory is None
            or self._manifest_publisher_factory is None
        ):
            raise RuntimeError("data onboarding execution is not configured")

    def _publish(self, inspection, manifest, context):
        self._manifest_publisher_factory(
            inspection.project_root,
            inspection.project_uid,
            inspection.results_root,
        ).publish(manifest, context=context)


def _content_identity(content: InputContentContract) -> ProvisioningInputIdentity:
    return ProvisioningInputIdentity(
        kind="regular-file",
        owner=content.backend_id,
        logical_target=content.logical_path,
        sha256=content.sha256,
        size_bytes=content.size_bytes,
        source_token=f"input-content:{canonical_digest(content)}",
    )


def _token_identity(owner: str, target: str, value: object):
    return ProvisioningInputIdentity(
        kind="binding",
        owner=owner,
        logical_target=target,
        source_token=f"binding:{canonical_digest(value)}",
    )


def _registration_plan(request, inspection, limitations):
    effects: list[ProvisioningEffect] = []
    if inspection.backend_kind == "dvc":
        effects.extend(
            (
                ProvisioningEffect(
                    effect_id="data.dvc-repository",
                    ownership="portable-git",
                    kind="write-dvc-metadata",
                    logical_target=".dvc/config",
                    required_before="absent",
                    proposed_identity=_token_identity(
                        "portable-git", ".dvc/config", {"profile": "dvc-init-v1"}
                    ),
                    reversible=True,
                    recovery="reconcile-tool",
                ),
                ProvisioningEffect(
                    effect_id="data.local-remote",
                    ownership="dvc-local-state",
                    kind="write-local-binding",
                    logical_target=".dvc/config.local",
                    required_before="absent",
                    proposed_identity=_token_identity(
                        "dvc-local-state",
                        ".dvc/config.local",
                        {
                            "remote": inspection.remote_name,
                            "path": inspection.remote_path,
                        },
                    ),
                    reversible=True,
                    recovery="reconcile-tool",
                ),
            )
        )
    effects.append(
        ProvisioningEffect(
            effect_id="data.payload",
            ownership=(
                "dvc-payload" if inspection.backend_kind == "dvc" else "portable-git"
            ),
            kind="copy-payload",
            logical_target=inspection.content.logical_path,
            required_before="absent",
            proposed_identity=_content_identity(inspection.content),
            reversible=True,
            recovery="verify-and-reuse",
        )
    )
    if inspection.backend_kind == "dvc":
        locator = inspection.content.locator
        effects.extend(
            (
                ProvisioningEffect(
                    effect_id="data.dvc-pointer",
                    ownership="portable-git",
                    kind="write-dvc-metadata",
                    logical_target=locator.metadata_path,
                    required_before="absent",
                    proposed_identity=_token_identity(
                        "portable-git",
                        locator.metadata_path,
                        {"payload": inspection.content.model_dump(mode="json")},
                    ),
                    reversible=True,
                    recovery="reconcile-tool",
                ),
                ProvisioningEffect(
                    effect_id="data.remote-object",
                    ownership="dvc-local-state",
                    kind="invoke-dvc",
                    logical_target=f"dvc-remote:{inspection.remote_name}/{inspection.content.logical_path}",
                    required_before="exact",
                    proposed_identity=_token_identity(
                        "dvc-local-state",
                        f"dvc-remote:{inspection.remote_name}/{inspection.content.logical_path}",
                        {
                            "remote": inspection.remote_path,
                            "content": inspection.content.model_dump(mode="json"),
                        },
                    ),
                    reversible=False,
                    recovery="reconcile-tool",
                ),
            )
        )
    return DataRegistrationPlan(
        schema_version=1,
        actor=request.actor,
        project_uid=inspection.project_uid,
        destination_binding=str(inspection.project_root),
        request=request,
        inputs=inspection.inputs,
        tools=inspection.tools,
        policy=(_policy(inspection.findings),),
        effects=tuple(effects),
        readiness=inspection.findings,
        limitations=limitations,
        content_contract=inspection.content,
        proposed_toml_fragment=inspection.proposed_toml_fragment,
    )


def _materialization_plan(request, inspection, limitations):
    effects: list[ProvisioningEffect] = []
    if inspection.backend_kind == "dvc":
        effects.append(
            ProvisioningEffect(
                effect_id="data.local-remote",
                ownership="dvc-local-state",
                kind="write-local-binding",
                logical_target=".dvc/config.local",
                required_before="exact",
                proposed_identity=_token_identity(
                    "dvc-local-state",
                    ".dvc/config.local",
                    {"remote": inspection.remote_name, "path": inspection.remote_path},
                ),
                reversible=True,
                recovery="reconcile-tool",
            )
        )
    effects.append(
        ProvisioningEffect(
            effect_id="data.payload",
            ownership=(
                "dvc-payload" if inspection.backend_kind == "dvc" else "portable-git"
            ),
            kind=(
                "invoke-dvc" if inspection.backend_kind == "dvc" else "verify-existing"
            ),
            logical_target=inspection.binding.content.logical_path,
            required_before="declared-exact",
            proposed_identity=_content_identity(inspection.binding.content),
            reversible=True,
            recovery="reconcile-tool"
            if inspection.backend_kind == "dvc"
            else "verify-and-reuse",
        )
    )
    return DataMaterializationPlan(
        schema_version=1,
        actor=request.actor,
        project_uid=inspection.project_uid,
        destination_binding=str(inspection.project_root),
        request=request,
        inputs=inspection.inputs,
        tools=inspection.tools,
        policy=(_policy(inspection.findings),),
        effects=tuple(effects),
        readiness=inspection.findings,
        limitations=limitations,
        binding=inspection.binding,
    )


def _policy(findings):
    ready = all(item.status == "ready" for item in findings)
    return ProvisioningPolicyAssertion(
        policy_id="exact-local-input-v1",
        status="admitted" if ready else "denied",
        detail=(
            "The exact source, owner, target, tool, and local storage binding are admitted."
            if ready
            else "One or more exact local-input prerequisites are blocked."
        ),
    )


def _require_same_plan(actual, expected, context):
    if actual != expected:
        raise framework_failure(
            "reference.stale",
            "The data-registration plan no longer matches its exact source, Site, or Project inputs.",
            context=context,
            retry="after-change",
            effect="none",
        )


def _delivery_context(context, operation, key):
    return OperationContext(
        correlation_id=context.correlation_id,
        operation=operation,
        idempotency_key=key,
        reconciliation_operation=operation,
    )


__all__ = [
    "DataInspector",
    "DataManifestPublisher",
    "DataMaterializationInspection",
    "DataOnboardingService",
    "DataRegistrationInspection",
]

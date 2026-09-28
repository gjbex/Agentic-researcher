"""Reviewed Study and Experiment installation through exact provisioning plans."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agentic_researcher.application.onboarding import (
    ExperimentAddExecutionRequest,
    ExperimentAddPreviewRequest,
    ExperimentInstallationPlan,
    ExperimentInstallationResult,
    ProjectDoctorRequest,
    ProjectReadinessReport,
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
    StudyAddExecutionRequest,
    StudyAddPreviewRequest,
    StudyInstallationPlan,
    StudyInstallationResult,
)
from agentic_researcher.domain import (
    ExactOwnerRef,
    ExperimentSpec,
    StudySpec,
    specification_ref,
)
from agentic_researcher.ports.deliveries import DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure


@dataclass(frozen=True, slots=True)
class StudyInstallationInspection:
    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    study: StudySpec
    document: ProvisioningDocumentProjection
    directory_preexisting: bool
    inputs: tuple[ProvisioningInputIdentity, ...]
    findings: tuple[ProvisioningReadinessFinding, ...]


@dataclass(frozen=True, slots=True)
class ExperimentInstallationInspection:
    project_root: Path
    project_uid: str
    project_reference: ExactOwnerRef
    generated_records_owner: str
    results_root: str
    study: StudySpec
    experiment: ExperimentSpec
    document: ProvisioningDocumentProjection
    directory_preexisting: bool
    inputs: tuple[ProvisioningInputIdentity, ...]
    findings: tuple[ProvisioningReadinessFinding, ...]


class SpecificationInstallationInspector(Protocol):
    def inspect_study(
        self, request: StudyAddPreviewRequest, *, context: OperationContext
    ) -> StudyInstallationInspection: ...

    def inspect_experiment(
        self, request: ExperimentAddPreviewRequest, *, context: OperationContext
    ) -> ExperimentInstallationInspection: ...


class SpecificationManifestPublisher(Protocol):
    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None: ...


class SpecificationDoctor(Protocol):
    def diagnose(
        self, request: ProjectDoctorRequest, *, context: OperationContext
    ) -> ProjectReadinessReport: ...


class SpecificationOnboardingService:
    """Install validated researcher bytes without normalizing or inventing science."""

    _LIMITATIONS = (
        "The installed TOML is copied byte-for-byte from the reviewed source.",
        "Installation never edits an occupied specification or commits Git state.",
        "Operational readiness is reported separately from scientific correctness.",
    )

    def __init__(
        self,
        *,
        inspector: SpecificationInstallationInspector,
        delivery: ProvisioningDeliveryService | None = None,
        deliveries: DeliveryRepository | None = None,
        executor_factory: Callable[
            [
                StudyInstallationPlan | ExperimentInstallationPlan,
                StudyInstallationInspection | ExperimentInstallationInspection,
                bool,
                OperationContext,
            ],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        manifest_publisher_factory: Callable[
            [Path, str, str], SpecificationManifestPublisher
        ]
        | None = None,
        doctor_factory: Callable[[Path], SpecificationDoctor] | None = None,
    ) -> None:
        self._inspector = inspector
        self._delivery = delivery
        self._deliveries = deliveries
        self._executor_factory = executor_factory
        self._manifest_publisher_factory = manifest_publisher_factory
        self._doctor_factory = doctor_factory

    def study_add(self, request, *, context: OperationContext):
        if isinstance(request, StudyAddPreviewRequest):
            inspection = self._inspector.inspect_study(request, context=context)
            return ProvisioningPlanDocument.from_plan(
                _study_plan(request, inspection, self._LIMITATIONS)
            )
        return self._install_study(request, context=context)

    def experiment_add(self, request, *, context: OperationContext):
        if isinstance(request, ExperimentAddPreviewRequest):
            inspection = self._inspector.inspect_experiment(request, context=context)
            return ProvisioningPlanDocument.from_plan(
                _experiment_plan(request, inspection, self._LIMITATIONS)
            )
        return self._install_experiment(request, context=context)

    def _install_study(self, request, *, context: OperationContext):
        if not isinstance(request, StudyAddExecutionRequest) or not isinstance(
            request.plan.plan, StudyInstallationPlan
        ):
            raise _invalid_plan("Study installation", context)
        plan = request.plan.plan
        inspection = self._inspector.inspect_study(plan.request, context=context)
        self._require_current(plan, inspection, context)
        manifest, status = self._deliver(request, plan, inspection, context)
        report = self._doctor(inspection, plan, context)
        return StudyInstallationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=report.findings,
        )

    def _install_experiment(self, request, *, context: OperationContext):
        if not isinstance(request, ExperimentAddExecutionRequest) or not isinstance(
            request.plan.plan, ExperimentInstallationPlan
        ):
            raise _invalid_plan("Experiment installation", context)
        plan = request.plan.plan
        inspection = self._inspector.inspect_experiment(plan.request, context=context)
        self._require_current(plan, inspection, context)
        manifest, status = self._deliver(request, plan, inspection, context)
        report = self._doctor(inspection, plan, context)
        return ExperimentInstallationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=report.findings,
        )

    def _require_current(self, plan, inspection, context) -> None:
        expected = (
            _study_plan(plan.request, inspection, self._LIMITATIONS)
            if isinstance(plan, StudyInstallationPlan)
            else _experiment_plan(plan.request, inspection, self._LIMITATIONS)
        )
        # Destination status changes after a successful first delivery. All pinned
        # source, ancestry, bytes, effects and policy projections remain exact.
        if (
            plan.project_uid != expected.project_uid
            or plan.destination_binding != expected.destination_binding
            or plan.request != expected.request
            or plan.inputs != expected.inputs
            or not _same_effect_projection(plan.effects, expected.effects)
            or plan.document != expected.document
            or plan.limitations != expected.limitations
            or any(item.status != "ready" for item in inspection.findings[:-1])
        ):
            raise framework_failure(
                "reference.stale",
                "The reviewed specification plan no longer matches its pinned inputs.",
                context=context,
                retry="after-change",
                effect="none",
            )

    def _deliver(self, request, plan, inspection, context):
        self._require_execution()
        operation = plan.operation
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation=operation,
            idempotency_key=request.idempotency_key,
            reconciliation_operation=operation,
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        executor = self._executor_factory(plan, inspection, replay, delivery_context)
        installed = (
            inspection.study
            if isinstance(inspection, StudyInstallationInspection)
            else inspection.experiment
        )
        references = [inspection.project_reference]
        if isinstance(inspection, ExperimentInstallationInspection):
            references.append(
                specification_ref(inspection.study, project_uid=inspection.project_uid)
            )
        references.append(
            specification_ref(installed, project_uid=inspection.project_uid)
        )
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=tuple(references),
            completion=ProvisioningCompletion(
                created_portable_paths=(plan.document.logical_target,),
                generated_records_owner=inspection.generated_records_owner,
                limitations=plan.limitations,
            ),
            context=delivery_context,
        )
        self._manifest_publisher_factory(
            inspection.project_root,
            inspection.project_uid,
            inspection.results_root,
        ).publish(manifest, context=delivery_context)
        return manifest, status

    def _doctor(self, inspection, plan, context):
        if self._doctor_factory is None:
            return ProjectReadinessReport(
                schema_version=1,
                project_uid=inspection.project_uid,
                status="blocked",
                findings=(
                    ProvisioningReadinessFinding(
                        code="project.execution",
                        status="blocked",
                        message="Readiness diagnosis is not configured.",
                        remedy="Run project doctor after installation.",
                    ),
                ),
            )
        study_id = inspection.study.id
        experiment_id = (
            inspection.experiment.id
            if isinstance(inspection, ExperimentInstallationInspection)
            else None
        )
        return self._doctor_factory(inspection.project_root).diagnose(
            ProjectDoctorRequest(
                schema_version=1,
                study_id=study_id,
                experiment_id=experiment_id,
            ),
            context=context,
        )

    def _require_execution(self) -> None:
        if (
            self._delivery is None
            or self._deliveries is None
            or self._executor_factory is None
            or self._manifest_publisher_factory is None
        ):
            raise RuntimeError("specification installation execution is not configured")


def _study_plan(request, inspection, limitations):
    return StudyInstallationPlan(
        **_plan_fields(request, inspection, limitations),
        document=inspection.document,
    )


def _experiment_plan(request, inspection, limitations):
    return ExperimentInstallationPlan(
        **_plan_fields(request, inspection, limitations),
        document=inspection.document,
    )


def _plan_fields(request, inspection, limitations):
    identity = ProvisioningInputIdentity(
        kind="document",
        owner="portable-git",
        logical_target=inspection.document.logical_target,
        sha256=inspection.document.sha256,
        size_bytes=inspection.document.size_bytes,
        source_token=f"reviewed-spec:{inspection.document.sha256}",
    )
    admitted = all(item.status == "ready" for item in inspection.findings)
    return {
        "schema_version": 1,
        "operation": request.operation,
        "actor": request.actor,
        "project_uid": inspection.project_uid,
        "destination_binding": str(inspection.project_root),
        "request": request,
        "inputs": inspection.inputs,
        "policy": (
            ProvisioningPolicyAssertion(
                policy_id="reviewed-specification-installation",
                status="admitted" if admitted else "denied",
                detail=(
                    "The complete reviewed specification may be created at its absent conventional path."
                    if admitted
                    else "One or more specification-installation prerequisites are blocked."
                ),
            ),
        ),
        "effects": _effects(
            inspection.document,
            identity,
            directory_preexisting=inspection.directory_preexisting,
        ),
        "readiness": inspection.findings,
        "limitations": limitations,
    }


def _effects(document, document_identity, *, directory_preexisting: bool):
    target = Path(document.logical_target)
    directory = target.parent.as_posix()
    directory_identity = ProvisioningInputIdentity(
        kind="directory",
        owner="portable-git",
        logical_target=directory,
        source_token=f"conventional-directory:{directory}",
    )
    return (
        ProvisioningEffect(
            effect_id="specification.directory",
            ownership="portable-git",
            kind="create-directory",
            logical_target=directory,
            required_before="exact" if directory_preexisting else "absent",
            proposed_identity=directory_identity,
            reversible=True,
            recovery="verify-and-reuse",
        ),
        ProvisioningEffect(
            effect_id="specification.document",
            ownership="portable-git",
            kind="create-file",
            logical_target=document.logical_target,
            required_before="absent",
            proposed_identity=document_identity,
            reversible=True,
            recovery="verify-and-reuse",
        ),
    )


def _same_effect_projection(left, right):
    def projected(effect):
        return (
            effect.effect_id,
            effect.ownership,
            effect.kind,
            effect.logical_target,
            effect.proposed_identity,
            effect.reversible,
            effect.recovery,
        )

    return tuple(map(projected, left)) == tuple(map(projected, right))


def _invalid_plan(label: str, context: OperationContext):
    return framework_failure(
        "input.invalid",
        f"{label} requires its exact operation-specific plan.",
        context=context,
        retry="never",
        effect="none",
    )


__all__ = [
    "ExperimentInstallationInspection",
    "SpecificationInstallationInspector",
    "SpecificationOnboardingService",
    "StudyInstallationInspection",
]

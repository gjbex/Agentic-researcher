"""Trusted composition for Project onboarding before normal runtime bootstrap."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from agentic_researcher.adapters.filesystem import (
    FileDeliveryRepository,
    FileIdempotencyRepository,
    FileProjectManifestPublisher,
    FilesystemEnvironmentInspector,
    FilesystemEnvironmentVerifier,
    FilesystemProjectDestinationInspector,
    FilesystemProjectDoctor,
    FilesystemSiteInspector,
    FilesystemSiteVerifier,
    FilesystemSpecificationInspector,
    ProjectFilesystemEffectExecutor,
    SiteFilesystemEffectExecutor,
    SpecificationFilesystemEffectExecutor,
    UvEnvironmentEffectExecutor,
)
from agentic_researcher.adapters.filesystem.data_onboarding import (
    DataFilesystemEffectExecutor,
    FilesystemDataInspector,
)
from agentic_researcher.application import (
    DataMaterializeRequest,
    DataOnboardingService,
    DataRegisterExecutionRequest,
    EnvironmentOnboardingCommands,
    EnvironmentPreparationService,
    EnvironmentPrepareExecutionRequest,
    ExperimentAddExecutionRequest,
    ExperimentPlanRequest,
    ProjectInitExecutionRequest,
    ProjectInitializationService,
    ProjectOnboardingCommands,
    ProvisioningDeliveryService,
    ResearchApplication,
    RunPlanPreview,
    SiteInitExecutionRequest,
    SiteInitializationService,
    SiteOnboardingCommands,
    SpecificationOnboardingService,
    StudyAddExecutionRequest,
)
from agentic_researcher.interfaces.cli.parser import CliInvocation
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)


def project_onboarding_application(
    invocation: CliInvocation, context: OperationContext
) -> ResearchApplication:
    """Compose only the adapter capabilities required by one onboarding command."""
    if invocation.operation == "project.doctor":
        return ResearchApplication(
            onboarding=ProjectOnboardingCommands(
                None,
                FilesystemProjectDoctor(
                    invocation.project,
                    invocation.site_config,
                    planning_admission=_planning_admission(
                        invocation.project, invocation.site_config
                    ),
                ),
            )
        )
    if invocation.operation == "environment.verify":
        return ResearchApplication(
            onboarding=EnvironmentOnboardingCommands(
                None, FilesystemEnvironmentVerifier(invocation.project)
            )
        )
    if invocation.operation == "environment.prepare":
        inspector = FilesystemEnvironmentInspector(invocation.project)
        if not isinstance(invocation.request, EnvironmentPrepareExecutionRequest):
            return ResearchApplication(
                onboarding=EnvironmentOnboardingCommands(
                    EnvironmentPreparationService(inspector=inspector), None
                )
            )
        selected = invocation.request.plan.plan
        inspection = inspector.inspect(selected.request, context=context)
        state_root = (
            inspection.project_root
            / inspection.results_root
            / "records"
            / inspection.project_uid
            / "onboarding"
        )
        deliveries = FileDeliveryRepository(state_root)
        delivery = ProvisioningDeliveryService(
            deliveries=deliveries,
            checkpoints=FileIdempotencyRepository(state_root),
        )
        preparation = EnvironmentPreparationService(
            inspector=inspector,
            delivery=delivery,
            deliveries=deliveries,
            executor_factory=lambda plan, replay, operation: (
                UvEnvironmentEffectExecutor(
                    plan, allow_existing_replay=replay, context=operation
                )
            ),
            manifest_publisher_factory=lambda plan: FileProjectManifestPublisher(
                inspection.project_root,
                plan.project_uid,
                results_root=inspection.results_root,
            ),
            verifier_factory=lambda root: FilesystemEnvironmentVerifier(root),
        )
        return ResearchApplication(
            onboarding=EnvironmentOnboardingCommands(preparation, None)
        )
    if invocation.operation == "site.verify":
        return ResearchApplication(
            onboarding=SiteOnboardingCommands(
                None,
                FilesystemSiteVerifier(invocation.project, invocation.site_config),
            )
        )
    if invocation.operation == "site.init":
        inspector = FilesystemSiteInspector(invocation.project)
        if not isinstance(invocation.request, SiteInitExecutionRequest):
            return ResearchApplication(
                onboarding=SiteOnboardingCommands(
                    SiteInitializationService(inspector=inspector), None
                )
            )
        selected = invocation.request.plan.plan
        inspection = inspector.inspect(selected.request, context=context)
        state_root = (
            inspection.project_root
            / inspection.results_root
            / "records"
            / inspection.project_uid
            / "onboarding"
        )
        deliveries = FileDeliveryRepository(state_root)
        delivery = ProvisioningDeliveryService(
            deliveries=deliveries,
            checkpoints=FileIdempotencyRepository(state_root),
        )
        initialization = SiteInitializationService(
            inspector=inspector,
            delivery=delivery,
            deliveries=deliveries,
            executor_factory=lambda plan, replay, operation: (
                SiteFilesystemEffectExecutor(
                    plan, allow_existing_replay=replay, context=operation
                )
            ),
            manifest_publisher_factory=lambda plan: FileProjectManifestPublisher(
                inspection.project_root,
                plan.project_uid,
                results_root=inspection.results_root,
            ),
            verifier_factory=lambda root, site: FilesystemSiteVerifier(root, site),
        )
        return ResearchApplication(
            onboarding=SiteOnboardingCommands(initialization, None)
        )
    if invocation.operation in {"data.register", "data.materialize"}:
        inspector = FilesystemDataInspector(invocation.project, invocation.site_config)
        executing = isinstance(invocation.request, DataRegisterExecutionRequest) or (
            isinstance(invocation.request, DataMaterializeRequest)
            and not invocation.request.preview
        )
        if not executing:
            return ResearchApplication(
                onboarding=DataOnboardingService(inspector=inspector)
            )

        if isinstance(invocation.request, DataRegisterExecutionRequest):
            preview_request = invocation.request.plan.plan.request
            inspection = inspector.inspect_registration(
                preview_request, context=context
            )
        else:
            preview_request = invocation.request.model_copy(
                update={"preview": True, "idempotency_key": None}
            )
            inspection = inspector.inspect_materialization(
                preview_request, context=context
            )
        state_root = (
            inspection.project_root
            / inspection.results_root
            / "records"
            / inspection.project_uid
            / "onboarding"
        )
        deliveries = FileDeliveryRepository(state_root)
        delivery = ProvisioningDeliveryService(
            deliveries=deliveries,
            checkpoints=FileIdempotencyRepository(state_root),
        )
        service = DataOnboardingService(
            inspector=inspector,
            delivery=delivery,
            deliveries=deliveries,
            registration_executor_factory=lambda plan, facts, replay, operation: (
                DataFilesystemEffectExecutor(
                    plan,
                    facts,
                    allow_existing_replay=replay,
                    state_root=state_root,
                    context=operation,
                )
            ),
            materialization_executor_factory=lambda plan, facts, replay, operation: (
                DataFilesystemEffectExecutor(
                    plan,
                    facts,
                    allow_existing_replay=replay,
                    state_root=state_root,
                    context=operation,
                )
            ),
            manifest_publisher_factory=lambda root, uid, results: (
                FileProjectManifestPublisher(root, uid, results_root=results)
            ),
        )
        return ResearchApplication(onboarding=service)
    if invocation.operation in {"study.add", "experiment.add"}:
        inspector = FilesystemSpecificationInspector(invocation.project)
        executing = isinstance(
            invocation.request,
            (StudyAddExecutionRequest, ExperimentAddExecutionRequest),
        )
        if not executing:
            return ResearchApplication(
                onboarding=SpecificationOnboardingService(inspector=inspector)
            )
        selected = invocation.request.plan.plan
        inspection = (
            inspector.inspect_study(selected.request, context=context)
            if invocation.operation == "study.add"
            else inspector.inspect_experiment(selected.request, context=context)
        )
        state_root = (
            inspection.project_root
            / inspection.results_root
            / "records"
            / inspection.project_uid
            / "onboarding"
        )
        deliveries = FileDeliveryRepository(state_root)
        delivery = ProvisioningDeliveryService(
            deliveries=deliveries,
            checkpoints=FileIdempotencyRepository(state_root),
        )
        service = SpecificationOnboardingService(
            inspector=inspector,
            delivery=delivery,
            deliveries=deliveries,
            executor_factory=lambda plan, facts, replay, operation: (
                SpecificationFilesystemEffectExecutor(
                    plan,
                    facts,
                    allow_existing_replay=replay,
                    context=operation,
                )
            ),
            manifest_publisher_factory=lambda root, uid, results: (
                FileProjectManifestPublisher(root, uid, results_root=results)
            ),
            doctor_factory=lambda root: FilesystemProjectDoctor(
                root,
                invocation.site_config,
                planning_admission=_planning_admission(root, invocation.site_config),
            ),
        )
        return ResearchApplication(onboarding=service)
    if invocation.operation != "project.init":
        raise ValueError("unsupported Project onboarding operation")

    inspector = FilesystemProjectDestinationInspector()
    if not isinstance(invocation.request, ProjectInitExecutionRequest):
        return ResearchApplication(
            onboarding=ProjectOnboardingCommands(
                ProjectInitializationService(inspector=inspector),
                None,
            )
        )

    plan = invocation.request.plan.plan
    destination = Path(plan.destination_binding)
    state_root = _bootstrap_state_root(context) / _destination_key(destination)
    deliveries = FileDeliveryRepository(state_root)
    delivery = ProvisioningDeliveryService(
        deliveries=deliveries,
        checkpoints=FileIdempotencyRepository(state_root),
    )
    initialization = ProjectInitializationService(
        inspector=inspector,
        delivery=delivery,
        deliveries=deliveries,
        executor_factory=lambda selected, replay, operation: (
            ProjectFilesystemEffectExecutor(
                selected, allow_existing_replay=replay, context=operation
            )
        ),
        manifest_publisher_factory=lambda selected: FileProjectManifestPublisher(
            Path(selected.destination_binding), selected.project_uid
        ),
        doctor_factory=lambda selected: FilesystemProjectDoctor(selected),
    )
    return ResearchApplication(
        onboarding=ProjectOnboardingCommands(initialization, None)
    )


def _bootstrap_state_root(context: OperationContext) -> Path:
    configured = os.environ.get("XDG_STATE_HOME")
    if configured is not None:
        root = Path(configured)
        if not root.is_absolute():
            raise framework_failure(
                "input.path-invalid",
                "XDG_STATE_HOME must be absolute for bootstrap state.",
                context=context,
                retry="never",
                effect="none",
                details={"path": configured},
            )
    else:
        root = Path.home() / ".local" / "state"
    return root / "agentic-researcher" / "bootstrap"


def _destination_key(destination: Path) -> str:
    return hashlib.sha256(str(destination).encode("utf-8")).hexdigest()


def _planning_admission(project_selection, site_selection):
    """Use the production experiment-plan path as doctor's final admission gate."""

    def admit(study_id: str, experiment_id: str, context: OperationContext):
        from agentic_researcher.bootstrap import ProductionBootstrap

        planning_context = OperationContext(
            correlation_id=context.correlation_id,
            operation="experiment.plan",
        )
        try:
            with ProductionBootstrap(
                project_selection=project_selection,
                site_selection=site_selection,
                context=planning_context,
            ) as bootstrap:
                composition = bootstrap.compose(
                    study_id=study_id,
                    experiment_id=experiment_id,
                    context=planning_context,
                )
                preview = composition.application.experiment_plan(
                    ExperimentPlanRequest(
                        schema_version=1,
                        experiment={
                            "kind": "current",
                            "study_id": study_id,
                            "experiment_id": experiment_id,
                        },
                    ),
                    context=planning_context,
                )
            if not isinstance(preview, RunPlanPreview):
                return False, "Experiment planning returned an incompatible result."
            blocked = tuple(
                item for item in preview.readiness if item.status != "ready"
            )
            if blocked:
                return False, "Experiment planning reports blocked readiness."
            return True, "The selected Experiment is admitted by experiment plan."
        except FrameworkFailure as error:
            return (
                False,
                "Experiment planning is blocked: " + error.error.error.message,
            )

    return admit


__all__ = ["project_onboarding_application"]

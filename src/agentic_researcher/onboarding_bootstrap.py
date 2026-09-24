"""Trusted composition for Project onboarding before normal runtime bootstrap."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from agentic_researcher.adapters.filesystem import (
    FileDeliveryRepository,
    FileIdempotencyRepository,
    FileProjectManifestPublisher,
    FilesystemProjectDestinationInspector,
    FilesystemProjectDoctor,
    ProjectFilesystemEffectExecutor,
)
from agentic_researcher.application import (
    ProjectInitExecutionRequest,
    ProjectInitializationService,
    ProjectOnboardingCommands,
    ProvisioningDeliveryService,
    ResearchApplication,
)
from agentic_researcher.interfaces.cli.parser import CliInvocation
from agentic_researcher.ports.errors import OperationContext, framework_failure


def project_onboarding_application(
    invocation: CliInvocation, context: OperationContext
) -> ResearchApplication:
    """Compose only the adapter capabilities required by one onboarding command."""
    if invocation.operation == "project.doctor":
        return ResearchApplication(
            onboarding=ProjectOnboardingCommands(
                None,
                FilesystemProjectDoctor(invocation.project, invocation.site_config),
            )
        )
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


__all__ = ["project_onboarding_application"]

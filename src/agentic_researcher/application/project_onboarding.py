"""Project initialization planning, delivery, and readiness diagnosis."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from agentic_researcher.application.onboarding import (
    ProjectDoctorRequest,
    ProjectInitExecutionRequest,
    ProjectInitializationPlan,
    ProjectInitializationResult,
    ProjectInitPreviewRequest,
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
)
from agentic_researcher.domain import ProjectSpec, raw_octets_digest, specification_ref
from agentic_researcher.ports.deliveries import DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure


class ProjectDestinationInspector(Protocol):
    """Read-only admission checks for one exact initialization destination."""

    def inspect(
        self, destination: Path, *, context: OperationContext
    ) -> tuple[ProvisioningReadinessFinding, ...]: ...


class ProjectManifestPublisher(Protocol):
    """Publish the completed bootstrap manifest in the new generated owner."""

    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None: ...


class ProjectDoctor(Protocol):
    def diagnose(
        self, request: ProjectDoctorRequest, *, context: OperationContext
    ) -> ProjectReadinessReport: ...


class ProjectInitializationService:
    """Create exact starter plans and deliver only explicitly approved bytes."""

    def __init__(
        self,
        *,
        inspector: ProjectDestinationInspector,
        delivery: ProvisioningDeliveryService | None = None,
        deliveries: DeliveryRepository | None = None,
        executor_factory: Callable[
            [ProjectInitializationPlan, bool, OperationContext],
            ProvisioningEffectExecutor,
        ]
        | None = None,
        manifest_publisher_factory: Callable[
            [ProjectInitializationPlan], ProjectManifestPublisher
        ]
        | None = None,
        doctor_factory: Callable[[Path], ProjectDoctor] | None = None,
        uuid_factory: Callable[[], object] = uuid.uuid4,
    ) -> None:
        self._inspector = inspector
        self._delivery = delivery
        self._deliveries = deliveries
        self._executor_factory = executor_factory
        self._manifest_publisher_factory = manifest_publisher_factory
        self._doctor_factory = doctor_factory
        self._uuid_factory = uuid_factory

    def preview(
        self, request: ProjectInitPreviewRequest, *, context: OperationContext
    ) -> ProvisioningPlanDocument:
        """Return the exact Project bytes and ordered effects without mutation."""
        project_uid = str(self._uuid_factory())
        project = _project_spec(request, project_uid)
        documents = _starter_documents(request, project)
        directories = (
            ".",
            "data",
            "research",
            "research/studies",
            "research/templates",
        )
        effects = tuple(
            _directory_effect(index, target, request.template)
            for index, target in enumerate(directories, start=1)
        ) + tuple(
            _document_effect(index, document, request.template)
            for index, document in enumerate(documents, start=len(directories) + 1)
        )
        readiness = self._inspector.inspect(Path(request.destination), context=context)
        plan = ProjectInitializationPlan(
            schema_version=1,
            actor=request.actor,
            project_uid=project_uid,
            destination_binding=request.destination,
            request=request,
            inputs=(
                ProvisioningInputIdentity(
                    kind="binding",
                    owner="framework-template",
                    logical_target=request.template,
                    source_token=f"project-template:{request.template}:v1",
                ),
            ),
            policy=(
                ProvisioningPolicyAssertion(
                    policy_id="new-project-boundary",
                    status=(
                        "admitted"
                        if all(item.status == "ready" for item in readiness)
                        else "denied"
                    ),
                    detail=(
                        "The exact destination is an unambiguous new Project boundary."
                        if all(item.status == "ready" for item in readiness)
                        else "The destination is occupied or nested in an existing boundary."
                    ),
                ),
            ),
            effects=effects,
            readiness=readiness,
            limitations=(
                "Git and DVC repositories are not initialized or committed.",
                "Scientific starter documents are intentionally incomplete and inactive.",
                "Environment and Site preparation remain separate reviewed operations.",
            ),
            documents=documents,
        )
        return ProvisioningPlanDocument.from_plan(plan)

    def initialize(
        self, request: ProjectInitExecutionRequest, *, context: OperationContext
    ) -> ProjectInitializationResult:
        """Deliver an approved plan and verify/publish its immutable manifest."""
        if not isinstance(request.plan.plan, ProjectInitializationPlan):
            raise TypeError(
                "project initialization requires a ProjectInitializationPlan"
            )
        if (
            self._delivery is None
            or self._deliveries is None
            or self._executor_factory is None
            or self._manifest_publisher_factory is None
            or self._doctor_factory is None
        ):
            raise RuntimeError("project initialization execution is not configured")
        plan = request.plan.plan
        _require_template_plan(plan, context)
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation="project.init",
            idempotency_key=request.idempotency_key,
            reconciliation_operation="project.init",
        )
        replay = self._deliveries.read(context=delivery_context) is not None
        executor = self._executor_factory(plan, replay, delivery_context)
        project_document = next(
            item for item in plan.documents if item.logical_target == "project.toml"
        )
        project = ProjectSpec.model_validate(
            _strict_toml(project_document.content, "project.toml")
        )
        manifest, status = self._delivery.deliver(
            request,
            executor=executor,
            resolved_targets=(specification_ref(project),),
            completion=ProvisioningCompletion(
                created_portable_paths=tuple(
                    item.logical_target for item in plan.documents
                ),
                generated_records_owner=project.storage.generated_records_backend,
                limitations=plan.limitations,
            ),
            context=delivery_context,
        )
        self._manifest_publisher_factory(plan).publish(
            manifest, context=delivery_context
        )
        report = self._doctor_factory(Path(plan.destination_binding)).diagnose(
            ProjectDoctorRequest(schema_version=1), context=context
        )
        return ProjectInitializationResult(
            schema_version=1,
            status=status,
            manifest=manifest.exact_ref(),
            identities=tuple(item.observed_identity for item in manifest.effects),
            effects=manifest.effects,
            limitations=manifest.limitations,
            remaining_readiness=report.findings,
        )


class ProjectOnboardingCommands:
    """Thin application command surface shared by CLI and future interfaces."""

    def __init__(
        self,
        initialization: ProjectInitializationService | None,
        doctor: ProjectDoctor | None,
    ) -> None:
        self._initialization = initialization
        self._doctor = doctor

    def project_init(self, request, *, context: OperationContext):
        if self._initialization is None:
            raise RuntimeError("project initialization is not configured")
        if isinstance(request, ProjectInitPreviewRequest):
            return self._initialization.preview(request, context=context)
        return self._initialization.initialize(request, context=context)

    def project_doctor(
        self, request: ProjectDoctorRequest, *, context: OperationContext
    ) -> ProjectReadinessReport:
        if self._doctor is None:
            raise RuntimeError("project doctor is not configured")
        return self._doctor.diagnose(request, context=context)


def _project_spec(request: ProjectInitPreviewRequest, project_uid: str) -> ProjectSpec:
    return ProjectSpec.model_validate(
        {
            "schema_version": 1,
            "id": request.project_id,
            "project_uid": project_uid,
            "revision": 1,
            "title": request.title,
            "owners": request.owners,
            "paths": {
                "repository_root": ".",
                "readable_roots": ["."],
                "writable_roots": ["data", ".research", "results"],
                "generated_state_root": ".research",
                "results_root": "results",
            },
            "adapters": [
                {
                    "id": "git",
                    "kind": "git",
                    "enabled": True,
                    "capabilities": ["version-control"],
                },
                {
                    "id": "local-files",
                    "kind": "filesystem",
                    "enabled": True,
                    "capabilities": ["artifact-store"],
                },
                {
                    "id": "local-process",
                    "kind": "subprocess",
                    "enabled": True,
                    "capabilities": ["execution"],
                },
                {
                    "id": "dvc",
                    "kind": "dvc",
                    "enabled": True,
                    "capabilities": [
                        "artifact-store",
                        "execution",
                        "pipeline",
                        "metrics",
                    ],
                },
            ],
            "executors": [
                {
                    "id": "dvc",
                    "kind": "dvc",
                    "adapter_id": "dvc",
                    "enabled": True,
                    "required_capabilities": [
                        "framework-path-confinement",
                        "wall-timeout",
                        "cancellation",
                        "atomic-output-registration",
                    ],
                },
                {
                    "id": "local",
                    "kind": "local",
                    "adapter_id": "local-process",
                    "enabled": True,
                    "required_capabilities": [
                        "framework-path-confinement",
                        "wall-timeout",
                        "cancellation",
                        "atomic-output-registration",
                    ],
                },
            ],
            "default_executor_id": "dvc",
            "allow_dirty_dvc_execution": False,
            "storage": {
                "generated_records_backend": "local-results",
                "backends": [
                    {
                        "id": "dvc",
                        "adapter_id": "dvc",
                        "uri": "dvc://default",
                        "durability": "durable",
                    },
                    {
                        "id": "local-results",
                        "adapter_id": "local-files",
                        "uri": "file:results/artifacts",
                        "durability": "durable",
                    },
                    {
                        "id": "attempt-logs",
                        "adapter_id": "local-files",
                        "uri": "file:.research/attempts",
                        "durability": "transient",
                    },
                ],
                "rules": [
                    {"role": "input", "owning_backend": "dvc"},
                    {"role": "output", "owning_backend": "local-results"},
                    {"role": "stdout", "owning_backend": "local-results"},
                    {"role": "stderr", "owning_backend": "local-results"},
                    {"role": "diagnostic", "owning_backend": "local-results"},
                ],
            },
            "resources": {
                "defaults": {
                    "cpu_cores": 1,
                    "gpu_count": 0,
                    "memory_mb": 512,
                    "wall_time_seconds": 300,
                    "scientifically_relevant": [],
                },
                "limits": {
                    "cpu_cores": 4,
                    "gpu_count": 0,
                    "memory_mb": 8192,
                    "wall_time_seconds": 86400,
                    "storage_mb": 10240,
                    "concurrent_attempts": 1,
                    "automatic_retries": 0,
                },
            },
            "approvals": {
                "default_decision": "require-approval",
                "rules": [
                    {
                        "action": "inspect",
                        "decision": "allow",
                        "reason": "Read-only inspection does not change Project state",
                    },
                    {
                        "action": "plan",
                        "decision": "allow",
                        "reason": "Planning creates no execution side effect",
                    },
                    {
                        "action": "execute",
                        "decision": "require-approval",
                        "reason": "Execution requires deliberate researcher approval",
                    },
                    {
                        "action": "network-access",
                        "decision": "deny",
                        "reason": "The starter profile does not grant network access",
                    },
                    {
                        "action": "artifact-promotion",
                        "decision": "require-approval",
                        "reason": "Durable evidence selection requires review",
                    },
                    {
                        "action": "study-completion",
                        "decision": "require-approval",
                        "reason": "Study completion requires synthesis review",
                    },
                    {
                        "action": "publication",
                        "decision": "require-approval",
                        "reason": "Publication is externally visible",
                    },
                ],
            },
        }
    )


def _starter_documents(
    request: ProjectInitPreviewRequest, project: ProjectSpec
) -> tuple[ProvisioningDocumentProjection, ...]:
    owners = ", ".join(_toml_string(owner) for owner in request.owners)
    project_text = f"""schema_version = 1
id = {_toml_string(project.id)}
project_uid = {_toml_string(project.project_uid)}
revision = 1
title = {_toml_string(project.title)}
owners = [{owners}]
default_executor_id = "dvc"
allow_dirty_dvc_execution = false

[paths]
repository_root = "."
readable_roots = ["."]
writable_roots = ["data", ".research", "results"]
generated_state_root = ".research"
results_root = "results"

[[adapters]]
id = "git"
kind = "git"
enabled = true
capabilities = ["version-control"]

[[adapters]]
id = "local-files"
kind = "filesystem"
enabled = true
capabilities = ["artifact-store"]

[[adapters]]
id = "local-process"
kind = "subprocess"
enabled = true
capabilities = ["execution"]

[[adapters]]
id = "dvc"
kind = "dvc"
enabled = true
capabilities = ["artifact-store", "execution", "pipeline", "metrics"]

[[executors]]
id = "dvc"
kind = "dvc"
adapter_id = "dvc"
enabled = true
required_capabilities = ["framework-path-confinement", "wall-timeout", "cancellation", "atomic-output-registration"]

[[executors]]
id = "local"
kind = "local"
adapter_id = "local-process"
enabled = true
required_capabilities = ["framework-path-confinement", "wall-timeout", "cancellation", "atomic-output-registration"]

[storage]
generated_records_backend = "local-results"

[[storage.backends]]
id = "dvc"
adapter_id = "dvc"
uri = "dvc://default"
durability = "durable"

[[storage.backends]]
id = "local-results"
adapter_id = "local-files"
uri = "file:results/artifacts"
durability = "durable"

[[storage.backends]]
id = "attempt-logs"
adapter_id = "local-files"
uri = "file:.research/attempts"
durability = "transient"

[[storage.rules]]
role = "input"
owning_backend = "dvc"

[[storage.rules]]
role = "output"
owning_backend = "local-results"

[[storage.rules]]
role = "stdout"
owning_backend = "local-results"

[[storage.rules]]
role = "stderr"
owning_backend = "local-results"

[[storage.rules]]
role = "diagnostic"
owning_backend = "local-results"

[resources.defaults]
cpu_cores = 1
gpu_count = 0
memory_mb = 512
wall_time_seconds = 300
scientifically_relevant = []

[resources.limits]
cpu_cores = 4
gpu_count = 0
memory_mb = 8192
wall_time_seconds = 86400
storage_mb = 10240
concurrent_attempts = 1
automatic_retries = 0

[approvals]
default_decision = "require-approval"

[[approvals.rules]]
action = "inspect"
decision = "allow"
reason = "Read-only inspection does not change Project state"

[[approvals.rules]]
action = "plan"
decision = "allow"
reason = "Planning creates no execution side effect"

[[approvals.rules]]
action = "execute"
decision = "require-approval"
reason = "Execution requires deliberate researcher approval"

[[approvals.rules]]
action = "network-access"
decision = "deny"
reason = "The starter profile does not grant network access"

[[approvals.rules]]
action = "artifact-promotion"
decision = "require-approval"
reason = "Durable evidence selection requires review"

[[approvals.rules]]
action = "study-completion"
decision = "require-approval"
reason = "Study completion requires synthesis review"

[[approvals.rules]]
action = "publication"
decision = "require-approval"
reason = "Publication is externally visible"
"""
    files = {
        "project.toml": project_text,
        ".gitignore": ".research/\nresults/\n.venv/\n__pycache__/\n*.py[cod]\n.dvc/config.local\n",
        ".dvcignore": ".research\nresults\n.venv\n",
        "README.md": f"# {request.title}\n\nInitialized with `local-dvc-v1`. Add reviewed scientific specifications under `research/studies/`; the files in `research/templates/` are incomplete drafting aids and cannot be executed.\n",
        "research/README.md": "# Research specifications\n\nOnly complete, researcher-reviewed Study and Experiment TOML belongs under `studies/`. Drafting aids remain in `templates/` and are intentionally invalid as active specifications.\n",
        "research/templates/study-v2.toml": _study_template(request),
        "research/templates/experiment-v2.toml": _experiment_template(),
    }
    return tuple(_document(path, content) for path, content in files.items())


def _require_template_plan(
    plan: ProjectInitializationPlan, context: OperationContext
) -> None:
    request = plan.request
    project = _project_spec(request, plan.project_uid)
    documents = _starter_documents(request, project)
    directories = (
        ".",
        "data",
        "research",
        "research/studies",
        "research/templates",
    )
    effects = tuple(
        _directory_effect(index, target, request.template)
        for index, target in enumerate(directories, start=1)
    ) + tuple(
        _document_effect(index, document, request.template)
        for index, document in enumerate(documents, start=len(directories) + 1)
    )
    expected_input = ProvisioningInputIdentity(
        kind="binding",
        owner="framework-template",
        logical_target=request.template,
        source_token=f"project-template:{request.template}:v1",
    )
    expected_policy = ProvisioningPolicyAssertion(
        policy_id="new-project-boundary",
        status="admitted",
        detail="The exact destination is an unambiguous new Project boundary.",
    )
    expected_limitations = (
        "Git and DVC repositories are not initialized or committed.",
        "Scientific starter documents are intentionally incomplete and inactive.",
        "Environment and Site preparation remain separate reviewed operations.",
    )
    if (
        plan.destination_binding != request.destination
        or plan.documents != documents
        or plan.effects != effects
        or plan.inputs != (expected_input,)
        or plan.tools
        or plan.policy != (expected_policy,)
        or tuple(item.code for item in plan.readiness)
        != ("project.destination-boundary", "project.destination-empty")
        or plan.limitations != expected_limitations
    ):
        raise framework_failure(
            "input.invalid",
            "The supplied Project initialization plan is not the exact supported template projection.",
            context=context,
            retry="never",
            effect="none",
        )


def _study_template(request: ProjectInitPreviewRequest) -> str:
    return f"""# INCOMPLETE DRAFT: do not copy into research/studies until every TODO is resolved.
schema_version = 2
id = "todo-study-id"
revision = 1
project_id = {_toml_string(request.project_id)}
title = "TODO: precise study title"
owners = [{_toml_string(request.owners[0])}]
# TODO: add research_questions, falsifiable claims, scope, assumptions,
# datasets, planned_experiments, evidence requirements, stopping and completion.
draft_incomplete = true
"""


def _experiment_template() -> str:
    return """# INCOMPLETE DRAFT: do not install until every TODO is resolved.
schema_version = 2
id = "todo-experiment-id"
revision = 1
study_id = "todo-study-id"
description = "TODO: experimental design"
hypothesis = "TODO: falsifiable hypothesis"
# TODO: declare exact inputs, variables, parameters, determinism, execution,
# resources, expected outputs, and validation checks.
draft_incomplete = true
"""


def _document(path: str, content: str) -> ProvisioningDocumentProjection:
    payload = content.encode("utf-8")
    return ProvisioningDocumentProjection(
        logical_target=path,
        content=content,
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
    )


def _directory_effect(index: int, target: str, template: str) -> ProvisioningEffect:
    identity = ProvisioningInputIdentity(
        kind="directory",
        owner="portable-git",
        logical_target=target,
        source_token=f"project-template:{template}:directory:{target}",
    )
    return ProvisioningEffect(
        effect_id=f"directory.{index:02d}",
        ownership="portable-git",
        kind="create-directory",
        logical_target=target,
        required_before="absent",
        proposed_identity=identity,
        reversible=True,
        recovery="verify-and-reuse",
    )


def _document_effect(
    index: int, document: ProvisioningDocumentProjection, template: str
) -> ProvisioningEffect:
    identity = ProvisioningInputIdentity(
        kind="document",
        owner="portable-git",
        logical_target=document.logical_target,
        sha256=document.sha256,
        size_bytes=document.size_bytes,
        source_token=f"project-template:{template}:document:{document.logical_target}",
    )
    return ProvisioningEffect(
        effect_id=f"document.{index:02d}",
        ownership="portable-git",
        kind="create-file",
        logical_target=document.logical_target,
        required_before="absent",
        proposed_identity=identity,
        reversible=True,
        recovery="verify-and-reuse",
    )


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _strict_toml(content: str, label: str) -> dict[str, object]:
    import tomllib

    try:
        value = tomllib.loads(content)
    except tomllib.TOMLDecodeError as error:  # pragma: no cover - internal invariant
        raise ValueError(f"generated {label} is invalid TOML") from error
    return value


__all__ = [
    "ProjectDestinationInspector",
    "ProjectDoctor",
    "ProjectInitializationService",
    "ProjectManifestPublisher",
    "ProjectOnboardingCommands",
]

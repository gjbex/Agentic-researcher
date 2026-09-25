"""Typed onboarding plans and restart-safe delivery coordination.

The models in this module are public application-boundary values.  They contain
no filesystem handles, subprocess objects, adapter instances, or ambient tool
lookups.  Later onboarding services construct these plans and provide bounded
effect executors; this module owns approval, durable intent, checkpoint, and
replay invariants shared by every mutating operation.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import (
    Annotated,
    ClassVar,
    Literal,
    Protocol,
    Self,
    TypeAlias,
)

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from agentic_researcher.domain import (
    ExactOwnerRef,
    HumanSlug,
    IdempotencyKey,
    QualifiedSHA256,
    RecordRef,
    SpecificationMemberRef,
    SpecificationRef,
    canonical_bytes,
    canonical_digest,
    raw_octets_digest,
)
from agentic_researcher.domain.identifiers import (
    CanonicalizationProfile,
    SchemaVersion1,
    UUIDv4String,
)
from agentic_researcher.domain.input_bindings import (
    InputContentContract,
    PortableFilePath,
    PortableInputBinding,
)
from agentic_researcher.domain.models import NonEmptyString, NonNegativeInt
from agentic_researcher.ports.deliveries import (
    DeliveryDescriptor,
    DeliveryRepository,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.repositories import (
    IdempotencyRepository,
    IdempotencyReservation,
)

ProvisioningOperation: TypeAlias = Literal[
    "project.init",
    "project.doctor",
    "environment.prepare",
    "environment.verify",
    "site.init",
    "site.verify",
    "data.register",
    "data.materialize",
    "study.add",
    "experiment.add",
]
ProvisioningMutationOperation: TypeAlias = Literal[
    "project.init",
    "environment.prepare",
    "site.init",
    "data.register",
    "data.materialize",
    "study.add",
    "experiment.add",
]
PlanBoundProvisioningOperation: TypeAlias = Literal[
    "project.init",
    "environment.prepare",
    "site.init",
    "data.register",
    "study.add",
    "experiment.add",
]
ProvisioningOwnership: TypeAlias = Literal[
    "portable-git",
    "site-local",
    "environment-local",
    "dvc-payload",
    "dvc-local-state",
    "generated-durable",
    "transient",
]
ProvisioningEffectKind: TypeAlias = Literal[
    "create-file",
    "create-directory",
    "copy-payload",
    "invoke-uv",
    "invoke-dvc",
    "write-dvc-metadata",
    "write-local-binding",
    "publish-record",
    "verify-existing",
]


def _absolute_path(value: str) -> str:
    path = Path(value)
    if (
        "\x00" in value
        or not path.is_absolute()
        or ".." in path.parts
        or value != str(path)
    ):
        raise ValueError("path must be absolute and lexically normalized")
    return value


def _portable_directory(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or path.is_absolute()
        or value != path.as_posix()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ValueError("path must be a normalized portable Project-relative path")
    return value


AbsolutePath = Annotated[NonEmptyString, AfterValidator(_absolute_path)]
PortableDirectoryPath = Annotated[NonEmptyString, AfterValidator(_portable_directory)]
StableEffectId = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*$",
        strict=True,
    ),
]


def environment_sync_arguments(
    request: EnvironmentPreparePreviewRequest,
    *,
    project_root: str,
    network_mode: Literal["offline", "configured"],
) -> tuple[str, ...]:
    """Return the only uv mutation command admitted by python-uv-v1."""
    if request.profile != "python-uv-v1":  # pragma: no cover - closed by the model
        raise ValueError("unsupported environment profile")
    root = Path(project_root)
    if not root.is_absolute() or str(root) != project_root:
        raise ValueError("environment plan Project root must be absolute")
    arguments = (
        "sync",
        "--locked",
        "--no-default-groups",
        "--no-install-project",
        "--python",
        request.python,
        "--no-managed-python",
        "--no-python-downloads",
        "--project",
        project_root,
        "--no-config",
        "--no-progress",
        "--color",
        "never",
    )
    if network_mode == "offline":
        return (arguments[0], "--offline", *arguments[1:])
    return arguments


class _ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _BoundaryModel(_ClosedModel):
    schema_version: SchemaVersion1


class ProvisioningInputIdentity(_ClosedModel):
    """Exact source or proposed-output identity used by an onboarding plan."""

    kind: Literal[
        "regular-file",
        "directory",
        "document",
        "binding",
        "operation-receipt",
    ]
    owner: NonEmptyString
    logical_target: NonEmptyString
    sha256: QualifiedSHA256 | None = None
    size_bytes: NonNegativeInt | None = None
    source_token: NonEmptyString | None = None
    reference: SpecificationRef | RecordRef | SpecificationMemberRef | None = None

    @model_validator(mode="after")
    def require_complete_identity(self) -> Self:
        if (self.sha256 is None) != (self.size_bytes is None):
            raise ValueError("content digest and size must be supplied together")
        if self.source_token is None and self.reference is None and self.sha256 is None:
            raise ValueError(
                "an identity requires a token, reference, or content digest"
            )
        if self.kind in {"regular-file", "document", "operation-receipt"} and (
            self.sha256 is None
        ):
            raise ValueError(f"{self.kind} identity requires exact content")
        return self


class ProvisioningToolIdentity(_ClosedModel):
    """One exact, explicitly selected local executable."""

    tool_id: HumanSlug
    path: AbsolutePath
    sha256: QualifiedSHA256
    size_bytes: NonNegativeInt
    observed_version: NonEmptyString
    compatibility: Literal["admitted", "incompatible"]


class ProvisioningPolicyAssertion(_ClosedModel):
    policy_id: HumanSlug
    status: Literal["admitted", "denied"]
    detail: NonEmptyString


class ProvisioningEffect(_ClosedModel):
    """One ordered proposed or terminal onboarding effect."""

    effect_id: StableEffectId
    ownership: ProvisioningOwnership
    kind: ProvisioningEffectKind
    logical_target: NonEmptyString
    required_before: Literal["absent", "exact", "declared-exact"]
    proposed_identity: ProvisioningInputIdentity
    reversible: StrictBool
    recovery: Literal["verify-and-reuse", "reconcile-tool", "recreate-if-absent"]
    status: Literal["planned", "created", "verified", "reused"] = "planned"
    observed_identity: ProvisioningInputIdentity | None = None

    @model_validator(mode="after")
    def require_truthful_observation(self) -> Self:
        if self.proposed_identity.logical_target != self.logical_target:
            raise ValueError("effect proposal must describe its logical target")
        if (self.status == "planned") != (self.observed_identity is None):
            raise ValueError(
                "planned effects omit observations and terminal effects require them"
            )
        if self.observed_identity is not None and (
            self.observed_identity != self.proposed_identity
        ):
            raise ValueError(
                "effect observation must match its approved after identity"
            )
        return self


class ProvisioningReadinessFinding(_ClosedModel):
    code: NonEmptyString
    status: Literal["ready", "blocked", "unsupported"]
    message: NonEmptyString
    remedy: NonEmptyString | None = None
    reference: SpecificationRef | RecordRef | SpecificationMemberRef | None = None


class ProvisioningDocumentProjection(_ClosedModel):
    """Exact UTF-8 text proposed for one absent destination."""

    logical_target: NonEmptyString
    content: str
    sha256: QualifiedSHA256
    size_bytes: NonNegativeInt

    @model_validator(mode="after")
    def verify_exact_content(self) -> Self:
        payload = self.content.encode("utf-8")
        if raw_octets_digest(payload) != self.sha256 or len(payload) != self.size_bytes:
            raise ValueError("document digest or size does not match its UTF-8 bytes")
        return self


class DatasetSelection(_ClosedModel):
    kind: Literal["dataset"]
    study_id: HumanSlug
    dataset_id: HumanSlug


class InputSelection(_ClosedModel):
    kind: Literal["input"]
    study_id: HumanSlug
    experiment_id: HumanSlug
    input_id: HumanSlug


DataSelection: TypeAlias = Annotated[
    DatasetSelection | InputSelection, Field(discriminator="kind")
]


class ProjectInitPreviewRequest(_BoundaryModel):
    operation: Literal["project.init"] = "project.init"
    actor: NonEmptyString
    destination: AbsolutePath
    template: Literal["local-dvc-v1"]
    project_id: HumanSlug
    title: NonEmptyString
    owners: tuple[NonEmptyString, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_owners(self) -> Self:
        if len(self.owners) != len(set(self.owners)):
            raise ValueError("Project owners must be unique")
        return self


class EnvironmentPreparePreviewRequest(_BoundaryModel):
    operation: Literal["environment.prepare"] = "environment.prepare"
    actor: NonEmptyString
    profile: Literal["python-uv-v1"]
    uv: AbsolutePath
    python: AbsolutePath
    environment: PortableDirectoryPath


class ExecutableSelection(_ClosedModel):
    executable_id: HumanSlug
    path: AbsolutePath


class SiteInitPreviewRequest(_BoundaryModel):
    operation: Literal["site.init"] = "site.init"
    actor: NonEmptyString
    output: AbsolutePath
    profile_id: HumanSlug
    executables: tuple[ExecutableSelection, ...] = Field(min_length=1)
    allocation_root: AbsolutePath | None = None
    object_remote_root: AbsolutePath | None = None
    remote_name: HumanSlug | None = None

    @model_validator(mode="after")
    def require_complete_dvc_roots(self) -> Self:
        dvc = (self.allocation_root, self.object_remote_root, self.remote_name)
        if any(value is not None for value in dvc) and not all(
            value is not None for value in dvc
        ):
            raise ValueError("DVC Site roots and remote name must be supplied together")
        identifiers = tuple(item.executable_id for item in self.executables)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Site executable identifiers must be unique")
        return self


class DataRegisterPreviewRequest(_BoundaryModel):
    operation: Literal["data.register"] = "data.register"
    actor: NonEmptyString
    source: AbsolutePath
    target: PortableFilePath
    backend_id: HumanSlug
    selection: DataSelection
    dvc_metadata: PortableFilePath | None = None
    origin: NonEmptyString
    license_access: NonEmptyString | None = None


class StudyAddPreviewRequest(_BoundaryModel):
    operation: Literal["study.add"] = "study.add"
    actor: NonEmptyString
    source: AbsolutePath


class ExperimentAddPreviewRequest(_BoundaryModel):
    operation: Literal["experiment.add"] = "experiment.add"
    actor: NonEmptyString
    study_id: HumanSlug
    source: AbsolutePath


class ProjectDoctorRequest(_BoundaryModel):
    operation: Literal["project.doctor"] = "project.doctor"
    study_id: HumanSlug | None = None
    experiment_id: HumanSlug | None = None

    @model_validator(mode="after")
    def require_study_for_experiment(self) -> Self:
        if self.experiment_id is not None and self.study_id is None:
            raise ValueError("an Experiment inspection requires its Study")
        return self


class EnvironmentVerifyRequest(_BoundaryModel):
    operation: Literal["environment.verify"] = "environment.verify"
    environment: PortableDirectoryPath


class SiteVerifyRequest(_BoundaryModel):
    operation: Literal["site.verify"] = "site.verify"


class DataMaterializeRequest(_BoundaryModel):
    operation: Literal["data.materialize"] = "data.materialize"
    actor: NonEmptyString
    selection: DataSelection
    preview: StrictBool
    idempotency_key: IdempotencyKey | None = None

    @model_validator(mode="after")
    def require_key_only_for_execution(self) -> Self:
        if self.preview == (self.idempotency_key is not None):
            raise ValueError(
                "only materialization execution requires an idempotency key"
            )
        return self


PreviewRequest: TypeAlias = Annotated[
    ProjectInitPreviewRequest
    | EnvironmentPreparePreviewRequest
    | SiteInitPreviewRequest
    | DataRegisterPreviewRequest
    | DataMaterializeRequest
    | StudyAddPreviewRequest
    | ExperimentAddPreviewRequest,
    Field(discriminator="operation"),
]


class ProvisioningPlanBase(_BoundaryModel):
    operation: ProvisioningMutationOperation
    actor: NonEmptyString
    project_uid: UUIDv4String
    destination_binding: NonEmptyString
    request: PreviewRequest
    inputs: tuple[ProvisioningInputIdentity, ...] = ()
    tools: tuple[ProvisioningToolIdentity, ...] = ()
    policy: tuple[ProvisioningPolicyAssertion, ...] = ()
    effects: tuple[ProvisioningEffect, ...] = Field(min_length=1)
    readiness: tuple[ProvisioningReadinessFinding, ...] = ()
    limitations: tuple[NonEmptyString, ...] = ()

    @model_validator(mode="after")
    def require_ordered_unique_proposals(self) -> Self:
        if self.request.operation != self.operation or self.request.actor != self.actor:
            raise ValueError("plan operation and actor must match its preview request")
        identifiers = tuple(item.effect_id for item in self.effects)
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("plan effect identifiers must be unique")
        if any(item.status != "planned" for item in self.effects):
            raise ValueError("plans may contain only proposed effects")
        if len(self.limitations) != len(set(self.limitations)):
            raise ValueError("plan limitations must be unique")
        if len(self.tools) != len({item.tool_id for item in self.tools}):
            raise ValueError("plan tool identifiers must be unique")
        if len(self.policy) != len({item.policy_id for item in self.policy}):
            raise ValueError("plan policy identifiers must be unique")
        if len(self.readiness) != len({item.code for item in self.readiness}):
            raise ValueError("plan readiness codes must be unique")
        input_keys = tuple(item.model_dump_json() for item in self.inputs)
        if len(input_keys) != len(set(input_keys)):
            raise ValueError("plan input identities must be unique")
        return self


class ProjectInitializationPlan(ProvisioningPlanBase):
    operation: Literal["project.init"] = "project.init"
    request: ProjectInitPreviewRequest
    documents: tuple[ProvisioningDocumentProjection, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_document_effects(self) -> Self:
        _require_document_effects(self.effects, self.documents)
        return self


class EnvironmentPreparationPlan(ProvisioningPlanBase):
    operation: Literal["environment.prepare"] = "environment.prepare"
    request: EnvironmentPreparePreviewRequest
    environment_identity: ProvisioningInputIdentity
    network_mode: Literal["offline", "configured"]
    sync_arguments: tuple[NonEmptyString, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_environment_effect(self) -> Self:
        _require_identity_effect(self.effects, self.environment_identity)
        expected = environment_sync_arguments(
            self.request,
            project_root=self.destination_binding,
            network_mode=self.network_mode,
        )
        if self.sync_arguments != expected:
            raise ValueError("environment plan does not use the closed uv sync command")
        return self


class SiteInitializationPlan(ProvisioningPlanBase):
    operation: Literal["site.init"] = "site.init"
    request: SiteInitPreviewRequest
    site_document: ProvisioningDocumentProjection

    @model_validator(mode="after")
    def require_site_effect(self) -> Self:
        _require_document_effects(self.effects, (self.site_document,))
        return self


class DataRegistrationPlan(ProvisioningPlanBase):
    operation: Literal["data.register"] = "data.register"
    request: DataRegisterPreviewRequest
    content_contract: InputContentContract
    proposed_toml_fragment: NonEmptyString

    @model_validator(mode="after")
    def require_content_effect(self) -> Self:
        _require_content_effect(self.effects, self.content_contract)
        return self


class DataMaterializationPlan(ProvisioningPlanBase):
    operation: Literal["data.materialize"] = "data.materialize"
    request: DataMaterializeRequest
    binding: PortableInputBinding

    @model_validator(mode="after")
    def require_preview_request(self) -> Self:
        if not self.request.preview:
            raise ValueError("a materialization plan requires a preview request")
        _require_content_effect(self.effects, self.binding.content)
        return self


class StudyInstallationPlan(ProvisioningPlanBase):
    operation: Literal["study.add"] = "study.add"
    request: StudyAddPreviewRequest
    document: ProvisioningDocumentProjection

    @model_validator(mode="after")
    def require_document_effect(self) -> Self:
        _require_document_effects(self.effects, (self.document,))
        return self


class ExperimentInstallationPlan(ProvisioningPlanBase):
    operation: Literal["experiment.add"] = "experiment.add"
    request: ExperimentAddPreviewRequest
    document: ProvisioningDocumentProjection

    @model_validator(mode="after")
    def require_document_effect(self) -> Self:
        _require_document_effects(self.effects, (self.document,))
        return self


def _require_identity_effect(
    effects: tuple[ProvisioningEffect, ...], identity: ProvisioningInputIdentity
) -> None:
    if not any(effect.proposed_identity == identity for effect in effects):
        raise ValueError("proposed output identity has no matching effect")


def _require_document_effects(
    effects: tuple[ProvisioningEffect, ...],
    documents: tuple[ProvisioningDocumentProjection, ...],
) -> None:
    for document in documents:
        if not any(
            effect.logical_target == document.logical_target
            and effect.proposed_identity.sha256 == document.sha256
            and effect.proposed_identity.size_bytes == document.size_bytes
            for effect in effects
        ):
            raise ValueError("proposed document has no exact matching effect")


def _require_content_effect(
    effects: tuple[ProvisioningEffect, ...], content: InputContentContract
) -> None:
    if not any(
        effect.logical_target == content.logical_path
        and effect.proposed_identity.sha256 == content.sha256
        and effect.proposed_identity.size_bytes == content.size_bytes
        for effect in effects
    ):
        raise ValueError("proposed input content has no exact matching effect")


ProvisioningPlan: TypeAlias = Annotated[
    ProjectInitializationPlan
    | EnvironmentPreparationPlan
    | SiteInitializationPlan
    | DataRegistrationPlan
    | DataMaterializationPlan
    | StudyInstallationPlan
    | ExperimentInstallationPlan,
    Field(discriminator="operation"),
]


class ProvisioningPlanDocument(_BoundaryModel):
    """Transport document whose digest covers only the typed plan body."""

    plan: ProvisioningPlan
    canonicalization: CanonicalizationProfile
    plan_digest: QualifiedSHA256

    @model_validator(mode="after")
    def require_plan_digest(self) -> Self:
        if canonical_digest(self.plan) != self.plan_digest:
            raise ValueError("plan digest does not match the canonical plan body")
        return self

    @classmethod
    def from_plan(cls, plan: ProvisioningPlan) -> ProvisioningPlanDocument:
        return cls(
            schema_version=1,
            plan=plan,
            canonicalization="ar-jcs-v1",
            plan_digest=canonical_digest(plan),
        )


class ProvisioningExecutionRequest(_BoundaryModel):
    operation: PlanBoundProvisioningOperation
    plan: ProvisioningPlanDocument
    actor: NonEmptyString
    idempotency_key: IdempotencyKey
    approved_plan_digest: QualifiedSHA256

    @model_validator(mode="after")
    def require_exact_approval(self) -> Self:
        if self.operation != self.plan.plan.operation:
            raise ValueError("execution operation does not match its plan")
        if self.actor != self.plan.plan.actor:
            raise ValueError("execution actor does not match its plan")
        if self.approved_plan_digest != self.plan.plan_digest:
            raise ValueError("approved plan digest does not match the supplied plan")
        if any(item.status != "ready" for item in self.plan.plan.readiness):
            raise ValueError("a blocked or unsupported plan cannot execute")
        if any(item.status != "admitted" for item in self.plan.plan.policy):
            raise ValueError("a denied plan cannot execute")
        if any(item.compatibility != "admitted" for item in self.plan.plan.tools):
            raise ValueError("an incompatible tool plan cannot execute")
        return self


class ProjectInitExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["project.init"] = "project.init"


class EnvironmentPrepareExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["environment.prepare"] = "environment.prepare"


class SiteInitExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["site.init"] = "site.init"


class DataRegisterExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["data.register"] = "data.register"


class StudyAddExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["study.add"] = "study.add"


class ExperimentAddExecutionRequest(ProvisioningExecutionRequest):
    operation: Literal["experiment.add"] = "experiment.add"


class ProvisioningManifestRef(_ClosedModel):
    kind: Literal["provisioning-manifest"] = "provisioning-manifest"
    id: UUIDv4String
    operation: ProvisioningMutationOperation
    project_uid: UUIDv4String | None
    schema_version: SchemaVersion1
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


class ProvisioningManifest(_BoundaryModel):
    """Immutable operational provenance; never scientific Run evidence."""

    schema_kind: ClassVar[Literal["provisioning-manifest"]] = "provisioning-manifest"
    id: UUIDv4String
    operation: ProvisioningMutationOperation
    project_uid: UUIDv4String | None
    actor: NonEmptyString
    intent_digest: QualifiedSHA256
    approved_plan_digest: QualifiedSHA256 | None
    started_at: AwareDatetime
    completed_at: AwareDatetime
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    effects: tuple[ProvisioningEffect, ...] = Field(min_length=1)
    created_portable_paths: tuple[PortableFilePath, ...]
    local_bindings: tuple[NonEmptyString, ...]
    generated_records_owner: NonEmptyString | None
    child_manifests: tuple[ProvisioningManifestRef, ...]
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def require_completed_manifest(self) -> Self:
        for name, value in (
            ("started_at", self.started_at),
            ("completed_at", self.completed_at),
        ):
            if value.utcoffset() != timedelta(0):
                raise ValueError(f"{name} must use UTC")
        if self.completed_at < self.started_at:
            raise ValueError("manifest completion precedes its start")
        if self.operation == "data.materialize":
            if self.approved_plan_digest is not None:
                raise ValueError("materialization does not accept plan approval")
        elif self.approved_plan_digest is None:
            raise ValueError("plan-bound mutation requires an approved digest")
        if any(item.status == "planned" for item in self.effects):
            raise ValueError("completed manifests require terminal effects")
        effect_ids = tuple(item.effect_id for item in self.effects)
        if len(effect_ids) != len(set(effect_ids)):
            raise ValueError("manifest effect identifiers must be unique")
        if len(self.created_portable_paths) != len(set(self.created_portable_paths)):
            raise ValueError("created portable paths must be unique")
        if len(self.local_bindings) != len(set(self.local_bindings)):
            raise ValueError("local bindings must be unique")
        if len(self.limitations) != len(set(self.limitations)):
            raise ValueError("manifest limitations must be unique")
        child_ids = tuple(item.id for item in self.child_manifests)
        if len(child_ids) != len(set(child_ids)):
            raise ValueError("child manifests must be unique")
        return self

    def exact_ref(self) -> ProvisioningManifestRef:
        return ProvisioningManifestRef(
            id=self.id,
            operation=self.operation,
            project_uid=self.project_uid,
            schema_version=self.schema_version,
            canonicalization="ar-jcs-v1",
            digest=canonical_digest(self),
        )


class ProvisioningResultBase(_BoundaryModel):
    operation: ProvisioningMutationOperation
    status: Literal["completed", "replayed"]
    manifest: ProvisioningManifestRef
    identities: tuple[ProvisioningInputIdentity, ...]
    effects: tuple[ProvisioningEffect, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]
    remaining_readiness: tuple[ProvisioningReadinessFinding, ...]

    @model_validator(mode="after")
    def require_terminal_effects(self) -> Self:
        if self.manifest.operation != self.operation:
            raise ValueError("result operation must match its manifest")
        if any(item.status == "planned" for item in self.effects):
            raise ValueError("provisioning results require terminal effects")
        observed = tuple(item.observed_identity for item in self.effects)
        if self.identities != observed:
            raise ValueError("result identities must match its terminal effects")
        return self


class ProjectInitializationResult(ProvisioningResultBase):
    operation: Literal["project.init"] = "project.init"


class EnvironmentPreparationResult(ProvisioningResultBase):
    operation: Literal["environment.prepare"] = "environment.prepare"
    interpreter_identity: ProvisioningInputIdentity
    inventory_identity: ProvisioningInputIdentity


class SiteInitializationResult(ProvisioningResultBase):
    operation: Literal["site.init"] = "site.init"


class DataRegistrationResult(ProvisioningResultBase):
    operation: Literal["data.register"] = "data.register"
    content_contract: InputContentContract
    proposed_toml_fragment: NonEmptyString


class DataMaterializationResult(ProvisioningResultBase):
    operation: Literal["data.materialize"] = "data.materialize"
    binding: PortableInputBinding


class StudyInstallationResult(ProvisioningResultBase):
    operation: Literal["study.add"] = "study.add"


class ExperimentInstallationResult(ProvisioningResultBase):
    operation: Literal["experiment.add"] = "experiment.add"


class _ReadinessReport(_BoundaryModel):
    operation: ProvisioningOperation
    project_uid: UUIDv4String
    status: Literal["ready", "blocked", "unsupported"]
    inputs: tuple[ProvisioningInputIdentity, ...] = ()
    tools: tuple[ProvisioningToolIdentity, ...] = ()
    findings: tuple[ProvisioningReadinessFinding, ...]

    @model_validator(mode="after")
    def require_aggregate_status(self) -> Self:
        statuses = {item.status for item in self.findings}
        expected = (
            "blocked"
            if "blocked" in statuses
            else ("unsupported" if "unsupported" in statuses else "ready")
        )
        if self.status != expected:
            raise ValueError("report status does not summarize its findings")
        return self


class ProjectReadinessReport(_ReadinessReport):
    operation: Literal["project.doctor"] = "project.doctor"
    project_uid: UUIDv4String | None


class EnvironmentVerificationReport(_ReadinessReport):
    operation: Literal["environment.verify"] = "environment.verify"


class SiteVerificationReport(_ReadinessReport):
    operation: Literal["site.verify"] = "site.verify"


class ProvisioningCompletion(_ClosedModel):
    """Plan-bound manifest fields known before effect delivery begins."""

    created_portable_paths: tuple[PortableFilePath, ...] = ()
    local_bindings: tuple[NonEmptyString, ...] = ()
    generated_records_owner: NonEmptyString | None = None
    child_manifests: tuple[ProvisioningManifestRef, ...] = ()
    limitations: tuple[NonEmptyString, ...] = ()


class ProvisioningEffectExecutor(Protocol):
    """Operation-specific, safely confined implementation of planned effects."""

    def apply(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect: ...

    def verify(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect: ...


class _StoredProvisioningRequest(_BoundaryModel):
    operation: ProvisioningMutationOperation
    actor: NonEmptyString
    idempotency_key: IdempotencyKey
    plan: ProvisioningPlanDocument
    approved_plan_digest: QualifiedSHA256 | None
    manifest_id: UUIDv4String
    started_at: AwareDatetime
    completion: ProvisioningCompletion

    @model_validator(mode="after")
    def require_utc_start(self) -> Self:
        if self.started_at.utcoffset() != timedelta(0):
            raise ValueError("delivery start time must use UTC")
        return self


@dataclass(frozen=True, slots=True)
class _DeliveryState:
    descriptor: DeliveryDescriptor
    reservation: IdempotencyReservation
    stored: _StoredProvisioningRequest
    intent_digest: QualifiedSHA256


class ProvisioningDeliveryService:
    """Persist plans before mutation and reconcile ordered effect checkpoints."""

    def __init__(
        self,
        *,
        deliveries: DeliveryRepository,
        checkpoints: IdempotencyRepository,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        uuid_factory: Callable[[], object] = uuid.uuid4,
    ) -> None:
        self._deliveries = deliveries
        self._checkpoints = checkpoints
        self._clock = clock
        self._uuid_factory = uuid_factory

    def deliver(
        self,
        request: ProvisioningExecutionRequest | DataMaterializeRequest,
        *,
        executor: ProvisioningEffectExecutor,
        resolved_targets: tuple[ExactOwnerRef, ...],
        completion: ProvisioningCompletion = ProvisioningCompletion(),
        materialization_plan: ProvisioningPlanDocument | None = None,
        context: OperationContext,
    ) -> tuple[ProvisioningManifest, Literal["completed", "replayed"]]:
        """Execute or reconcile one exact plan under its durable delivery key."""
        plan, approved_digest, key = self._execution_values(
            request, materialization_plan, context
        )
        delivery_context = OperationContext(
            correlation_id=context.correlation_id,
            operation=plan.plan.operation,
            idempotency_key=key,
            reconciliation_operation=plan.plan.operation,
        )
        with self._deliveries.hold(context=delivery_context):
            state = self._state(
                request=request,
                plan=plan,
                approved_digest=approved_digest,
                key=key,
                resolved_targets=resolved_targets,
                completion=completion,
                context=delivery_context,
            )
            if state.descriptor.state == "completed":
                manifest = self._stored_manifest(state, delivery_context)
                self._verify_effects(manifest.effects, executor, delivery_context)
                return manifest, "replayed"

            effects = self._deliver_effects(state, executor, delivery_context)
            manifest = ProvisioningManifest(
                schema_version=1,
                id=state.stored.manifest_id,
                operation=state.stored.operation,
                project_uid=state.stored.plan.plan.project_uid,
                actor=state.stored.actor,
                intent_digest=state.intent_digest,
                approved_plan_digest=state.stored.approved_plan_digest,
                started_at=state.stored.started_at,
                completed_at=self._clock(),
                inputs=state.stored.plan.plan.inputs,
                tools=state.stored.plan.plan.tools,
                effects=effects,
                created_portable_paths=state.stored.completion.created_portable_paths,
                local_bindings=state.stored.completion.local_bindings,
                generated_records_owner=(
                    state.stored.completion.generated_records_owner
                ),
                child_manifests=state.stored.completion.child_manifests,
                limitations=state.stored.completion.limitations,
            )
            self._deliveries.complete(
                state.descriptor,
                result_digest=canonical_digest(manifest),
                result_payload=canonical_bytes(manifest).decode(),
                context=delivery_context,
            )
            return manifest, "completed"

    def _execution_values(
        self,
        request: ProvisioningExecutionRequest | DataMaterializeRequest,
        materialization_plan: ProvisioningPlanDocument | None,
        context: OperationContext,
    ) -> tuple[ProvisioningPlanDocument, QualifiedSHA256 | None, IdempotencyKey]:
        if isinstance(request, DataMaterializeRequest):
            if request.preview or request.idempotency_key is None:
                raise framework_failure(
                    "input.invalid",
                    "A materialization preview cannot be delivered.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            if (
                materialization_plan is None
                or materialization_plan.plan.operation != "data.materialize"
                or materialization_plan.plan.actor != request.actor
                or materialization_plan.plan.request.selection != request.selection
            ):
                raise framework_failure(
                    "input.invalid",
                    "Materialization delivery requires its internally resolved exact plan.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            plan = materialization_plan
            approved = None
            key = request.idempotency_key
        else:
            if materialization_plan is not None:
                raise ValueError("plan-bound execution embeds its exact plan")
            plan = request.plan
            approved = request.approved_plan_digest
            key = request.idempotency_key
        if (
            any(item.status != "ready" for item in plan.plan.readiness)
            or any(item.status != "admitted" for item in plan.plan.policy)
            or any(item.compatibility != "admitted" for item in plan.plan.tools)
        ):
            raise framework_failure(
                "state.not-ready",
                "The exact onboarding plan is not ready for delivery.",
                context=context,
                retry="after-change",
                effect="none",
            )
        if context.operation != plan.plan.operation or context.idempotency_key != key:
            raise framework_failure(
                "conflict.idempotency",
                "The delivery context does not match the onboarding request.",
                context=context,
                retry="never",
                effect="none",
            )
        return plan, approved, key

    def _state(
        self,
        *,
        request: ProvisioningExecutionRequest | DataMaterializeRequest,
        plan: ProvisioningPlanDocument,
        approved_digest: QualifiedSHA256 | None,
        key: IdempotencyKey,
        resolved_targets: tuple[ExactOwnerRef, ...],
        completion: ProvisioningCompletion,
        context: OperationContext,
    ) -> _DeliveryState:
        del request
        intent = _provisioning_intent(plan, approved_digest)
        intent_payload = canonical_bytes(intent).decode()
        intent_digest = canonical_digest(intent)
        descriptor = self._deliveries.read(context=context)
        if descriptor is None:
            stored = _StoredProvisioningRequest(
                schema_version=1,
                operation=plan.plan.operation,
                actor=plan.plan.actor,
                idempotency_key=key,
                plan=plan,
                approved_plan_digest=approved_digest,
                manifest_id=str(self._uuid_factory()),
                started_at=self._clock(),
                completion=completion,
            )
            descriptor = DeliveryDescriptor(
                schema_version=1,
                project_uid=plan.plan.project_uid,
                operation=plan.plan.operation,
                idempotency_key=key,
                intent_digest=intent_digest,
                intent_payload=intent_payload,
                resolved_targets=resolved_targets,
                request_digest=canonical_digest(stored),
                request_payload=canonical_bytes(stored).decode(),
                state="in-progress",
                revision=1,
            )
            descriptor = self._deliveries.create(descriptor, context=context)
        else:
            if (
                descriptor.intent_digest != intent_digest
                or descriptor.intent_payload != intent_payload
                or descriptor.project_uid != plan.plan.project_uid
                or descriptor.resolved_targets != resolved_targets
            ):
                raise framework_failure(
                    "conflict.idempotency",
                    "This onboarding key is bound to different exact intent.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            try:
                stored = _StoredProvisioningRequest.model_validate_json(
                    descriptor.request_payload
                )
            except ValueError as error:
                raise framework_failure(
                    "integrity.corrupt-record",
                    "The stored onboarding request is invalid.",
                    context=context,
                    retry="never",
                    effect="none",
                ) from error
            if (
                canonical_digest(stored) != descriptor.request_digest
                or stored.plan != plan
                or stored.completion != completion
            ):
                raise framework_failure(
                    "conflict.idempotency",
                    "This onboarding key is bound to different delivery details.",
                    context=context,
                    retry="never",
                    effect="none",
                )
        reservation = self._checkpoints.reserve(
            descriptor.request_digest, context=context
        )
        return _DeliveryState(descriptor, reservation, stored, intent_digest)

    def _deliver_effects(
        self,
        state: _DeliveryState,
        executor: ProvisioningEffectExecutor,
        context: OperationContext,
    ) -> tuple[ProvisioningEffect, ...]:
        reservation = state.reservation
        terminal: list[ProvisioningEffect] = []
        for planned in state.stored.plan.plan.effects:
            step = f"effect.{planned.effect_id}"
            payload = reservation.payload_for(step)
            if payload is not None:
                try:
                    observed = ProvisioningEffect.model_validate_json(payload)
                except ValueError as error:
                    raise framework_failure(
                        "integrity.corrupt-record",
                        "An onboarding effect checkpoint is invalid.",
                        context=context,
                        retry="never",
                        effect="partial",
                    ) from error
                self._require_terminal_match(planned, observed, context)
                verified = executor.verify(observed, context=context)
                self._require_verified_match(observed, verified, context)
            else:
                observed = executor.apply(planned, context=context)
                self._require_terminal_match(planned, observed, context)
                reservation = self._checkpoints.record_step(
                    reservation,
                    step,
                    payload=canonical_bytes(observed).decode(),
                    context=context,
                )
            terminal.append(observed)
        return tuple(terminal)

    def _verify_effects(
        self,
        effects: tuple[ProvisioningEffect, ...],
        executor: ProvisioningEffectExecutor,
        context: OperationContext,
    ) -> None:
        for observed in effects:
            verified = executor.verify(observed, context=context)
            self._require_verified_match(observed, verified, context)

    @staticmethod
    def _require_terminal_match(
        planned: ProvisioningEffect,
        observed: ProvisioningEffect,
        context: OperationContext,
    ) -> None:
        if observed.status == "planned" or _effect_contract(
            planned
        ) != _effect_contract(observed):
            raise framework_failure(
                "integrity.incomplete-inventory",
                "An effect result does not match the approved onboarding plan.",
                context=context,
                retry="never",
                effect="partial",
            )

    @staticmethod
    def _require_verified_match(
        observed: ProvisioningEffect,
        verified: ProvisioningEffect,
        context: OperationContext,
    ) -> None:
        if (
            verified.status not in {"verified", "reused"}
            or _effect_contract(observed) != _effect_contract(verified)
            or observed.observed_identity != verified.observed_identity
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "A completed onboarding effect no longer has its recorded identity.",
                context=context,
                retry="never",
                effect="none",
            )

    @staticmethod
    def _stored_manifest(
        state: _DeliveryState, context: OperationContext
    ) -> ProvisioningManifest:
        if state.descriptor.result_payload is None:
            raise framework_failure(
                "integrity.corrupt-record",
                "A completed onboarding delivery has no manifest.",
                context=context,
                retry="never",
                effect="none",
            )
        try:
            manifest = ProvisioningManifest.model_validate_json(
                state.descriptor.result_payload
            )
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The stored onboarding manifest is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if (
            canonical_digest(manifest) != state.descriptor.result_digest
            or manifest.intent_digest != state.intent_digest
            or manifest.id != state.stored.manifest_id
            or manifest.operation != state.stored.operation
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The stored onboarding manifest does not match its delivery.",
                context=context,
                retry="never",
                effect="none",
            )
        return manifest


def _provisioning_intent(
    plan: ProvisioningPlanDocument, approved_digest: QualifiedSHA256 | None
) -> dict[str, object]:
    return {
        "profile": "provisioning-intent-v1",
        "operation": plan.plan.operation,
        "actor": plan.plan.actor,
        "plan_digest": plan.plan_digest,
        "approved_plan_digest": approved_digest,
    }


def _effect_contract(effect: ProvisioningEffect) -> tuple[object, ...]:
    return (
        effect.effect_id,
        effect.ownership,
        effect.kind,
        effect.logical_target,
        effect.required_before,
        effect.proposed_identity,
        effect.reversible,
        effect.recovery,
    )


PUBLIC_ONBOARDING_MODELS = (
    ProvisioningPlanBase,
    ProvisioningPlanDocument,
    ProvisioningExecutionRequest,
    ProvisioningManifest,
    ProvisioningResultBase,
    ProjectInitPreviewRequest,
    ProjectInitializationPlan,
    ProjectInitExecutionRequest,
    ProjectInitializationResult,
    ProjectDoctorRequest,
    ProjectReadinessReport,
    EnvironmentPreparePreviewRequest,
    EnvironmentPreparationPlan,
    EnvironmentPrepareExecutionRequest,
    EnvironmentPreparationResult,
    EnvironmentVerifyRequest,
    EnvironmentVerificationReport,
    SiteInitPreviewRequest,
    SiteInitializationPlan,
    SiteInitExecutionRequest,
    SiteInitializationResult,
    SiteVerifyRequest,
    SiteVerificationReport,
    DataRegisterPreviewRequest,
    DataRegistrationPlan,
    DataRegisterExecutionRequest,
    DataRegistrationResult,
    DataMaterializeRequest,
    DataMaterializationPlan,
    DataMaterializationResult,
    StudyAddPreviewRequest,
    StudyInstallationPlan,
    StudyAddExecutionRequest,
    StudyInstallationResult,
    ExperimentAddPreviewRequest,
    ExperimentInstallationPlan,
    ExperimentAddExecutionRequest,
    ExperimentInstallationResult,
)

__all__ = [model.__name__ for model in PUBLIC_ONBOARDING_MODELS] + [
    "DataSelection",
    "DatasetSelection",
    "ExecutableSelection",
    "InputSelection",
    "PreviewRequest",
    "ProvisioningCompletion",
    "ProvisioningDeliveryService",
    "ProvisioningDocumentProjection",
    "ProvisioningEffect",
    "ProvisioningEffectExecutor",
    "ProvisioningInputIdentity",
    "ProvisioningManifestRef",
    "ProvisioningOperation",
    "ProvisioningPlan",
    "ProvisioningPlanBase",
    "ProvisioningPolicyAssertion",
    "ProvisioningReadinessFinding",
    "ProvisioningResultBase",
    "ProvisioningToolIdentity",
]

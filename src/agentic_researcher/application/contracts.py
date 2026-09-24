"""Strict public application DTOs; none contain runtime plans or adapter handles.

These describe the accepted command boundary. They do not install the facade,
implement queries, reserve deliveries, or orchestrate later milestone effects.
"""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from agentic_researcher.domain import (
    CodeIdentity,
    DeterminismSpec,
    HumanSlug,
    IdempotencyKey,
    NamedIdentity,
    ParameterAssignment,
    QualifiedSHA256,
    RecordRef,
    ResourceRequest,
    RunParameterSelection,
    RunResourceOverride,
    RunSeedSelection,
    RunState,
    SeedAssignment,
    SiteProfileProvenance,
    SpecificationMemberRef,
    SpecificationRef,
    ValueOrigin,
    canonical_digest,
)
from agentic_researcher.domain.identifiers import SchemaVersion1, UUIDv4String
from agentic_researcher.domain.input_bindings import PortableInputBinding
from agentic_researcher.domain.models import (
    ExecutionSpec,
    NonEmptyString,
    OutputSpec,
    ValidationCheck,
)
from agentic_researcher.domain.references import (
    ExperimentSpecificationRef,
    ProjectSpecificationRef,
    StudySpecificationRef,
)
from agentic_researcher.domain.selections import EvidenceSelection


class _ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BoundaryModel(_ClosedModel):
    schema_version: SchemaVersion1


class CurrentStudySelector(_ClosedModel):
    kind: Literal["current"]
    study_id: HumanSlug


class ExactStudySelector(_ClosedModel):
    kind: Literal["exact"]
    reference: StudySpecificationRef


StudySelector: TypeAlias = Annotated[
    CurrentStudySelector | ExactStudySelector, Field(discriminator="kind")
]


class CurrentExperimentSelector(_ClosedModel):
    kind: Literal["current"]
    study_id: HumanSlug
    experiment_id: HumanSlug


class ExactExperimentSelector(_ClosedModel):
    kind: Literal["exact"]
    reference: ExperimentSpecificationRef


ExperimentSelector: TypeAlias = Annotated[
    CurrentExperimentSelector | ExactExperimentSelector, Field(discriminator="kind")
]


class CurrentRunSelector(_ClosedModel):
    kind: Literal["current"]
    run_id: UUIDv4String


class ExactRunSelector(_ClosedModel):
    kind: Literal["exact"]
    reference: RecordRef

    @model_validator(mode="after")
    def require_run(self) -> Self:
        _require_kind(self.reference, "run")
        return self


RunSelector: TypeAlias = Annotated[
    CurrentRunSelector | ExactRunSelector, Field(discriminator="kind")
]


class ProjectInspectRequest(BoundaryModel):
    pass


class StudyValidateRequest(BoundaryModel):
    study: StudySelector


class StudyPlanRequest(StudyValidateRequest):
    source_traces: StrictBool = False


class StudyGetRequest(StudyValidateRequest):
    evidence: tuple[EvidenceSelection, ...] = ()


class ExperimentValidateRequest(BoundaryModel):
    experiment: ExperimentSelector


class ExperimentPlanRequest(ExperimentValidateRequest):
    parameters: tuple[RunParameterSelection, ...] = ()
    seeds: tuple[RunSeedSelection, ...] = ()
    resources: RunResourceOverride | None = None
    record_dirty: StrictBool = False
    source_traces: StrictBool = False

    @model_validator(mode="after")
    def require_unique_overrides(self) -> Self:
        for values in (self.parameters, self.seeds):
            ids = tuple(item.id for item in values)
            if len(ids) != len(set(ids)):
                raise ValueError("duplicate scientific override identifiers")
        return self


class _Mutation(BoundaryModel):
    actor: NonEmptyString
    idempotency_key: IdempotencyKey
    preview: StrictBool = False
    supplied_fields: tuple[NonEmptyString, ...] | None = None

    @model_validator(mode="after")
    def preserve_caller_presence(self) -> Self:
        if self.supplied_fields is None:
            object.__setattr__(self, "supplied_fields", tuple(_supplied_fields(self)))
        elif tuple(sorted(set(self.supplied_fields))) != self.supplied_fields:
            raise ValueError("supplied_fields must be sorted and unique")
        return self


class RunSubmitIntent(ExperimentPlanRequest, _Mutation):
    operation: ClassVar[str] = "run.submit"


class RunStatusRequest(BoundaryModel):
    run: RunSelector
    manifest: RecordRef | None = None
    attempt: RecordRef | None = None

    @model_validator(mode="after")
    def require_snapshot_kinds(self) -> Self:
        if self.manifest is not None:
            _require_kind(self.manifest, "run-evidence-manifest")
        if self.attempt is not None:
            _require_kind(self.attempt, "execution-attempt")
        return self


class RunCompareRequest(_Mutation):
    operation: ClassVar[str] = "run.compare"
    left: EvidenceSelection
    right: EvidenceSelection


class RunReproduceRequest(_Mutation):
    operation: ClassVar[str] = "run.reproduce"
    source: EvidenceSelection
    allow_environment_change: StrictBool = False


class RunPromoteRequest(_Mutation):
    operation: ClassVar[str] = "run.promote"
    selection: EvidenceSelection
    rationale: NonEmptyString
    intended_use: NonEmptyString
    approve_plan: QualifiedSHA256 | None = None

    @model_validator(mode="after")
    def require_explicit_approval(self) -> Self:
        if not self.preview and self.approve_plan is None:
            raise ValueError("promotion execution requires approve_plan")
        return self


class EvidenceExclusion(_ClosedModel):
    selection: EvidenceSelection
    reason: NonEmptyString


class StudySynthesizeRequest(BoundaryModel):
    study: StudySpecificationRef
    evidence: tuple[EvidenceSelection, ...]
    excluded: tuple[EvidenceExclusion, ...] = ()

    @model_validator(mode="after")
    def require_unambiguous_evidence(self) -> Self:
        included = tuple(item.model_dump_json() for item in self.evidence)
        excluded = tuple(item.selection.model_dump_json() for item in self.excluded)
        if len(set(included)) != len(included) or len(set(excluded)) != len(excluded):
            raise ValueError("duplicate evidence selections")
        if set(included) & set(excluded):
            raise ValueError("evidence cannot be both included and excluded")
        return self


class ReadinessFinding(_ClosedModel):
    code: NonEmptyString
    status: Literal["ready", "blocked", "unavailable", "missing", "invalid"]
    message: NonEmptyString
    reference: SpecificationRef | RecordRef | SpecificationMemberRef | None = None


class CapabilityLimit(_ClosedModel):
    capability: NonEmptyString
    declared: StrictBool
    admitted: StrictBool
    limitation: NonEmptyString | None = None


class OwnerSummary(_ClosedModel):
    role: Literal["specifications", "generated-records", "artifacts", "native-evidence"]
    backend_id: HumanSlug
    writable: StrictBool


class ProposedEffect(_ClosedModel):
    kind: Literal[
        "spec-snapshot",
        "record-create",
        "artifact-write",
        "native-transfer",
        "native-protection",
        "lifecycle-append",
        "delivery-create",
        "execute",
    ]
    owner: HumanSlug
    description: NonEmptyString
    references: tuple[RecordRef | SpecificationRef, ...] = ()


class SourceLayer(_ClosedModel):
    layer: Literal[
        "run-override",
        "experiment",
        "study-default",
        "project-default",
        "built-in-default",
    ]
    status: Literal["present", "absent", "not-applicable"]
    field_path: NonEmptyString | None = None
    source_reference: SpecificationRef | None = None


class SourceTrace(_ClosedModel):
    category: NonEmptyString
    name: NonEmptyString
    selected_source: NonEmptyString
    layers: tuple[SourceLayer, ...]


class ProjectInspection(BoundaryModel):
    project: ProjectSpecificationRef
    studies: tuple[StudySpecificationRef, ...]
    owners: tuple[OwnerSummary, ...]
    capabilities: tuple[CapabilityLimit, ...]
    readiness: tuple[ReadinessFinding, ...]


class SpecificationValidationReport(BoundaryModel):
    target: StudySelector | ExperimentSelector
    valid: StrictBool
    specification: SpecificationRef | None
    findings: tuple[ReadinessFinding, ...]


class ExperimentReadiness(_ClosedModel):
    experiment_id: HumanSlug
    specification: ExperimentSpecificationRef | None
    findings: tuple[ReadinessFinding, ...]


class StudyPlanPreview(BoundaryModel):
    study: StudySpecificationRef
    dependency_order: tuple[HumanSlug, ...]
    claim_requirements: tuple[SpecificationMemberRef, ...]
    experiments: tuple[ExperimentReadiness, ...]
    findings: tuple[ReadinessFinding, ...]


class ProjectedRunSummary(_ClosedModel):
    run: RecordRef
    state: RunState

    @model_validator(mode="after")
    def require_run(self) -> Self:
        _require_kind(self.run, "run")
        return self


class StudyEvidenceView(BoundaryModel):
    study: StudySpecificationRef
    declarations: tuple[SpecificationMemberRef, ...]
    evidence: tuple[EvidenceSelection, ...]
    projected_runs: tuple[ProjectedRunSummary, ...]
    missing: tuple[ReadinessFinding, ...]


class PlannedInput(_ClosedModel):
    id: HumanSlug
    binding: PortableInputBinding | None
    verified: StrictBool

    @model_validator(mode="after")
    def require_binding_when_verified(self) -> Self:
        if self.verified and self.binding is None:
            raise ValueError("verified inputs require an executable content binding")
        return self


class RunPlanPreview(BoundaryModel):
    project: ProjectSpecificationRef
    study: StudySpecificationRef
    experiment: ExperimentSpecificationRef
    parameters: tuple[ParameterAssignment, ...]
    inputs: tuple[PlannedInput, ...]
    seeds: tuple[SeedAssignment, ...]
    determinism: DeterminismSpec
    execution: ExecutionSpec
    resources: ResourceRequest
    value_origins: tuple[ValueOrigin, ...]
    source_traces: tuple[SourceTrace, ...]
    code_identity: CodeIdentity | None
    dependency_identities: tuple[NamedIdentity, ...]
    environment_identities: tuple[NamedIdentity, ...]
    expected_outputs: tuple[OutputSpec, ...]
    validation_checks: tuple[ValidationCheck, ...]
    readiness: tuple[ReadinessFinding, ...]
    capabilities: tuple[CapabilityLimit, ...]
    proposed_effects: tuple[ProposedEffect, ...]

    @model_validator(mode="after")
    def require_common_ancestry(self) -> Self:
        if (
            len(
                {
                    self.project.project_uid,
                    self.study.project_uid,
                    self.experiment.project_uid,
                }
            )
            != 1
            or self.study.study_id != self.experiment.study_id
        ):
            raise ValueError("plan references must share Project and Study ancestry")
        return self


class RunSubmissionResult(BoundaryModel):
    selection: EvidenceSelection
    outcome: Literal["satisfied", "checks-unsatisfied", "invocation-unsuccessful"]
    run_state: Literal["verified", "failed"]
    findings: tuple[ReadinessFinding, ...]


class ActiveAttemptView(_ClosedModel):
    id: UUIDv4String
    ordinal: Annotated[int, Field(strict=True, ge=1)]
    state: Literal["staged", "submitted", "running"]


class RunStatusView(BoundaryModel):
    run: RecordRef
    selection: RunSelector
    projected_state: ProjectedRunSummary
    active_attempt: ActiveAttemptView | None
    finalized_attempts: tuple[RecordRef, ...]
    manifests: tuple[RecordRef, ...]
    selected_snapshot: EvidenceSelection | None
    findings: tuple[ReadinessFinding, ...]

    @model_validator(mode="after")
    def require_consistent_inventory(self) -> Self:
        _require_kind(self.run, "run")
        if self.projected_state.run != self.run:
            raise ValueError("status projection must describe the selected Run")
        for item in self.finalized_attempts:
            _require_kind(item, "execution-attempt")
        for item in self.manifests:
            _require_kind(item, "run-evidence-manifest")
        if (
            self.selected_snapshot is not None
            and self.selected_snapshot.run != self.run
        ):
            raise ValueError("status snapshot must describe the selected Run")
        return self


class ComparisonPreview(BoundaryModel):
    left: EvidenceSelection
    right: EvidenceSelection
    findings: tuple[ReadinessFinding, ...]
    proposed_effects: tuple[ProposedEffect, ...]


class RunComparisonResult(BoundaryModel):
    comparison: RecordRef
    manifests: tuple[RecordRef, RecordRef]
    findings: tuple[ReadinessFinding, ...]

    @model_validator(mode="after")
    def require_result_kinds(self) -> Self:
        _require_kind(self.comparison, "comparison")
        for manifest in self.manifests:
            _require_kind(manifest, "run-evidence-manifest")
        if self.manifests[0] == self.manifests[1]:
            raise ValueError("comparison result requires two successor manifests")
        return self


class ReproductionPreview(BoundaryModel):
    source: EvidenceSelection
    plan: RunPlanPreview
    allow_environment_change: StrictBool
    identity_findings: tuple[ReadinessFinding, ...]


class RunReproductionResult(BoundaryModel):
    source: EvidenceSelection
    reproduced: RunSubmissionResult
    comparison: RunComparisonResult | None
    environment_changes: tuple[ReadinessFinding, ...]

    @model_validator(mode="after")
    def require_distinct_run(self) -> Self:
        if self.source.run.id == self.reproduced.selection.run.id:
            raise ValueError("reproduction result requires a distinct linked Run")
        return self


class ProtectedClosure(_ClosedModel):
    specifications: tuple[SpecificationRef, ...]
    records: tuple[RecordRef, ...]
    artifacts: tuple[RecordRef, ...]

    @model_validator(mode="after")
    def require_artifact_kinds(self) -> Self:
        for item in self.artifacts:
            _require_kind(item, "artifact-ref")
        return self


class NativeProtectionDestination(_ClosedModel):
    backend_id: HumanSlug
    repository_identity: QualifiedSHA256
    reference_name: NonEmptyString
    expected_revision: NonEmptyString


class PromotionPlan(_ClosedModel):
    selection: EvidenceSelection
    actor: NonEmptyString
    rationale: NonEmptyString
    intended_use: NonEmptyString
    closure: ProtectedClosure
    owners: tuple[OwnerSummary, ...]
    checks: tuple[ReadinessFinding, ...]
    policy_project: ProjectSpecificationRef
    site_profile: SiteProfileProvenance | None
    policy_decision: RecordRef | None
    policy_findings: tuple[ReadinessFinding, ...]
    proposed_effects: tuple[ProposedEffect, ...]
    native_destinations: tuple[NativeProtectionDestination, ...]

    @model_validator(mode="after")
    def require_policy_kind(self) -> Self:
        if self.policy_decision is not None:
            _require_kind(self.policy_decision, "policy-decision")
        return self


class PromotionPreview(BoundaryModel):
    plan: PromotionPlan
    plan_digest: QualifiedSHA256
    readiness: tuple[ReadinessFinding, ...]

    @model_validator(mode="after")
    def require_plan_digest(self) -> Self:
        if self.plan_digest != canonical_digest(self.plan):
            raise ValueError("promotion plan digest must match the complete typed plan")
        return self


class RunPromotionResult(BoundaryModel):
    selection: EvidenceSelection
    promotion: RecordRef
    approved_plan: QualifiedSHA256
    closure: ProtectedClosure
    native_evidence: tuple[NamedIdentity, ...]
    verification: tuple[ReadinessFinding, ...]

    @model_validator(mode="after")
    def require_promotion(self) -> Self:
        _require_kind(self.promotion, "promotion")
        return self


class CandidateAssociation(_ClosedModel):
    requirement: SpecificationMemberRef
    evidence: EvidenceSelection
    disposition: Literal["positive", "negative", "conflicting", "unavailable"]
    reason: NonEmptyString


class StudyReviewDraft(BoundaryModel):
    study: StudySpecificationRef
    requirements: tuple[SpecificationMemberRef, ...]
    included: tuple[EvidenceSelection, ...]
    excluded: tuple[EvidenceExclusion, ...]
    candidates: tuple[CandidateAssociation, ...]
    gaps: tuple[ReadinessFinding, ...]
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def require_exact_draft_inventory(self) -> Self:
        if len(set(self.requirements)) != len(self.requirements) or any(
            item.kind != "evidence-requirement" or item.owner != self.study
            for item in self.requirements
        ):
            raise ValueError(
                "review requirements must be unique members of the exact Study"
            )
        included = {item.model_dump_json() for item in self.included}
        excluded = {item.selection.model_dump_json() for item in self.excluded}
        if len(included) != len(self.included) or len(excluded) != len(self.excluded):
            raise ValueError("review evidence selections must be unique")
        if included & excluded:
            raise ValueError("review evidence cannot be included and excluded")
        associations = set()
        for candidate in self.candidates:
            if candidate.requirement not in self.requirements:
                raise ValueError("candidate references an unknown evidence requirement")
            if candidate.evidence.model_dump_json() not in included:
                raise ValueError("candidate evidence must be included in the draft")
            identity = (
                candidate.requirement,
                candidate.evidence.model_dump_json(),
            )
            if identity in associations:
                raise ValueError("duplicate candidate association")
            associations.add(identity)
        if len(set(self.limitations)) != len(self.limitations):
            raise ValueError("review limitations must be unique")
        return self


def _require_kind(reference: RecordRef, kind: str) -> None:
    if reference.kind != kind:
        raise ValueError(f"expected {kind} reference")


_DISPLAY_FIELDS = frozenset(
    {
        "preview",
        "source_traces",
        "idempotency_key",
        "supplied_fields",
        "approve_plan",
    }
)


def _supplied_fields(model: BaseModel, prefix: str = "") -> list[str]:
    paths: list[str] = []
    for name in sorted(model.model_fields_set - _DISPLAY_FIELDS - {"schema_version"}):
        path = f"{prefix}/{name}"
        paths.append(path)
        value = getattr(model, name)
        if isinstance(value, BaseModel):
            paths.extend(_supplied_fields(value, path))
        elif isinstance(value, tuple):
            for index, item in enumerate(value):
                if isinstance(item, BaseModel):
                    member = getattr(item, "id", index)
                    paths.extend(_supplied_fields(item, f"{path}/{member}"))
    return sorted(paths)


def semantic_intent_projection(request: _Mutation) -> dict[str, object]:
    """Return the canonical request-intent-v1 semantic projection."""
    projection = request.model_dump(mode="python", exclude=_DISPLAY_FIELDS)
    if isinstance(request, RunSubmitIntent):
        for name in ("parameters", "seeds"):
            projection[name] = sorted(projection[name], key=lambda item: item["id"])
        for item in projection["parameters"]:
            value = item["value"]
            tag = {bool: "boolean", int: "integer", float: "float", str: "string"}[
                type(value)
            ]
            item["value"] = {"type": tag, "value": value}
    return {
        "profile": "request-intent-v1",
        "operation": request.operation,
        "request": projection,
        "supplied_fields": request.supplied_fields,
    }


def semantic_intent_digest(request: _Mutation) -> QualifiedSHA256:
    """Digest the type-tagged request-intent-v1 semantic projection."""
    return canonical_digest(semantic_intent_projection(request))


PUBLIC_BOUNDARY_MODELS = (
    ProjectInspectRequest,
    ProjectInspection,
    StudyValidateRequest,
    SpecificationValidationReport,
    StudyPlanRequest,
    StudyPlanPreview,
    StudyGetRequest,
    StudyEvidenceView,
    ExperimentValidateRequest,
    ExperimentPlanRequest,
    RunPlanPreview,
    RunSubmitIntent,
    RunSubmissionResult,
    RunStatusRequest,
    RunStatusView,
    RunCompareRequest,
    ComparisonPreview,
    RunComparisonResult,
    RunReproduceRequest,
    ReproductionPreview,
    RunReproductionResult,
    RunPromoteRequest,
    PromotionPreview,
    RunPromotionResult,
    StudySynthesizeRequest,
    StudyReviewDraft,
)

__all__ = [model.__name__ for model in PUBLIC_BOUNDARY_MODELS] + [
    "EvidenceExclusion",
    "semantic_intent_digest",
    "semantic_intent_projection",
]

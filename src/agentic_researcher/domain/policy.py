"""Durable policy admission decisions without runtime enforcement behavior."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.evidence import Comparison
from agentic_researcher.domain.identifiers import (
    CanonicalizationProfile,
    HumanSlug,
    QualifiedSHA256,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.models import (
    ApprovalAction,
    ApprovalDecision,
    CapabilityCheck,
    ProjectSpec,
    Run,
)
from agentic_researcher.domain.references import (
    ExactOwnerRef,
    ProjectSpecificationRef,
    RecordRef,
    SpecificationRef,
    record_ref,
    specification_ref,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]


class _PolicyModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PolicyRequestIdentity(_PolicyModel):
    """Exact identity of the canonical request evaluated by policy."""

    id: UUIDv4String
    schema_version: SupportedSchemaVersion
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


class PolicyReason(_PolicyModel):
    """A stable, auditable reason for one policy outcome."""

    code: HumanSlug
    detail: NonEmptyString


class PolicyConstraint(_PolicyModel):
    """One applicable constraint and its evaluated state."""

    id: HumanSlug
    satisfied: StrictBool
    detail: NonEmptyString


class PolicyDecision(_PolicyModel):
    """Immutable evidence of policy admission, not authority or enforcement."""

    record_kind: ClassVar[Literal["policy-decision"]] = "policy-decision"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    project: ProjectSpecificationRef
    action: ApprovalAction
    subject: ExactOwnerRef
    request: PolicyRequestIdentity
    outcome: ApprovalDecision
    reasons: tuple[PolicyReason, ...] = Field(min_length=1)
    constraints: tuple[PolicyConstraint, ...]
    capabilities: tuple[CapabilityCheck, ...]
    actor: NonEmptyString
    decided_at: AwareDatetime
    supersedes: RecordRef | None = None

    @field_validator("decided_at")
    @classmethod
    def require_utc_decided_at(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("decided_at must use UTC")
        return value

    @model_validator(mode="after")
    def require_coherent_audit_record(self) -> Self:
        _require_unique_values(
            "policy reason codes", tuple(r.code for r in self.reasons)
        )
        _require_unique_values(
            "policy constraint identifiers",
            tuple(constraint.id for constraint in self.constraints),
        )
        _require_unique_values(
            "policy capability identifiers",
            tuple(capability.id for capability in self.capabilities),
        )
        if self.outcome == "allow":
            if any(not constraint.satisfied for constraint in self.constraints):
                raise ValueError(
                    "an allow decision cannot have unsatisfied constraints"
                )
            if any(not capability.available for capability in self.capabilities):
                raise ValueError(
                    "an allow decision cannot require unavailable capabilities"
                )
        if self.supersedes is not None:
            if self.supersedes.kind != "policy-decision":
                raise ValueError(
                    "PolicyDecision supersedes must reference a policy decision"
                )
            if self.supersedes.id == self.id:
                raise ValueError("a PolicyDecision cannot supersede itself")
        return self

    def exact_ref(self) -> RecordRef:
        """Return this immutable decision's exact content reference."""
        return record_ref(self)


def validate_policy_decision(
    project: ProjectSpec,
    decision: PolicyDecision,
    *,
    subject_records: Sequence[BaseModel] = (),
    prior_decisions: Sequence[PolicyDecision] = (),
) -> None:
    """Resolve the exact Project, subject, and optional correction scope."""
    expected_project = specification_ref(project)
    if decision.project != expected_project:
        raise ValueError("PolicyDecision references the wrong ProjectSpec revision")

    if isinstance(decision.subject, ProjectSpecificationRef):
        if decision.subject != expected_project:
            raise ValueError("PolicyDecision subject belongs to the wrong Project")
    else:
        _validate_subject_scope(project, decision.subject, subject_records)

    if decision.supersedes is not None:
        prior = _require_resolved(
            decision.supersedes,
            _exact_record_map(prior_decisions),
            "PolicyDecision supersedes",
        )
        if not isinstance(prior, PolicyDecision):
            raise ValueError(
                "PolicyDecision supersedes resolved to the wrong record type"
            )
        unchanged_scope = (
            prior.project == decision.project
            and prior.action == decision.action
            and prior.subject == decision.subject
            and prior.request == decision.request
        )
        if not unchanged_scope:
            raise ValueError(
                "PolicyDecision cannot supersede a different request scope"
            )
        if decision.decided_at < prior.decided_at:
            raise ValueError("PolicyDecision cannot predate the record it supersedes")


def _validate_subject_scope(
    project: ProjectSpec,
    subject: ExactOwnerRef,
    records: Sequence[BaseModel],
) -> None:
    expected_project = specification_ref(project)
    if not isinstance(subject, RecordRef):
        if subject.project_uid != project.project_uid:
            raise ValueError("PolicyDecision subject belongs to the wrong Project")
        matching = [
            record
            for record in records
            if _specification_ref(record, project.project_uid) == subject
        ]
        if not matching:
            raise ValueError(
                "PolicyDecision subject is absent from the supplied records"
            )
        return

    record = _require_resolved(
        subject,
        _exact_record_map(records),
        "PolicyDecision subject",
    )
    if isinstance(record, Run) and record.project_spec != expected_project:
        raise ValueError("PolicyDecision subject belongs to the wrong Project")
    record_project = getattr(record, "project_spec", None)
    if record_project is not None and record_project != expected_project:
        raise ValueError("PolicyDecision subject belongs to the wrong Project")
    decision_project = getattr(record, "project", None)
    if isinstance(decision_project, ProjectSpecificationRef):
        if decision_project != expected_project:
            raise ValueError("PolicyDecision subject belongs to the wrong Project")
    record_study = getattr(record, "study", None)
    if record_study is not None and record_study.project_uid != project.project_uid:
        raise ValueError("PolicyDecision subject belongs to the wrong Project")

    resolved = _exact_record_map(records)
    run_reference = getattr(record, "run", None)
    if isinstance(run_reference, RecordRef) and run_reference.kind == "run":
        run = _require_resolved(run_reference, resolved, "PolicyDecision subject Run")
        if not isinstance(run, Run) or run.project_spec != expected_project:
            raise ValueError("PolicyDecision subject belongs to the wrong Project")

    if isinstance(record, Comparison):
        for item in record.inputs:
            compared_run = _require_resolved(
                item.run,
                resolved,
                "PolicyDecision comparison Run",
            )
            if (
                not isinstance(compared_run, Run)
                or compared_run.project_spec != expected_project
            ):
                raise ValueError("PolicyDecision subject belongs to the wrong Project")


def _specification_ref(record: BaseModel, project_uid: str) -> SpecificationRef | None:
    kind = getattr(type(record), "specification_kind", None)
    if kind is None:
        return None
    return specification_ref(record, project_uid=project_uid)


def _exact_record_map(records: Iterable[BaseModel]) -> dict[tuple[str, str], BaseModel]:
    resolved: dict[tuple[str, str], BaseModel] = {}
    references: dict[tuple[str, str], RecordRef] = {}
    for record in records:
        reference = record_ref(record)
        key = (reference.kind, reference.id)
        if key in references and references[key] != reference:
            raise ValueError("resolved records contain conflicting exact identities")
        references[key] = reference
        resolved[key] = record
    return resolved


def _require_resolved(
    reference: RecordRef,
    resolved: dict[tuple[str, str], BaseModel],
    label: str,
) -> BaseModel:
    record = resolved.get((reference.kind, reference.id))
    if record is None:
        raise ValueError(f"{label} is absent from the supplied records")
    if record_ref(record) != reference:
        raise ValueError(f"{label} does not match its exact reference")
    return record


def _require_unique_values(label: str, values: Sequence[object]) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label} are not allowed")


__all__ = [
    "PolicyConstraint",
    "PolicyDecision",
    "PolicyReason",
    "PolicyRequestIdentity",
    "validate_policy_decision",
]

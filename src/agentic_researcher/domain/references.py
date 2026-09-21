"""Closed exact-reference families for specifications and generated records."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentic_researcher.domain.canonicalization import canonical_digest
from agentic_researcher.domain.identifiers import (
    CanonicalizationProfile,
    ExactSchemaVersion,
    HumanSlug,
    PositiveRevision,
    QualifiedSHA256,
    SupportedSchemaVersion,
    UUIDv4String,
)

SpecificationKind: TypeAlias = Literal["project", "study", "experiment"]
RecordKind: TypeAlias = Literal[
    "run",
    "execution-attempt",
    "artifact-ref",
    "observation",
    "validation-result",
    "comparison",
    "policy-decision",
    "study-synthesis",
    "run-evidence-manifest",
    "promotion",
    "archive",
    "deletion",
    "hold",
    "publication",
    "export-manifest",
]
_RECORD_KINDS = frozenset(get_args(RecordKind))
SpecificationMemberKind: TypeAlias = Literal[
    "adapter",
    "executor",
    "storage-backend",
    "claim",
    "dataset",
    "planned-experiment",
    "evidence-requirement",
    "study-link",
    "input",
    "variable",
    "parameter",
    "seed",
    "output",
    "validation-check",
    "dependency-identity",
    "environment-identity",
]

_MEMBER_OWNER_KINDS: dict[str, frozenset[str]] = {
    "project": frozenset({"adapter", "executor", "storage-backend"}),
    "study": frozenset(
        {
            "claim",
            "dataset",
            "planned-experiment",
            "evidence-requirement",
            "study-link",
        }
    ),
    "experiment": frozenset(
        {"input", "variable", "parameter", "seed", "output", "validation-check"}
    ),
    "run": frozenset(
        {
            "input",
            "parameter",
            "seed",
            "output",
            "validation-check",
            "dependency-identity",
            "environment-identity",
        }
    ),
}


class _ReferenceModel(BaseModel):
    """Common immutable and closed behavior for exact references."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ProjectSpecificationRef(_ReferenceModel):
    """Exact reference to one ProjectSpec revision and canonical content."""

    kind: Literal["project"]
    project_uid: UUIDv4String
    project_id: HumanSlug
    revision: PositiveRevision
    schema_version: SupportedSchemaVersion
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


class StudySpecificationRef(_ReferenceModel):
    """Exact reference to one StudySpec revision with full Project ancestry."""

    kind: Literal["study"]
    project_uid: UUIDv4String
    study_id: HumanSlug
    revision: PositiveRevision
    schema_version: ExactSchemaVersion
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


class ExperimentSpecificationRef(_ReferenceModel):
    """Exact reference to one ExperimentSpec revision with full ancestry."""

    kind: Literal["experiment"]
    project_uid: UUIDv4String
    study_id: HumanSlug
    experiment_id: HumanSlug
    revision: PositiveRevision
    schema_version: ExactSchemaVersion
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256


SpecificationRef: TypeAlias = Annotated[
    ProjectSpecificationRef | StudySpecificationRef | ExperimentSpecificationRef,
    Field(discriminator="kind"),
]


class RecordRef(_ReferenceModel):
    """Exact reference to one immutable generated record."""

    kind: RecordKind
    id: UUIDv4String
    schema_version: ExactSchemaVersion
    canonicalization: CanonicalizationProfile
    digest: QualifiedSHA256

    @model_validator(mode="after")
    def require_implemented_record_version(self) -> RecordRef:
        if self.schema_version == 2 and self.kind != "run":
            raise ValueError("schema_version 2 is implemented only for Run records")
        return self

    @classmethod
    def from_record(cls, record: BaseModel) -> RecordRef:
        """Build a reference after checking that the model is durably citable."""
        return record_ref(record)

    @classmethod
    def from_run(cls, run: BaseModel) -> RecordRef:
        """Compatibility constructor for the former ``RunReference`` name."""
        reference = record_ref(run)
        if reference.kind != "run":
            raise ValueError("RunReference.from_run requires a Run record")
        return reference


ExactOwnerRef: TypeAlias = Annotated[
    ProjectSpecificationRef
    | StudySpecificationRef
    | ExperimentSpecificationRef
    | RecordRef,
    Field(discriminator="kind"),
]


class SpecificationMemberRef(_ReferenceModel):
    """Exact reference to one named member of an exact owning record."""

    owner: ExactOwnerRef
    kind: SpecificationMemberKind
    member_id: HumanSlug

    @model_validator(mode="after")
    def require_compatible_owner(self) -> SpecificationMemberRef:
        allowed = _MEMBER_OWNER_KINDS.get(self.owner.kind, frozenset())
        if self.kind not in allowed:
            raise ValueError(
                f"member kind {self.kind!r} is not valid for owner "
                f"kind {self.owner.kind!r}"
            )
        return self


def specification_ref(
    specification: BaseModel,
    *,
    project_uid: str | None = None,
) -> SpecificationRef:
    """Build the exact reference appropriate for a validated specification."""
    kind = getattr(type(specification), "specification_kind", None)
    common = {
        "revision": _model_attribute(specification, "revision"),
        "schema_version": _model_attribute(specification, "schema_version"),
        "canonicalization": "ar-jcs-v1",
        "digest": canonical_digest(specification),
    }
    if kind == "project":
        return ProjectSpecificationRef(
            kind="project",
            project_uid=_model_attribute(specification, "project_uid"),
            project_id=_model_attribute(specification, "id"),
            **common,
        )
    if project_uid is None:
        raise ValueError(f"a {kind or 'non-project'} reference requires project_uid")
    if kind == "study":
        return StudySpecificationRef(
            kind="study",
            project_uid=project_uid,
            study_id=_model_attribute(specification, "id"),
            **common,
        )
    if kind == "experiment":
        return ExperimentSpecificationRef(
            kind="experiment",
            project_uid=project_uid,
            study_id=_model_attribute(specification, "study_id"),
            experiment_id=_model_attribute(specification, "id"),
            **common,
        )
    raise TypeError("exact specification references require a domain specification")


def record_ref(record: BaseModel) -> RecordRef:
    """Build an exact reference to a validated, immutable generated record."""
    kind = getattr(type(record), "record_kind", None)
    if kind == "execution-attempt" and not getattr(record, "is_finalized", False):
        raise ValueError("an ExecutionAttempt must be finalized before it is citable")
    if kind not in _RECORD_KINDS:
        raise TypeError("exact record references require a citable domain record")
    return RecordRef(
        kind=kind,
        id=_model_attribute(record, "id"),
        schema_version=_model_attribute(record, "schema_version"),
        canonicalization="ar-jcs-v1",
        digest=canonical_digest(record),
    )


def _model_attribute(model: BaseModel, name: str) -> object:
    try:
        return getattr(model, name)
    except AttributeError as error:
        raise TypeError(f"{type(model).__name__} has no {name!r} field") from error


# Preserve the public import names while replacing their preliminary shapes.
SpecificationReference: TypeAlias = SpecificationRef
RunReference = RecordRef


__all__ = [
    "ExactOwnerRef",
    "ExperimentSpecificationRef",
    "ProjectSpecificationRef",
    "RecordKind",
    "RecordRef",
    "RunReference",
    "SpecificationKind",
    "SpecificationMemberKind",
    "SpecificationMemberRef",
    "SpecificationRef",
    "SpecificationReference",
    "StudySpecificationRef",
    "record_ref",
    "specification_ref",
]

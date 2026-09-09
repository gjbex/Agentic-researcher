"""Researcher-approved Study synthesis records and graph validation."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Annotated, ClassVar, Literal, Self, TypeAlias

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.evidence import Comparison
from agentic_researcher.domain.identifiers import (
    HumanSlug,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.lifecycles import StudyLifecycleEvent
from agentic_researcher.domain.manifests import RunEvidenceManifest
from agentic_researcher.domain.models import (
    ExecutionAttempt,
    ExperimentSpec,
    ProjectSpec,
    Run,
    StudySpec,
    validate_study_membership,
)
from agentic_researcher.domain.references import (
    RecordRef,
    SpecificationMemberRef,
    StudySpecificationRef,
    record_ref,
    specification_ref,
)

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
ClaimConclusion: TypeAlias = Literal[
    "supported", "contradicted", "mixed", "inconclusive"
]
_SYNTHESIS_EVIDENCE_KINDS = frozenset(
    {"artifact-ref", "observation", "validation-result", "comparison"}
)


class _SynthesisModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SynthesisEvidenceSelection(_SynthesisModel):
    """One included or excluded result attributed to a Study claim."""

    id: HumanSlug
    claim: SpecificationMemberRef
    run: RecordRef
    evidence_manifest: RecordRef
    selected_attempt: RecordRef | None = None
    evidence: tuple[RecordRef, ...]
    rationale: NonEmptyString

    @model_validator(mode="after")
    def require_exact_evidence_kinds(self) -> Self:
        _require_kind("selection claim", self.claim, "claim")
        _require_kind("selection Run", self.run, "run")
        _require_kind(
            "selection evidence manifest",
            self.evidence_manifest,
            "run-evidence-manifest",
        )
        if self.selected_attempt is not None:
            _require_kind(
                "selection attempt",
                self.selected_attempt,
                "execution-attempt",
            )
        if any(ref.kind not in _SYNTHESIS_EVIDENCE_KINDS for ref in self.evidence):
            raise ValueError("selection evidence contains a non-evidence record")
        _require_unique_refs("selection evidence", self.evidence)
        return self


class ClaimDisposition(_SynthesisModel):
    """The explicit Study-level conclusion and evidence inventory for one claim."""

    claim: SpecificationMemberRef
    conclusion: ClaimConclusion
    supporting_evidence: tuple[HumanSlug, ...]
    conflicting_evidence: tuple[HumanSlug, ...]
    missing_evidence: tuple[NonEmptyString, ...]
    excluded_evidence: tuple[HumanSlug, ...]
    rationale: NonEmptyString

    @model_validator(mode="after")
    def require_coherent_conclusion(self) -> Self:
        _require_kind("claim disposition", self.claim, "claim")
        for name in (
            "supporting_evidence",
            "conflicting_evidence",
            "missing_evidence",
            "excluded_evidence",
        ):
            _require_unique_values(name, getattr(self, name))

        categorized = set(self.supporting_evidence) | set(self.conflicting_evidence)
        if set(self.supporting_evidence) & set(self.conflicting_evidence):
            raise ValueError("evidence cannot both support and conflict with a claim")
        if self.conclusion == "supported" and not self.supporting_evidence:
            raise ValueError("a supported claim requires supporting evidence")
        if self.conclusion == "contradicted" and not self.conflicting_evidence:
            raise ValueError("a contradicted claim requires conflicting evidence")
        if self.conclusion == "mixed" and not (
            self.supporting_evidence and self.conflicting_evidence
        ):
            raise ValueError(
                "a mixed claim requires supporting and conflicting evidence"
            )
        if self.conclusion == "inconclusive" and not (
            categorized or self.missing_evidence or self.excluded_evidence
        ):
            raise ValueError("an inconclusive claim requires an explicit evidence gap")
        return self


class SynthesisConflict(_SynthesisModel):
    """A conflict among selected evidence that must remain visible."""

    id: HumanSlug
    claims: tuple[SpecificationMemberRef, ...] = Field(min_length=1)
    evidence: tuple[HumanSlug, ...] = Field(min_length=1)
    description: NonEmptyString
    resolution: NonEmptyString | None = None

    @model_validator(mode="after")
    def require_unique_links(self) -> Self:
        if any(claim.kind != "claim" for claim in self.claims):
            raise ValueError("synthesis conflicts may reference only claim members")
        _require_unique_values("conflict claims", self.claims)
        _require_unique_values("conflict evidence", self.evidence)
        return self


class StudySynthesis(_SynthesisModel):
    """One immutable, researcher-approved conclusion over exact Study evidence."""

    record_kind: ClassVar[Literal["study-synthesis"]] = "study-synthesis"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    study: StudySpecificationRef
    included_evidence: tuple[SynthesisEvidenceSelection, ...]
    excluded_evidence: tuple[SynthesisEvidenceSelection, ...]
    claim_dispositions: tuple[ClaimDisposition, ...] = Field(min_length=1)
    conflicts: tuple[SynthesisConflict, ...]
    limitations: tuple[NonEmptyString, ...]
    unresolved_questions: tuple[NonEmptyString, ...]
    rationale: NonEmptyString
    approved_by: NonEmptyString
    accepted_at: AwareDatetime
    supersedes: RecordRef | None = None

    @field_validator("accepted_at")
    @classmethod
    def require_utc_accepted_at(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("accepted_at must use UTC")
        return value

    @model_validator(mode="after")
    def require_complete_local_evidence_map(self) -> Self:
        if self.supersedes is not None:
            _require_kind(
                "StudySynthesis supersedes", self.supersedes, "study-synthesis"
            )
            if self.supersedes.id == self.id:
                raise ValueError("a StudySynthesis cannot supersede itself")

        all_selections = (*self.included_evidence, *self.excluded_evidence)
        _require_unique_ids("synthesis evidence selection", all_selections)
        included_values = {
            _selection_identity(selection) for selection in self.included_evidence
        }
        excluded_values = {
            _selection_identity(selection) for selection in self.excluded_evidence
        }
        if included_values & excluded_values:
            raise ValueError("evidence cannot be both included and excluded")
        _require_unique_values(
            "synthesis evidence selection identities",
            tuple(_selection_identity(selection) for selection in all_selections),
        )
        _require_unique_ids("synthesis conflict", self.conflicts)
        disposition_claims = tuple(item.claim for item in self.claim_dispositions)
        _require_unique_values("claim disposition", disposition_claims)

        expected_owner = self.study
        for selection in all_selections:
            if selection.claim.owner != expected_owner:
                raise ValueError("synthesis evidence cites a claim from another Study")
        for disposition in self.claim_dispositions:
            if disposition.claim.owner != expected_owner:
                raise ValueError("claim disposition belongs to another Study")
        for conflict in self.conflicts:
            if any(claim.owner != expected_owner for claim in conflict.claims):
                raise ValueError("synthesis conflict belongs to another Study")

        included = {item.id: item for item in self.included_evidence}
        excluded = {item.id: item for item in self.excluded_evidence}
        used_included: set[str] = set()
        used_excluded: set[str] = set()
        for disposition in self.claim_dispositions:
            supporting = set(disposition.supporting_evidence)
            conflicting = set(disposition.conflicting_evidence)
            rejected = set(disposition.excluded_evidence)
            _require_known("supporting evidence", supporting, included)
            _require_known("conflicting evidence", conflicting, included)
            _require_known("excluded evidence", rejected, excluded)
            for selection_id in supporting | conflicting:
                if included[selection_id].claim != disposition.claim:
                    raise ValueError(
                        "included evidence is attributed to the wrong claim"
                    )
            for selection_id in rejected:
                if excluded[selection_id].claim != disposition.claim:
                    raise ValueError(
                        "excluded evidence is attributed to the wrong claim"
                    )
            used_included.update(supporting | conflicting)
            used_excluded.update(rejected)

        if used_included != included.keys():
            raise ValueError("every included evidence selection must be categorized")
        if used_excluded != excluded.keys():
            raise ValueError("every excluded evidence selection must be reported")

        selection_ids = included.keys() | excluded.keys()
        for conflict in self.conflicts:
            _require_known("conflict evidence", conflict.evidence, selection_ids)
        return self

    def exact_ref(self) -> RecordRef:
        """Return this accepted synthesis's exact content reference."""
        return record_ref(self)


def validate_study_synthesis(
    project: ProjectSpec,
    study: StudySpec,
    synthesis: StudySynthesis,
    *,
    experiments: Sequence[ExperimentSpec],
    runs: Sequence[Run],
    manifests: Sequence[RunEvidenceManifest],
    attempts: Sequence[ExecutionAttempt] = (),
    evidence_records: Sequence[BaseModel] = (),
    prior_syntheses: Sequence[StudySynthesis] = (),
) -> None:
    """Resolve a synthesis against the exact Study and selected evidence graph."""
    validate_study_membership(project, study)
    expected_project = specification_ref(project)
    expected_study = specification_ref(study, project_uid=project.project_uid)
    if synthesis.study != expected_study:
        raise ValueError("StudySynthesis references the wrong StudySpec revision")

    actual_claims = {
        SpecificationMemberRef(owner=expected_study, kind="claim", member_id=claim.id)
        for claim in study.claims
    }
    disposition_claims = {item.claim for item in synthesis.claim_dispositions}
    if disposition_claims != actual_claims:
        raise ValueError("StudySynthesis must report every claim in its StudySpec")

    resolved_runs = _exact_record_map(runs)
    resolved_manifests = _exact_record_map(manifests)
    resolved_attempts = _exact_record_map(attempts)
    resolved_evidence = _exact_record_map(evidence_records)
    experiment_refs = {
        specification_ref(experiment, project_uid=project.project_uid): experiment
        for experiment in experiments
    }
    all_selections = (*synthesis.included_evidence, *synthesis.excluded_evidence)
    for selection in all_selections:
        run = _require_resolved(selection.run, resolved_runs, "synthesis Run")
        if not isinstance(run, Run):
            raise ValueError("synthesis Run resolved to the wrong record type")
        if run.project_spec != expected_project or run.study_spec != expected_study:
            raise ValueError("synthesis Run belongs to the wrong Study")
        if run.experiment_spec not in experiment_refs:
            raise ValueError("synthesis Run references an unresolved ExperimentSpec")
        experiment = experiment_refs[run.experiment_spec]
        if experiment.study_id != study.id:
            raise ValueError("synthesis Run belongs to an Experiment in another Study")

        manifest = _require_resolved(
            selection.evidence_manifest,
            resolved_manifests,
            "synthesis evidence manifest",
        )
        if not isinstance(manifest, RunEvidenceManifest):
            raise ValueError("synthesis manifest resolved to the wrong record type")
        if manifest.run != selection.run:
            raise ValueError("synthesis manifest belongs to the wrong Run")

        if selection.selected_attempt is not None:
            attempt = _require_resolved(
                selection.selected_attempt,
                resolved_attempts,
                "synthesis selected attempt",
            )
            if not isinstance(attempt, ExecutionAttempt):
                raise ValueError("selected attempt resolved to the wrong record type")
            if not attempt.is_finalized:
                raise ValueError("synthesis selected attempt must be finalized")
            if attempt.run != selection.run:
                raise ValueError("synthesis selected attempt belongs to the wrong Run")
            if selection.selected_attempt not in manifest.attempts:
                raise ValueError(
                    "synthesis selected attempt is absent from its manifest"
                )

        manifest_evidence = {
            *manifest.observations,
            *manifest.validation_results,
            *manifest.comparisons,
            *manifest.artifacts,
        }
        for reference in selection.evidence:
            evidence = _require_resolved(
                reference,
                resolved_evidence,
                "synthesis evidence",
            )
            if reference not in manifest_evidence:
                raise ValueError("synthesis evidence is absent from its manifest")
            attributed_run = getattr(evidence, "run", None)
            if attributed_run is not None and attributed_run != selection.run:
                raise ValueError("synthesis evidence belongs to the wrong Run")
            if isinstance(evidence, Comparison) and selection.run not in {
                item.run for item in evidence.inputs
            }:
                raise ValueError("synthesis comparison does not include its Run")

    if synthesis.supersedes is not None:
        prior = _require_resolved(
            synthesis.supersedes,
            _exact_record_map(prior_syntheses),
            "StudySynthesis supersedes",
        )
        if not isinstance(prior, StudySynthesis):
            raise ValueError(
                "StudySynthesis supersedes resolved to the wrong record type"
            )
        if prior.study != synthesis.study:
            raise ValueError("StudySynthesis cannot supersede a different Study")
        if synthesis.accepted_at < prior.accepted_at:
            raise ValueError("StudySynthesis cannot predate the record it supersedes")


def validate_study_completion(
    project: ProjectSpec,
    study: StudySpec,
    synthesis: StudySynthesis,
    completion_event: StudyLifecycleEvent,
    *,
    experiments: Sequence[ExperimentSpec],
    runs: Sequence[Run],
    manifests: Sequence[RunEvidenceManifest],
    attempts: Sequence[ExecutionAttempt] = (),
    evidence_records: Sequence[BaseModel] = (),
    prior_syntheses: Sequence[StudySynthesis] = (),
) -> None:
    """Require a graph-valid accepted synthesis for one completion event."""
    validate_study_synthesis(
        project,
        study,
        synthesis,
        experiments=experiments,
        runs=runs,
        manifests=manifests,
        attempts=attempts,
        evidence_records=evidence_records,
        prior_syntheses=prior_syntheses,
    )
    if completion_event.state != "completed":
        raise ValueError("Study completion validation requires a completed event")
    if completion_event.study_spec != synthesis.study:
        raise ValueError("completion event belongs to a different Study")
    if completion_event.synthesis != synthesis.exact_ref():
        raise ValueError("completion event does not name the accepted StudySynthesis")


def _exact_record_map(records: Iterable[BaseModel]) -> dict[tuple[str, str], BaseModel]:
    resolved: dict[tuple[str, str], BaseModel] = {}
    references: dict[tuple[str, str], RecordRef] = {}
    for record in records:
        if isinstance(record, ExecutionAttempt) and not record.is_finalized:
            raise ValueError("synthesis selected attempt must be finalized")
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


def _require_kind(
    label: str,
    reference: SpecificationMemberRef | RecordRef,
    kind: str,
) -> None:
    if reference.kind != kind:
        raise ValueError(f"{label} must reference a {kind}")


def _selection_identity(selection: SynthesisEvidenceSelection) -> tuple[object, ...]:
    return (
        selection.claim,
        selection.run,
        selection.evidence_manifest,
        selection.selected_attempt,
        selection.evidence,
    )


def _require_unique_ids(label: str, values: Sequence[object]) -> None:
    _require_unique_values(label, tuple(getattr(value, "id") for value in values))


def _require_unique_refs(label: str, references: Sequence[RecordRef]) -> None:
    _require_unique_values(
        label,
        tuple((reference.kind, reference.id) for reference in references),
    )


def _require_unique_values(label: str, values: Sequence[object]) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label} values are not allowed")


def _require_known(
    label: str, values: Iterable[object], known: Iterable[object]
) -> None:
    unknown = set(values) - set(known)
    if unknown:
        raise ValueError(f"{label} contains unknown identifiers")


__all__ = [
    "ClaimConclusion",
    "ClaimDisposition",
    "StudySynthesis",
    "SynthesisConflict",
    "SynthesisEvidenceSelection",
    "validate_study_completion",
    "validate_study_synthesis",
]

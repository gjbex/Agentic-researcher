"""Read-only assembly of exact Study evidence for researcher review."""

from __future__ import annotations

from dataclasses import dataclass

from agentic_researcher.application.contracts import (
    CandidateAssociation,
    ExactStudySelector,
    ReadinessFinding,
    StudyReviewDraft,
    StudySynthesizeRequest,
)
from agentic_researcher.application.discovery import ConfigurationQueryService
from agentic_researcher.application.evidence_selection import (
    validate_evidence_selection,
)
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    EvidenceSelection,
    ExecutionAttempt,
    Observation,
    RecordRef,
    Run,
    RunEvidenceManifest,
    SpecificationMemberRef,
    ValidationResult,
    specification_ref,
    validate_run_evidence_manifest,
    validate_study_membership,
)
from agentic_researcher.ports.artifacts import ArtifactStorePort
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.queries import ImmutableRecordQueryRepository


@dataclass(frozen=True, slots=True)
class _ResolvedEvidence:
    selection: EvidenceSelection
    run: Run
    attempt: ExecutionAttempt
    manifest: RunEvidenceManifest
    validation_results: tuple[ValidationResult, ...]
    comparisons: tuple[Comparison, ...]
    gaps: tuple[ReadinessFinding, ...]


class StudyReviewService:
    """Assemble a conservative draft without accepting scientific claims."""

    def __init__(
        self,
        configuration: ConfigurationQueryService,
        records: ImmutableRecordQueryRepository,
        *,
        artifact_stores: dict[str, ArtifactStorePort] | None = None,
    ) -> None:
        self._configuration = configuration
        self._records = records
        self._artifact_stores = dict(artifact_stores or {})

    def synthesize(
        self, request: StudySynthesizeRequest, *, context: OperationContext
    ) -> StudyReviewDraft:
        project, study = self._configuration.resolve_study(
            ExactStudySelector(kind="exact", reference=request.study), context=context
        )
        validate_study_membership(project, study)
        study_ref = specification_ref(study, project_uid=project.project_uid)
        project_ref = specification_ref(project)
        if study_ref != request.study:
            raise _failure(
                "reference.stale",
                "The selected Study does not match its exact specification reference.",
                context,
            )

        included = tuple(
            self._resolve(selection, project_ref, study_ref, context)
            for selection in request.evidence
        )
        excluded = tuple(
            self._resolve(item.selection, project_ref, study_ref, context)
            for item in request.excluded
        )
        requirement_refs = {
            requirement.id: SpecificationMemberRef(
                owner=study_ref,
                kind="evidence-requirement",
                member_id=requirement.id,
            )
            for requirement in study.evidence_requirements
        }

        candidates: list[CandidateAssociation] = []
        gaps = [finding for item in (*included, *excluded) for finding in item.gaps]
        limitations = [
            "This is a read-only review draft; candidate associations are not accepted claim dispositions.",
            "Narrative supports_when and rejects_when predicates require researcher review and are not evaluated automatically.",
            *study.synthesis.limitations,
            *(
                limitation
                for requirement in study.evidence_requirements
                for limitation in requirement.limitations
            ),
        ]
        included_experiments: dict[str, list[_ResolvedEvidence]] = {}
        excluded_experiments: dict[str, list[_ResolvedEvidence]] = {}
        excluded_reasons = {
            item.selection.model_dump_json(): item.reason for item in request.excluded
        }
        for resolved in included:
            experiment_id = resolved.run.experiment_spec.experiment_id
            included_experiments.setdefault(experiment_id, []).append(resolved)
            matched = tuple(
                requirement
                for requirement in study.evidence_requirements
                if experiment_id in requirement.experiment_ids
            )
            if not matched:
                limitations.append(
                    f"Included Run {resolved.selection.run.id} has no declared evidence-requirement association in this Study revision."
                )
            disposition, reason = _candidate_outcome(resolved)
            for requirement in matched:
                candidates.append(
                    CandidateAssociation(
                        requirement=requirement_refs[requirement.id],
                        evidence=resolved.selection,
                        disposition=disposition,
                        reason=reason,
                    )
                )

        for resolved in excluded:
            experiment_id = resolved.run.experiment_spec.experiment_id
            excluded_experiments.setdefault(experiment_id, []).append(resolved)

        for requirement in study.evidence_requirements:
            reference = requirement_refs[requirement.id]
            for experiment_id in requirement.experiment_ids:
                if included_experiments.get(experiment_id):
                    continue
                excluded_matches = excluded_experiments.get(experiment_id, [])
                if excluded_matches:
                    reasons = tuple(
                        excluded_reasons[item.selection.model_dump_json()]
                        for item in excluded_matches
                    )
                    gaps.append(
                        ReadinessFinding(
                            code="evidence.excluded",
                            status="missing",
                            message=(
                                f"Declared Experiment {experiment_id!r} has only excluded evidence: "
                                + "; ".join(reasons)
                            ),
                            reference=reference,
                        )
                    )
                else:
                    gaps.append(
                        ReadinessFinding(
                            code="evidence.missing",
                            status="missing",
                            message=f"No included evidence was selected for declared Experiment {experiment_id!r}.",
                            reference=reference,
                        )
                    )
            if requirement.reference_ids:
                gaps.append(
                    ReadinessFinding(
                        code="evidence.external-reference-unavailable",
                        status="unavailable",
                        message=(
                            "This command accepts exact Run evidence selections only; "
                            "declared external references remain for researcher review: "
                            + ", ".join(requirement.reference_ids)
                        ),
                        reference=reference,
                    )
                )

        return StudyReviewDraft(
            schema_version=1,
            study=study_ref,
            requirements=tuple(requirement_refs.values()),
            included=request.evidence,
            excluded=request.excluded,
            candidates=tuple(candidates),
            gaps=_unique_findings(gaps),
            limitations=_unique_strings(limitations),
        )

    def _resolve(self, selection, project_ref, study_ref, context):
        run = self._read_exact(selection.run, Run, context)
        if run.project_spec != project_ref:
            raise _failure(
                "reference.stale",
                "Selected evidence belongs to another Project.",
                context,
            )
        if run.study_spec != study_ref:
            raise _failure(
                "reference.stale",
                "Selected evidence belongs to another exact Study revision.",
                context,
            )
        manifest = self._read_exact(selection.manifest, RunEvidenceManifest, context)
        attempt = self._read_exact(selection.attempt, ExecutionAttempt, context)
        try:
            validate_evidence_selection(
                selection, run=run, manifest=manifest, attempt=attempt
            )
        except ValueError as error:
            raise _failure(
                "integrity.incomplete-inventory",
                f"The selected Study evidence is incompatible: {error}",
                context,
            ) from error

        attempts, attempt_gaps = self._load_optional(
            manifest.attempts, ExecutionAttempt, "attempt", context
        )
        observations, observation_gaps = self._load_optional(
            manifest.observations, Observation, "observation", context
        )
        results, result_gaps = self._load_optional(
            manifest.validation_results,
            ValidationResult,
            "validation result",
            context,
        )
        comparisons, comparison_gaps = self._load_optional(
            manifest.comparisons, Comparison, "comparison", context
        )
        artifacts, artifact_gaps = self._load_optional(
            manifest.artifacts, ArtifactRef, "artifact record", context
        )
        predecessor = None
        predecessor_gaps: tuple[ReadinessFinding, ...] = ()
        if manifest.predecessor is not None:
            values, predecessor_gaps = self._load_optional(
                (manifest.predecessor,),
                RunEvidenceManifest,
                "predecessor manifest",
                context,
            )
            predecessor = values[0] if values else None
        gaps = (
            *attempt_gaps,
            *observation_gaps,
            *result_gaps,
            *comparison_gaps,
            *artifact_gaps,
            *predecessor_gaps,
        )
        if not gaps:
            try:
                validate_run_evidence_manifest(
                    run,
                    manifest,
                    attempts=attempts,
                    observations=observations,
                    validation_results=results,
                    comparisons=comparisons,
                    artifacts=artifacts,
                    predecessor=predecessor,
                )
            except ValueError as error:
                raise _failure(
                    "integrity.incomplete-inventory",
                    f"The selected evidence graph is inconsistent: {error}",
                    context,
                ) from error
        payload_gaps = tuple(
            finding
            for artifact in artifacts
            for finding in self._payload_findings(artifact, context)
        )
        return _ResolvedEvidence(
            selection,
            run,
            attempt,
            manifest,
            results,
            comparisons,
            (*gaps, *payload_gaps),
        )

    def _load_optional(self, references, model_type, label, context):
        values = []
        findings = []
        for reference in references:
            try:
                values.append(self._read_exact(reference, model_type, context))
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                findings.append(
                    ReadinessFinding(
                        code="evidence.record-missing",
                        status="missing",
                        message=f"The exact {label} named by the manifest is unavailable.",
                        reference=reference,
                    )
                )
        return tuple(values), tuple(findings)

    def _read_exact(self, reference: RecordRef, model_type, context):
        matches = self._records.find(
            reference.kind, model_type, record_id=reference.id, context=context
        )
        if not matches:
            raise _failure(
                "reference.not-found",
                "The selected exact evidence record does not exist.",
                context,
            )
        if len(matches) != 1:
            raise _failure(
                "reference.ambiguous",
                "The selected evidence record identity is ambiguous.",
                context,
            )
        actual, value = matches[0]
        if actual != reference:
            raise _failure(
                "reference.stale",
                "The selected evidence record does not match its exact reference.",
                context,
            )
        return value

    def _payload_findings(self, artifact, context):
        store = self._artifact_stores.get(artifact.owning_backend)
        if store is None:
            return (
                ReadinessFinding(
                    code="payload.owner-unavailable",
                    status="unavailable",
                    message=f"Artifact owner {artifact.owning_backend!r} is unavailable for read-only verification.",
                    reference=artifact.exact_ref(),
                ),
            )
        try:
            store.verify(artifact, context=context)
        except FrameworkFailure as error:
            if error.code not in {"reference.not-found", "storage.unavailable"}:
                raise
            return (
                ReadinessFinding(
                    code="payload.unavailable",
                    status="unavailable",
                    message="The exact artifact payload is currently unavailable.",
                    reference=artifact.exact_ref(),
                ),
            )
        return ()


def _candidate_outcome(resolved: _ResolvedEvidence):
    if resolved.gaps:
        return (
            "unavailable",
            "The selected exact evidence has missing or unavailable closure members; no claim disposition is inferred.",
        )
    statuses = {
        finding.status
        for result in resolved.validation_results
        for finding in result.findings
    }
    comparison_note = (
        f" The manifest includes {len(resolved.comparisons)} exact comparison record(s)."
        if resolved.comparisons
        else ""
    )
    disclaimer = " This recorded outcome is only a candidate association; the Study's narrative support and rejection rules require researcher review."
    if "failed" in statuses:
        return (
            "negative",
            "The selected evidence contains one or more recorded failed scientific findings; other passed checks do not conceal that negative outcome."
            + comparison_note
            + disclaimer,
        )
    if "passed" in statuses:
        return (
            "positive",
            "All available selected scientific findings passed."
            + comparison_note
            + disclaimer,
        )
    if resolved.attempt.state != "succeeded":
        return (
            "negative",
            f"The selected finalized attempt has operational state {resolved.attempt.state!r}."
            + comparison_note
            + disclaimer,
        )
    return (
        "unavailable",
        "The selected successful attempt has no available finalized scientific findings."
        + comparison_note
        + disclaimer,
    )


def _unique_findings(values):
    result = []
    seen = set()
    for item in values:
        identity = item.model_dump_json()
        if identity not in seen:
            seen.add(identity)
            result.append(item)
    return tuple(result)


def _unique_strings(values):
    return tuple(dict.fromkeys(values))


def _failure(code, message, context):
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change" if code.startswith("reference.") else "never",
        effect="none",
    )


__all__ = ["StudyReviewService"]

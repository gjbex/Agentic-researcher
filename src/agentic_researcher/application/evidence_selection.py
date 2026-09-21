"""Resolved exact-selection checks shared by later queries and mutations."""

from agentic_researcher.domain import ExecutionAttempt, Run, RunEvidenceManifest
from agentic_researcher.domain.selections import EvidenceSelection


def validate_evidence_selection(
    selection: EvidenceSelection,
    *,
    run: Run,
    manifest: RunEvidenceManifest,
    attempt: ExecutionAttempt,
    require_succeeded: bool = False,
) -> None:
    """Verify exact content and membership, not just matching reference kinds."""
    if (
        run.exact_ref() != selection.run
        or manifest.exact_ref() != selection.manifest
        or attempt.exact_ref() != selection.attempt
    ):
        raise ValueError("selected evidence does not match its exact references")
    if manifest.run != selection.run or attempt.run != selection.run:
        raise ValueError("selected manifest and attempt must belong to the source Run")
    if selection.attempt not in manifest.attempts:
        raise ValueError("selected finalized attempt is not a member of the manifest")
    if require_succeeded and attempt.state != "succeeded":
        raise ValueError("reproduction requires a finalized SUCCEEDED source attempt")


def validate_reproduction_source(
    reproduced: Run,
    source: Run,
    manifest: RunEvidenceManifest,
    attempt: ExecutionAttempt,
) -> None:
    selection = getattr(reproduced, "reproduction_source", None)
    if selection is None:
        raise ValueError("reproduced Run requires exact source linkage")
    validate_evidence_selection(
        selection,
        run=source,
        manifest=manifest,
        attempt=attempt,
        require_succeeded=True,
    )
    if source.id == reproduced.id:
        raise ValueError("reproduction must create a distinct Run")
    source_scope = (
        source.project_spec.project_uid,
        source.study_spec.study_id,
        source.experiment_spec.experiment_id,
    )
    target_scope = (
        reproduced.project_spec.project_uid,
        reproduced.study_spec.study_id,
        reproduced.experiment_spec.experiment_id,
    )
    if source_scope != target_scope:
        raise ValueError(
            "reproduction source and target must share scientific ancestry"
        )

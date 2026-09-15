"""Tests for accepted Study synthesis and its resolved evidence graph.

Compact schema sketch:

- StudySynthesis has one exact StudySpec parent and an optional exact
  StudySynthesis correction predecessor.
- Included and excluded selections each bind one claim member, Run, evidence
  manifest, optional finalized attempt, exact evidence records, and rationale.
- Every Study claim has one disposition that explicitly inventories supporting,
  conflicting, missing, and excluded evidence. Collections preserve deliberate
  researcher order while duplicate local identities are rejected.
"""

from __future__ import annotations

import json
import tomllib
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ExperimentSpec,
    ProjectSpec,
    SpecificationMemberRef,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    SynthesisEvidenceSelection,
    canonical_digest,
    project_study_state,
    specification_ref,
    validate_study_completion,
    validate_study_synthesis,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_evidence_records import (
    _artifact,
    _run,
    _successful_attempt,
    _uuid,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ROOT = TINY_STUDY_ROOT / "research" / "studies" / "finite-difference-convergence"
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "study-synthesis-v1.schema.json"
ACCEPTED_AT = DOMAIN_TEST_VALUES.utc_timestamp + timedelta(minutes=2)


def _load_toml(path: Path) -> dict[str, object]:
    with path.open("rb") as stream:
        return tomllib.load(stream)


def _specifications() -> tuple[ProjectSpec, StudySpec, ExperimentSpec]:
    project = ProjectSpec.model_validate(_load_toml(TINY_STUDY_ROOT / "project.toml"))
    study = StudySpec.model_validate(_load_toml(STUDY_ROOT / "study.toml"))
    experiment = ExperimentSpec.model_validate(
        _load_toml(STUDY_ROOT / "experiments" / "mesh-convergence.toml")
    )
    return project, study, experiment


def _claim(study, project, claim_id: str) -> SpecificationMemberRef:
    return SpecificationMemberRef(
        owner=specification_ref(study, project_uid=project.project_uid),
        kind="claim",
        member_id=claim_id,
    )


def _synthesis_graph():
    project, study, experiment = _specifications()
    run = _run(ordinal=1, parameter=0.1).model_copy(
        update={
            "project_spec": specification_ref(project),
            "study_spec": specification_ref(study, project_uid=project.project_uid),
            "experiment_spec": specification_ref(
                experiment,
                project_uid=project.project_uid,
            ),
        }
    )
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    manifest = _manifest(
        run,
        attempts=(attempt,),
        artifacts=(artifact,),
    )
    included = SynthesisEvidenceSelection(
        id="convergence-result",
        claim=_claim(study, project, "second-order"),
        run=run.exact_ref(),
        evidence_manifest=manifest.exact_ref(),
        selected_attempt=attempt.exact_ref(),
        evidence=(artifact.exact_ref(),),
        rationale="The finalized output directly addresses the convergence claim.",
    )
    excluded = SynthesisEvidenceSelection(
        id="non-discriminating-result",
        claim=_claim(study, project, "invalid-result-detected"),
        run=run.exact_ref(),
        evidence_manifest=manifest.exact_ref(),
        selected_attempt=attempt.exact_ref(),
        evidence=(artifact.exact_ref(),),
        rationale="This run was not designed to test failure discrimination.",
    )
    synthesis = StudySynthesis(
        schema_version=1,
        id=_uuid(100),
        study=specification_ref(study, project_uid=project.project_uid),
        included_evidence=(included,),
        excluded_evidence=(excluded,),
        claim_dispositions=(
            {
                "claim": included.claim,
                "conclusion": "supported",
                "supporting_evidence": (included.id,),
                "conflicting_evidence": (),
                "missing_evidence": (),
                "excluded_evidence": (),
                "rationale": "The selected result supports the declared claim.",
            },
            {
                "claim": excluded.claim,
                "conclusion": "inconclusive",
                "supporting_evidence": (),
                "conflicting_evidence": (),
                "missing_evidence": (
                    "No accepted failure-discrimination result is available.",
                ),
                "excluded_evidence": (excluded.id,),
                "rationale": "The available result is outside this claim's design.",
            },
            {
                "claim": _claim(
                    study,
                    project,
                    "execution-outcomes-distinct",
                ),
                "conclusion": "inconclusive",
                "supporting_evidence": (),
                "conflicting_evidence": (),
                "missing_evidence": (
                    "No accepted local execution-outcome evidence is available.",
                ),
                "excluded_evidence": (),
                "rationale": (
                    "The synthesis fixture predates local execution acceptance."
                ),
            },
        ),
        conflicts=(),
        limitations=("Only one finalized Run is represented in this fixture.",),
        unresolved_questions=("A discrimination experiment is still required.",),
        rationale="Accept the supported claim and retain the explicit evidence gap.",
        approved_by="Researcher One",
        accepted_at=ACCEPTED_AT,
    )
    graph = {
        "experiments": (experiment,),
        "runs": (run,),
        "manifests": (manifest,),
        "attempts": (attempt,),
        "evidence_records": (artifact,),
    }
    return project, study, synthesis, graph


def test_synthesis_is_immutable_citable_schema_backed_and_graph_valid() -> None:
    project, study, synthesis, graph = _synthesis_graph()

    validate_study_synthesis(project, study, synthesis, **graph)

    assert synthesis.exact_ref().kind == "study-synthesis"
    assert synthesis.exact_ref().digest == canonical_digest(synthesis)
    assert "digest" not in StudySynthesis.model_fields
    with pytest.raises(ValidationError, match="frozen"):
        synthesis.rationale = "Changed"
    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert committed_schema == StudySynthesis.model_json_schema()


def test_valid_synthesis_is_required_for_a_completed_study_event() -> None:
    project, study, synthesis, graph = _synthesis_graph()
    study_ref = synthesis.study
    events = (
        StudyLifecycleEvent(
            schema_version=1,
            sequence=1,
            study_spec=study_ref,
            state="draft",
            occurred_at=ACCEPTED_AT - timedelta(seconds=3),
            idempotency_key="study:draft",
        ),
        StudyLifecycleEvent(
            schema_version=1,
            sequence=2,
            study_spec=study_ref,
            state="active",
            occurred_at=ACCEPTED_AT - timedelta(seconds=2),
            idempotency_key="study:active",
        ),
        StudyLifecycleEvent(
            schema_version=1,
            sequence=3,
            study_spec=study_ref,
            state="synthesis",
            occurred_at=ACCEPTED_AT - timedelta(seconds=1),
            idempotency_key="study:synthesis",
        ),
        StudyLifecycleEvent(
            schema_version=1,
            sequence=4,
            study_spec=study_ref,
            state="completed",
            synthesis=synthesis.exact_ref(),
            occurred_at=ACCEPTED_AT,
            idempotency_key="study:completed",
        ),
    )

    validate_study_completion(project, study, synthesis, events[-1], **graph)
    assert project_study_state(events) == "completed"

    wrong_event = events[-1].model_copy(
        update={
            "synthesis": synthesis.exact_ref().model_copy(
                update={"digest": "sha256:" + "f" * 64}
            )
        }
    )
    with pytest.raises(ValueError, match="does not name the accepted"):
        validate_study_completion(project, study, synthesis, wrong_event, **graph)


def test_synthesis_requires_every_claim_and_exact_claim_ownership() -> None:
    project, study, synthesis, graph = _synthesis_graph()
    incomplete = synthesis.model_copy(
        update={"claim_dispositions": synthesis.claim_dispositions[:1]}
    )
    with pytest.raises(ValueError, match="must report every claim"):
        validate_study_synthesis(project, study, incomplete, **graph)

    other_owner = synthesis.study.model_copy(update={"study_id": "other-study"})
    data = synthesis.model_dump(mode="python")
    dispositions = list(data["claim_dispositions"])
    dispositions[0]["claim"]["owner"] = other_owner.model_dump(mode="python")
    data["claim_dispositions"] = dispositions
    with pytest.raises(ValidationError, match="belongs to another Study"):
        StudySynthesis.model_validate(data)


def test_synthesis_rejects_orphaned_and_cross_categorized_selections() -> None:
    _, _, synthesis, _ = _synthesis_graph()
    data = synthesis.model_dump(mode="python")
    dispositions = list(data["claim_dispositions"])
    dispositions[0]["supporting_evidence"] = ()
    dispositions[0]["missing_evidence"] = ("Evidence was not categorized.",)
    dispositions[0]["conclusion"] = "inconclusive"
    data["claim_dispositions"] = dispositions
    with pytest.raises(ValidationError, match="must be categorized"):
        StudySynthesis.model_validate(data)

    duplicated = synthesis.model_dump(mode="python")
    duplicated["excluded_evidence"] = (
        synthesis.included_evidence[0].model_copy(update={"id": "renamed-result"}),
    )
    with pytest.raises(ValidationError, match="both included and excluded"):
        StudySynthesis.model_validate(duplicated)

    unknown_conflict = synthesis.model_dump(mode="python")
    unknown_conflict["conflicts"] = (
        {
            "id": "unresolved-conflict",
            "claims": (synthesis.claim_dispositions[0].claim,),
            "evidence": ("unknown-selection",),
            "description": "The selected evidence disagrees.",
        },
    )
    with pytest.raises(ValidationError, match="conflict evidence contains unknown"):
        StudySynthesis.model_validate(unknown_conflict)


def test_synthesis_rejects_unresolved_or_mismatched_graph_records() -> None:
    project, study, synthesis, graph = _synthesis_graph()
    with pytest.raises(ValueError, match="unresolved ExperimentSpec"):
        validate_study_synthesis(
            project,
            study,
            synthesis,
            **{**graph, "experiments": ()},
        )
    with pytest.raises(ValueError, match="selected attempt is absent"):
        validate_study_synthesis(
            project,
            study,
            synthesis,
            **{**graph, "attempts": ()},
        )
    with pytest.raises(ValueError, match="synthesis evidence is absent"):
        validate_study_synthesis(
            project,
            study,
            synthesis,
            **{**graph, "evidence_records": ()},
        )

    active_attempt = graph["attempts"][0].model_copy(
        update={"events": graph["attempts"][0].events[:-1]}
    )
    with pytest.raises(ValueError, match="selected attempt must be finalized"):
        validate_study_synthesis(
            project,
            study,
            synthesis,
            **{**graph, "attempts": (active_attempt,)},
        )

    unlisted_artifact = _artifact(ordinal=2)
    changed_data = synthesis.model_dump(mode="python")
    changed_data["included_evidence"][0]["evidence"] = (unlisted_artifact.exact_ref(),)
    changed_synthesis = StudySynthesis.model_validate(changed_data)
    with pytest.raises(ValueError, match="evidence is absent from its manifest"):
        validate_study_synthesis(
            project,
            study,
            changed_synthesis,
            **{
                **graph,
                "evidence_records": (
                    graph["evidence_records"][0],
                    unlisted_artifact,
                ),
            },
        )

    bad_manifest = graph["manifests"][0].model_copy(
        update={"run": _run(ordinal=2, parameter=0.05).exact_ref()}
    )
    with pytest.raises(ValueError, match="manifest does not match its exact reference"):
        validate_study_synthesis(
            project,
            study,
            synthesis,
            **{**graph, "manifests": (bad_manifest,)},
        )


def test_synthesis_correction_cannot_cross_studies_or_move_backwards() -> None:
    project, study, synthesis, graph = _synthesis_graph()
    corrected = StudySynthesis.model_validate(
        {
            **synthesis.model_dump(mode="python"),
            "id": _uuid(101),
            "accepted_at": ACCEPTED_AT + timedelta(seconds=1),
            "supersedes": synthesis.exact_ref(),
            "rationale": "Corrected wording without changing the evidence graph.",
        }
    )
    validate_study_synthesis(
        project,
        study,
        corrected,
        **graph,
        prior_syntheses=(synthesis,),
    )

    other_study = synthesis.model_copy(
        update={
            "id": _uuid(102),
            "study": synthesis.study.model_copy(update={"study_id": "other-study"}),
        }
    )
    cross_study = corrected.model_copy(update={"supersedes": other_study.exact_ref()})
    with pytest.raises(ValueError, match="cannot supersede a different Study"):
        validate_study_synthesis(
            project,
            study,
            cross_study,
            **graph,
            prior_syntheses=(other_study,),
        )

    backdated = corrected.model_copy(
        update={"accepted_at": ACCEPTED_AT - timedelta(seconds=1)}
    )
    with pytest.raises(ValueError, match="cannot predate"):
        validate_study_synthesis(
            project,
            study,
            backdated,
            **graph,
            prior_syntheses=(synthesis,),
        )


def test_synthesis_rejects_unknown_versions_naive_time_and_empty_rationale() -> None:
    _, _, synthesis, _ = _synthesis_graph()
    data = synthesis.model_dump(mode="python")
    with pytest.raises(ValidationError):
        StudySynthesis.model_validate({**data, "schema_version": 2})
    with pytest.raises(ValidationError, match="timezone info"):
        StudySynthesis.model_validate(
            {**data, "accepted_at": ACCEPTED_AT.replace(tzinfo=None)}
        )
    with pytest.raises(ValidationError):
        StudySynthesis.model_validate({**data, "rationale": " "})
    data["excluded_evidence"][0]["rationale"] = " "
    with pytest.raises(ValidationError):
        StudySynthesis.model_validate(data)

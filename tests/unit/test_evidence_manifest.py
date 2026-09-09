"""Tests for immutable, predecessor-linked Run evidence snapshots.

Compact schema sketch:

- RunEvidenceManifest has one exact Run parent and an optional exact manifest
  predecessor.
- Attempts, observations, validation results, comparisons, and artifacts are
  exact-reference collections sorted by canonical reference identity, with no
  duplicate logical identities.
- A successor may add exact references but may not remove or replace anything
  named by its predecessor. The manifest body never contains its own digest.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    RunEvidenceManifest,
    canonical_bytes,
    canonical_digest,
    validate_run_evidence_manifest,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_evidence_records import (
    _artifact,
    _comparison,
    _observation,
    _record_ref,
    _run,
    _successful_attempt,
    _uuid,
    _validation_result,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "run-evidence-manifest-v1.schema.json"
CREATED_AT = DOMAIN_TEST_VALUES.utc_timestamp + timedelta(seconds=10)


def _manifest(
    run,
    *,
    suffix: int = 90,
    predecessor: RunEvidenceManifest | None = None,
    attempts=(),
    observations=(),
    validation_results=(),
    comparisons=(),
    artifacts=(),
    created_at=CREATED_AT,
) -> RunEvidenceManifest:
    def references(records):
        return tuple(
            sorted((record.exact_ref() for record in records), key=lambda ref: ref.id)
        )

    return RunEvidenceManifest(
        schema_version=1,
        id=_uuid(suffix),
        run=run.exact_ref(),
        predecessor=None if predecessor is None else predecessor.exact_ref(),
        attempts=references(attempts),
        observations=references(observations),
        validation_results=references(validation_results),
        comparisons=references(comparisons),
        artifacts=references(artifacts),
        created_at=created_at,
    )


def _evidence_graph():
    run = _run(ordinal=1, parameter=0.1)
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    observation = _observation(run, attempt, artifact, ordinal=1, value=1.0)
    result = _validation_result(run, observation, ordinal=1)
    manifest = _manifest(
        run,
        attempts=(attempt,),
        observations=(observation,),
        validation_results=(result,),
        artifacts=(artifact,),
    )
    return run, artifact, attempt, observation, result, manifest


def test_manifest_is_immutable_independently_citable_and_schema_backed() -> None:
    run, artifact, attempt, observation, result, manifest = _evidence_graph()

    validate_run_evidence_manifest(
        run,
        manifest,
        attempts=(attempt,),
        observations=(observation,),
        validation_results=(result,),
        artifacts=(artifact,),
    )

    assert manifest.exact_ref().kind == "run-evidence-manifest"
    assert manifest.exact_ref().digest == canonical_digest(manifest)
    assert "digest" not in RunEvidenceManifest.model_fields
    assert "digest" not in RunEvidenceManifest.model_json_schema()["properties"]
    with pytest.raises(ValidationError, match="frozen"):
        manifest.artifacts = ()

    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert committed_schema == RunEvidenceManifest.model_json_schema()


@pytest.mark.parametrize(
    ("field", "references", "message"),
    [
        (
            "attempts",
            (_record_ref("observation", 2),),
            "must contain only execution-attempt",
        ),
        (
            "artifacts",
            (_record_ref("artifact-ref", 2), _record_ref("artifact-ref", 2)),
            "duplicate artifacts references",
        ),
        (
            "observations",
            (_record_ref("observation", 2), _record_ref("observation", 1)),
            "deterministic order",
        ),
    ],
)
def test_manifest_reference_collections_are_closed_unique_and_ordered(
    field: str,
    references: tuple,
    message: str,
) -> None:
    run = _run(ordinal=1, parameter=0.1)
    data = _manifest(run).model_dump(mode="python")
    data[field] = references

    with pytest.raises(ValidationError, match=message):
        RunEvidenceManifest.model_validate(data)


def test_manifest_requires_exact_run_and_predecessor_reference_kinds() -> None:
    run = _run(ordinal=1, parameter=0.1)
    data = _manifest(run).model_dump(mode="python")

    with pytest.raises(ValidationError, match="must reference a run record"):
        RunEvidenceManifest.model_validate(
            {**data, "run": _record_ref("observation", 1)}
        )
    with pytest.raises(
        ValidationError,
        match="must reference a run-evidence-manifest record",
    ):
        RunEvidenceManifest.model_validate(
            {**data, "predecessor": _record_ref("run", 1)}
        )
    with pytest.raises(ValidationError, match="cannot name itself"):
        RunEvidenceManifest.model_validate(
            {
                **data,
                "predecessor": _record_ref("run-evidence-manifest", 90),
            }
        )


def test_manifest_rejects_unsupported_schema_non_utc_time_and_digest_field() -> None:
    run = _run(ordinal=1, parameter=0.1)
    data = _manifest(run).model_dump(mode="python")

    with pytest.raises(ValidationError):
        RunEvidenceManifest.model_validate({**data, "schema_version": 2})
    with pytest.raises(ValidationError, match="timezone info"):
        RunEvidenceManifest.model_validate(
            {**data, "created_at": CREATED_AT.replace(tzinfo=None)}
        )
    with pytest.raises(ValidationError, match="Extra inputs"):
        RunEvidenceManifest.model_validate({**data, "digest": "sha256:" + "0" * 64})


def test_manifest_validation_rejects_wrong_run_missing_records_and_digest_drift() -> (
    None
):
    run, artifact, attempt, observation, result, manifest = _evidence_graph()
    other_run = _run(ordinal=2, parameter=0.05)

    with pytest.raises(ValueError, match="attributed to the wrong Run"):
        validate_run_evidence_manifest(other_run, manifest)
    with pytest.raises(ValueError, match="manifest attempt is absent"):
        validate_run_evidence_manifest(run, manifest)

    bad_attempt_ref = attempt.exact_ref().model_copy(
        update={"digest": "sha256:" + "f" * 64}
    )
    changed = RunEvidenceManifest.model_validate(
        {**manifest.model_dump(mode="python"), "attempts": (bad_attempt_ref,)}
    )
    with pytest.raises(ValueError, match="does not match its exact reference"):
        validate_run_evidence_manifest(
            run,
            changed,
            attempts=(attempt,),
            observations=(observation,),
            validation_results=(result,),
            artifacts=(artifact,),
        )


def test_manifest_accepts_only_terminal_consecutive_attempts() -> None:
    run, artifact, attempt, observation, result, manifest = _evidence_graph()
    active = attempt.model_copy(update={"events": attempt.events[:-1]})

    with pytest.raises(ValueError, match="attempts must be finalized"):
        validate_run_evidence_manifest(
            run,
            manifest,
            attempts=(active,),
            observations=(observation,),
            validation_results=(result,),
            artifacts=(artifact,),
        )

    noninitial = attempt.model_copy(update={"ordinal": 2, "purpose": "reproduction"})
    only_second = _manifest(run, attempts=(noninitial,))
    with pytest.raises(ValueError, match="ordinals must be consecutive"):
        validate_run_evidence_manifest(run, only_second, attempts=(noninitial,))


def test_manifest_requires_closed_observation_and_validation_evidence() -> None:
    run, artifact, attempt, observation, result, _ = _evidence_graph()
    missing_artifact = _manifest(
        run,
        attempts=(attempt,),
        observations=(observation,),
    )
    with pytest.raises(ValueError, match="source artifact is absent"):
        validate_run_evidence_manifest(
            run,
            missing_artifact,
            attempts=(attempt,),
            observations=(observation,),
        )

    missing_observation = _manifest(
        run,
        attempts=(attempt,),
        validation_results=(result,),
        artifacts=(artifact,),
    )
    with pytest.raises(ValueError, match="evidence is absent"):
        validate_run_evidence_manifest(
            run,
            missing_observation,
            attempts=(attempt,),
            validation_results=(result,),
            artifacts=(artifact,),
        )


def test_manifest_items_are_attributed_to_its_run_where_applicable() -> None:
    run, artifact, attempt, _, _, _ = _evidence_graph()
    other_run = _run(ordinal=2, parameter=0.05)
    other_artifact = _artifact(ordinal=2)
    other_attempt = _successful_attempt(other_run, other_artifact, ordinal=2)
    other_observation = _observation(
        other_run,
        other_attempt,
        other_artifact,
        ordinal=2,
        value=1.2,
    )
    wrong_observation = _manifest(
        run,
        attempts=(attempt,),
        observations=(other_observation,),
        artifacts=(artifact,),
    )
    with pytest.raises(ValueError, match="observation belongs to the wrong Run"):
        validate_run_evidence_manifest(
            run,
            wrong_observation,
            attempts=(attempt,),
            observations=(other_observation,),
            artifacts=(artifact,),
        )

    third_run = other_run.model_copy(
        update={
            "id": _uuid(98),
            "plan_id": _uuid(99),
            "parameters": (
                other_run.parameters[0].model_copy(update={"value": 0.025}),
            ),
        }
    )
    third_artifact = other_artifact.model_copy(update={"id": _uuid(44)})
    third_attempt = _successful_attempt(third_run, third_artifact, ordinal=2)
    third_observation = _observation(
        third_run,
        third_attempt,
        third_artifact,
        ordinal=2,
        value=1.3,
    ).model_copy(update={"id": _uuid(63)})
    unrelated = _comparison(
        other_run,
        third_run,
        other_observation,
        third_observation,
    )
    wrong_comparison = _manifest(run, comparisons=(unrelated,))
    with pytest.raises(ValueError, match="comparison does not include its Run"):
        validate_run_evidence_manifest(
            run,
            wrong_comparison,
            comparisons=(unrelated,),
        )


def test_successor_adds_evidence_without_mutating_run_or_predecessor() -> None:
    run, artifact, attempt, observation, result, predecessor = _evidence_graph()
    other_run = _run(ordinal=2, parameter=0.05)
    other_artifact = _artifact(ordinal=2)
    other_attempt = _successful_attempt(other_run, other_artifact, ordinal=2)
    other_observation = _observation(
        other_run,
        other_attempt,
        other_artifact,
        ordinal=2,
        value=1.2,
    )
    comparison = _comparison(
        run,
        other_run,
        observation,
        other_observation,
    )
    run_before = canonical_bytes(run)
    predecessor_before = canonical_bytes(predecessor)
    successor = _manifest(
        run,
        suffix=91,
        predecessor=predecessor,
        attempts=(attempt,),
        observations=(observation,),
        validation_results=(result,),
        comparisons=(comparison,),
        artifacts=(artifact,),
        created_at=CREATED_AT + timedelta(seconds=1),
    )

    validate_run_evidence_manifest(
        run,
        successor,
        attempts=(attempt,),
        observations=(observation,),
        validation_results=(result,),
        comparisons=(comparison,),
        artifacts=(artifact,),
        predecessor=predecessor,
    )

    assert canonical_bytes(run) == run_before
    assert canonical_bytes(predecessor) == predecessor_before
    assert predecessor.exact_ref() == successor.predecessor
    assert comparison.exact_ref() in successor.comparisons
    assert successor.exact_ref() != predecessor.exact_ref()


def test_successor_cannot_remove_evidence_or_change_predecessor_identity() -> None:
    run, artifact, attempt, observation, result, predecessor = _evidence_graph()
    successor = _manifest(
        run,
        suffix=91,
        predecessor=predecessor,
        attempts=(attempt,),
        validation_results=(result,),
        artifacts=(artifact,),
        created_at=CREATED_AT + timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="cannot remove or replace observations"):
        validate_run_evidence_manifest(
            run,
            successor,
            attempts=(attempt,),
            validation_results=(result,),
            artifacts=(artifact,),
            predecessor=predecessor,
        )

    changed_predecessor = predecessor.model_copy(
        update={"id": _uuid(92), "created_at": CREATED_AT + timedelta(seconds=2)}
    )
    with pytest.raises(ValueError, match="does not match its exact reference"):
        validate_run_evidence_manifest(
            run,
            successor,
            attempts=(attempt,),
            validation_results=(result,),
            artifacts=(artifact,),
            predecessor=changed_predecessor,
        )


def test_predecessor_must_name_the_same_run_and_precede_the_successor() -> None:
    run = _run(ordinal=1, parameter=0.1)
    other_run = _run(ordinal=2, parameter=0.05)
    wrong_run_predecessor = _manifest(other_run, suffix=92)
    wrong_run_successor = _manifest(
        run,
        suffix=93,
        predecessor=wrong_run_predecessor,
        created_at=CREATED_AT + timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="predecessor belongs to the wrong Run"):
        validate_run_evidence_manifest(
            run,
            wrong_run_successor,
            predecessor=wrong_run_predecessor,
        )

    predecessor = _manifest(run)
    early_successor = _manifest(
        run,
        suffix=91,
        predecessor=predecessor,
        created_at=CREATED_AT - timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="cannot precede its predecessor"):
        validate_run_evidence_manifest(
            run,
            early_successor,
            predecessor=predecessor,
        )

"""Tests for exact specification, record, and named-member references."""

from __future__ import annotations

import tomllib
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArtifactRef,
    ExecutionAttempt,
    ExperimentSpec,
    ExperimentSpecificationRef,
    ProjectSpec,
    ProjectSpecificationRef,
    RecordRef,
    SpecificationMemberRef,
    StudySpec,
    StudySpecificationRef,
    canonical_digest,
    record_ref,
    specification_ref,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_execution_attempts import _execution_context

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ROOT = (
    TINY_STUDY_ROOT / "research" / "studies" / ("finite-difference-convergence")
)
PROJECT_PATH = TINY_STUDY_ROOT / "project.toml"
STUDY_PATH = STUDY_ROOT / "study.toml"
EXPERIMENT_PATH = STUDY_ROOT / "experiments" / "mesh-convergence.toml"
DIGEST = DOMAIN_TEST_VALUES.qualified_sha256


def _load_toml(path: Path) -> dict[str, object]:
    with path.open("rb") as stream:
        return tomllib.load(stream)


@pytest.fixture
def specifications() -> tuple[ProjectSpec, StudySpec, ExperimentSpec]:
    return (
        ProjectSpec.model_validate(_load_toml(PROJECT_PATH)),
        StudySpec.model_validate(_load_toml(STUDY_PATH)),
        ExperimentSpec.model_validate(_load_toml(EXPERIMENT_PATH)),
    )


def test_specification_helpers_bind_full_ancestry_and_canonical_content(
    specifications: tuple[ProjectSpec, StudySpec, ExperimentSpec],
) -> None:
    project, study, experiment = specifications

    project_reference = specification_ref(project)
    study_reference = specification_ref(study, project_uid=project.project_uid)
    experiment_reference = specification_ref(
        experiment,
        project_uid=project.project_uid,
    )

    assert isinstance(project_reference, ProjectSpecificationRef)
    assert project_reference.project_uid == project.project_uid
    assert project_reference.project_id == project.id
    assert isinstance(study_reference, StudySpecificationRef)
    assert study_reference.project_uid == project.project_uid
    assert study_reference.study_id == study.id
    assert isinstance(experiment_reference, ExperimentSpecificationRef)
    assert experiment_reference.project_uid == project.project_uid
    assert experiment_reference.study_id == study.id
    assert experiment_reference.experiment_id == experiment.id
    assert experiment_reference.digest == canonical_digest(experiment)


def test_any_projected_specification_change_changes_the_exact_digest(
    specifications: tuple[ProjectSpec, StudySpec, ExperimentSpec],
) -> None:
    project, _, experiment = specifications
    changed = ExperimentSpec.model_validate(
        {
            **experiment.model_dump(mode="python"),
            "description": "Changed modeled content under the same test identity",
        }
    )

    original_ref = specification_ref(experiment, project_uid=project.project_uid)
    changed_ref = specification_ref(changed, project_uid=project.project_uid)

    assert original_ref.experiment_id == changed_ref.experiment_id
    assert original_ref.revision == changed_ref.revision
    assert original_ref.digest != changed_ref.digest


def test_nonproject_specification_references_require_project_ancestry(
    specifications: tuple[ProjectSpec, StudySpec, ExperimentSpec],
) -> None:
    _, study, experiment = specifications

    with pytest.raises(ValueError, match="requires project_uid"):
        specification_ref(study)
    with pytest.raises(ValueError, match="requires project_uid"):
        specification_ref(experiment)


@pytest.mark.parametrize(
    "changed",
    [
        {"project_id": "current"},
        {"project_uid": "not-a-uuid"},
        {"digest": "0" * 64},
        {"canonicalization": "future"},
    ],
)
def test_specification_references_reject_aliases_and_inexact_fields(
    changed: dict[str, object],
) -> None:
    data: dict[str, object] = {
        "kind": "project",
        "project_uid": DOMAIN_TEST_VALUES.project_uid,
        "project_id": "tiny-study",
        "revision": 1,
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": DIGEST,
    }
    data.update(changed)

    with pytest.raises(ValidationError):
        ProjectSpecificationRef.model_validate(data)


def _artifact(*, uri: str = "content://sha256/example") -> ArtifactRef:
    return ArtifactRef(
        schema_version=1,
        id=DOMAIN_TEST_VALUES.artifact_ids["result"],
        uri=uri,
        content_digest="sha256:" + "a" * 64,
        size_bytes=12,
        media_type="application/octet-stream",
        role="output",
        owning_backend="dvc",
    )


def test_artifact_payload_identity_is_separate_from_record_identity() -> None:
    artifact = _artifact()
    changed_location = _artifact(uri="dvc://remote/new-location")

    reference = artifact.exact_ref()
    changed_reference = record_ref(changed_location)

    assert reference.kind == "artifact-ref"
    assert reference.digest == canonical_digest(artifact)
    assert reference.digest != artifact.content_digest
    assert reference.id == changed_reference.id
    assert reference.digest != changed_reference.digest


def test_artifact_has_exactly_one_required_owning_backend() -> None:
    data = _artifact().model_dump(mode="python")
    missing_owner = dict(data)
    missing_owner.pop("owning_backend")
    with pytest.raises(ValidationError):
        ArtifactRef.model_validate(missing_owner)

    data["owning_backends"] = ["dvc", "local-files"]
    with pytest.raises(ValidationError):
        ArtifactRef.model_validate(data)


def _attempt(*, finalized: bool) -> ExecutionAttempt:
    timestamp = DOMAIN_TEST_VALUES.utc_timestamp
    states = ["staged"]
    if finalized:
        states.extend(["submitted", "running", "succeeded"])
    events = []
    for sequence, state in enumerate(states, start=1):
        terminal = state == "succeeded"
        events.append(
            {
                "sequence": sequence,
                "state": state,
                "occurred_at": timestamp + timedelta(seconds=sequence - 1),
                "idempotency_key": f"event-{sequence}",
                "detail": None,
                "identities": [],
                "exit_status": 0 if terminal else None,
                "termination": None,
                "artifacts": [],
            }
        )
    data = {
        "schema_version": 1,
        "id": DOMAIN_TEST_VALUES.attempt_ids[0],
        "run": {
            "kind": "run",
            "id": DOMAIN_TEST_VALUES.run_ids[0],
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": DIGEST,
        },
        "ordinal": 1,
        "purpose": "initial",
        "executor": {"kind": "local", "name": "subprocess", "version": None},
        "assigned_resources": {
            "cpu_cores": 1,
            "gpu_count": 0,
            "memory_mb": 128,
            "wall_time_seconds": 60,
            "scientifically_relevant": [],
        },
        "events": events,
    }
    if finalized:
        data["execution_context"] = _execution_context(
            captured_at=timestamp + timedelta(seconds=3)
        )
    return ExecutionAttempt.model_validate(data)


def test_only_finalized_attempts_have_exact_record_references() -> None:
    staged = _attempt(finalized=False)
    finalized = _attempt(finalized=True)

    assert staged.is_finalized is False
    with pytest.raises(ValueError, match="finalized before it is citable"):
        staged.exact_ref()

    reference = finalized.exact_ref()
    assert finalized.is_finalized is True
    assert reference.kind == "execution-attempt"
    assert reference.digest == canonical_digest(finalized)


def test_record_references_are_closed_and_exact() -> None:
    data = {
        "kind": "run-plan",
        "id": DOMAIN_TEST_VALUES.run_ids[0],
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": DIGEST,
    }
    with pytest.raises(ValidationError):
        RecordRef.model_validate(data)

    data["kind"] = "run"
    data["digest"] = "0" * 64
    with pytest.raises(ValidationError):
        RecordRef.model_validate(data)


def test_named_member_references_require_an_exact_compatible_owner(
    specifications: tuple[ProjectSpec, StudySpec, ExperimentSpec],
) -> None:
    project, study, _ = specifications
    owner = specification_ref(study, project_uid=project.project_uid)

    reference = SpecificationMemberRef(
        owner=owner,
        kind="claim",
        member_id=study.claims[0].id,
    )
    assert reference.owner == owner

    with pytest.raises(ValidationError, match="not valid for owner"):
        SpecificationMemberRef(
            owner=owner,
            kind="parameter",
            member_id="step-size",
        )
    with pytest.raises(ValidationError):
        SpecificationMemberRef.model_validate(
            {
                "owner": study.id,
                "kind": "claim",
                "member_id": study.claims[0].id,
            }
        )

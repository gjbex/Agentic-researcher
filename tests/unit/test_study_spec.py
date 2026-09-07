"""Tests for the versioned StudySpec contract."""

from __future__ import annotations

import json
import tomllib
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import StudySpec

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
STUDY_PATH = (
    REPOSITORY_ROOT
    / "examples"
    / "tiny-study"
    / "research"
    / "studies"
    / "finite-difference-convergence"
    / "study.toml"
)
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "study-spec-v1.schema.json"


@pytest.fixture
def study_data() -> dict[str, object]:
    with STUDY_PATH.open("rb") as stream:
        return tomllib.load(stream)


def test_toml_spec_round_trips_deterministically(study_data: dict[str, object]) -> None:
    study = StudySpec.model_validate(study_data)

    serialized = study.model_dump_json()

    assert StudySpec.model_validate_json(serialized) == study
    assert StudySpec.model_validate(study.model_dump(mode="json")) == study
    assert study.model_dump_json() == serialized


def test_spec_and_nested_values_are_frozen(study_data: dict[str, object]) -> None:
    study = StudySpec.model_validate(study_data)

    with pytest.raises(ValidationError, match="Instance is frozen"):
        study.title = "A changed interpretation"
    with pytest.raises(ValidationError, match="Instance is frozen"):
        study.claims[0].statement = "A changed claim"


@pytest.mark.parametrize("schema_version", [0, 2, "1"])
def test_unsupported_schema_versions_are_rejected(
    study_data: dict[str, object], schema_version: object
) -> None:
    study_data["schema_version"] = schema_version

    with pytest.raises(ValidationError, match="Input should be 1"):
        StudySpec.model_validate(study_data)


def test_unknown_keys_are_rejected(study_data: dict[str, object]) -> None:
    study_data["status"] = "completed"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        StudySpec.model_validate(study_data)


def test_study_and_named_member_ids_must_be_slugs(
    study_data: dict[str, object],
) -> None:
    invalid_study = deepcopy(study_data)
    invalid_study["id"] = "latest"
    with pytest.raises(ValidationError):
        StudySpec.model_validate(invalid_study)

    invalid_claim = deepcopy(study_data)
    claims = invalid_claim["claims"]
    assert isinstance(claims, list)
    claims[0]["id"] = "not_a_slug"
    with pytest.raises(ValidationError):
        StudySpec.model_validate(invalid_claim)


def test_every_claim_requires_evidence(study_data: dict[str, object]) -> None:
    requirements = study_data["evidence_requirements"]
    assert isinstance(requirements, list)
    requirements.pop()

    with pytest.raises(ValidationError, match="claims without evidence requirements"):
        StudySpec.model_validate(study_data)


def test_dangling_experiment_reference_is_rejected(
    study_data: dict[str, object],
) -> None:
    changed = deepcopy(study_data)
    requirements = changed["evidence_requirements"]
    assert isinstance(requirements, list)
    requirements[0]["experiment_ids"] = ["missing-experiment"]

    with pytest.raises(ValidationError, match="unknown experiments"):
        StudySpec.model_validate(changed)


def test_cyclic_experiment_dependencies_are_rejected(
    study_data: dict[str, object],
) -> None:
    experiments = study_data["planned_experiments"]
    assert isinstance(experiments, list)
    experiments[0]["depends_on"] = ["failing-validation"]

    with pytest.raises(ValidationError, match="cyclic experiment dependencies"):
        StudySpec.model_validate(study_data)


def test_committed_schema_matches_the_model() -> None:
    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert committed_schema == StudySpec.model_json_schema()

"""Tests for the versioned ExperimentSpec contract."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArgvExecution,
    ExperimentSpec,
    StudySpec,
    validate_experiment_membership,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ROOT = TINY_STUDY_ROOT / "research" / "studies" / "finite-difference-convergence"
STUDY_PATH = STUDY_ROOT / "study.toml"
EXPERIMENT_PATHS = tuple(sorted((STUDY_ROOT / "experiments").glob("*.toml")))
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "experiment-spec-v1.schema.json"


def _load_toml(path: Path) -> dict[str, object]:
    with path.open("rb") as stream:
        return tomllib.load(stream)


@pytest.fixture
def study() -> StudySpec:
    return StudySpec.model_validate(_load_toml(STUDY_PATH))


@pytest.fixture
def experiment_data() -> dict[str, object]:
    return _load_toml(STUDY_ROOT / "experiments" / "mesh-convergence.toml")


@pytest.mark.parametrize(
    "experiment_path", EXPERIMENT_PATHS, ids=lambda path: path.stem
)
def test_toml_specs_round_trip_and_belong_to_study(
    experiment_path: Path, study: StudySpec
) -> None:
    experiment = ExperimentSpec.model_validate(_load_toml(experiment_path))

    serialized = experiment.model_dump_json()

    assert ExperimentSpec.model_validate_json(serialized) == experiment
    assert (
        ExperimentSpec.model_validate(experiment.model_dump(mode="json")) == experiment
    )
    assert experiment.model_dump_json() == serialized
    assert validate_experiment_membership(study, experiment) is None


def test_spec_and_nested_values_are_frozen(experiment_data: dict[str, object]) -> None:
    experiment = ExperimentSpec.model_validate(experiment_data)

    with pytest.raises(ValidationError, match="Instance is frozen"):
        experiment.hypothesis = "A changed hypothesis"
    with pytest.raises(ValidationError, match="Instance is frozen"):
        experiment.parameters[0].default = 0.05


@pytest.mark.parametrize("schema_version", [0, 2, "1"])
def test_unsupported_schema_versions_are_rejected(
    experiment_data: dict[str, object], schema_version: object
) -> None:
    experiment_data["schema_version"] = schema_version

    with pytest.raises(ValidationError, match="Input should be 1"):
        ExperimentSpec.model_validate(experiment_data)


def test_unknown_keys_are_rejected(experiment_data: dict[str, object]) -> None:
    experiment_data["shell"] = "python experiment.py"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ExperimentSpec.model_validate(experiment_data)


def test_experiment_and_named_member_ids_must_be_slugs(
    experiment_data: dict[str, object],
) -> None:
    experiment_data["id"] = "current"
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate(experiment_data)

    experiment_data["id"] = "valid-experiment"
    outputs = experiment_data["expected_outputs"]
    assert isinstance(outputs, list)
    outputs[0]["id"] = "Not-A-Slug"
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate(experiment_data)


def test_direct_execution_uses_an_argument_vector(
    experiment_data: dict[str, object],
) -> None:
    experiment_data["execution"] = {
        "kind": "argv",
        "argv": ["python", "experiment.py", "--case", "convergence"],
        "working_directory": ".",
        "environment": [],
    }

    experiment = ExperimentSpec.model_validate(experiment_data)

    assert isinstance(experiment.execution, ArgvExecution)
    assert experiment.execution.argv[0] == "python"


@pytest.mark.parametrize(
    ("field", "unsafe_path"),
    [
        ("working_directory", "../outside"),
        ("working_directory", "$HOME/work"),
        ("output", "results\\metrics.json"),
        ("output", "results//metrics.json"),
        ("input", "/external/input.dat"),
    ],
)
def test_portable_experiment_paths_reject_noncanonical_spelling(
    experiment_data: dict[str, object], field: str, unsafe_path: str
) -> None:
    if field == "working_directory":
        execution = experiment_data["execution"]
        assert isinstance(execution, dict)
        execution["working_directory"] = unsafe_path
    elif field == "output":
        outputs = experiment_data["expected_outputs"]
        assert isinstance(outputs, list)
        outputs[0]["path"] = unsafe_path
    else:
        inputs = experiment_data["inputs"]
        assert isinstance(inputs, list)
        inputs[0]["kind"] = "path"
        inputs[0]["reference"] = unsafe_path

    with pytest.raises(ValidationError, match="project path"):
        ExperimentSpec.model_validate(experiment_data)


def test_parameter_default_must_be_inside_its_domain(
    experiment_data: dict[str, object],
) -> None:
    parameters = experiment_data["parameters"]
    assert isinstance(parameters, list)
    parameters[0]["default"] = 0.2

    with pytest.raises(ValidationError, match="default value.*is not allowed"):
        ExperimentSpec.model_validate(experiment_data)


def test_execution_overrides_must_be_inside_parameter_domain(
    experiment_data: dict[str, object],
) -> None:
    execution = experiment_data["execution"]
    assert isinstance(execution, dict)
    overrides = execution["parameter_overrides"]
    assert isinstance(overrides, list)
    overrides[0]["values"] = [0.2]

    with pytest.raises(ValidationError, match="value outside its domain"):
        ExperimentSpec.model_validate(experiment_data)


def test_observed_variables_require_expected_outputs(
    experiment_data: dict[str, object],
) -> None:
    outputs = experiment_data["expected_outputs"]
    assert isinstance(outputs, list)
    outputs[0]["observed_variable_ids"] = ["absolute-error"]

    with pytest.raises(ValidationError, match="observed variables without"):
        ExperimentSpec.model_validate(experiment_data)


def test_metric_check_cannot_target_a_plot(experiment_data: dict[str, object]) -> None:
    checks = experiment_data["validation_checks"]
    assert isinstance(checks, list)
    checks[1]["output_id"] = "convergence-plot"

    with pytest.raises(ValidationError, match="requires a metric output"):
        ExperimentSpec.model_validate(experiment_data)


def test_deterministic_mode_rejects_random_seeds(
    experiment_data: dict[str, object],
) -> None:
    determinism = experiment_data["determinism"]
    assert isinstance(determinism, dict)
    determinism["seeds"] = [{"id": "simulation", "value": 42}]

    with pytest.raises(ValidationError, match="cannot declare random seeds"):
        ExperimentSpec.model_validate(experiment_data)


def test_study_membership_rejects_wrong_parent(
    experiment_data: dict[str, object], study: StudySpec
) -> None:
    experiment_data["study_id"] = "another-study"
    experiment = ExperimentSpec.model_validate(experiment_data)

    with pytest.raises(ValueError, match="belongs to study"):
        validate_experiment_membership(study, experiment)


def test_study_membership_rejects_unplanned_revision(
    experiment_data: dict[str, object], study: StudySpec
) -> None:
    experiment_data["revision"] += 1
    experiment = ExperimentSpec.model_validate(experiment_data)

    with pytest.raises(ValueError, match="does not match planned revision"):
        validate_experiment_membership(study, experiment)


def test_study_membership_rejects_unknown_claim(
    experiment_data: dict[str, object], study: StudySpec
) -> None:
    experiment_data["claim_ids"] = ["unknown-claim"]
    experiment = ExperimentSpec.model_validate(experiment_data)

    with pytest.raises(ValueError, match="unknown experiment claim references"):
        validate_experiment_membership(study, experiment)


def test_study_membership_rejects_unknown_dataset(
    experiment_data: dict[str, object], study: StudySpec
) -> None:
    inputs = experiment_data["inputs"]
    assert isinstance(inputs, list)
    inputs[0]["reference"] = "unknown-dataset"
    experiment = ExperimentSpec.model_validate(experiment_data)

    with pytest.raises(ValueError, match="unknown experiment study-dataset references"):
        validate_experiment_membership(study, experiment)


def test_committed_schema_matches_the_model() -> None:
    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert committed_schema == ExperimentSpec.model_json_schema()

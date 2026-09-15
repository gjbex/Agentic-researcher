"""Tests for the versioned ProjectSpec operational contract."""

from __future__ import annotations

import json
import tomllib
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ExperimentSpec,
    ProjectSpec,
    StudySpec,
    validate_experiment_policy,
    validate_study_membership,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
PROJECT_PATH = TINY_STUDY_ROOT / "project.toml"
STUDY_ROOT = TINY_STUDY_ROOT / "research" / "studies" / "finite-difference-convergence"
STUDY_PATH = STUDY_ROOT / "study.toml"
EXPERIMENT_PATHS = tuple(sorted((STUDY_ROOT / "experiments").glob("*.toml")))
SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "project-spec-v1.schema.json"


def _load_toml(path: Path) -> dict[str, object]:
    with path.open("rb") as stream:
        return tomllib.load(stream)


@pytest.fixture
def project_data() -> dict[str, object]:
    return _load_toml(PROJECT_PATH)


@pytest.fixture
def project(project_data: dict[str, object]) -> ProjectSpec:
    return ProjectSpec.model_validate(project_data)


def test_toml_spec_round_trips_and_owns_the_study(project: ProjectSpec) -> None:
    study = StudySpec.model_validate(_load_toml(STUDY_PATH))
    serialized = project.model_dump_json()

    assert ProjectSpec.model_validate_json(serialized) == project
    assert ProjectSpec.model_validate(project.model_dump(mode="json")) == project
    assert project.model_dump_json() == serialized
    assert validate_study_membership(project, study) is None


def test_spec_and_nested_policy_are_frozen(project: ProjectSpec) -> None:
    with pytest.raises(ValidationError, match="Instance is frozen"):
        project.title = "Changed title"
    with pytest.raises(ValidationError, match="Instance is frozen"):
        project.resources.limits.cpu_cores = 8


@pytest.mark.parametrize("schema_version", [0, 2, "1"])
def test_unsupported_schema_versions_are_rejected(
    project_data: dict[str, object], schema_version: object
) -> None:
    project_data["schema_version"] = schema_version

    with pytest.raises(ValidationError, match="Input should be 1"):
        ProjectSpec.model_validate(project_data)


def test_unknown_keys_and_omitted_required_sections_are_rejected(
    project_data: dict[str, object],
) -> None:
    unknown = deepcopy(project_data)
    unknown["network_credentials"] = "secret"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ProjectSpec.model_validate(unknown)

    omitted = deepcopy(project_data)
    omitted.pop("paths")
    with pytest.raises(ValidationError, match="Field required"):
        ProjectSpec.model_validate(omitted)


@pytest.mark.parametrize("identifier", ["current", "latest", "Uppercase", "a_b"])
def test_project_and_named_member_ids_must_be_slugs(
    project_data: dict[str, object], identifier: str
) -> None:
    changed_project = deepcopy(project_data)
    changed_project["id"] = identifier
    with pytest.raises(ValidationError):
        ProjectSpec.model_validate(changed_project)

    changed_adapter = deepcopy(project_data)
    adapters = changed_adapter["adapters"]
    assert isinstance(adapters, list)
    adapters[0]["id"] = identifier
    with pytest.raises(ValidationError):
        ProjectSpec.model_validate(changed_adapter)


def test_project_uid_must_be_a_canonical_uuidv4(
    project_data: dict[str, object],
) -> None:
    project_data["project_uid"] = "00000000-0000-3000-8000-000000000001"

    with pytest.raises(ValidationError):
        ProjectSpec.model_validate(project_data)


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "/tmp/outside",
        "../outside",
        "a//b",
        "a\\b",
        "a/./b",
        "a/b/",
        "$HOME/results",
        "C:/outside",
    ],
)
def test_project_paths_must_be_canonical_and_repository_relative(
    project_data: dict[str, object], unsafe_path: str
) -> None:
    paths = project_data["paths"]
    assert isinstance(paths, dict)
    paths["results_root"] = unsafe_path

    with pytest.raises(ValidationError, match="project path"):
        ProjectSpec.model_validate(project_data)


def test_write_and_generated_roots_remain_inside_declared_boundaries(
    project_data: dict[str, object],
) -> None:
    outside_read = deepcopy(project_data)
    paths = outside_read["paths"]
    assert isinstance(paths, dict)
    paths["readable_roots"] = ["data"]
    with pytest.raises(ValidationError, match="outside readable roots"):
        ProjectSpec.model_validate(outside_read)

    outside_write = deepcopy(project_data)
    paths = outside_write["paths"]
    assert isinstance(paths, dict)
    paths["generated_state_root"] = "scratch"
    with pytest.raises(ValidationError, match="outside writable roots"):
        ProjectSpec.model_validate(outside_write)


def test_project_requires_unique_owners_adapters_and_capabilities(
    project_data: dict[str, object],
) -> None:
    duplicate_owner = deepcopy(project_data)
    duplicate_owner["owners"] = ["owner", "owner"]
    with pytest.raises(ValidationError, match="duplicate project owners"):
        ProjectSpec.model_validate(duplicate_owner)

    duplicate_adapter = deepcopy(project_data)
    adapters = duplicate_adapter["adapters"]
    assert isinstance(adapters, list)
    adapters[1]["id"] = adapters[0]["id"]
    with pytest.raises(ValidationError, match="duplicate project adapter"):
        ProjectSpec.model_validate(duplicate_adapter)

    duplicate_capability = deepcopy(project_data)
    adapters = duplicate_capability["adapters"]
    assert isinstance(adapters, list)
    adapters[0]["capabilities"] = ["version-control", "version-control"]
    with pytest.raises(ValidationError, match="duplicate capabilities"):
        ProjectSpec.model_validate(duplicate_capability)


def test_project_requires_an_enabled_version_control_adapter(
    project_data: dict[str, object],
) -> None:
    adapters = project_data["adapters"]
    assert isinstance(adapters, list)
    adapters[0]["enabled"] = False

    with pytest.raises(ValidationError, match="enabled version-control adapter"):
        ProjectSpec.model_validate(project_data)


def test_default_executor_must_exist_and_be_enabled(
    project_data: dict[str, object],
) -> None:
    missing = deepcopy(project_data)
    missing["default_executor_id"] = "missing"
    with pytest.raises(ValidationError, match="unknown default executor"):
        ProjectSpec.model_validate(missing)

    disabled = deepcopy(project_data)
    executors = disabled["executors"]
    assert isinstance(executors, list)
    executors[0]["enabled"] = False
    with pytest.raises(ValidationError, match="default executor must be enabled"):
        ProjectSpec.model_validate(disabled)


def test_enabled_executor_requires_enabled_execution_adapter(
    project_data: dict[str, object],
) -> None:
    disabled = deepcopy(project_data)
    adapters = disabled["adapters"]
    assert isinstance(adapters, list)
    adapters[2]["enabled"] = False
    with pytest.raises(ValidationError, match="uses a disabled adapter"):
        ProjectSpec.model_validate(disabled)

    wrong_capability = deepcopy(project_data)
    adapters = wrong_capability["adapters"]
    assert isinstance(adapters, list)
    adapters[2]["capabilities"] = ["metrics"]
    with pytest.raises(ValidationError, match="lacks execution capability"):
        ProjectSpec.model_validate(wrong_capability)


def test_executor_required_capabilities_are_closed_and_unique(
    project_data: dict[str, object],
) -> None:
    duplicate = deepcopy(project_data)
    executors = duplicate["executors"]
    assert isinstance(executors, list)
    executors[1]["required_capabilities"].append("wall-timeout")
    with pytest.raises(ValidationError, match="duplicate required capabilities"):
        ProjectSpec.model_validate(duplicate)

    unsupported = deepcopy(project_data)
    executors = unsupported["executors"]
    assert isinstance(executors, list)
    executors[1]["required_capabilities"] = ["best-effort-sandbox"]
    with pytest.raises(ValidationError):
        ProjectSpec.model_validate(unsupported)


def test_pipeline_executor_requires_pipeline_capability(
    project_data: dict[str, object],
) -> None:
    adapters = project_data["adapters"]
    assert isinstance(adapters, list)
    adapters[3]["capabilities"] = ["artifact-store", "execution", "metrics"]

    with pytest.raises(ValidationError, match="lacks pipeline capability"):
        ProjectSpec.model_validate(project_data)


def test_storage_backends_require_enabled_artifact_store_adapters(
    project_data: dict[str, object],
) -> None:
    disabled = deepcopy(project_data)
    adapters = disabled["adapters"]
    assert isinstance(adapters, list)
    adapters[1]["enabled"] = False
    with pytest.raises(ValidationError, match="uses a disabled adapter"):
        ProjectSpec.model_validate(disabled)

    wrong_capability = deepcopy(project_data)
    adapters = wrong_capability["adapters"]
    assert isinstance(adapters, list)
    adapters[1]["capabilities"] = ["metrics"]
    with pytest.raises(ValidationError, match="lacks artifact-store capability"):
        ProjectSpec.model_validate(wrong_capability)


@pytest.mark.parametrize(
    "experiment_path", EXPERIMENT_PATHS, ids=lambda path: path.stem
)
def test_tiny_experiments_comply_with_project_policy(
    project: ProjectSpec, experiment_path: Path
) -> None:
    experiment = ExperimentSpec.model_validate(_load_toml(experiment_path))

    assert validate_experiment_policy(project, experiment) is None


def test_experiment_requires_an_enabled_executor_kind(
    project_data: dict[str, object],
) -> None:
    project_data["default_executor_id"] = "local"
    executors = project_data["executors"]
    assert isinstance(executors, list)
    executors[0]["enabled"] = False
    project = ProjectSpec.model_validate(project_data)
    experiment = ExperimentSpec.model_validate(_load_toml(EXPERIMENT_PATHS[0]))

    with pytest.raises(ValueError, match="does not enable a 'dvc' executor"):
        validate_experiment_policy(project, experiment)


def test_experiment_resources_and_output_owners_must_comply(
    project_data: dict[str, object],
) -> None:
    constrained = deepcopy(project_data)
    resources = constrained["resources"]
    assert isinstance(resources, dict)
    defaults = resources["defaults"]
    limits = resources["limits"]
    assert isinstance(defaults, dict)
    assert isinstance(limits, dict)
    defaults["memory_mb"] = 128
    limits["memory_mb"] = 128
    project = ProjectSpec.model_validate(constrained)
    experiment = ExperimentSpec.model_validate(_load_toml(EXPERIMENT_PATHS[0]))
    with pytest.raises(ValueError, match="memory_mb request exceeds"):
        validate_experiment_policy(project, experiment)

    experiment_data = _load_toml(EXPERIMENT_PATHS[0])
    outputs = experiment_data["expected_outputs"]
    assert isinstance(outputs, list)
    outputs[0]["owning_backend"] = "unconfigured-store"
    experiment = ExperimentSpec.model_validate(experiment_data)
    with pytest.raises(ValueError, match="unknown experiment output storage"):
        validate_experiment_policy(ProjectSpec.model_validate(project_data), experiment)


def test_every_artifact_role_has_one_known_owner(
    project_data: dict[str, object],
) -> None:
    missing = deepcopy(project_data)
    storage = missing["storage"]
    assert isinstance(storage, dict)
    rules = storage["rules"]
    assert isinstance(rules, list)
    rules.pop()
    with pytest.raises(ValidationError, match="missing artifact storage roles"):
        ProjectSpec.model_validate(missing)

    duplicate = deepcopy(project_data)
    storage = duplicate["storage"]
    assert isinstance(storage, dict)
    rules = storage["rules"]
    assert isinstance(rules, list)
    rules[1]["role"] = rules[0]["role"]
    with pytest.raises(ValidationError, match="duplicate artifact storage roles"):
        ProjectSpec.model_validate(duplicate)

    unknown = deepcopy(project_data)
    storage = unknown["storage"]
    assert isinstance(storage, dict)
    rules = storage["rules"]
    assert isinstance(rules, list)
    rules[0]["owning_backend"] = "missing"
    with pytest.raises(ValidationError, match="unknown artifact storage backends"):
        ProjectSpec.model_validate(unknown)


def test_generated_records_have_one_explicit_durable_owner(
    project: ProjectSpec, project_data: dict[str, object]
) -> None:
    assert project.storage.generated_records_backend == "local-results"

    unknown = deepcopy(project_data)
    storage = unknown["storage"]
    assert isinstance(storage, dict)
    storage["generated_records_backend"] = "missing"
    with pytest.raises(ValidationError, match="unknown generated record"):
        ProjectSpec.model_validate(unknown)

    transient = deepcopy(project_data)
    storage = transient["storage"]
    assert isinstance(storage, dict)
    storage["generated_records_backend"] = "attempt-logs"
    with pytest.raises(ValidationError, match="require a durable"):
        ProjectSpec.model_validate(transient)


@pytest.mark.parametrize(
    ("field_name", "too_large"),
    [
        ("cpu_cores", 5),
        ("gpu_count", 1),
        ("memory_mb", 4097),
        ("wall_time_seconds", 3601),
    ],
)
def test_resource_defaults_cannot_exceed_hard_limits(
    project_data: dict[str, object], field_name: str, too_large: int
) -> None:
    resources = project_data["resources"]
    assert isinstance(resources, dict)
    defaults = resources["defaults"]
    assert isinstance(defaults, dict)
    defaults[field_name] = too_large

    with pytest.raises(ValidationError, match=f"default {field_name}"):
        ProjectSpec.model_validate(project_data)


def test_approval_policy_has_explicit_rules_and_a_declared_fallback(
    project: ProjectSpec, project_data: dict[str, object]
) -> None:
    assert project.approvals.decision_for("execute") == "allow"
    assert project.approvals.decision_for("budget-increase") == "require-approval"

    approvals = project_data["approvals"]
    assert isinstance(approvals, dict)
    rules = approvals["rules"]
    assert isinstance(rules, list)
    rules[1]["action"] = rules[0]["action"]
    with pytest.raises(ValidationError, match="duplicate approval actions"):
        ProjectSpec.model_validate(project_data)


def test_study_cannot_be_reparented(project: ProjectSpec) -> None:
    study_data = _load_toml(STUDY_PATH)
    study_data["project_id"] = "another-project"
    study = StudySpec.model_validate(study_data)

    with pytest.raises(ValueError, match="belongs to project"):
        validate_study_membership(project, study)


def test_committed_schema_matches_the_model() -> None:
    committed_schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert committed_schema == ProjectSpec.model_json_schema()

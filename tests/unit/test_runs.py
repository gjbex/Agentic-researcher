"""Tests for RunPlan validation and immutable Run freezing."""

from __future__ import annotations

import json
import tomllib
from datetime import timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArgvExecution,
    DvcStageExecution,
    ExperimentSpec,
    ParameterAssignment,
    ProjectSpec,
    Run,
    RunInput,
    RunPlan,
    StudySpec,
    specification_ref,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
PROJECT_PATH = TINY_STUDY_ROOT / "project.toml"
STUDY_ROOT = TINY_STUDY_ROOT / "research" / "studies" / "finite-difference-convergence"
PLAN_SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "run-plan-v1.schema.json"
RUN_SCHEMA_PATH = REPOSITORY_ROOT / "schemas" / "run-v1.schema.json"
RUN_PLAN_IDS = DOMAIN_TEST_VALUES.run_plan_ids
RUN_IDS = DOMAIN_TEST_VALUES.run_ids
CREATED_AT = DOMAIN_TEST_VALUES.utc_timestamp
FROZEN_AT = CREATED_AT + timedelta(minutes=1)


def _load_toml(path: Path) -> dict[str, object]:
    with path.open("rb") as stream:
        return tomllib.load(stream)


@pytest.fixture
def study() -> StudySpec:
    return StudySpec.model_validate(_load_toml(STUDY_ROOT / "study.toml"))


@pytest.fixture
def experiment() -> ExperimentSpec:
    path = STUDY_ROOT / "experiments" / "mesh-convergence.toml"
    return ExperimentSpec.model_validate(_load_toml(path))


def _make_plan(
    study: StudySpec,
    experiment: ExperimentSpec,
    *,
    parameter_value: float = 0.1,
    resolved_input: bool = True,
    capability_available: bool = True,
    include_dependencies: bool = True,
    omit_origin: tuple[str, str] | None = None,
    plan_id: str = RUN_PLAN_IDS[0],
) -> RunPlan:
    project = ProjectSpec.model_validate(_load_toml(PROJECT_PATH))
    experiment_reference = specification_ref(
        experiment,
        project_uid=project.project_uid,
    )
    assert isinstance(experiment.execution, DvcStageExecution)
    execution = experiment.execution.model_copy(
        update={
            "parameter_overrides": (
                experiment.execution.parameter_overrides[0].model_copy(
                    update={"values": (parameter_value,)}
                ),
            )
        }
    )
    input_spec = experiment.inputs[0]
    origins = [
        {"category": "parameter", "name": "step-size", "source": "run-override"},
        {"category": "input", "name": input_spec.id, "source": "experiment"},
        {"category": "execution", "name": "kind", "source": "experiment"},
        {"category": "execution", "name": "target", "source": "experiment"},
        {
            "category": "execution",
            "name": "working_directory",
            "source": "experiment",
        },
        {"category": "resource", "name": "cpu_cores", "source": "experiment"},
        {"category": "resource", "name": "gpu_count", "source": "experiment"},
        {"category": "resource", "name": "memory_mb", "source": "experiment"},
        {
            "category": "resource",
            "name": "wall_time_seconds",
            "source": "experiment",
        },
        {
            "category": "resource",
            "name": "scientifically_relevant",
            "source": "experiment",
        },
    ]
    if omit_origin is not None:
        origins = [
            origin
            for origin in origins
            if (origin["category"], origin["name"]) != omit_origin
        ]
    origins = [
        {
            **origin,
            "field_path": f"/{origin['category']}/{origin['name']}",
            "explicit": True,
            **(
                {
                    "request_id": "00000000-0000-4000-8000-000000000091",
                    "request_idempotency_key": "run-plan-test-request",
                }
                if origin["source"] == "run-override"
                else {"source_reference": experiment_reference}
            ),
        }
        for origin in origins
    ]
    resolved_identity = (
        {"kind": "analytic-definition", "value": "cos(x) at x=0.5"}
        if resolved_input
        else None
    )
    dependencies = (
        (
            {
                "id": "python-environment",
                "identity": {"kind": "uv-lock-sha256", "value": "test-lock-digest"},
            },
        )
        if include_dependencies
        else ()
    )
    return RunPlan.model_validate(
        {
            "schema_version": 1,
            "id": plan_id,
            "state": "draft",
            "project_spec": specification_ref(project),
            "study_spec": specification_ref(
                study,
                project_uid=project.project_uid,
            ),
            "experiment_spec": experiment_reference,
            "parameters": [{"id": "step-size", "value": parameter_value}],
            "inputs": [
                {
                    "id": input_spec.id,
                    "reference": input_spec.reference,
                    "expected_identity": input_spec.expected_identity,
                    "resolved_identity": resolved_identity,
                }
            ],
            "seeds": [],
            "execution": execution,
            "resources": experiment.resources,
            "value_origins": origins,
            "capabilities": [
                {
                    "id": "dvc",
                    "available": capability_available,
                    "detail": "DVC capability probe used by the unit fixture",
                }
            ],
            "code_identity": {
                "repository": ".",
                "revision": "0123456789abcdef0123456789abcdef01234567",
                "dirty": False,
            },
            "dependency_identities": dependencies,
            "environment_identities": [
                {
                    "id": "python",
                    "identity": {"kind": "interpreter", "value": "CPython 3.11"},
                }
            ],
            "site_profile": None,
            "created_at": CREATED_AT,
        }
    )


def _freeze(
    plan: RunPlan,
    study: StudySpec,
    experiment: ExperimentSpec,
    *,
    run_id: str = RUN_IDS[0],
) -> Run:
    plan.validate_for(study, experiment)
    return plan.freeze(
        study,
        experiment,
        run_id=run_id,
        frozen_at=FROZEN_AT,
    )


def test_valid_plan_transitions_to_an_immutable_run(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)

    assert plan.validate_for(study, experiment) is plan
    assert plan.state == "validated"
    run = plan.freeze(study, experiment, run_id=RUN_IDS[0], frozen_at=FROZEN_AT)

    assert plan.state == "frozen"
    assert run.project_spec.project_uid == DOMAIN_TEST_VALUES.project_uid
    assert run.experiment_spec.experiment_id == experiment.id
    assert run.experiment_spec.revision == experiment.revision
    assert run.experiment_spec.digest.startswith("sha256:")
    assert run.parameters == (ParameterAssignment(id="step-size", value=0.1),)
    assert run.inputs[0].resolved_identity.value == "cos(x) at x=0.5"
    assert run.expected_outputs == experiment.expected_outputs
    assert run.validation_checks == experiment.validation_checks
    with pytest.raises(ValidationError, match="Instance is frozen"):
        run.id = "changed"


def test_plan_and_run_round_trip_deterministically(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    draft_json = plan.model_dump_json()
    assert RunPlan.model_validate_json(draft_json) == plan

    run = _freeze(plan, study, experiment)
    run_json = run.model_dump_json()

    assert RunPlan.model_validate_json(plan.model_dump_json()) == plan
    assert Run.model_validate_json(run_json) == run
    assert run.model_dump_json() == run_json


def test_site_profile_provenance_is_explicit_and_frozen_with_the_run(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    no_site_plan = _make_plan(study, experiment)
    assert no_site_plan.site_profile is None
    no_site_run = _freeze(no_site_plan, study, experiment)
    assert no_site_run.site_profile is None

    data = _make_plan(study, experiment).model_dump(mode="python")
    data["site_profile"] = {
        "profile_id": "local-lab",
        "projection": "site-provenance-v1",
        "canonicalization": "ar-jcs-v1",
        "digest": "sha256:" + "e" * 64,
    }
    plan = RunPlan.model_validate(data)
    run = _freeze(plan, study, experiment)

    assert run.site_profile == plan.site_profile
    assert run.site_profile is not None
    assert run.site_profile.profile_id == "local-lab"


def test_value_origins_require_typed_source_specific_provenance(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    data = plan.value_origins[0].model_dump(mode="python")
    data["request_id"] = None
    with pytest.raises(ValidationError, match="requires request identity"):
        type(plan.value_origins[0]).model_validate(data)

    experiment_origin = plan.value_origins[1].model_dump(mode="python")
    experiment_origin["source_reference"] = None
    with pytest.raises(ValidationError, match="exact source reference"):
        type(plan.value_origins[1]).model_validate(experiment_origin)


def test_draft_values_can_change_but_validated_values_cannot(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    plan.parameters = (ParameterAssignment(id="step-size", value=0.05),)
    assert plan.parameters[0].value == 0.05

    plan.execution = plan.execution.model_copy(
        update={
            "parameter_overrides": (
                plan.execution.parameter_overrides[0].model_copy(
                    update={"values": (0.05,)}
                ),
            )
        }
    )
    plan.validate_for(study, experiment)

    with pytest.raises(ValueError, match="cannot change scientific values"):
        plan.parameters = (ParameterAssignment(id="step-size", value=0.025),)
    with pytest.raises(ValueError, match="lifecycle operation"):
        plan.state = "frozen"


def test_illegal_lifecycle_transitions_are_rejected(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)

    with pytest.raises(ValueError, match="cannot freeze.*draft"):
        plan.freeze(study, experiment, run_id=RUN_IDS[0], frozen_at=FROZEN_AT)

    plan.validate_for(study, experiment)
    with pytest.raises(ValueError, match="cannot validate.*validated"):
        plan.validate_for(study, experiment)


def test_plan_and_run_ids_must_be_uuidv4(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan_data = _make_plan(study, experiment).model_dump(mode="python")
    plan_data["id"] = "plan-1"
    with pytest.raises(ValidationError):
        RunPlan.model_validate(plan_data)

    plan = _make_plan(study, experiment)
    plan.validate_for(study, experiment)
    with pytest.raises(ValidationError):
        plan.freeze(study, experiment, run_id="run-1", frozen_at=FROZEN_AT)


def test_plan_requires_every_experiment_parameter(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    plan.parameters = ()

    with pytest.raises(ValueError, match="missing run-plan parameters"):
        plan.validate_for(study, experiment)
    assert plan.state == "draft"


def test_plan_rejects_parameter_outside_experiment_domain(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    plan.parameters = (ParameterAssignment(id="step-size", value=0.2),)

    with pytest.raises(ValueError, match="outside its domain"):
        plan.validate_for(study, experiment)


def test_one_run_cannot_retain_a_parameter_sweep(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    assert isinstance(plan.execution, DvcStageExecution)
    plan.execution = experiment.execution

    with pytest.raises(ValueError, match="must select one value"):
        plan.validate_for(study, experiment)


def test_direct_argv_plan_uses_local_executor_capability(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    direct_execution = ArgvExecution(
        kind="argv",
        argv=("python", "experiment.py", "--step-size", "0.1"),
        working_directory=".",
        environment=(),
    )
    direct_experiment = ExperimentSpec.model_validate(
        {
            **experiment.model_dump(mode="python"),
            "execution": direct_execution,
        }
    )
    plan_data = _make_plan(study, experiment).model_dump(mode="python")
    project_spec = plan_data["project_spec"]
    assert isinstance(project_spec, dict)
    project_uid = project_spec["project_uid"]
    assert isinstance(project_uid, str)
    plan_data["experiment_spec"] = specification_ref(
        direct_experiment,
        project_uid=project_uid,
    )
    plan_data["execution"] = direct_execution
    plan_data["capabilities"] = [
        {
            "id": "local-executor",
            "available": True,
            "detail": "Local argument-vector execution is available",
        }
    ]
    plan_data["value_origins"] = [
        {
            **origin,
            "name": "argv" if origin["name"] == "target" else origin["name"],
        }
        for origin in plan_data["value_origins"]
    ]
    plan = RunPlan.model_validate(plan_data)

    run = _freeze(plan, study, direct_experiment)

    assert isinstance(run.execution, ArgvExecution)


def test_plan_requires_complete_value_origin_record(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(
        study,
        experiment,
        omit_origin=("resource", "wall_time_seconds"),
    )

    with pytest.raises(ValueError, match="missing value origins.*wall_time_seconds"):
        plan.validate_for(study, experiment)


def test_plan_requires_available_execution_capability(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment, capability_available=False)

    with pytest.raises(ValueError, match="required capability is unavailable: dvc"):
        plan.validate_for(study, experiment)


def test_freeze_requires_resolved_input_identity(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment, resolved_input=False)
    plan.validate_for(study, experiment)

    with pytest.raises(ValueError, match="unresolved input identities"):
        plan.freeze(study, experiment, run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
    assert plan.state == "validated"

    resolved_inputs = (
        RunInput.model_validate(
            {
                **plan.inputs[0].model_dump(mode="python"),
                "resolved_identity": {
                    "kind": "analytic-definition",
                    "value": "cos(x) at x=0.5",
                },
            }
        ),
    )
    plan.resolve_identities(inputs=resolved_inputs)
    run = plan.freeze(study, experiment, run_id=RUN_IDS[0], frozen_at=FROZEN_AT)

    assert run.inputs[0].resolved_identity.value == "cos(x) at x=0.5"


def test_identity_resolution_cannot_change_validated_scientific_values(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    plan.validate_for(study, experiment)
    original = plan.inputs[0]

    with pytest.raises(ValueError, match="use identity resolution"):
        plan.inputs = plan.inputs

    with pytest.raises(ValueError, match="cannot change validated inputs"):
        plan.resolve_identities(
            inputs=(original.model_copy(update={"reference": "changed/reference"}),)
        )

    with pytest.raises(ValueError, match="cannot replace a resolved input"):
        plan.resolve_identities(
            inputs=(
                original.model_copy(
                    update={
                        "resolved_identity": original.resolved_identity.model_copy(
                            update={"value": "different-content"}
                        )
                    }
                ),
            )
        )


def test_freeze_requires_dependency_and_environment_identity(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment, include_dependencies=False)
    plan.validate_for(study, experiment)

    with pytest.raises(ValueError, match="requires a dependency identity"):
        plan.freeze(study, experiment, run_id=RUN_IDS[0], frozen_at=FROZEN_AT)


def test_dirty_code_requires_content_identity(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan_data = _make_plan(study, experiment).model_dump(mode="json")
    plan_data["code_identity"] = {
        "repository": ".",
        "revision": "0123456789abcdef0123456789abcdef01234567",
        "dirty": True,
    }

    with pytest.raises(ValidationError, match="dirty code requires"):
        RunPlan.model_validate(plan_data)


def test_timestamps_must_be_utc(study: StudySpec, experiment: ExperimentSpec) -> None:
    plan_data = _make_plan(study, experiment).model_dump(mode="python")
    plan_data["created_at"] = CREATED_AT.astimezone(timezone(timedelta(hours=1)))

    with pytest.raises(ValidationError, match="created_at must use UTC"):
        RunPlan.model_validate(plan_data)

    plan = _make_plan(study, experiment)
    plan.validate_for(study, experiment)
    with pytest.raises(ValueError, match="frozen_at must use UTC"):
        plan.freeze(
            study,
            experiment,
            run_id=RUN_IDS[0],
            frozen_at=FROZEN_AT.astimezone(timezone(timedelta(hours=1))),
        )
    with pytest.raises(ValueError, match="frozen_at cannot precede"):
        plan.freeze(
            study,
            experiment,
            run_id=RUN_IDS[0],
            frozen_at=CREATED_AT - timedelta(seconds=1),
        )


def test_specification_hash_detects_content_change_without_revision_change(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    first = _freeze(_make_plan(study, experiment), study, experiment, run_id=RUN_IDS[0])
    changed_experiment = ExperimentSpec.model_validate(
        {
            **experiment.model_dump(mode="python"),
            "description": "Changed content using the same test revision",
        }
    )
    second = _freeze(
        _make_plan(study, changed_experiment, plan_id=RUN_PLAN_IDS[1]),
        study,
        changed_experiment,
        run_id=RUN_IDS[1],
    )

    assert first.experiment_spec.revision == second.experiment_spec.revision
    assert first.experiment_spec.digest != second.experiment_spec.digest


def test_plan_rejects_changed_specification_behind_an_exact_reference(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    plan = _make_plan(study, experiment)
    changed_experiment = ExperimentSpec.model_validate(
        {
            **experiment.model_dump(mode="python"),
            "description": "Changed without updating the plan reference",
        }
    )

    with pytest.raises(ValueError, match="does not reference the supplied"):
        plan.validate_for(study, changed_experiment)


def test_deserialized_run_rejects_nonconcrete_execution(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    run = _freeze(_make_plan(study, experiment), study, experiment)
    run_data = run.model_dump(mode="python")
    execution = run_data["execution"]
    assert isinstance(execution, dict)
    overrides = execution["parameter_overrides"]
    assert isinstance(overrides, tuple)
    overrides[0]["values"] = [0.1, 0.05]

    with pytest.raises(ValidationError, match="must select one value"):
        Run.model_validate(run_data)


def test_parameter_change_creates_a_distinct_run_contract(
    study: StudySpec, experiment: ExperimentSpec
) -> None:
    first = _freeze(_make_plan(study, experiment), study, experiment, run_id=RUN_IDS[0])
    second = _freeze(
        _make_plan(
            study,
            experiment,
            parameter_value=0.05,
            plan_id=RUN_PLAN_IDS[1],
        ),
        study,
        experiment,
        run_id=RUN_IDS[1],
    )

    assert first.parameters != second.parameters
    assert first.execution != second.execution
    assert first.experiment_spec == second.experiment_spec


@pytest.mark.parametrize(
    ("schema_path", "model"),
    [(PLAN_SCHEMA_PATH, RunPlan), (RUN_SCHEMA_PATH, Run)],
)
def test_committed_schemas_match_the_models(schema_path: Path, model: type) -> None:
    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))

    assert committed_schema == model.model_json_schema()

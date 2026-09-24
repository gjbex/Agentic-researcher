"""Contract tests for the complete implemented public schema registry."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

import agentic_researcher.domain as domain
from agentic_researcher.application.onboarding import PUBLIC_ONBOARDING_MODELS
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    ExperimentSpec,
    FrameworkError,
    Observation,
    PolicyDecision,
    ProjectSpec,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunPlan,
    RunRequest,
    SiteProfile,
    SpecificationMemberRef,
    SpecificationRef,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    ValidationResult,
    specification_ref,
)
from agentic_researcher.schema_registry import (
    PUBLIC_M1_SCHEMAS,
    PUBLIC_M2_SCHEMAS,
    PUBLIC_M4_SCHEMAS,
    PUBLIC_SCHEMAS,
    PublicSchema,
)
from scripts.generate_schemas import check_schemas, main, write_schemas
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_evidence_records import (
    _artifact,
    _comparison,
    _observation,
    _run,
    _successful_attempt,
    _validation_result,
)
from tests.unit.test_framework_errors import _framework_error
from tests.unit.test_policy_decision import _decision
from tests.unit.test_run_request import _run_request
from tests.unit.test_runs import _freeze, _make_plan
from tests.unit.test_site_profile import _site_profile
from tests.unit.test_study_synthesis import _specifications, _synthesis_graph

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIRECTORY = REPOSITORY_ROOT / "schemas"

EXPECTED_PUBLIC_ROOTS = {
    "artifact-ref-v1.schema.json": ArtifactRef,
    "comparison-v1.schema.json": Comparison,
    "execution-attempt-v1.schema.json": ExecutionAttempt,
    "experiment-spec-v1.schema.json": ExperimentSpec,
    "framework-error-v1.schema.json": FrameworkError,
    "observation-v1.schema.json": Observation,
    "policy-decision-v1.schema.json": PolicyDecision,
    "project-spec-v1.schema.json": ProjectSpec,
    "record-ref-v1.schema.json": RecordRef,
    "run-evidence-manifest-v1.schema.json": RunEvidenceManifest,
    "run-lifecycle-event-v1.schema.json": RunLifecycleEvent,
    "run-plan-v1.schema.json": RunPlan,
    "run-request-v1.schema.json": RunRequest,
    "run-v1.schema.json": Run,
    "site-profile-v1.schema.json": SiteProfile,
    "specification-member-ref-v1.schema.json": SpecificationMemberRef,
    "specification-ref-v1.schema.json": SpecificationRef,
    "study-lifecycle-event-v1.schema.json": StudyLifecycleEvent,
    "study-spec-v1.schema.json": StudySpec,
    "study-synthesis-v1.schema.json": StudySynthesis,
    "validation-result-v1.schema.json": ValidationResult,
}


@pytest.fixture(scope="module")
def public_values() -> dict[str, object]:
    project, study, experiment = _specifications()
    plan = _make_plan(study, experiment)
    run = _freeze(_make_plan(study, experiment), study, experiment)

    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    validation_result = _validation_result(first_run, first_observation, ordinal=1)
    comparison = _comparison(
        first_run,
        second_run,
        first_observation,
        second_observation,
    )
    manifest = _manifest(
        first_run,
        attempts=(first_attempt,),
        observations=(first_observation,),
        validation_results=(validation_result,),
        artifacts=(first_artifact,),
    )
    _, _, synthesis, _ = _synthesis_graph()
    policy_decision = _decision(project)
    project_ref = specification_ref(project)
    study_ref = specification_ref(study, project_uid=project.project_uid)
    member_ref = SpecificationMemberRef(
        owner=study_ref,
        kind="claim",
        member_id=study.claims[0].id,
    )
    study_event = StudyLifecycleEvent(
        schema_version=1,
        sequence=1,
        study_spec=study_ref,
        state="draft",
        occurred_at=plan.created_at,
        idempotency_key="study:draft",
    )
    run_event = RunLifecycleEvent(
        schema_version=1,
        sequence=1,
        run=run.exact_ref(),
        state="frozen",
        occurred_at=run.frozen_at,
        idempotency_key="run:frozen",
    )

    return {
        "artifact-ref-v1.schema.json": first_artifact,
        "comparison-v1.schema.json": comparison,
        "execution-attempt-v1.schema.json": first_attempt,
        "experiment-spec-v1.schema.json": experiment,
        "framework-error-v1.schema.json": _framework_error(),
        "observation-v1.schema.json": first_observation,
        "policy-decision-v1.schema.json": policy_decision,
        "project-spec-v1.schema.json": project,
        "record-ref-v1.schema.json": first_run.exact_ref(),
        "run-evidence-manifest-v1.schema.json": manifest,
        "run-lifecycle-event-v1.schema.json": run_event,
        "run-plan-v1.schema.json": plan,
        "run-request-v1.schema.json": _run_request(),
        "run-v1.schema.json": run,
        "site-profile-v1.schema.json": _site_profile(),
        "specification-member-ref-v1.schema.json": member_ref,
        "specification-ref-v1.schema.json": project_ref,
        "study-lifecycle-event-v1.schema.json": study_event,
        "study-spec-v1.schema.json": study,
        "study-synthesis-v1.schema.json": synthesis,
        "validation-result-v1.schema.json": validation_result,
    }


def test_registry_contains_every_public_root_once_in_filename_order() -> None:
    filenames = tuple(registration.filename for registration in PUBLIC_SCHEMAS)

    assert filenames == tuple(sorted(filenames))
    assert set(EXPECTED_PUBLIC_ROOTS) <= set(filenames)
    assert len(filenames) == len(set(filenames))
    assert all(
        re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*-v[12]\.schema\.json", filename)
        for filename in filenames
    )
    for registration in PUBLIC_M2_SCHEMAS:
        assert registration.root_type is EXPECTED_PUBLIC_ROOTS[registration.filename]
    assert {item.root_type for item in PUBLIC_M4_SCHEMAS} == set(
        PUBLIC_ONBOARDING_MODELS
    )


def test_milestone_1_compatibility_view_keeps_original_roots() -> None:
    filenames = {registration.filename for registration in PUBLIC_M1_SCHEMAS}

    assert len(filenames) == 18
    assert filenames <= {registration.filename for registration in PUBLIC_SCHEMAS}
    assert filenames.isdisjoint(
        {
            "framework-error-v1.schema.json",
            "run-request-v1.schema.json",
            "site-profile-v1.schema.json",
        }
    )


def test_registry_covers_every_public_top_level_domain_contract() -> None:
    public_models = {
        value
        for name in domain.__all__
        if inspect.isclass(value := getattr(domain, name))
        and issubclass(value, BaseModel)
        and (
            getattr(value, "specification_kind", None) is not None
            or getattr(value, "record_kind", None) is not None
            or getattr(value, "schema_kind", None) is not None
            or name.endswith("LifecycleEvent")
            or name == "RunPlan"
        )
    }

    assert public_models | {
        RecordRef,
        SpecificationMemberRef,
        SpecificationRef,
    } <= {item.root_type for item in PUBLIC_SCHEMAS}


@pytest.mark.parametrize(
    "registration", PUBLIC_M2_SCHEMAS, ids=lambda item: item.filename
)
def test_every_public_root_round_trips_deterministically(
    registration: PublicSchema,
    public_values: dict[str, object],
) -> None:
    adapter = TypeAdapter(registration.root_type)
    serialized = adapter.dump_json(public_values[registration.filename])
    restored = adapter.validate_json(serialized)

    assert adapter.dump_json(restored) == serialized
    assert restored == public_values[registration.filename]


@pytest.mark.parametrize(
    "registration", PUBLIC_M2_SCHEMAS, ids=lambda item: item.filename
)
def test_every_public_root_rejects_unknown_fields(
    registration: PublicSchema,
    public_values: dict[str, object],
) -> None:
    adapter = TypeAdapter(registration.root_type)
    data = adapter.dump_python(public_values[registration.filename], mode="python")
    assert isinstance(data, dict)
    data["unexpected_m1_field"] = True

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        adapter.validate_python(data)


@pytest.mark.parametrize(
    "registration", PUBLIC_M2_SCHEMAS, ids=lambda item: item.filename
)
def test_every_public_root_rejects_unsupported_schema_versions(
    registration: PublicSchema,
    public_values: dict[str, object],
) -> None:
    adapter = TypeAdapter(registration.root_type)
    data = adapter.dump_python(public_values[registration.filename], mode="python")
    assert isinstance(data, dict)
    if registration.root_type is SpecificationMemberRef:
        owner = data["owner"]
        assert isinstance(owner, dict)
        owner["schema_version"] = 99
    else:
        data["schema_version"] = 99

    with pytest.raises(ValidationError):
        adapter.validate_python(data)


@pytest.mark.parametrize("registration", PUBLIC_SCHEMAS, ids=lambda item: item.filename)
def test_committed_schema_matches_registered_pydantic_contract(
    registration: PublicSchema,
) -> None:
    committed = json.loads(
        (SCHEMA_DIRECTORY / registration.filename).read_text(encoding="utf-8")
    )

    assert committed == registration.json_schema()


def test_check_mode_accepts_the_complete_committed_schema_set() -> None:
    assert main(["--check"]) == 0
    assert check_schemas() == ()


def test_check_mode_reports_all_drift_without_modifying_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_schemas(tmp_path)
    missing = tmp_path / PUBLIC_SCHEMAS[0].filename
    stale = tmp_path / PUBLIC_SCHEMAS[1].filename
    unexpected = tmp_path / "obsolete-v1.schema.json"
    missing.unlink()
    stale.write_text("{}\n", encoding="utf-8")
    unexpected.write_text("{}\n", encoding="utf-8")
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    assert main(["--check"], schema_directory=tmp_path) == 1

    assert capsys.readouterr().err.splitlines() == [
        f"missing generated schema: {missing.name}",
        f"stale generated schema: {stale.name}",
        f"unregistered generated schema: {unexpected.name}",
    ]
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before

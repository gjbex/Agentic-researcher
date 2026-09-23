"""WP2 boundary, exact-source and explicit migration acceptance evidence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from agentic_researcher.application import contracts as api
from agentic_researcher.domain import (
    EvidenceSelection,
    ExperimentSpec,
    ExperimentSpecV2,
    InputContentContract,
    PortableInputBinding,
    Promotion,
    PromotionClosure,
    PromotionValidationSummary,
    Run,
    RunLifecycleEvent,
    RunPlanV2,
    RunV2,
    SpecificationSnapshot,
    StudySpec,
    StudySpecV2,
    canonical_digest,
    specification_ref,
)
from agentic_researcher.domain.versions import RunContract, RunPreparation
from agentic_researcher.schema_registry import PUBLIC_M3_SCHEMAS
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_evidence_records import _artifact, _successful_attempt
from tests.unit.test_runs import FROZEN_AT, RUN_IDS, _freeze, _make_plan
from tests.unit.test_study_synthesis import _specifications

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "m3-contracts"


def _versions():
    project, study, experiment = _specifications()
    binding = InputContentContract.model_validate(
        {
            "schema_version": 1,
            "kind": "regular-file",
            "logical_path": "inputs/reference.txt",
            "backend_id": "local-results",
            "sha256": "sha256:" + "a" * 64,
            "size_bytes": 13,
            "locator": {"kind": "file", "path": "inputs/reference.txt"},
        }
    )
    study2 = StudySpecV2.model_validate(
        {
            **study.model_dump(mode="python"),
            "schema_version": 2,
            "revision": study.revision + 1,
            "planned_experiments": [
                {**item.model_dump(mode="python"), "revision": item.revision + 1}
                for item in study.planned_experiments
            ],
        }
    )
    experiment2 = ExperimentSpecV2.model_validate(
        {
            **experiment.model_dump(mode="python"),
            "schema_version": 2,
            "revision": experiment.revision + 1,
            "inputs": [
                {
                    **experiment.inputs[0].model_dump(mode="python"),
                    "kind": "path",
                    "reference": binding.logical_path,
                    "binding": binding,
                }
            ],
        }
    )
    plan_data = _make_plan(study2, experiment2).model_dump(mode="python")
    plan_data["schema_version"] = 2
    plan_data["inputs"][0]["binding"] = PortableInputBinding(
        schema_version=1,
        member={
            "kind": "input",
            "member_id": experiment2.inputs[0].id,
            "owner": plan_data["experiment_spec"],
        },
        content=binding,
    )
    plan_data["inputs"][0]["resolved_identity"] = {
        "kind": "sha256",
        "value": binding.sha256,
    }
    return project, study2, experiment2, RunPlanV2.model_validate(plan_data)


def _source():
    _, study, experiment = _specifications()
    run = _freeze(_make_plan(study, experiment), study, experiment)
    attempt = _successful_attempt(run, _artifact(ordinal=1), ordinal=1)
    manifest = _manifest(run, attempts=(attempt,))
    selection = EvidenceSelection(
        schema_version=1,
        run=run.exact_ref(),
        attempt=attempt.exact_ref(),
        manifest=manifest.exact_ref(),
    )
    return run, attempt, manifest, selection


@pytest.fixture(scope="module")
def m3_values():
    project, study, experiment, plan = _versions()
    draft = RunPlanV2.model_validate_json(plan.model_dump_json())
    run = _freeze(plan, study, experiment, run_id=RUN_IDS[1])
    source, attempt, manifest, selection = _source()
    study_selector = {"kind": "exact", "reference": run.study_spec}
    experiment_selector = {"kind": "exact", "reference": run.experiment_spec}
    run_selector = {"kind": "exact", "reference": source.exact_ref()}
    mutation = {"actor": "researcher:test", "idempotency_key": "wp2-test"}
    preview = api.RunPlanPreview(
        schema_version=1,
        project=run.project_spec,
        study=run.study_spec,
        experiment=run.experiment_spec,
        parameters=run.parameters,
        inputs=(
            {
                "id": run.inputs[0].id,
                "binding": run.inputs[0].binding,
                "verified": True,
            },
        ),
        seeds=(),
        determinism=run.determinism,
        execution=run.execution,
        resources=run.resources,
        value_origins=run.value_origins,
        source_traces=(),
        code_identity=run.code_identity,
        dependency_identities=run.dependency_identities,
        environment_identities=run.environment_identities,
        expected_outputs=run.expected_outputs,
        validation_checks=run.validation_checks,
        readiness=(),
        capabilities=(),
        proposed_effects=(),
    )
    submission = api.RunSubmissionResult(
        schema_version=1,
        selection=selection,
        outcome="satisfied",
        run_state="verified",
        findings=(),
    )
    closure = api.ProtectedClosure(
        specifications=(run.project_spec, run.study_spec, run.experiment_spec),
        records=(selection.run, selection.manifest, selection.attempt),
        artifacts=(),
    )
    promotion_plan = api.PromotionPlan(
        selection=selection,
        **{"actor": mutation["actor"]},
        rationale="Preserve negative and positive evidence",
        intended_use="local-review",
        closure=closure,
        owners=(),
        checks=(),
        policy_project=specification_ref(project),
        policy_decision=None,
        site_profile=None,
        policy_findings=(),
        proposed_effects=(),
        native_destinations=(),
    )
    promotion_ref = selection.run.model_copy(update={"kind": "promotion"})
    validation_ref = selection.run.model_copy(update={"kind": "validation-result"})
    policy_ref = selection.run.model_copy(update={"kind": "policy-decision"})
    artifact = attempt.artifacts[0]
    lifecycle = (
        RunLifecycleEvent(
            schema_version=1,
            sequence=1,
            occurred_at=FROZEN_AT,
            idempotency_key="run:frozen",
            run=selection.run,
            state="frozen",
        ),
        RunLifecycleEvent(
            schema_version=1,
            sequence=2,
            occurred_at=FROZEN_AT,
            idempotency_key="run:staged",
            run=selection.run,
            state="staged",
        ),
        RunLifecycleEvent(
            schema_version=1,
            sequence=3,
            occurred_at=FROZEN_AT,
            idempotency_key="run:executing",
            run=selection.run,
            state="executing",
        ),
        RunLifecycleEvent(
            schema_version=1,
            sequence=4,
            occurred_at=FROZEN_AT,
            idempotency_key="run:executed",
            run=selection.run,
            state="executed",
            successful_attempt=selection.attempt,
        ),
        RunLifecycleEvent(
            schema_version=1,
            sequence=5,
            occurred_at=FROZEN_AT,
            idempotency_key="run:verified",
            run=selection.run,
            state="verified",
            validation_results=(validation_ref,),
        ),
    )
    promotion = Promotion(
        schema_version=1,
        id=promotion_ref.id,
        selection=selection,
        actor="researcher:test",
        promoted_at=FROZEN_AT,
        rationale="Preserve negative and positive evidence",
        intended_use="local-review",
        validation=PromotionValidationSummary(
            results=(validation_ref,), passed=1, failed=0, unavailable=0
        ),
        run_lifecycle=lifecycle,
        closure=PromotionClosure(
            specifications=(
                source.project_spec,
                source.study_spec,
                source.experiment_spec,
            ),
            records=(
                selection.run,
                selection.manifest,
                selection.attempt,
                validation_ref,
                policy_ref,
                artifact.exact_ref(),
            ),
            artifacts=(artifact.exact_ref(),),
        ),
        project=source.project_spec,
        policy_decision=policy_ref,
        approved_plan=canonical_digest(promotion_plan),
        backend_references=(),
    )
    comparison_ref = selection.manifest.model_copy(update={"kind": "comparison"})
    comparison = api.RunComparisonResult(
        schema_version=1,
        comparison=comparison_ref,
        manifests=(
            selection.manifest,
            selection.manifest.model_copy(
                update={"id": "00000000-0000-4000-8000-000000000099"}
            ),
        ),
        findings=(),
    )
    values = {
        api.ProjectInspectRequest: {},
        api.ProjectInspection: {
            "project": run.project_spec,
            "studies": (run.study_spec,),
            "owners": (),
            "capabilities": (),
            "readiness": (),
        },
        api.StudyValidateRequest: {"study": study_selector},
        api.SpecificationValidationReport: {
            "target": study_selector,
            "valid": False,
            "specification": None,
            "findings": (
                {
                    "code": "input.invalid",
                    "status": "invalid",
                    "message": "Invalid source TOML",
                },
            ),
        },
        api.StudyPlanRequest: {"study": study_selector},
        api.StudyPlanPreview: {
            "study": run.study_spec,
            "dependency_order": (experiment.id,),
            "claim_requirements": (),
            "experiments": (),
            "findings": (),
        },
        api.StudyGetRequest: {"study": study_selector, "evidence": ()},
        api.StudyEvidenceView: {
            "study": run.study_spec,
            "declarations": (),
            "evidence": (),
            "projected_runs": (),
            "missing": (),
        },
        api.ExperimentValidateRequest: {"experiment": experiment_selector},
        api.ExperimentPlanRequest: {
            "experiment": experiment_selector,
            "parameters": ({"id": "step-size", "value": 1.0},),
        },
        api.RunSubmitIntent: {"experiment": experiment_selector, **mutation},
        api.RunStatusRequest: {
            "run": run_selector,
            "manifest": selection.manifest,
            "attempt": selection.attempt,
        },
        api.RunStatusView: {
            "run": selection.run,
            "selection": run_selector,
            "projected_state": {"run": selection.run, "state": "verified"},
            "active_attempt": None,
            "finalized_attempts": (selection.attempt,),
            "manifests": (selection.manifest,),
            "selected_snapshot": selection,
            "findings": (),
        },
        api.RunCompareRequest: {"left": selection, "right": selection, **mutation},
        api.ComparisonPreview: {
            "left": selection,
            "right": selection,
            "findings": (),
            "proposed_effects": (),
        },
        api.RunReproduceRequest: {"source": selection, **mutation},
        api.ReproductionPreview: {
            "source": selection,
            "plan": preview,
            "allow_environment_change": False,
            "identity_findings": (),
        },
        api.RunReproductionResult: {
            "source": selection,
            "reproduced": submission.model_copy(
                update={
                    "selection": selection.model_copy(update={"run": run.exact_ref()})
                }
            ),
            "comparison": comparison,
            "environment_changes": (),
        },
        api.RunPromoteRequest: {
            "selection": selection,
            "rationale": "Keep evidence",
            "intended_use": "local-review",
            "approve_plan": canonical_digest(promotion_plan),
            **mutation,
        },
        api.PromotionPreview: {
            "plan": promotion_plan,
            "plan_digest": canonical_digest(promotion_plan),
            "readiness": (),
        },
        api.RunPromotionResult: {
            "selection": selection,
            "promotion": promotion_ref,
            "approved_plan": canonical_digest(promotion_plan),
            "closure": closure,
            "native_evidence": (),
            "verification": (),
        },
        api.StudySynthesizeRequest: {"study": source.study_spec, "evidence": ()},
        api.StudyReviewDraft: {
            "study": source.study_spec,
            "requirements": (),
            "included": (),
            "excluded": (),
            "candidates": (),
            "gaps": (),
            "limitations": ("Draft only",),
        },
    }
    roots = {
        model: model.model_validate({"schema_version": 1, **data})
        for model, data in values.items()
    }
    roots.update(
        {
            api.RunPlanPreview: preview,
            api.RunSubmissionResult: submission,
            api.RunComparisonResult: comparison,
            StudySpecV2: study,
            ExperimentSpecV2: experiment,
            RunPlanV2: draft,
            RunV2: run,
            EvidenceSelection: selection,
            InputContentContract: run.inputs[0].binding.content,
            PortableInputBinding: run.inputs[0].binding,
            SpecificationSnapshot: SpecificationSnapshot(
                schema_version=1,
                reference=run.experiment_spec,
                value=experiment,
                source={
                    "logical_path": "research/experiment.toml",
                    "source_digest": "sha256:" + "b" * 64,
                },
            ),
            Promotion: promotion,
        }
    )
    return roots


@pytest.mark.parametrize(
    "registration", PUBLIC_M3_SCHEMAS, ids=lambda item: item.filename
)
def test_new_public_root_round_trip(registration, m3_values):
    adapter = TypeAdapter(registration.root_type)
    value = m3_values[registration.root_type]
    payload = adapter.dump_json(value)
    restored = adapter.validate_json(payload)
    assert restored == value
    assert adapter.dump_json(restored) == payload


@pytest.mark.parametrize(
    "registration", PUBLIC_M3_SCHEMAS, ids=lambda item: item.filename
)
@pytest.mark.parametrize(
    "change", [{"unexpected": True}, {"schema_version": 99}, {"schema_version": True}]
)
def test_new_public_root_is_closed_and_versioned(registration, m3_values, change):
    value = m3_values[registration.root_type].model_dump(mode="python")
    value.update(change)
    with pytest.raises(ValidationError):
        TypeAdapter(registration.root_type).validate_python(value)


def _intent(**changes):
    return api.RunSubmitIntent.model_validate(
        {
            "schema_version": 1,
            "actor": "researcher:test",
            "idempotency_key": "intent-1",
            "experiment": {
                "kind": "current",
                "study_id": "study-a",
                "experiment_id": "experiment-a",
            },
            **changes,
        }
    )


def test_semantic_intent_preserves_scalar_kinds_presence_and_nested_presence():
    digests = {
        api.semantic_intent_digest(
            _intent(parameters=({"id": "value", "value": value},))
        )
        for value in (True, 1, 1.0, "1")
    }
    assert len(digests) == 4
    assert api.semantic_intent_digest(_intent()) != api.semantic_intent_digest(
        _intent(record_dirty=False)
    )
    assert api.semantic_intent_digest(
        _intent(resources={"cpu_cores": 1})
    ) != api.semantic_intent_digest(
        _intent(resources={"cpu_cores": 1, "gpu_count": None})
    )
    request = _intent(
        parameters=({"id": "value", "value": 1.0},), resources={"cpu_cores": 1}
    )
    restored = api.RunSubmitIntent.model_validate_json(request.model_dump_json())
    assert type(restored.parameters[0].value) is float
    assert api.semantic_intent_digest(restored) == api.semantic_intent_digest(request)


def test_semantic_intent_normalizes_named_order_and_ignores_delivery_display():
    fields = [{"id": "beta", "value": 1}, {"id": "alpha", "value": 2}]
    assert api.semantic_intent_digest(
        _intent(parameters=fields)
    ) == api.semantic_intent_digest(
        _intent(
            parameters=fields[::-1],
            idempotency_key="another",
            preview=True,
            source_traces=True,
        )
    )
    assert api.semantic_intent_digest(
        _intent(actor="other")
    ) != api.semantic_intent_digest(_intent())


@pytest.mark.parametrize(
    "fields",
    [
        {"experiment": {"kind": "current", "experiment_id": "alone"}},
        {"parameters": [{"id": "value", "value": []}]},
        {"parameters": [{"id": "value", "value": float("nan")}]},
        {"parameters": [{"id": "value", "value": 1}, {"id": "value", "value": 2}]},
        {"seeds": [{"id": "rng", "value": True}]},
    ],
)
def test_invalid_scientific_request_rejected_before_services(fields):
    with pytest.raises(ValidationError):
        _intent(**fields)


def test_reproduction_has_no_override_surface_and_promotion_requires_approval(
    m3_values,
):
    data = m3_values[api.RunReproduceRequest].model_dump(mode="python")
    data["parameters"] = []
    with pytest.raises(ValidationError, match="Extra inputs"):
        api.RunReproduceRequest.model_validate(data)
    data = m3_values[api.RunPromoteRequest].model_dump(mode="python")
    data["approve_plan"] = None
    with pytest.raises(ValidationError, match="approve_plan"):
        api.RunPromoteRequest.model_validate(data)
    data["preview"] = True
    api.RunPromoteRequest.model_validate(data)


def test_v1_migration_fixtures_keep_original_canonical_digests():
    expected = json.loads((FIXTURES / "v1-digests.json").read_text())
    for name, model in (
        ("study", StudySpec),
        ("experiment", ExperimentSpec),
        ("run", Run),
    ):
        value = model.model_validate_json((FIXTURES / f"{name}-v1.json").read_text())
        assert canonical_digest(value) == expected[name]
        assert "binding" not in value.model_dump_json()
        assert "reproduction_source" not in value.model_dump_json()


def test_explicit_migration_requires_new_version_and_revision():
    original = ExperimentSpec.model_validate_json(
        (FIXTURES / "experiment-v1.json").read_text()
    )
    migrated = ExperimentSpecV2.model_validate_json(
        (FIXTURES / "experiment-v2.json").read_text()
    )
    assert migrated.revision == original.revision + 1
    assert migrated.schema_version == 2
    assert migrated.inputs[0].binding is not None
    assert canonical_digest(migrated) != canonical_digest(original)
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate_json(migrated.model_dump_json())


def test_version_dispatch_and_linkage_survive_freeze(m3_values):
    _, study, experiment, plan = _versions()
    plan.reproduction_source = m3_values[EvidenceSelection]
    run = _freeze(plan, study, experiment, run_id=RUN_IDS[1])
    assert isinstance(
        TypeAdapter(RunContract).validate_json(run.model_dump_json()), RunV2
    )
    assert TypeAdapter(RunPreparation).validate_json(plan.model_dump_json()) == plan
    assert run.reproduction_source == plan.reproduction_source
    assert run.frozen_at == FROZEN_AT

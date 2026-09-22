"""M3 WP5 acceptance for read-only discovery, planning, and evidence queries."""

from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import (
    FileEvidenceQueryRepository,
    FileLifecycleJournal,
    FileRecordRepository,
    FilesystemConfigurationLoader,
)
from agentic_researcher.application import (
    ConfigurationQueryService,
    EvidenceQueryService,
    ExperimentPlanningService,
    ExperimentPlanRequest,
    ProjectInspectRequest,
    RunConfigurationService,
    RunStatusRequest,
    StudyGetRequest,
    StudyPlanRequest,
    StudyQueryService,
    StudyValidateRequest,
)
from agentic_researcher.domain import (
    ExecutionAttempt,
    ExecutorDescriptor,
    RunLifecycleEvent,
    TerminationReason,
    project_run_state,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_configuration_resolution import (
    MutableIdentityResolver,
    _snapshot,
)
from tests.unit.test_configuration_resolution import (
    _request as _configuration_request,
)
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_evidence_records import _artifact, _run
from tests.unit.test_execution_attempts import _execution_context

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
CORRELATION_ID = "00000000-0000-4000-8000-000000000951"


def _context(operation: str) -> OperationContext:
    return OperationContext(correlation_id=CORRELATION_ID, operation=operation)


def _tree(root: Path) -> tuple[tuple[str, bytes], ...]:
    return tuple(
        (str(path.relative_to(root)), path.read_bytes())
        for path in sorted(root.rglob("*"))
        if path.is_file()
    )


def test_configuration_queries_are_complete_ordered_and_read_only(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    before = _tree(root)
    service = ConfigurationQueryService(
        FilesystemConfigurationLoader(), project_selection=root
    )

    inspection = service.inspect(
        ProjectInspectRequest(schema_version=1), context=_context("project.inspect")
    )
    validation = service.validate_study(
        StudyValidateRequest(
            schema_version=1,
            study={"kind": "current", "study_id": STUDY_ID},
        ),
        context=_context("study.validate"),
    )
    plan = service.plan_study(
        StudyPlanRequest(
            schema_version=1,
            study={"kind": "current", "study_id": STUDY_ID},
            source_traces=True,
        ),
        context=_context("study.plan"),
    )

    assert tuple(item.study_id for item in inspection.studies) == (STUDY_ID,)
    assert validation.valid is True
    assert plan.dependency_order == (
        "local-mesh-convergence",
        "local-process-failure",
        "local-slow-execution",
        "mesh-convergence",
        "failing-validation",
        "local-failing-validation",
    )
    assert all(item.specification is not None for item in plan.experiments)
    assert len(plan.claim_requirements) == 3
    assert _tree(root) == before
    assert not (root / ".research").exists()
    assert not (root / "results").exists()


def test_validation_reports_invalid_selected_toml_without_writing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    study = root / "research" / "studies" / STUDY_ID / "study.toml"
    study.write_text(study.read_text(encoding="utf-8") + "\nunknown = true\n")
    before = _tree(root)

    report = ConfigurationQueryService(
        FilesystemConfigurationLoader(), project_selection=root
    ).validate_study(
        StudyValidateRequest(
            schema_version=1,
            study={"kind": "current", "study_id": STUDY_ID},
        ),
        context=_context("study.validate"),
    )

    assert report.valid is False
    assert report.specification is None
    assert report.findings[0].code == "input.unknown-field"
    assert _tree(root) == before


def test_experiment_plan_reuses_resolution_and_optionally_reports_traces(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    before = _tree(root)
    loader = FilesystemConfigurationLoader()
    planner = ExperimentPlanningService(
        RunConfigurationService(loader, MutableIdentityResolver(_snapshot())),
        loader,
        project_selection=root,
        now=lambda: DOMAIN_TEST_VALUES.utc_timestamp,
    )

    preview = planner.plan(
        ExperimentPlanRequest(
            schema_version=1,
            experiment={
                "kind": "current",
                "study_id": STUDY_ID,
                "experiment_id": "mesh-convergence",
            },
            parameters=({"id": "step-size", "value": 0.05},),
            resources={"wall_time_seconds": 30},
            source_traces=True,
        ),
        context=_context("experiment.plan"),
    )

    assert preview.parameters[0].value == 0.05
    assert preview.resources.wall_time_seconds == 30
    assert preview.source_traces
    assert preview.source_traces[0].layers[0].layer == "run-override"
    assert preview.code_identity == _snapshot().code
    assert tuple(item.kind for item in preview.proposed_effects) == (
        "delivery-create",
        "spec-snapshot",
        "record-create",
        "execute",
    )
    assert preview.readiness[0].code == "policy.execute-allowed"
    assert _tree(root) == before


def test_preview_exposes_approval_without_reserving_or_writing(tmp_path: Path) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    project = root / "project.toml"
    project.write_text(
        project.read_text(encoding="utf-8").replace(
            'action = "execute"\ndecision = "allow"',
            'action = "execute"\ndecision = "require-approval"',
        ),
        encoding="utf-8",
    )
    before = _tree(root)
    loader = FilesystemConfigurationLoader()
    planner = ExperimentPlanningService(
        RunConfigurationService(loader, MutableIdentityResolver(_snapshot())),
        loader,
        project_selection=root,
        now=lambda: DOMAIN_TEST_VALUES.utc_timestamp,
    )

    preview = planner.plan(
        ExperimentPlanRequest(
            schema_version=1,
            experiment={
                "kind": "current",
                "study_id": STUDY_ID,
                "experiment_id": "mesh-convergence",
            },
        ),
        context=_context("experiment.plan"),
    )

    assert preview.readiness[0].code == "policy.approval-required"
    assert preview.readiness[0].status == "blocked"
    assert _tree(root) == before
    assert not (root / ".research").exists()
    assert not (root / "results").exists()


def test_explicit_override_equal_to_toml_preserves_values_and_changes_origins(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    loader = FilesystemConfigurationLoader()
    planner = ExperimentPlanningService(
        RunConfigurationService(loader, MutableIdentityResolver(_snapshot())),
        loader,
        project_selection=root,
        now=lambda: DOMAIN_TEST_VALUES.utc_timestamp,
    )
    selector = {
        "kind": "current",
        "study_id": STUDY_ID,
        "experiment_id": "mesh-convergence",
    }
    configured = planner.plan(
        ExperimentPlanRequest(schema_version=1, experiment=selector),
        context=_context("experiment.plan"),
    )
    explicit = planner.plan(
        ExperimentPlanRequest(
            schema_version=1,
            experiment=selector,
            parameters=(
                {
                    "id": configured.parameters[0].id,
                    "value": configured.parameters[0].value,
                },
            ),
        ),
        context=_context("experiment.plan"),
    )

    assert explicit.parameters == configured.parameters
    assert explicit.seeds == configured.seeds
    assert explicit.execution == configured.execution
    assert explicit.resources == configured.resources
    configured_origin = next(
        item
        for item in configured.value_origins
        if item.category == "parameter" and item.name == configured.parameters[0].id
    )
    explicit_origin = next(
        item
        for item in explicit.value_origins
        if item.category == "parameter" and item.name == configured.parameters[0].id
    )
    assert configured_origin.source == "experiment"
    assert explicit_origin.source == "run-override"


def _failed_attempt(run):
    attempt = ExecutionAttempt.stage(
        attempt_id=DOMAIN_TEST_VALUES.attempt_ids[0],
        run=run,
        ordinal=1,
        purpose="initial",
        executor=ExecutorDescriptor(kind="local", name="subprocess", version="3.11"),
        assigned_resources=run.resources,
        occurred_at=DOMAIN_TEST_VALUES.utc_timestamp,
        idempotency_key="wp5:staged",
    )
    attempt = attempt.transition(
        "submitted",
        occurred_at=DOMAIN_TEST_VALUES.utc_timestamp + timedelta(seconds=1),
        idempotency_key="wp5:submitted",
    )
    attempt = attempt.transition(
        "running",
        occurred_at=DOMAIN_TEST_VALUES.utc_timestamp + timedelta(seconds=2),
        idempotency_key="wp5:running",
    )
    return attempt.transition(
        "failed",
        occurred_at=DOMAIN_TEST_VALUES.utc_timestamp + timedelta(seconds=3),
        idempotency_key="wp5:failed",
        exit_status=2,
        termination=TerminationReason(
            kind="exit-status", message="fixture process returned status 2"
        ),
        execution_context=_execution_context(
            captured_at=DOMAIN_TEST_VALUES.utc_timestamp + timedelta(seconds=3)
        ),
    )


def _failed_evidence(tmp_path: Path):
    records_root = tmp_path / "records"
    operations_root = tmp_path / "operations"
    records = FileRecordRepository(records_root, operations_root)
    run = _run(ordinal=1, parameter=0.1)
    attempt = _failed_attempt(run)
    manifest = _manifest(run, attempts=(attempt,))
    context = _context("run.submit")
    for record in (run, attempt, manifest):
        records.create(record, context=context)
    journal = FileLifecycleJournal(
        operations_root, "runs", RunLifecycleEvent, project_run_state
    )
    states = ("frozen", "staged", "executing", "failed")
    for sequence, state in enumerate(states, 1):
        journal.append(
            run.id,
            RunLifecycleEvent(
                schema_version=1,
                sequence=sequence,
                occurred_at=DOMAIN_TEST_VALUES.utc_timestamp
                + timedelta(seconds=sequence),
                idempotency_key=f"wp5:run:{state}",
                run=run.exact_ref(),
                state=state,
                failed_attempts=(attempt.exact_ref(),) if state == "failed" else (),
            ),
            context=context,
        )
    return records_root, operations_root, run, attempt, manifest


def test_failed_run_status_returns_exact_inventory_without_execution_assertion(
    tmp_path: Path,
) -> None:
    records_root, operations_root, run, attempt, manifest = _failed_evidence(tmp_path)
    before = _tree(tmp_path)
    repository = FileEvidenceQueryRepository(records_root, operations_root)
    service = EvidenceQueryService(
        repository, repository, project_uid=run.project_spec.project_uid
    )

    status = service.run_status(
        RunStatusRequest(
            schema_version=1,
            run={"kind": "current", "run_id": run.id},
            attempt=attempt.exact_ref(),
            manifest=manifest.exact_ref(),
        ),
        context=_context("run.status"),
    )

    assert status.projected_state.state == "failed"
    assert status.selected_snapshot is not None
    assert status.selected_snapshot.attempt == attempt.exact_ref()
    assert status.finalized_attempts == (attempt.exact_ref(),)
    assert status.active_attempt is None
    assert _tree(tmp_path) == before


def test_study_get_separates_declarations_evidence_and_missing_work(
    tmp_path: Path,
) -> None:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY, root)
    loader = FilesystemConfigurationLoader()
    prepared = RunConfigurationService(
        loader, MutableIdentityResolver(_snapshot())
    ).prepare(
        _configuration_request(root),
        project_selection=root,
        plan_id=DOMAIN_TEST_VALUES.run_plan_ids[0],
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0],
        frozen_at=DOMAIN_TEST_VALUES.utc_timestamp + timedelta(minutes=1),
    )
    records_root = tmp_path / "records"
    operations_root = tmp_path / "operations"
    FileRecordRepository(records_root, operations_root).create(
        run, context=_context("run.submit")
    )
    repository = FileEvidenceQueryRepository(records_root, operations_root)
    evidence = EvidenceQueryService(
        repository, repository, project_uid=run.project_spec.project_uid
    )
    query = StudyQueryService(
        ConfigurationQueryService(loader, project_selection=root), evidence
    )
    before = _tree(tmp_path)

    view = query.get(
        StudyGetRequest(
            schema_version=1,
            study={"kind": "current", "study_id": STUDY_ID},
        ),
        context=_context("study.get"),
    )

    assert view.declarations
    assert view.projected_runs[0].run == run.exact_ref()
    assert view.projected_runs[0].state == "frozen"
    assert view.evidence == ()
    assert {item.reference.member_id for item in view.missing} == {
        "failing-validation",
        "local-failing-validation",
        "local-mesh-convergence",
        "local-process-failure",
        "local-slow-execution",
    }
    assert _tree(tmp_path) == before


def test_status_distinguishes_stale_corrupt_and_incompatible_evidence(
    tmp_path: Path,
) -> None:
    records_root, operations_root, run, attempt, manifest = _failed_evidence(tmp_path)
    repository = FileEvidenceQueryRepository(records_root, operations_root)
    service = EvidenceQueryService(
        repository, repository, project_uid=run.project_spec.project_uid
    )
    stale = run.exact_ref().model_copy(update={"digest": "sha256:" + "f" * 64})
    with pytest.raises(FrameworkFailure) as stale_failure:
        service.run_status(
            RunStatusRequest(
                schema_version=1,
                run={"kind": "exact", "reference": stale},
            ),
            context=_context("run.status"),
        )
    assert stale_failure.value.code == "reference.stale"

    incompatible = _manifest(run, suffix=91)
    FileRecordRepository(records_root, operations_root).create(
        incompatible, context=_context("run.submit")
    )
    with pytest.raises(FrameworkFailure) as incompatible_failure:
        service.run_status(
            RunStatusRequest(
                schema_version=1,
                run={"kind": "exact", "reference": run.exact_ref()},
                attempt=attempt.exact_ref(),
                manifest=incompatible.exact_ref(),
            ),
            context=_context("run.status"),
        )
    assert incompatible_failure.value.code == "integrity.incomplete-inventory"

    artifact = _artifact(ordinal=1)
    unavailable = _manifest(run, suffix=92, artifacts=(artifact,))
    writer = FileRecordRepository(records_root, operations_root)
    writer.create(artifact, context=_context("run.submit"))
    writer.create(unavailable, context=_context("run.submit"))
    payload_status = service.run_status(
        RunStatusRequest(
            schema_version=1,
            run={"kind": "exact", "reference": run.exact_ref()},
        ),
        context=_context("run.status"),
    )
    assert any(
        item.code == "payload.owner-unavailable" and item.status == "unavailable"
        for item in payload_status.findings
    )

    manifest_path = records_root / "run-evidence-manifest" / f"{manifest.id}.json"
    manifest_path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(FrameworkFailure) as corrupt_failure:
        service.run_status(
            RunStatusRequest(
                schema_version=1,
                run={"kind": "exact", "reference": run.exact_ref()},
            ),
            context=_context("run.status"),
        )
    assert corrupt_failure.value.code == "integrity.corrupt-record"

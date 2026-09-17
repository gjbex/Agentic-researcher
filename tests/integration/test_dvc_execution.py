"""Offline acceptance for synchronous DVC execution and recovery."""

import json

import pytest

from agentic_researcher.adapters.dvc import (
    DvcAttemptArtifactStore,
    DvcCommandRunner,
    DvcProcessExecutor,
    SubprocessDvcLauncher,
)
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileAttemptOrdinalRepository,
    FileFinalizationJournal,
    FileIdempotencyRepository,
    FileLifecycleJournal,
    FileRecordRepository,
    FilesystemConfigurationLoader,
    LocalArtifactStore,
)
from agentic_researcher.adapters.local import NeverCancelled
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
    RunApplication,
    RunConfigurationService,
    RunRuntime,
)
from agentic_researcher.domain import (
    ExecutableBinding,
    ExecutionAttempt,
    IdentityValue,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunRequest,
    project_run_state,
    specification_ref,
)
from agentic_researcher.policy import ProjectPolicyAdmission
from agentic_researcher.ports import FrameworkFailure
from agentic_researcher.validation import ValidationEngine
from tests.contract.test_dvc_commands import _context, _Logs
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.integration.test_dvc_repository import prepare_repository
from tests.unit.test_dvc_executor import _FaultJournal


def test_reference_inventory_shape(dvc_repository):
    fixture = dvc_repository
    fixture.dvc(
        "exp",
        "run",
        "--name",
        "inventory-fixture",
        "--no-hydra",
        "--set-param",
        "params.toml:simulation.step_size=0.05",
        "simulate",
    )
    inventory = json.loads(
        fixture.dvc(
            "exp", "show", "--json", "--sha", "--rev", fixture.baseline_revision
        ).stdout
    )
    assert isinstance(inventory, list)
    assert inventory[1]["rev"] == fixture.baseline_revision
    assert inventory[1]["experiments"][0]["revs"][0]["name"] == "inventory-fixture"


def _application(
    fixture,
    resolver,
    prepared,
    planning,
    *,
    operations=None,
    execution_journal=None,
    records=None,
    runner=None,
):
    project = prepared.context.project
    active = fixture.root / ".research"
    records = records or FileRecordRepository(fixture.root / "results/records", active)
    dvc_store = DvcAttemptArtifactStore(
        next(item for item in project.storage.backends if item.id == "dvc"),
        resolver,
        bindings={
            output.path: ("dvc.lock", prepared.context.experiment.execution.target)
            for output in prepared.context.experiment.expected_outputs
        },
    )
    stores = {
        item.id: LocalArtifactStore(item, resolver)
        for item in project.storage.backends
        if item.uri.startswith("file:")
    }
    stores["dvc"] = dvc_store
    executor = DvcProcessExecutor(
        planning=planning,
        planning_context=prepared.context,
        journal=execution_journal
        or FileIdempotencyRepository(active, state_directory="dvc-execution"),
        resolver=resolver,
        admission=planning._admission,
        logs=lambda _command: _Logs(),
        runner=runner or planning._runner,
    )
    runtime = RunRuntime(
        project=project,
        resolver=resolver,
        records=records,
        operations=operations or FileIdempotencyRepository(active),
        attempt_ordinals=FileAttemptOrdinalRepository(active),
        run_lifecycle=FileLifecycleJournal(
            active, "runs", RunLifecycleEvent, project_run_state
        ),
        workspaces=AttemptWorkspaceManager(project, resolver),
        finalizer=ArtifactFinalizationService(
            project, resolver, stores, records, FileFinalizationJournal(active)
        ),
        executor=executor,
        validator=ValidationEngine(stores),
        policy=ProjectPolicyAdmission(),
        executable=ExecutableBinding(
            id="dvc",
            path=str(planning._admission.executable.physical_path),
            identity=IdentityValue(
                kind="raw-file-sha256",
                value=planning._admission.executable.content_digest,
            ),
        ),
        generated_records_owner="local-results",
        available_storage_owners=tuple(stores),
        cancellation=NeverCancelled(),
        prepare_artifacts=dvc_store.bind_attempt,
    )
    request = RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000791",
        experiment_spec=specification_ref(
            prepared.context.experiment, project_uid=project.project_uid
        ),
        idempotency_key="dvc-execution-1",
        actor="researcher:test",
        parameters=(),
        seeds=(),
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    return (
        RunApplication(
            RunConfigurationService(FilesystemConfigurationLoader(), planning), runtime
        ),
        runtime,
        request,
    )


def test_frozen_run_executes_to_exact_revision_and_manifest(dvc_repository):
    prepared, planning = prepare_repository(dvc_repository)
    with AnchoredPathResolver(
        dvc_repository.root, prepared.context.project, context=_context()
    ) as resolver:
        app, runtime, request = _application(
            dvc_repository, resolver, prepared, planning
        )
        result = app.execute_run(request, project_selection=dvc_repository.root)
        assert result.attempt_state == "succeeded"
        assert result.run_state == "verified"
        assert result.validation.all_required_passed
        attempt = runtime.records.read(
            result.attempts[0], ExecutionAttempt, context=_context()
        )
        identities = {item.id: item.identity for item in attempt.identities}
        revision = identities["dvc-experiment-revision"].value.rsplit(":", 1)[1]
        assert (
            identities["dvc-experiment-revision"].kind == "dvc-experiment-revision-v1"
        )
        assert identities["dvc-repository-baseline"].value.endswith(
            f":{dvc_repository.baseline_revision}/clean"
        )
        assert [event.state for event in attempt.events] == [
            "staged",
            "submitted",
            "running",
            "succeeded",
        ]
        assert attempt.execution_context.process is not None
        assert attempt.execution_context.child_filesystem_sandbox == "not-sandboxed"
        outputs = [
            artifact for artifact in attempt.artifacts if artifact.role == "output"
        ]
        assert len(outputs) == 2
        assert all(f"/{revision}?" in artifact.uri for artifact in outputs)
        manifest = runtime.records.read(
            result.evidence_manifest, RunEvidenceManifest, context=_context()
        )
        run = runtime.records.read(result.run, Run, context=_context())
        assert manifest.run == run.exact_ref()
        assert app.execute_run(request, project_selection=dvc_repository.root) == result
        assert (
            dvc_repository.git("rev-parse", "HEAD").stdout.decode().strip()
            == dvc_repository.baseline_revision
        )


def test_scientific_failure_remains_distinct_from_dvc_command_failure(dvc_repository):
    prepared, planning = prepare_repository(
        dvc_repository, experiment_id="failing-validation"
    )
    with AnchoredPathResolver(
        dvc_repository.root, prepared.context.project, context=_context()
    ) as resolver:
        app, runtime, request = _application(
            dvc_repository, resolver, prepared, planning
        )
        result = app.execute_run(request, project_selection=dvc_repository.root)
        assert result.attempt_state == "succeeded"
        assert result.run_state == "verified"  # Checks ran, not acceptance.
        assert not result.validation.all_required_passed
        assert result.validation.failed == 1
        attempt = runtime.records.read(
            result.attempts[0], ExecutionAttempt, context=_context()
        )
        assert any(item.id == "dvc-experiment-revision" for item in attempt.identities)
        assert any(item.role == "output" for item in attempt.artifacts)
        assert app.execute_run(request, project_selection=dvc_repository.root) == result


class _CountingLauncher:
    def __init__(self):
        self.count = 0
        self.delegate = SubprocessDvcLauncher()

    def launch(self, argv, **kwargs):
        if argv[1:3] == ("exp", "run"):
            self.count += 1
        return self.delegate.launch(argv, **kwargs)


@pytest.mark.parametrize(
    "boundary",
    [
        "attempt.1.staged",
        "dvc.submitted",
        "execution.1.running",
        "dvc.command",
        "dvc.revision",
        "execution.1.completed",
        "artifact-ref",
        "execution-attempt",
        "validation-result",
        "run-evidence-manifest",
    ],
)
def test_real_submission_and_publication_boundaries_are_restart_safe(
    dvc_repository, boundary
):
    prepared, planning = prepare_repository(dvc_repository)
    root = dvc_repository.root
    active = root / ".research"
    operations = FileIdempotencyRepository(active)
    execution_journal = FileIdempotencyRepository(
        active, state_directory="dvc-execution"
    )
    if boundary.startswith("dvc."):
        execution_journal = _FaultJournal(execution_journal, boundary)
    else:
        operations = _FaultJournal(operations, boundary)
    injected = False

    def fault(stage, path):
        nonlocal injected
        if not injected and stage == "after-publish" and path.parent.name == boundary:
            injected = True
            raise OSError(5, "Injected publication interruption.")

    records = FileRecordRepository(
        root / "results/records", active, fault_injector=fault
    )
    launcher = _CountingLauncher()
    runner = DvcCommandRunner(
        launcher=launcher, operational_environment=dvc_repository.environment
    )
    with AnchoredPathResolver(
        root, prepared.context.project, context=_context()
    ) as resolver:
        app, runtime, request = _application(
            dvc_repository,
            resolver,
            prepared,
            planning,
            operations=operations,
            execution_journal=execution_journal,
            records=records,
            runner=runner,
        )
        with pytest.raises(FrameworkFailure):
            app.execute_run(request, project_selection=root)
        submitted = launcher.count
        # Reconstruct the full service/runtime, including stores and filesystem
        # repositories. Only persisted checkpoint facts may drive recovery.
        fresh, runtime, request = _application(
            dvc_repository,
            resolver,
            prepared,
            planning,
            execution_journal=FileIdempotencyRepository(
                active, state_directory="dvc-execution"
            ),
            runner=runner,
        )
        recovered = fresh.execute_run(request, project_selection=root)
        assert launcher.count <= 1
        assert launcher.count == submitted or boundary == "attempt.1.staged"
        assert len(recovered.attempts) == 1
        if boundary in {"dvc.submitted", "execution.1.running"}:
            assert recovered.attempt_state == "lost"
        else:
            assert recovered.attempt_state == "succeeded"
            assert recovered.validation.all_required_passed
        assert fresh.execute_run(request, project_selection=root) == recovered
        inventory = json.loads(
            dvc_repository.dvc(
                "exp",
                "show",
                "--json",
                "--sha",
                "--rev",
                dvc_repository.baseline_revision,
            ).stdout
        )
        experiments = inventory[1]["experiments"] or []
        assert len(experiments) <= 1
        assert (
            len(list((root / "results/records/execution-attempt").glob("*.json"))) == 1
        )
        assert (
            len(list((root / "results/records/run-evidence-manifest").glob("*.json")))
            == 1
        )

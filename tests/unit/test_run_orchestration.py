"""Acceptance tests for recoverable local Run application orchestration."""

from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileAttemptOrdinalRepository,
    FileFinalizationJournal,
    FileIdempotencyRepository,
    FileLifecycleJournal,
    FileRecordRepository,
    LocalArtifactStore,
)
from agentic_researcher.adapters.local import (
    LocalProcessExecutor,
    NeverCancelled,
    SubprocessLauncher,
)
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
    LocalRunApplication,
    LocalRunRuntime,
)
from agentic_researcher.domain import (
    ExecutableBinding,
    ExecutionAttempt,
    IdentityValue,
    PolicyDecision,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunRequest,
    project_run_state,
)
from agentic_researcher.policy import ProjectPolicyAdmission
from agentic_researcher.ports import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.validation import ValidationEngine
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import _local_project, _local_run


class _Clock:
    def __init__(self) -> None:
        self._ticks = 0

    def __call__(self):
        self._ticks += 1
        return DOMAIN_TEST_VALUES.utc_timestamp + timedelta(microseconds=self._ticks)


class _Prepared:
    def __init__(self, project, run: Run) -> None:
        self.context = SimpleNamespace(project=project, site_profile=None)
        self._run = run

    def freeze(self, *, run_id: str, frozen_at) -> Run:
        data = self._run.model_dump(mode="python")
        data.update(id=run_id, plan_id=self._plan_id, frozen_at=frozen_at)
        return Run.model_validate(data)

    @property
    def _plan_id(self) -> str:
        return self.__dict__["plan_id"]

    @_plan_id.setter
    def _plan_id(self, value: str) -> None:
        self.__dict__["plan_id"] = value


class _Configuration:
    def __init__(self, project, run: Run) -> None:
        self._project = project
        self._run = run

    def prepare(self, request, **kwargs):
        del request
        prepared = _Prepared(self._project, self._run)
        prepared._plan_id = kwargs["plan_id"]
        return prepared


class _CountingLauncher:
    def __init__(self) -> None:
        self.count = 0
        self._delegate = SubprocessLauncher()

    def launch(self, argv, **kwargs):
        self.count += 1
        return self._delegate.launch(argv, **kwargs)


@dataclass
class _FailingFinalizer:
    delegate: ArtifactFinalizationService
    failed: bool = False

    def recover_sealed_attempt(self, *args, **kwargs):
        return self.delegate.recover_sealed_attempt(*args, **kwargs)

    def finalize_artifacts(self, *args, **kwargs):
        if not self.failed:
            self.failed = True
            context = kwargs["context"]
            raise framework_failure(
                "storage.finalization-failed",
                "Injected interruption after process completion.",
                context=context,
                retry="unknown",
                effect="partial",
            )
        return self.delegate.finalize_artifacts(*args, **kwargs)

    def seal_attempt(self, *args, **kwargs):
        return self.delegate.seal_attempt(*args, **kwargs)


@dataclass
class _FailingOperations:
    delegate: FileIdempotencyRepository
    failed: bool = False

    def hold(self, **kwargs):
        return self.delegate.hold(**kwargs)

    def reserve(self, *args, **kwargs):
        return self.delegate.reserve(*args, **kwargs)

    def record_step(self, reservation, step, **kwargs):
        updated = self.delegate.record_step(reservation, step, **kwargs)
        if not self.failed and step == "execution.1.running":
            self.failed = True
            raise framework_failure(
                "storage.write-failed",
                "Injected interruption after the running checkpoint.",
                context=kwargs["context"],
                retry="unknown",
                effect="partial",
            )
        return updated

    def complete(self, *args, **kwargs):
        return self.delegate.complete(*args, **kwargs)

    def read(self, *args, **kwargs):
        return self.delegate.read(*args, **kwargs)


def _identity(path: Path) -> IdentityValue:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return IdentityValue(kind="raw-file-sha256", value=f"sha256:{digest}")


def _request(run: Run, *, key: str = "orchestration-request-1") -> RunRequest:
    return RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000401",
        experiment_spec=run.experiment_spec,
        idempotency_key=key,
        actor="researcher:test",
        parameters=(),
        seeds=(),
        resources=None,
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )


def _run_for(project, script: str) -> Run:
    run = _local_run(project)
    data = run.model_dump(mode="python")
    data["execution"] = {
        "kind": "argv",
        "argv": ("python", script),
        "working_directory": ".",
        "environment": (),
    }
    data["dependency_identities"] = (
        *run.dependency_identities,
        {"id": "bound-program", "identity": _identity(Path(sys.executable))},
    )
    return Run.model_validate(data)


def _runtime(
    root: Path,
    project,
    run: Run,
    resolver: AnchoredPathResolver,
    launcher: _CountingLauncher,
    *,
    records=None,
    finalizer_wrapper: bool = False,
    operations_wrapper: bool = False,
):
    active = root / ".research"
    stores = {
        backend.id: LocalArtifactStore(backend, resolver)
        for backend in project.storage.backends
    }
    record_repository = records or FileRecordRepository(
        root / "results" / "records", active
    )
    finalizer = ArtifactFinalizationService(
        project,
        resolver,
        stores,
        record_repository,
        FileFinalizationJournal(active),
    )
    if finalizer_wrapper:
        finalizer = _FailingFinalizer(finalizer)
    operations = FileIdempotencyRepository(active)
    if operations_wrapper:
        operations = _FailingOperations(operations)
    runtime = LocalRunRuntime(
        project=project,
        resolver=resolver,
        records=record_repository,
        operations=operations,
        attempt_ordinals=FileAttemptOrdinalRepository(active),
        run_lifecycle=FileLifecycleJournal(
            active, "runs", RunLifecycleEvent, project_run_state
        ),
        workspaces=AttemptWorkspaceManager(project, resolver),
        finalizer=finalizer,
        executor=LocalProcessExecutor(launcher=launcher),
        validator=ValidationEngine(stores),
        policy=ProjectPolicyAdmission(),
        executable=ExecutableBinding(
            id="python", path=sys.executable, identity=_identity(Path(sys.executable))
        ),
        generated_records_owner=project.storage.generated_records_backend,
        available_storage_owners=tuple(stores),
        cancellation=NeverCancelled(),
    )
    return runtime, record_repository


def _application(root: Path, project, run: Run, resolver, launcher, **kwargs):
    runtime, records = _runtime(root, project, run, resolver, launcher, **kwargs)
    return (
        LocalRunApplication(_Configuration(project, run), runtime, clock=_Clock()),
        runtime,
        records,
    )


def test_success_persists_verified_graph_and_redelivery_does_not_rerun(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = tmp_path / "solve.py"
    script.write_text(
        "import pathlib\n"
        "pathlib.Path('results').mkdir(exist_ok=True)\n"
        "pathlib.Path('results/result.json').write_text('{\\\"value\\\":1.25}\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, runtime, records = _application(tmp_path, project, run, resolver, launcher)
        first = app.execute_local_run(request, project_selection=tmp_path)
        replayed = app.execute_local_run(request, project_selection=tmp_path)

        assert replayed == first
        assert launcher.count == 1
        assert first.run_state == "verified"
        assert first.attempt_state == "succeeded"
        assert first.validation.passed == 1
        manifest = records.read(
            first.evidence_manifest,
            RunEvidenceManifest,
            context=_resolver_context(request),
        )
        assert manifest.run == first.run
        assert manifest.attempts == first.attempts
        history = runtime.run_lifecycle.read(
            first.run.id, context=_resolver_context(request)
        )
        assert tuple(event.state for event in history) == (
            "frozen",
            "staged",
            "executing",
            "executed",
            "verified",
        )


def test_process_failure_retries_then_returns_failed_evidence(tmp_path: Path) -> None:
    project = _local_project()
    script = tmp_path / "fail.py"
    script.write_text("raise SystemExit(2)\n", encoding="utf-8")
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, records = _application(
            tmp_path, project, run, resolver, launcher
        )
        result = app.execute_local_run(request, project_selection=tmp_path)
        manifest = records.read(
            result.evidence_manifest,
            RunEvidenceManifest,
            context=_resolver_context(request),
        )
        predecessor = records.read(
            manifest.predecessor,
            RunEvidenceManifest,
            context=_resolver_context(request),
        )

    assert launcher.count == 2
    assert result.run_state == "failed"
    assert result.attempt_state == "failed"
    assert result.validation.unavailable == 1
    assert len(result.attempts) == 2
    assert predecessor.attempts[0] in manifest.attempts


def test_retry_replaces_only_sealed_partial_output_and_preserves_evidence(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = tmp_path / "retry.py"
    script.write_text(
        "from pathlib import Path\n"
        "counter = Path('.research/retry-count')\n"
        "n = int(counter.read_text()) + 1 if counter.exists() else 1\n"
        "counter.write_text(str(n))\n"
        "Path('results/result.json').write_text('partial' if n == 1 else '{\"value\":1.25}')\n"
        "raise SystemExit(2 if n == 1 else 0)\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()
    context = _resolver_context(request)
    with AnchoredPathResolver(tmp_path, project, context=context) as resolver:
        app, runtime, records = _application(tmp_path, project, run, resolver, launcher)
        result = app.execute_local_run(request, project_selection=tmp_path)
        assert result.run_state == "verified"
        assert launcher.count == 2
        attempts = [
            records.read(ref, ExecutionAttempt, context=context)
            for ref in result.attempts
        ]
        first = next(attempt for attempt in attempts if attempt.ordinal == 1)
        assert first.state == "failed"
        partial = next(
            artifact for artifact in first.artifacts if artifact.role == "output"
        )
        assert (
            runtime.validator._stores[partial.owning_backend].read_bytes(
                partial, context=context
            )
            == b"partial"
        )
        assert app.execute_local_run(request, project_selection=tmp_path) == result
        assert launcher.count == 2


def test_changed_partial_output_is_not_overwritten_by_retry(tmp_path: Path) -> None:
    project = _local_project()
    script = tmp_path / "partial.py"
    script.write_text(
        "from pathlib import Path\nPath('results/result.json').write_text('partial')\nraise SystemExit(2)\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()
    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, runtime, _ = _application(tmp_path, project, run, resolver, launcher)

        class EditAfterSeal:
            def __getattr__(self, name):
                return getattr(runtime.finalizer, name)

            def seal_attempt(self, *args, **kwargs):
                sealed = runtime.finalizer.seal_attempt(*args, **kwargs)
                (tmp_path / "results/result.json").write_text(
                    "user edit", encoding="utf-8"
                )
                return sealed

        app._runtime = replace(runtime, finalizer=EditAfterSeal())
        with pytest.raises(FrameworkFailure) as failure:
            app.execute_local_run(request, project_selection=tmp_path)
        assert failure.value.code == "state.path-changed"
        assert launcher.count == 1
        assert (tmp_path / "results/result.json").read_text() == "user edit"


def test_live_redelivery_cannot_reconcile_or_seal_the_active_attempt(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = tmp_path / "solve.py"
    script.write_text(
        "from pathlib import Path\nimport time\n"
        "while not Path('delivery-release').exists(): time.sleep(0.01)\n"
        "Path('results/result.json').write_text('{\"value\":1.25}')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()
    started, release = Event(), Event()
    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, runtime, _ = _application(tmp_path, project, run, resolver, launcher)

        class PausedExecutor:
            def __getattr__(self, name):
                return getattr(runtime.executor, name)

            def execute(self, **kwargs):
                original = kwargs["on_started"]

                def pause(process):
                    original(process)
                    started.set()
                    assert release.wait(10), "Timed out releasing the live delivery"

                return runtime.executor.execute(**{**kwargs, "on_started": pause})

        app._runtime = replace(runtime, executor=PausedExecutor())
        duplicate = LocalRunApplication(
            _Configuration(project, run),
            replace(
                runtime, operations=FileIdempotencyRepository(tmp_path / ".research")
            ),
            clock=app._clock,
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            live = pool.submit(
                app.execute_local_run, request, project_selection=tmp_path
            )
            try:
                assert started.wait(10)
                with pytest.raises(FrameworkFailure) as failure:
                    duplicate.execute_local_run(request, project_selection=tmp_path)
                assert failure.value.code == "state.not-ready"
                assert failure.value.error.error.retry == "safe"
                assert failure.value.error.error.effect == "none"
                assert not list(
                    (tmp_path / "results/records").glob("execution-attempt/*.json")
                )
            finally:
                (tmp_path / "delivery-release").touch()
                release.set()
            result = live.result(timeout=10)
        assert result.run_state == "verified"
        assert (
            duplicate.execute_local_run(request, project_selection=tmp_path) == result
        )
        assert launcher.count == 1


def test_scientific_failure_is_typed_data_on_a_verified_run(tmp_path: Path) -> None:
    project = _local_project()
    script = tmp_path / "scientific_failure.py"
    script.write_text(
        "import pathlib\n"
        "pathlib.Path('results').mkdir(exist_ok=True)\n"
        "pathlib.Path('results/result.json').write_text('{\\\"value\\\":3.0}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, _records = _application(
            tmp_path, project, run, resolver, launcher
        )
        result = app.execute_local_run(request, project_selection=tmp_path)

    assert result.run_state == "verified"
    assert result.attempt_state == "succeeded"
    assert result.validation.failed == 1
    assert result.validation.all_required_passed is False
    assert launcher.count == 1


def test_interrupted_finalization_recovers_without_second_child(tmp_path: Path) -> None:
    project = _local_project()
    script = tmp_path / "solve.py"
    script.write_text(
        "import pathlib\n"
        "pathlib.Path('results').mkdir(exist_ok=True)\n"
        "pathlib.Path('results/result.json').write_text('{\\\"value\\\":1.0}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, _records = _application(
            tmp_path,
            project,
            run,
            resolver,
            launcher,
            finalizer_wrapper=True,
        )
        with pytest.raises(FrameworkFailure) as interrupted:
            app.execute_local_run(request, project_selection=tmp_path)
        recovered = app.execute_local_run(request, project_selection=tmp_path)

    assert interrupted.value.error.error.effect == "partial"
    assert recovered.run_state == "verified"
    assert launcher.count == 1


def test_interrupted_running_attempt_is_finalized_lost_and_never_rerun(
    tmp_path: Path,
) -> None:
    project_data = _local_project().model_dump(mode="python")
    project_data["resources"]["limits"]["automatic_retries"] = 0
    project = type(_local_project()).model_validate(project_data)
    script = tmp_path / "slow.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, _records = _application(
            tmp_path,
            project,
            run,
            resolver,
            launcher,
            operations_wrapper=True,
        )
        with pytest.raises(FrameworkFailure):
            app.execute_local_run(request, project_selection=tmp_path)
        recovered = app.execute_local_run(request, project_selection=tmp_path)

    assert recovered.run_state == "failed"
    assert recovered.attempt_state == "lost"
    assert launcher.count == 1


@pytest.mark.parametrize(
    "record_kind",
    [
        "policy-decision",
        "run",
        "artifact-ref",
        "execution-attempt",
        "observation",
        "validation-result",
        "run-evidence-manifest",
    ],
)
def test_every_immutable_record_boundary_recovers_without_duplicate_execution(
    tmp_path: Path, record_kind: str
) -> None:
    project = _local_project()
    script = tmp_path / "solve.py"
    script.write_text(
        "import pathlib\n"
        "pathlib.Path('results').mkdir(exist_ok=True)\n"
        "pathlib.Path('results/result.json').write_text('{\\\"value\\\":1.0}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()
    injected = False

    def fail_after_publication(stage: str, path: Path) -> None:
        nonlocal injected
        if (
            not injected
            and stage == "after-publish"
            and path.parent.name == record_kind
        ):
            injected = True
            raise OSError(5, "injected post-publication interruption")

    records = FileRecordRepository(
        tmp_path / "results" / "records",
        tmp_path / ".research",
        fault_injector=fail_after_publication,
    )
    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, _records = _application(
            tmp_path,
            project,
            run,
            resolver,
            launcher,
            records=records,
        )
        with pytest.raises(FrameworkFailure):
            app.execute_local_run(request, project_selection=tmp_path)
        recovered = app.execute_local_run(request, project_selection=tmp_path)

    assert injected is True
    assert recovered.run_state == "verified"
    assert launcher.count == 1


def test_same_key_with_changed_payload_conflicts_before_second_effect(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = tmp_path / "solve.py"
    script.write_text(
        "import pathlib\n"
        "pathlib.Path('results').mkdir(exist_ok=True)\n"
        "pathlib.Path('results/result.json').write_text('{\\\"value\\\":1.0}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    run = _run_for(project, script.name)
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, _runtime_value, _records = _application(
            tmp_path, project, run, resolver, launcher
        )
        app.execute_local_run(request, project_selection=tmp_path)
        changed = request.model_copy(update={"actor": "researcher:changed"})
        with pytest.raises(FrameworkFailure) as conflict:
            app.execute_local_run(changed, project_selection=tmp_path)

    assert conflict.value.code == "conflict.idempotency"
    assert launcher.count == 1


def test_policy_decision_is_persisted_before_denied_execution(tmp_path: Path) -> None:
    project_data = _local_project().model_dump(mode="python")
    rules = list(project_data["approvals"]["rules"])
    for rule in rules:
        if rule["action"] == "execute":
            rule["decision"] = "require-approval"
    project_data["approvals"]["rules"] = rules
    project = type(_local_project()).model_validate(project_data)
    run = _run_for(project, "never.py")
    request = _request(run)
    launcher = _CountingLauncher()

    with AnchoredPathResolver(
        tmp_path, project, context=_resolver_context(request)
    ) as resolver:
        app, runtime, records = _application(tmp_path, project, run, resolver, launcher)
        with pytest.raises(FrameworkFailure) as denied:
            app.execute_local_run(request, project_selection=tmp_path)
        with pytest.raises(FrameworkFailure) as replayed:
            app.execute_local_run(request, project_selection=tmp_path)
        reservation = runtime.operations.read(context=_operation_context(request))
        decision = records.read(
            reservation.result, PolicyDecision, context=_resolver_context(request)
        )

    assert denied.value.code == replayed.value.code == "policy.approval-required"
    assert decision.outcome == "require-approval"
    assert launcher.count == 0


def _operation_context(request: RunRequest) -> OperationContext:
    return OperationContext(
        correlation_id=request.id,
        operation="run.execute-local",
        idempotency_key=request.idempotency_key,
        reconciliation_operation="run.reconcile-local",
    )


def _resolver_context(request: RunRequest) -> OperationContext:
    return OperationContext(
        correlation_id=request.id,
        operation="path.resolve",
        idempotency_key=request.idempotency_key,
        reconciliation_operation="run.reconcile-local",
    )

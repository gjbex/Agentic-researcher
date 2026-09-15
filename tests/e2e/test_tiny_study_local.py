"""End-to-end acceptance for the persisted local tiny-study workflow."""

from __future__ import annotations

import hashlib
import shutil
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import pytest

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
from agentic_researcher.adapters.local import LocalProcessExecutor, SubprocessLauncher
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
    LocalRunApplication,
    LocalRunRuntime,
    PlanningContext,
    PlanningIdentitySnapshot,
    ResolvedInputIdentity,
    RunConfigurationService,
)
from agentic_researcher.domain import (
    ArtifactRef,
    CapabilityCheck,
    CodeIdentity,
    ExecutableBinding,
    ExecutionAttempt,
    IdentityValue,
    NamedIdentity,
    Observation,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunRequest,
    ValidationResult,
    project_run_state,
    specification_ref,
    validate_run_evidence_manifest,
)
from agentic_researcher.policy import ProjectPolicyAdmission
from agentic_researcher.ports import FrameworkFailure, OperationContext
from agentic_researcher.validation import ValidationEngine

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
REQUEST_IDS = {
    "local-mesh-convergence": "00000000-0000-4000-8000-000000000501",
    "local-failing-validation": "00000000-0000-4000-8000-000000000502",
    "local-process-failure": "00000000-0000-4000-8000-000000000503",
    "local-slow-execution": "00000000-0000-4000-8000-000000000504",
}


class _CountingLauncher:
    def __init__(self) -> None:
        self.count = 0
        self.argv: list[tuple[str, ...]] = []
        self._delegate = SubprocessLauncher()

    def launch(self, argv, **kwargs):
        self.count += 1
        self.argv.append(argv)
        return self._delegate.launch(argv, **kwargs)


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


class _CancelAfterLaunch:
    """Allow submission, then cancel during the executor polling loop."""

    def __init__(self) -> None:
        self.calls = 0

    def is_cancelled(self) -> bool:
        self.calls += 1
        return self.calls >= 4


@dataclass(frozen=True, slots=True)
class _FixtureIdentityResolver:
    project_root: Path
    executable_identity: IdentityValue
    capabilities: tuple[CapabilityCheck, ...]

    def capture(self, context: PlanningContext) -> PlanningIdentitySnapshot:
        program_path = self.project_root / context.experiment.execution.argv[1]
        program_identity = _file_identity(program_path)
        return PlanningIdentitySnapshot(
            inputs=tuple(
                ResolvedInputIdentity(
                    input_id=item.id,
                    identity=IdentityValue(
                        kind="analytic-definition",
                        value=item.expected_identity,
                    ),
                )
                for item in context.experiment.inputs
            ),
            code=CodeIdentity(
                repository=".",
                revision=program_identity.value,
                dirty=False,
            ),
            control_plane=NamedIdentity(
                id="agentic-researcher",
                identity=IdentityValue(
                    kind="python-package",
                    value=version("agentic-researcher"),
                ),
            ),
            program=NamedIdentity(id="python", identity=self.executable_identity),
            dependencies=(
                NamedIdentity(
                    id="finite-difference-program",
                    identity=program_identity,
                ),
            ),
            environment=(
                NamedIdentity(
                    id="python-runtime",
                    identity=IdentityValue(
                        kind="interpreter",
                        value=(
                            f"CPython {sys.version_info.major}."
                            f"{sys.version_info.minor}.{sys.version_info.micro}"
                        ),
                    ),
                ),
            ),
            capabilities=self.capabilities,
        )


@dataclass(frozen=True, slots=True)
class _LoadedGraph:
    run: Run
    manifest: RunEvidenceManifest
    attempts: tuple[ExecutionAttempt, ...]
    observations: tuple[Observation, ...]
    results: tuple[ValidationResult, ...]
    artifacts: tuple[ArtifactRef, ...]


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    destination = tmp_path / "tiny-study"
    shutil.copytree(TINY_STUDY_ROOT, destination)
    return destination


def _file_identity(path: Path) -> IdentityValue:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return IdentityValue(kind="raw-file-sha256", value=f"sha256:{digest}")


def _request(project_root: Path, experiment_id: str, *, actor: str = "researcher:test"):
    loader = FilesystemConfigurationLoader()
    anchor = loader.discover_project(project_root)
    loaded = loader.load_portable(
        anchor,
        study_id=STUDY_ID,
        experiment_id=experiment_id,
    )
    return RunRequest(
        schema_version=1,
        id=REQUEST_IDS[experiment_id],
        experiment_spec=specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        idempotency_key=f"tiny-study-local-{experiment_id}",
        actor=actor,
        parameters=(),
        seeds=(),
        resources=None,
        created_at=datetime(2026, 9, 15, tzinfo=UTC),
    )


def _context(request: RunRequest, operation: str = "path.resolve") -> OperationContext:
    return OperationContext(
        correlation_id=request.id,
        operation=operation,
        idempotency_key=request.idempotency_key,
        reconciliation_operation="run.reconcile-local",
    )


def _application(
    project_root: Path,
    request: RunRequest,
    launcher: _CountingLauncher,
    cancellation,
):
    loader = FilesystemConfigurationLoader()
    anchor = loader.discover_project(project_root)
    loaded = loader.load_portable(
        anchor,
        study_id=request.experiment_spec.study_id,
        experiment_id=request.experiment_spec.experiment_id,
    )
    project = loaded.project.value
    executor = LocalProcessExecutor(
        launcher=launcher,
        poll_interval_seconds=0.01,
        termination_grace_seconds=0.5,
    )
    executable_path = Path(sys.executable).resolve(strict=True)
    executable_identity = _file_identity(executable_path)
    identity_resolver = _FixtureIdentityResolver(
        project_root=project_root,
        executable_identity=executable_identity,
        capabilities=tuple(
            CapabilityCheck(
                id=item.capability,
                available=item.level != "unavailable",
                detail=item.detail,
            )
            for item in executor.inspect()
        )
        + (
            CapabilityCheck(
                id="local-executor",
                available=True,
                detail="The bounded local process adapter is selected.",
            ),
        ),
    )
    resolver = AnchoredPathResolver(
        project_root,
        project,
        context=_context(request),
    )
    stores = {
        backend.id: LocalArtifactStore(backend, resolver)
        for backend in project.storage.backends
        if backend.uri.startswith("file:")
    }
    active = project_root / ".research"
    records = FileRecordRepository(project_root / "results" / "records", active)
    runtime = LocalRunRuntime(
        project=project,
        resolver=resolver,
        records=records,
        operations=FileIdempotencyRepository(active),
        attempt_ordinals=FileAttemptOrdinalRepository(active),
        run_lifecycle=FileLifecycleJournal(
            active,
            "runs",
            RunLifecycleEvent,
            project_run_state,
        ),
        workspaces=AttemptWorkspaceManager(project, resolver),
        finalizer=ArtifactFinalizationService(
            project,
            resolver,
            stores,
            records,
            FileFinalizationJournal(active),
        ),
        executor=executor,
        validator=ValidationEngine(stores),
        policy=ProjectPolicyAdmission(),
        executable=ExecutableBinding(
            id="python",
            path=str(executable_path),
            identity=executable_identity,
        ),
        generated_records_owner=project.storage.generated_records_backend,
        available_storage_owners=tuple(stores),
        cancellation=cancellation,
    )
    application = LocalRunApplication(
        RunConfigurationService(loader, identity_resolver),
        runtime,
    )
    return application, runtime, resolver


def _execute(
    project_root: Path,
    experiment_id: str,
    *,
    launcher: _CountingLauncher | None = None,
    cancellation=None,
):
    request = _request(project_root, experiment_id)
    launcher = launcher or _CountingLauncher()
    application, runtime, resolver = _application(
        project_root,
        request,
        launcher,
        cancellation or _NeverCancelled(),
    )
    try:
        result = application.execute_local_run(
            request,
            project_selection=project_root,
        )
    finally:
        resolver.close()
    return request, result, launcher, runtime


def _reload_graph(project_root: Path, result, request: RunRequest) -> _LoadedGraph:
    records = FileRecordRepository(
        project_root / "results" / "records",
        project_root / ".research",
    )
    context = _context(request, "record.reload")
    run = records.read(result.run, Run, context=context)
    manifest = records.read(
        result.evidence_manifest,
        RunEvidenceManifest,
        context=context,
    )
    attempts = tuple(
        records.read(reference, ExecutionAttempt, context=context)
        for reference in manifest.attempts
    )
    observations = tuple(
        records.read(reference, Observation, context=context)
        for reference in manifest.observations
    )
    validation_results = tuple(
        records.read(reference, ValidationResult, context=context)
        for reference in manifest.validation_results
    )
    artifacts = tuple(
        records.read(reference, ArtifactRef, context=context)
        for reference in manifest.artifacts
    )
    predecessor = (
        None
        if manifest.predecessor is None
        else records.read(
            manifest.predecessor,
            RunEvidenceManifest,
            context=context,
        )
    )
    validate_run_evidence_manifest(
        run,
        manifest,
        attempts=attempts,
        observations=observations,
        validation_results=validation_results,
        artifacts=artifacts,
        predecessor=predecessor,
    )
    return _LoadedGraph(
        run=run,
        manifest=manifest,
        attempts=attempts,
        observations=observations,
        results=validation_results,
        artifacts=artifacts,
    )


def _artifact_bytes(project_root: Path, artifact: ArtifactRef) -> bytes:
    assert artifact.uri.startswith("file:")
    return (project_root / artifact.uri.removeprefix("file:")).read_bytes()


def test_passing_run_reloads_as_a_graph_valid_snapshot(
    project_root: Path,
) -> None:
    source_bytes = {
        path.relative_to(project_root): path.read_bytes()
        for path in project_root.rglob("*.toml")
    }
    request = _request(project_root, "local-mesh-convergence")
    launcher = _CountingLauncher()
    first_app, first_runtime, first_resolver = _application(
        project_root,
        request,
        launcher,
        _NeverCancelled(),
    )
    try:
        first = first_app.execute_local_run(request, project_selection=project_root)
    finally:
        first_resolver.close()

    graph = _reload_graph(project_root, first, request)
    lifecycle = first_runtime.run_lifecycle.read(
        graph.run.id,
        context=_context(request, "lifecycle.reload"),
    )
    current_source_bytes = {
        path.relative_to(project_root): path.read_bytes()
        for path in project_root.rglob("*.toml")
    }

    assert launcher.count == 1
    assert launcher.argv == [graph.run.execution.argv]
    assert first.run_state == "verified"
    assert first.attempt_state == "succeeded"
    assert first.validation.total == 7
    assert first.validation.passed == 7
    assert first.validation.all_required_passed is True
    assert len(graph.attempts) == 1
    assert graph.attempts[0].execution_context.child_filesystem_sandbox == (
        "not-sandboxed"
    )
    assert all(item.owning_backend == "local-results" for item in graph.artifacts)
    assert tuple(event.state for event in lifecycle) == (
        "frozen",
        "staged",
        "executing",
        "executed",
        "verified",
    )
    assert current_source_bytes == source_bytes


def test_same_request_redelivery_reconstructs_the_application_without_rerun(
    project_root: Path,
) -> None:
    request = _request(project_root, "local-mesh-convergence")
    launcher = _CountingLauncher()
    first_app, _first_runtime, first_resolver = _application(
        project_root,
        request,
        launcher,
        _NeverCancelled(),
    )
    try:
        first = first_app.execute_local_run(request, project_selection=project_root)
    finally:
        first_resolver.close()

    replay_app, _replay_runtime, replay_resolver = _application(
        project_root,
        request,
        launcher,
        _NeverCancelled(),
    )
    try:
        replayed = replay_app.execute_local_run(request, project_selection=project_root)
    finally:
        replay_resolver.close()

    assert replayed == first
    assert launcher.count == 1
    assert _reload_graph(project_root, replayed, request).manifest.exact_ref() == (
        replayed.evidence_manifest
    )


def test_scientific_failure_is_a_failed_finding_on_a_verified_run(
    project_root: Path,
) -> None:
    request, result, launcher, _runtime = _execute(
        project_root,
        "local-failing-validation",
    )
    graph = _reload_graph(project_root, result, request)
    findings = {item.check.member_id: item.findings[0] for item in graph.results}

    assert launcher.count == 1
    assert result.run_state == "verified"
    assert result.attempt_state == "succeeded"
    assert findings["process-succeeded"].status == "passed"
    assert findings["second-order-range"].status == "failed"
    assert findings["second-order-range"].observed_value == 1.0


def test_process_failure_preserves_retried_attempts_and_stderr(
    project_root: Path,
) -> None:
    request, result, launcher, _runtime = _execute(
        project_root,
        "local-process-failure",
    )
    graph = _reload_graph(project_root, result, request)

    assert launcher.count == 2
    assert result.run_state == "failed"
    assert result.attempt_state == "failed"
    assert len(graph.attempts) == 2
    assert {attempt.exit_status for attempt in graph.attempts} == {7}
    assert all(
        attempt.termination is not None and attempt.termination.kind == "exit-status"
        for attempt in graph.attempts
    )
    assert result.validation.unavailable == 1
    stderr_artifacts = tuple(
        artifact
        for attempt in graph.attempts
        for artifact in attempt.artifacts
        if artifact.role == "stderr"
    )
    assert len(stderr_artifacts) == 2
    assert all(
        b"controlled process failure" in _artifact_bytes(project_root, artifact)
        for artifact in stderr_artifacts
    )


@pytest.mark.parametrize(
    ("cancellation", "expected_state", "expected_reason", "expected_launches"),
    [
        (_NeverCancelled(), "failed", "timeout", 2),
        (_CancelAfterLaunch(), "cancelled", "cancelled", 1),
    ],
    ids=("timeout", "cancellation"),
)
def test_timeout_and_cancellation_have_distinct_persisted_terminal_reasons(
    project_root: Path,
    cancellation,
    expected_state: str,
    expected_reason: str,
    expected_launches: int,
) -> None:
    request, result, launcher, _runtime = _execute(
        project_root,
        "local-slow-execution",
        cancellation=cancellation,
    )
    graph = _reload_graph(project_root, result, request)
    terminal = max(graph.attempts, key=lambda item: item.ordinal)

    assert launcher.count == expected_launches
    assert result.run_state == "failed"
    assert result.attempt_state == expected_state
    assert terminal.termination is not None
    assert terminal.termination.kind == expected_reason
    assert result.validation.unavailable == 1


def test_same_idempotency_key_with_changed_payload_has_no_second_effect(
    project_root: Path,
) -> None:
    request = _request(project_root, "local-mesh-convergence")
    launcher = _CountingLauncher()
    application, _runtime, resolver = _application(
        project_root,
        request,
        launcher,
        _NeverCancelled(),
    )
    try:
        application.execute_local_run(request, project_selection=project_root)
        changed = request.model_copy(update={"actor": "researcher:changed"})
        with pytest.raises(FrameworkFailure) as captured:
            application.execute_local_run(changed, project_selection=project_root)
    finally:
        resolver.close()

    assert captured.value.code == "conflict.idempotency"
    assert launcher.count == 1

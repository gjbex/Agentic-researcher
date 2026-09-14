"""Acceptance tests for local artifact capture and resumable finalization."""

from __future__ import annotations

import stat
from datetime import timedelta
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileFinalizationJournal,
    FileRecordRepository,
    LocalArtifactStore,
)
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
)
from agentic_researcher.domain import (
    ArtifactRef,
    ExecutionAttempt,
    ProjectSpec,
    Run,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports import (
    ArtifactCaptureRequest,
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_evidence_records import _run
from tests.unit.test_execution_attempts import _execution_context
from tests.unit.test_policy_decision import _project


def _context(
    key: str = "artifact-request-1", *, operation: str = "artifact.finalize"
) -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000097",
        operation=operation,
        idempotency_key=key,
        reconciliation_operation="artifact.reconcile",
    )


def _local_project(*, transient_logs: bool = False) -> ProjectSpec:
    data = _project().model_dump(mode="json")
    backends = [
        {
            "id": "local-artifacts",
            "adapter_id": "local-files",
            "uri": "file:results/artifacts",
            "durability": "durable",
        }
    ]
    if transient_logs:
        backends.append(
            {
                "id": "attempt-logs",
                "adapter_id": "local-files",
                "uri": "file:.research/artifacts",
                "durability": "transient",
            }
        )
    data["storage"] = {
        "generated_records_backend": "local-artifacts",
        "backends": backends,
        "rules": [
            {
                "role": role,
                "owning_backend": (
                    "attempt-logs"
                    if transient_logs and role in {"stdout", "stderr", "diagnostic"}
                    else "local-artifacts"
                ),
            }
            for role in ("input", "output", "stdout", "stderr", "diagnostic")
        ],
    }
    return ProjectSpec.model_validate(data)


def _local_run(project: ProjectSpec) -> Run:
    data = _run(ordinal=1, parameter=0.1).model_dump(mode="json")
    data["project_spec"] = specification_ref(project).model_dump(mode="json")
    data["expected_outputs"][0]["owning_backend"] = "local-artifacts"
    return Run.model_validate(data)


def _terminal_attempt(
    run: Run, attempt_id: str, artifacts: tuple[ArtifactRef, ...]
) -> ExecutionAttempt:
    recorded = DOMAIN_TEST_VALUES.utc_timestamp
    attempt = ExecutionAttempt.stage(
        attempt_id=attempt_id,
        run=run,
        ordinal=1,
        purpose="initial",
        executor={"kind": "local", "name": "subprocess", "version": "3.11"},
        assigned_resources=run.resources,
        occurred_at=recorded,
        idempotency_key="attempt:staged",
    )
    attempt = attempt.transition(
        "submitted",
        occurred_at=recorded + timedelta(seconds=1),
        idempotency_key="attempt:submitted",
    )
    attempt = attempt.transition(
        "running",
        occurred_at=recorded + timedelta(seconds=2),
        idempotency_key="attempt:running",
    )
    return attempt.transition(
        "succeeded",
        occurred_at=recorded + timedelta(seconds=3),
        idempotency_key="attempt:succeeded",
        exit_status=0,
        artifacts=artifacts,
        execution_context=_execution_context(
            captured_at=recorded + timedelta(seconds=3)
        ),
    )


def _failed_attempt(
    run: Run, attempt_id: str, artifacts: tuple[ArtifactRef, ...]
) -> ExecutionAttempt:
    recorded = DOMAIN_TEST_VALUES.utc_timestamp
    attempt = ExecutionAttempt.stage(
        attempt_id=attempt_id,
        run=run,
        ordinal=1,
        purpose="initial",
        executor={"kind": "local", "name": "subprocess", "version": "3.11"},
        assigned_resources=run.resources,
        occurred_at=recorded,
        idempotency_key="failed-attempt:staged",
    )
    attempt = attempt.transition(
        "submitted",
        occurred_at=recorded + timedelta(seconds=1),
        idempotency_key="failed-attempt:submitted",
    )
    attempt = attempt.transition(
        "running",
        occurred_at=recorded + timedelta(seconds=2),
        idempotency_key="failed-attempt:running",
    )
    return attempt.transition(
        "failed",
        occurred_at=recorded + timedelta(seconds=3),
        idempotency_key="failed-attempt:failed",
        exit_status=2,
        termination={"kind": "exit-status", "message": "Process returned 2."},
        artifacts=artifacts,
        execution_context=_execution_context(
            captured_at=recorded + timedelta(seconds=3)
        ),
    )


def _services(
    project_root: Path,
    project: ProjectSpec,
    resolver: AnchoredPathResolver,
    *,
    records=None,
    ids: tuple[str, ...] | None = None,
):
    stores = {
        backend.id: LocalArtifactStore(backend, resolver)
        for backend in project.storage.backends
    }
    record_repository = records or FileRecordRepository(
        project_root / "results" / "records", project_root / ".research"
    )
    values = iter(
        ids
        or (
            "00000000-0000-4000-8000-000000000141",
            "00000000-0000-4000-8000-000000000142",
            "00000000-0000-4000-8000-000000000143",
        )
    )
    service = ArtifactFinalizationService(
        project,
        resolver,
        stores,
        record_repository,
        FileFinalizationJournal(project_root / ".research"),
        uuid_factory=lambda: next(values),
    )
    return service, stores, record_repository


def test_attempt_workspace_is_private_and_logs_are_opened_separately(
    tmp_path: Path,
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        streams = manager.open_logs(work_area, context=_context(operation="logs.open"))
        streams.stdout.write(b"stdout\x00bytes\n")
        streams.stderr.write(b"stderr\xffbytes\n")
        streams.close(context=_context(operation="logs.close"))

        assert manager.allocate(run, attempt_id, context=_context()) == work_area

    physical = tmp_path / work_area.logical_path
    assert stat.S_IMODE(physical.stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / work_area.stdout_path).stat().st_mode) == 0o600
    assert (tmp_path / work_area.stdout_path).read_bytes() == b"stdout\x00bytes\n"
    assert (tmp_path / work_area.stderr_path).read_bytes() == b"stderr\xffbytes\n"
    assert work_area.stdout_path != work_area.stderr_path


def test_declared_artifacts_are_content_addressed_verified_and_sealed(
    tmp_path: Path,
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    (tmp_path / "results").mkdir()
    output_path = tmp_path / run.expected_outputs[0].path
    output_path.write_bytes(b'{"value":1.25}\n')
    (tmp_path / "results" / "unexpected.bin").write_bytes(b"not evidence")

    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.stdout.write(b"solver output\n")
        logs.stderr.write(b"")
        logs.close(context=_context(operation="logs.close"))
        service, stores, records = _services(tmp_path, project, resolver)

        captured = service.finalize_artifacts(
            run,
            work_area,
            attempt_state="succeeded",
            context=_context(),
        )
        artifacts = tuple(item.artifact for item in captured.artifacts)
        sealed = service.seal_attempt(
            _terminal_attempt(run, attempt_id, artifacts),
            captured,
            context=_context(),
        )

        assert [item.name for item in captured.artifacts] == [
            "stdout",
            "stderr",
            "result",
        ]
        assert sealed.cleanup_eligible is True
        assert sealed.reservation.state == "completed"
        assert output_path.read_bytes() == b'{"value":1.25}\n'
        assert (tmp_path / "results" / "unexpected.bin").exists()
        assert not any(item.name == "unexpected.bin" for item in captured.artifacts)

        for item in captured.artifacts:
            artifact = records.read(item.record, ArtifactRef, context=_context())
            stores[artifact.owning_backend].verify(artifact, context=_context())
            owner_path = tmp_path / artifact.uri.removeprefix("file:")
            assert (
                stores[artifact.owning_backend].read_bytes(artifact, context=_context())
                == owner_path.read_bytes()
            )
            assert artifact.content_digest == raw_octets_digest(owner_path.read_bytes())
            assert artifact.size_bytes == len(owner_path.read_bytes())
            assert item.record == artifact.exact_ref()

        reloaded_attempt = records.read(
            sealed.attempt, ExecutionAttempt, context=_context()
        )
        assert reloaded_attempt.artifacts == artifacts


def test_failed_attempt_omits_missing_output_but_preserves_logs(tmp_path: Path) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.stdout.write(b"before failure\n")
        logs.stderr.write(b"failure detail\n")
        logs.close(context=_context(operation="logs.close"))
        service, _, records = _services(tmp_path, project, resolver)

        captured = service.finalize_artifacts(
            run, work_area, attempt_state="failed", context=_context()
        )
        artifacts = tuple(item.artifact for item in captured.artifacts)
        with pytest.raises(FrameworkFailure) as mismatch:
            service.seal_attempt(
                _terminal_attempt(run, attempt_id, artifacts),
                captured,
                context=_context(),
            )
        assert mismatch.value.code == "state.precondition-failed"
        sealed = service.seal_attempt(
            _failed_attempt(run, attempt_id, artifacts), captured, context=_context()
        )

    assert [item.name for item in captured.artifacts] == ["stdout", "stderr"]
    assert sealed.cleanup_eligible is False
    assert records.read(sealed.attempt, ExecutionAttempt, context=_context()).state == (
        "failed"
    )
    assert (tmp_path / work_area.logical_path).exists()


def test_reopened_workspace_must_still_have_private_permissions(
    tmp_path: Path,
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        (tmp_path / work_area.logical_path).chmod(0o755)

        with pytest.raises(FrameworkFailure) as failure:
            manager.allocate(run, attempt_id, context=_context())

    assert failure.value.code == "state.precondition-failed"


def test_finalization_reuses_planned_ids_after_a_partial_record_failure(
    tmp_path: Path,
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    (tmp_path / "results").mkdir()
    (tmp_path / run.expected_outputs[0].path).write_bytes(b'{"value":2}\n')
    delegate = FileRecordRepository(
        tmp_path / "results" / "records", tmp_path / ".research"
    )

    class FailSecondCreate:
        def __init__(self) -> None:
            self.calls = 0

        def create(self, record, *, context):
            self.calls += 1
            if self.calls == 2:
                raise framework_failure(
                    "storage.write-failed",
                    "Injected ArtifactRef record failure.",
                    context=context,
                    retry="after-change",
                    effect="none",
                )
            return delegate.create(record, context=context)

        def read(self, reference, model_type, *, context):
            return delegate.read(reference, model_type, context=context)

    failing = FailSecondCreate()

    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.close(context=_context(operation="logs.close"))
        service, _, _ = _services(tmp_path, project, resolver, records=failing)

        with pytest.raises(FrameworkFailure) as failure:
            service.finalize_artifacts(
                run, work_area, attempt_state="succeeded", context=_context()
            )
        assert failure.value.code == "storage.finalization-failed"
        assert failure.value.error.error.effect == "partial"
        assert failure.value.error.error.details["finalized_artifacts"] == 1
        recovery = FileFinalizationJournal(tmp_path / ".research").read(
            context=_context()
        )
        assert recovery is not None and recovery.state == "in-progress"

        resumed, _, _ = _services(
            tmp_path,
            project,
            resolver,
            records=delegate,
            ids=("00000000-0000-4000-8000-000000000199",),
        )
        captured = resumed.finalize_artifacts(
            run, work_area, attempt_state="succeeded", context=_context()
        )

    assert [item.artifact.id for item in captured.artifacts] == [
        "00000000-0000-4000-8000-000000000141",
        "00000000-0000-4000-8000-000000000142",
        "00000000-0000-4000-8000-000000000143",
    ]


@pytest.mark.parametrize(
    ("stage", "effect", "exists"),
    [
        ("write", "none", False),
        ("flush", "none", False),
        ("rename", "none", False),
        ("verification", "complete", True),
    ],
)
def test_atomic_artifact_publication_faults_report_observed_effect(
    tmp_path: Path, stage: str, effect: str, exists: bool
) -> None:
    project = _local_project()
    (tmp_path / "results" / "source").mkdir(parents=True)
    (tmp_path / "results" / "source" / "data.bin").write_bytes(b"payload")

    def inject(actual: str, logical_path: str) -> None:
        if actual == stage and "/objects/" in logical_path:
            raise OSError(28, f"injected {stage} failure")

    with AnchoredPathResolver(
        tmp_path, project, context=_context(), fault_injector=inject
    ) as resolver:
        backend = project.storage.backends[0]
        store = LocalArtifactStore(backend, resolver)
        source = resolver.authorize(
            "results/source/data.bin", "hash", expected_kind="file", context=_context()
        )
        with pytest.raises(FrameworkFailure) as failure:
            store.capture(
                ArtifactCaptureRequest(
                    source=source,
                    artifact_id="00000000-0000-4000-8000-000000000141",
                    media_type="application/octet-stream",
                    role="output",
                    expected_digest=raw_octets_digest(b"payload"),
                    expected_size_bytes=len(b"payload"),
                ),
                context=_context(),
            )

    assert failure.value.code == "storage.quota-exceeded"
    assert failure.value.error.error.effect == effect
    object_path = (
        tmp_path
        / "results/artifacts/objects/sha256"
        / raw_octets_digest(b"payload").removeprefix("sha256:")[:2]
        / raw_octets_digest(b"payload").removeprefix("sha256:")
    )
    assert object_path.exists() is exists


@pytest.mark.parametrize(
    ("stage", "effect"),
    [
        ("write", "none"),
        ("flush", "none"),
        ("rename", "none"),
        ("verification", "partial"),
    ],
)
def test_finalization_faults_keep_a_resumable_recovery_descriptor(
    tmp_path: Path, stage: str, effect: str
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    (tmp_path / "results").mkdir()
    (tmp_path / run.expected_outputs[0].path).write_bytes(b'{"value":3}\n')

    def inject(actual: str, logical_path: str) -> None:
        if actual == stage and "/objects/" in logical_path:
            raise OSError(28, f"injected {stage} failure")

    with AnchoredPathResolver(
        tmp_path, project, context=_context(), fault_injector=inject
    ) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.stdout.write(b"log bytes\n")
        logs.close(context=_context(operation="logs.close"))
        service, _, _ = _services(tmp_path, project, resolver)

        with pytest.raises(FrameworkFailure) as failure:
            service.finalize_artifacts(
                run, work_area, attempt_state="succeeded", context=_context()
            )

    assert failure.value.code == "storage.finalization-failed"
    assert failure.value.error.error.effect == effect
    recovery = FileFinalizationJournal(tmp_path / ".research").read(context=_context())
    assert recovery is not None
    assert recovery.state == "in-progress"
    assert (tmp_path / work_area.finalization_plan_path).exists()
    assert (tmp_path / work_area.logical_path).exists()


def test_capture_rejects_a_source_changed_after_identity_planning(
    tmp_path: Path,
) -> None:
    project = _local_project()
    source_path = tmp_path / "results/source/data.bin"
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(b"planned")
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        store = LocalArtifactStore(project.storage.backends[0], resolver)
        source = resolver.authorize(
            "results/source/data.bin", "hash", expected_kind="file", context=_context()
        )
        expected = resolver.hash_file(source, context=_context())
        source_path.write_bytes(b"changed after planning")

        with pytest.raises(FrameworkFailure) as failure:
            store.capture(
                ArtifactCaptureRequest(
                    source=source,
                    artifact_id="00000000-0000-4000-8000-000000000141",
                    media_type="application/octet-stream",
                    role="output",
                    expected_digest=expected.digest,
                    expected_size_bytes=expected.size_bytes,
                ),
                context=_context(),
            )

    assert failure.value.code == "state.path-changed"
    assert not (tmp_path / "results/artifacts").exists()


def test_artifact_readback_mismatch_keeps_recoverable_published_bytes(
    tmp_path: Path,
) -> None:
    project = _local_project()
    source_path = tmp_path / "results/source/data.bin"
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(b"expected payload")

    def corrupt(stage: str, logical_path: str) -> None:
        if stage == "after-publish":
            (tmp_path / logical_path).write_bytes(b"corrupt")

    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        store = LocalArtifactStore(
            project.storage.backends[0], resolver, fault_injector=corrupt
        )
        source = resolver.authorize(
            "results/source/data.bin", "hash", expected_kind="file", context=_context()
        )
        expected = resolver.hash_file(source, context=_context())
        with pytest.raises(FrameworkFailure) as failure:
            store.capture(
                ArtifactCaptureRequest(
                    source=source,
                    artifact_id="00000000-0000-4000-8000-000000000141",
                    media_type="application/octet-stream",
                    role="output",
                    expected_digest=expected.digest,
                    expected_size_bytes=expected.size_bytes,
                ),
                context=_context(),
            )

    assert failure.value.code == "integrity.digest-mismatch"
    assert failure.value.error.error.effect == "partial"
    object_path = (
        tmp_path
        / "results/artifacts/objects/sha256"
        / expected.digest.removeprefix("sha256:")[:2]
        / expected.digest.removeprefix("sha256:")
    )
    assert object_path.read_bytes() == b"corrupt"


def test_symlink_declared_output_is_rejected_without_following_it(
    tmp_path: Path,
) -> None:
    project = _local_project()
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    outside = tmp_path.parent / f"artifact-outside-{tmp_path.name}"
    outside.write_bytes(b"outside")
    (tmp_path / "results").mkdir()
    (tmp_path / run.expected_outputs[0].path).symlink_to(outside)

    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.close(context=_context(operation="logs.close"))
        service, _, _ = _services(tmp_path, project, resolver)
        with pytest.raises(FrameworkFailure) as failure:
            service.finalize_artifacts(
                run, work_area, attempt_state="succeeded", context=_context()
            )

    assert failure.value.code == "storage.finalization-failed"
    assert failure.value.error.error.effect == "none"
    assert failure.value.error.error.details["cause_code"] == "policy.path-denied"
    assert outside.read_bytes() == b"outside"


def test_transient_log_owner_blocks_cleanup_eligibility(tmp_path: Path) -> None:
    project = _local_project(transient_logs=True)
    run = _local_run(project)
    attempt_id = DOMAIN_TEST_VALUES.attempt_ids[0]
    (tmp_path / "results").mkdir()
    (tmp_path / run.expected_outputs[0].path).write_bytes(b'{"value":1}\n')
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(run, attempt_id, context=_context())
        logs = manager.open_logs(work_area, context=_context(operation="logs.open"))
        logs.close(context=_context(operation="logs.close"))
        service, _, _ = _services(tmp_path, project, resolver)
        captured = service.finalize_artifacts(
            run, work_area, attempt_state="succeeded", context=_context()
        )
        artifacts = tuple(item.artifact for item in captured.artifacts)
        sealed = service.seal_attempt(
            _terminal_attempt(run, attempt_id, artifacts),
            captured,
            context=_context(),
        )

    assert sealed.cleanup_eligible is False
    assert (tmp_path / work_area.logical_path).exists()

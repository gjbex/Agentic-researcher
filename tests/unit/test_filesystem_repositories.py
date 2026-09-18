"""Acceptance tests for filesystem persistence and recovery boundaries."""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import (
    FileAttemptOrdinalRepository,
    FileFinalizationJournal,
    FileIdempotencyRepository,
    FileLifecycleJournal,
    FileRecordRepository,
    FileSpecificationRepository,
)
from agentic_researcher.domain import (
    PolicyDecision,
    canonical_bytes,
    project_run_state,
    specification_ref,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_lifecycles import _run_event
from tests.unit.test_policy_decision import _decision, _project

REQUEST_DIGEST = "sha256:" + "a" * 64
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def _context(
    key: str = "request-1", *, operation: str = "record.create"
) -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000099",
        operation=operation,
        idempotency_key=key,
        reconciliation_operation="operation.reconcile",
    )


def _repository(
    tmp_path: Path, **kwargs: object
) -> FileRecordRepository[PolicyDecision]:
    return FileRecordRepository(tmp_path / "records", tmp_path / ".research", **kwargs)


def test_record_namespace_symlink_cannot_redirect_publication(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "records"
    root.mkdir()
    (root / "policy-decision").symlink_to(outside, target_is_directory=True)
    with pytest.raises(FrameworkFailure) as failure:
        _repository(tmp_path).create(_decision(_project()), context=_context())
    assert failure.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []


def test_record_leaf_symlink_is_not_read_or_reused(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    decision = _decision(_project())
    reference = repository.create(decision, context=_context())
    path = tmp_path / "records" / "policy-decision" / f"{decision.id}.json"
    outside = tmp_path / "outside.json"
    path.rename(outside)
    path.symlink_to(outside)
    for action in (
        lambda: repository.read(reference, PolicyDecision, context=_context()),
        lambda: repository.create(decision, context=_context()),
    ):
        with pytest.raises(FrameworkFailure) as failure:
            action()
        assert failure.value.code == "input.path-invalid"
    assert outside.read_bytes() == canonical_bytes(decision)


def test_directory_swap_during_record_publication_does_not_escape(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()

    def swap(stage: str, path: Path) -> None:
        if stage == "after-temp-sync":
            path.parent.rename(tmp_path / "old-namespace")
            path.parent.symlink_to(outside, target_is_directory=True)

    with pytest.raises(FrameworkFailure) as failure:
        _repository(tmp_path, fault_injector=swap).create(
            _decision(_project()), context=_context()
        )
    assert failure.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []
    assert list((tmp_path / "old-namespace").iterdir()) == []


@pytest.mark.parametrize("directory", ["idempotency", "attempt-ordinals", "locks"])
def test_runtime_state_symlinks_fail_closed(tmp_path: Path, directory: str) -> None:
    active = tmp_path / ".research"
    active.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (active / directory).symlink_to(outside, target_is_directory=True)
    repository = (
        FileAttemptOrdinalRepository(active)
        if directory == "attempt-ordinals"
        else FileIdempotencyRepository(active)
    )
    with pytest.raises(FrameworkFailure) as failure:
        if directory == "attempt-ordinals":
            repository.reserve(
                DOMAIN_TEST_VALUES.run_ids[0], REQUEST_DIGEST, context=_context()
            )
        else:
            repository.reserve(REQUEST_DIGEST, context=_context())
    assert failure.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []


def test_delivery_ownership_is_nonblocking_cross_instance_and_released(
    tmp_path: Path,
) -> None:
    first = FileIdempotencyRepository(tmp_path / ".research")
    second = FileIdempotencyRepository(tmp_path / ".research")
    with pytest.raises(RuntimeError, match="interrupted"):
        with first.hold(context=_context()):
            first.reserve(REQUEST_DIGEST, context=_context())
            with pytest.raises(FrameworkFailure) as failure:
                with second.hold(context=_context()):
                    pytest.fail("A live duplicate acquired delivery ownership")
            assert failure.value.code == "state.not-ready"
            assert failure.value.error.error.retry == "safe"
            assert failure.value.error.error.effect == "none"
            with second.hold(context=_context("different")):
                pass
            raise RuntimeError("interrupted")
    with second.hold(context=_context()):
        assert second.read(context=_context()) is not None


def _abandon_delivery(active: Path, ready) -> None:
    repository = FileIdempotencyRepository(active)
    with repository.hold(context=_context()):
        repository.reserve(REQUEST_DIGEST, context=_context())
        ready.send("owned")
        os._exit(0)  # Deliberately bypass finally: the OS must release the lease.


def test_process_death_releases_delivery_for_crash_recovery(tmp_path: Path) -> None:
    multiprocessing_context = multiprocessing.get_context("spawn")
    receiver, sender = multiprocessing_context.Pipe(duplex=False)
    active = tmp_path / ".research"
    owner = multiprocessing_context.Process(
        target=_abandon_delivery, args=(active, sender)
    )
    try:
        owner.start()
        sender.close()
        assert receiver.poll(10)
        assert receiver.recv() == "owned"
        owner.join(timeout=10)
        assert owner.exitcode == 0
        recovered = FileIdempotencyRepository(active)
        with recovered.hold(context=_context()):
            assert recovered.read(context=_context()).state == "in-progress"
    finally:
        if owner.is_alive():
            owner.terminate()
            owner.join(timeout=10)
        receiver.close()
        sender.close()


def test_delivery_ownership_does_not_reclassify_body_io_errors(tmp_path: Path) -> None:
    repository = FileIdempotencyRepository(tmp_path / ".research")
    with pytest.raises(OSError, match="owned operation failed"):
        with repository.hold(context=_context()):
            raise OSError("owned operation failed")
    with repository.hold(context=_context()):
        pass


def test_pinned_record_directory_replacement_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "records"
    root.mkdir()
    repository = _repository(tmp_path)
    root.rename(tmp_path / "old-records")
    root.mkdir()
    with pytest.raises(FrameworkFailure) as failure:
        repository.create(_decision(_project()), context=_context())
    assert failure.value.code == "state.path-changed"
    assert list(root.iterdir()) == []


def test_lock_leaf_symlink_is_rejected(tmp_path: Path) -> None:
    active = tmp_path / ".research"
    repository = FileIdempotencyRepository(active)
    with repository.hold(context=_context()):
        pass
    lock = next((active / "locks").glob("delivery-*.lock"))
    outside = tmp_path / "outside"
    outside.write_bytes(b"untouched")
    lock.unlink()
    lock.symlink_to(outside)
    with pytest.raises(FrameworkFailure) as failure:
        with repository.hold(context=_context()):
            pytest.fail("A symlinked lock was acquired")
    assert failure.value.code == "input.path-invalid"
    assert outside.read_bytes() == b"untouched"


def test_publication_temporary_symlink_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.write_bytes(b"untouched")

    def swap(stage: str, path: Path) -> None:
        if stage == "after-temp-sync":
            path.unlink()
            path.symlink_to(outside)

    with pytest.raises(FrameworkFailure) as failure:
        _repository(tmp_path, fault_injector=swap).create(
            _decision(_project()), context=_context()
        )
    assert failure.value.code == "input.path-invalid"
    assert outside.read_bytes() == b"untouched"
    assert list((tmp_path / "records/policy-decision").iterdir()) == []


def test_lifecycle_leaf_symlink_is_not_read_appended_or_truncated(
    tmp_path: Path,
) -> None:
    active = tmp_path / ".research"
    first = _run_event(1, "frozen")
    journal = FileLifecycleJournal(active, "runs", type(first), project_run_state)
    journal.append("run-1", first, context=_context())
    path = active / "journals/runs/run-1.jsonl"
    outside = tmp_path / "outside.jsonl"
    path.rename(outside)
    with outside.open("ab") as stream:
        stream.write(b"partial")
    original = outside.read_bytes()
    path.symlink_to(outside)
    for action in (
        lambda: journal.read("run-1", context=_context()),
        lambda: journal.append(
            "run-1", _run_event(2, "staged"), context=_context("second")
        ),
    ):
        with pytest.raises(FrameworkFailure) as failure:
            action()
        assert failure.value.code == "input.path-invalid"
    assert outside.read_bytes() == original


def test_specification_repository_requires_an_exact_reference() -> None:
    project = _project()
    repository = FileSpecificationRepository(
        REPOSITORY_ROOT / "examples" / "tiny-study"
    )
    reference = specification_ref(project)

    assert (
        repository.read(reference, context=_context(operation="specification.read"))
        == project
    )
    stale = reference.model_copy(update={"digest": "sha256:" + "f" * 64})
    with pytest.raises(FrameworkFailure) as failure:
        repository.read(stale, context=_context(operation="specification.read"))
    assert failure.value.code == "reference.stale"


def test_immutable_record_creation_is_exclusive_exact_and_idempotent(
    tmp_path: Path,
) -> None:
    decision = _decision(_project())
    repository = _repository(tmp_path)

    reference = repository.create(decision, context=_context())

    assert repository.create(decision, context=_context()) == reference
    assert repository.read(reference, PolicyDecision, context=_context()) == decision
    path = tmp_path / "records" / "policy-decision" / f"{decision.id}.json"
    assert path.read_bytes() == canonical_bytes(decision)


def test_immutable_record_rejects_a_different_value_with_the_same_identity(
    tmp_path: Path,
) -> None:
    decision = _decision(_project())
    repository = _repository(tmp_path)
    repository.create(decision, context=_context())
    changed = decision.model_copy(update={"actor": "policy-service:other"})

    with pytest.raises(FrameworkFailure) as failure:
        repository.create(changed, context=_context("request-2"))

    assert failure.value.code == "conflict.already-exists"
    assert failure.value.error.error.effect == "none"


def test_immutable_record_detects_readback_mismatch(tmp_path: Path) -> None:
    def corrupt_after_publish(stage: str, path: Path) -> None:
        if stage == "after-publish":
            path.write_bytes(b"{}")

    repository = _repository(tmp_path, fault_injector=corrupt_after_publish)

    with pytest.raises(FrameworkFailure) as failure:
        repository.create(_decision(_project()), context=_context())

    assert failure.value.code == "integrity.digest-mismatch"
    assert failure.value.error.error.effect == "partial"
    assert failure.value.error.error.details["idempotency_key"] == "request-1"


@pytest.mark.parametrize(
    ("stage", "effect"),
    [("after-temp-sync", "none"), ("after-publish", "complete")],
)
def test_immutable_record_reports_the_observed_effect_of_os_failures(
    tmp_path: Path, stage: str, effect: str
) -> None:
    def fail_at_stage(actual: str, path: Path) -> None:
        del path
        if actual == stage:
            raise OSError(28, "simulated quota exhaustion")

    with pytest.raises(FrameworkFailure) as failure:
        _repository(tmp_path, fault_injector=fail_at_stage).create(
            _decision(_project()), context=_context()
        )

    assert failure.value.code == "storage.quota-exceeded"
    assert failure.value.error.error.effect == effect


def test_lifecycle_journal_recovers_only_an_interrupted_final_line(
    tmp_path: Path,
) -> None:
    active = tmp_path / ".research"
    journal = FileLifecycleJournal(
        active, "runs", type(_run_event(1, "frozen")), project_run_state
    )
    first = _run_event(1, "frozen")
    second = _run_event(2, "staged")
    journal.append(
        "run-1", first, context=_context("event-1", operation="run.transition")
    )
    path = active / "journals" / "runs" / "run-1.jsonl"
    with path.open("ab") as stream:
        stream.write(b'{"interrupted":')

    history = journal.append(
        "run-1", second, context=_context("event-2", operation="run.transition")
    )

    assert history == (first, second)
    assert path.read_bytes().count(b"\n") == 2
    assert journal.read("run-1", context=_context(operation="run.read")) == history


def test_lifecycle_journal_rejects_idempotency_payload_conflicts(
    tmp_path: Path,
) -> None:
    journal = FileLifecycleJournal(
        tmp_path / ".research",
        "runs",
        type(_run_event(1, "frozen")),
        project_run_state,
    )
    first = _run_event(1, "frozen", idempotency_key="same-key")
    journal.append("run-1", first, context=_context(operation="run.transition"))

    with pytest.raises(FrameworkFailure) as failure:
        journal.append(
            "run-1",
            _run_event(1, "frozen", idempotency_key="same-key", seconds=20),
            context=_context(operation="run.transition"),
        )

    assert failure.value.code == "conflict.idempotency"


def test_attempt_ordinals_are_contiguous_under_concurrency_and_restart(
    tmp_path: Path,
) -> None:
    active = tmp_path / ".research"
    repository = FileAttemptOrdinalRepository(active)
    run_id = DOMAIN_TEST_VALUES.run_ids[0]

    def reserve(index: int) -> tuple[str, int]:
        key = f"attempt-{index}"
        ordinal = repository.reserve(
            run_id,
            REQUEST_DIGEST,
            context=_context(key, operation="attempt.reserve"),
        ).ordinal
        return key, ordinal

    with ThreadPoolExecutor(max_workers=8) as pool:
        reservations = dict(pool.map(reserve, range(1, 17)))

    assert sorted(reservations.values()) == list(range(1, 17))
    restarted = FileAttemptOrdinalRepository(active)
    assert (
        restarted.reserve(
            run_id,
            REQUEST_DIGEST,
            context=_context("attempt-4", operation="attempt.reserve"),
        ).ordinal
        == reservations["attempt-4"]
    )


def test_idempotency_reservation_replays_result_and_rejects_changed_request(
    tmp_path: Path,
) -> None:
    repository = FileIdempotencyRepository(tmp_path / ".research")
    context = _context(operation="run.create")
    reserved = repository.reserve(REQUEST_DIGEST, context=context)
    result = _decision(_project()).exact_ref()
    completed = repository.complete(reserved, result, context=context)

    assert repository.reserve(REQUEST_DIGEST, context=context) == completed
    assert (
        FileIdempotencyRepository(tmp_path / ".research").read(context=context)
        == completed
    )
    with pytest.raises(FrameworkFailure) as failure:
        repository.reserve("sha256:" + "b" * 64, context=context)
    assert failure.value.code == "conflict.idempotency"


def test_finalization_steps_survive_interruption_as_bounded_json(
    tmp_path: Path,
) -> None:
    active = tmp_path / ".research"
    context = _context(operation="record.finalize")
    journal = FileFinalizationJournal(active)
    reserved = journal.reserve(REQUEST_DIGEST, context=context)
    checkpoint = journal.record_step(
        reserved,
        "record.published",
        payload='{"record":"exact"}',
        context=context,
    )

    recovered = FileFinalizationJournal(active).read(context=context)

    assert recovered == checkpoint
    assert recovered is not None
    assert recovered.state == "in-progress"
    assert recovered.completed_steps == ("record.published",)
    assert recovered.payload_for("record.published") == '{"record":"exact"}'
    finalization_files = list((active / "finalization").iterdir())
    assert [path.suffix for path in finalization_files] == [".json"]

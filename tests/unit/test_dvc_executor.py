"""Deterministic DVC identity, process-outcome, and interruption contracts."""

import json
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from agentic_researcher.adapters.dvc import (
    DvcCommandFactory,
    DvcCommandRunner,
    DvcProcessExecutor,
)
from agentic_researcher.adapters.dvc.inventory import ExperimentRevision, revisions
from agentic_researcher.adapters.dvc.output import (
    DvcOutputError,
    decode_json_array,
    decode_json_object,
)
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileIdempotencyRepository,
)
from agentic_researcher.domain import (
    ExecutableBinding,
    IdentityValue,
    raw_octets_digest,
)
from agentic_researcher.ports import FrameworkFailure, framework_failure
from tests.contract.test_dvc_commands import (
    _admission,
    _CancelAfterLaunch,
    _context,
    _executable,
    _Launcher,
    _Logs,
    _NeverCancelled,
    _Process,
)
from tests.contract.test_dvc_repository_state import (
    planning_setup as existing_planning_setup,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import _local_project, _local_run

planning_setup = existing_planning_setup
BASELINE = "1" * 40
REVISION = "2" * 40


def _inventory_payload(*, name="attempt-1", oid=REVISION, error=None, active=None):
    row = {
        "rev": oid,
        "name": name,
        "data": {"rev": oid, "params": {}},
        "error": error,
        "experiments": None,
    }
    return [
        {"rev": "workspace"},
        {
            "rev": BASELINE,
            "data": {"rev": BASELINE},
            "error": None,
            "experiments": [{"name": name, "executor": active, "revs": [row]}],
        },
    ]


def test_inventory_is_the_reference_array_not_an_object():
    parsed = revisions(
        decode_json_array(json.dumps(_inventory_payload()).encode()), BASELINE
    )
    assert parsed[0].oid == REVISION
    assert parsed[0].name == "attempt-1"
    assert not parsed[0].active
    assert revisions(
        decode_json_array(
            json.dumps(_inventory_payload(active={"status": "Running"})).encode()
        ),
        BASELINE,
    )[0].active


@pytest.mark.parametrize(
    "mutation",
    [
        "root",
        "baseline",
        "short",
        "error",
        "data-revision",
        "duplicate",
        "name",
        "checkpoints",
    ],
)
def test_required_inventory_identity_facts_fail_closed(mutation):
    payload = _inventory_payload()
    group = payload[1]["experiments"][0]
    row = group["revs"][0]
    if mutation == "root":
        payload = {}
    elif mutation == "baseline":
        payload[1]["rev"] = "3" * 40
    elif mutation == "short":
        row["rev"] = "2222222"
    elif mutation == "error":
        row["error"] = {"type": "Missing"}
    elif mutation == "data-revision":
        row["data"]["rev"] = "3" * 40
    elif mutation == "duplicate":
        payload[1]["experiments"].append(group)
    elif mutation == "name":
        group["name"] = "other"
    elif mutation == "checkpoints":
        group["revs"].append(row)
    with pytest.raises(DvcOutputError):
        revisions(decode_json_array(json.dumps(payload).encode()), BASELINE)


class _Git:
    def __init__(self, root):
        self.root = root
        self.paths = sorted(
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
            and path.relative_to(root).parts[0] not in {".research", "results"}
        )

    def run(self, operation, **kwargs):
        if operation in {"tracked", "revision-paths"}:
            return ("\x00".join(self.paths) + "\x00").encode()
        if operation == "index-state":
            return "".join(
                f"100644 {BASELINE} 0\t{path}\x00" for path in self.paths
            ).encode()
        if operation in {"untracked", "workspace-diff"}:
            return b""
        if operation == "baseline":
            return (BASELINE + "\n").encode()
        if operation == "revision-type":
            return b"commit\n"
        if operation == "revision-file":
            return (self.root / kwargs["path"]).read_bytes()
        raise AssertionError(operation)


class _ExperimentGit(_Git):
    def __init__(self, root, *, unexpected: str | None = None):
        super().__init__(root)
        self.unexpected = unexpected

    def run(self, operation, **kwargs):
        if operation == "workspace-diff":
            paths = ["dvc.lock", "params.toml"]
            if self.unexpected is not None:
                paths.append(self.unexpected)
            return ("\x00".join(paths) + "\x00").encode()
        if operation == "revision-paths":
            paths = [*self.paths, "dvc.lock"]
            if self.unexpected is not None:
                paths.append(self.unexpected)
            return ("\x00".join(paths) + "\x00").encode()
        return super().run(operation, **kwargs)


class _FaultJournal:
    def __init__(self, delegate, step, *, after=True):
        self.delegate, self.step, self.after = delegate, step, after
        self.failed = False

    def __getattr__(self, name):
        return getattr(self.delegate, name)

    def record_step(self, reservation, step, **kwargs):
        if step == self.step and not self.failed:
            self.failed = True
            if self.after:
                self.delegate.record_step(reservation, step, **kwargs)
            raise framework_failure(
                "storage.write-failed",
                "Injected DVC checkpoint interruption.",
                context=kwargs["context"],
                retry="unknown",
                effect="partial",
            )
        return self.delegate.record_step(reservation, step, **kwargs)


def _executor(
    root,
    planning,
    plan,
    resolver,
    process,
    *,
    journal=None,
    inventory_mode="normal",
    monotonic=None,
    frozen_run=None,
    git=None,
):
    launcher = _Launcher(process)
    executor = DvcProcessExecutor(
        planning=planning,
        planning_context=plan.context,
        journal=journal
        or FileIdempotencyRepository(
            root / ".research", state_directory="dvc-execution"
        ),
        resolver=resolver,
        admission=planning._admission,
        logs=lambda _command: _Logs(),
        git=git or _Git(root),
        runner=DvcCommandRunner(
            launcher=launcher,
            monotonic=monotonic or (lambda: 0),
            sleeper=lambda _: None,
        ),
    )
    run = frozen_run or plan.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    report = planning._admission
    prepared = executor.prepare(
        plan.context.project,
        run,
        executor_id="dvc",
        executable=ExecutableBinding(
            id="dvc",
            path=str(report.executable.physical_path),
            identity=IdentityValue(
                kind="raw-file-sha256", value=report.executable.content_digest
            ),
        ),
        context=_context(),
    )
    _, name = executor._command(prepared, _context())
    data = decode_json_object(
        b'{"params":{"params.toml":{"data":{"simulation":{"step_size":0.05}}}}}'
    )

    def inventory(_run, _context, **_kwargs):
        if not launcher.calls or inventory_mode == "missing":
            return ()
        revision = ExperimentRevision(
            REVISION,
            name if inventory_mode != "wrong-name" else "other",
            inventory_mode == "active",
            data,
        )
        return (
            (revision, replace(revision, oid="3" * 40))
            if inventory_mode == "multiple"
            else (revision,)
        )

    executor._inventory = inventory
    return executor, prepared, launcher


def _execute(
    executor, prepared, resolver, *, cancellation=None, submitted=None, started=None
):
    working = resolver.authorize(
        ".", "read", expected_kind="directory", context=_context()
    )
    return executor.execute(
        prepared=prepared,
        resolver=resolver,
        working_directory=working,
        confined_paths=(),
        logs=_Logs(),
        cancellation=cancellation or _NeverCancelled(),
        on_submitted=submitted or (lambda: None),
        on_started=started or (lambda _: None),
        context=_context(),
    )


@pytest.mark.parametrize(
    "step",
    [
        "dvc.before",
        "dvc.submitted",
        "dvc.process",
        "dvc.command",
        "dvc.revision",
        "dvc.outcome",
    ],
)
@pytest.mark.parametrize("after", [False, True])
def test_all_adapter_checkpoint_boundaries_never_resubmit(planning_setup, step, after):
    root, planning, plan, _ = planning_setup
    journal = _FaultJournal(
        FileIdempotencyRepository(root / ".research", state_directory="dvc-execution"),
        step,
        after=after,
    )
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process(), journal=journal
        )
        with pytest.raises(FrameworkFailure):
            _execute(executor, prepared, resolver)
        before_count = len(launcher.calls)
        # A fresh adapter object, same durable journals and inventory facts.
        fresh, fresh_prepared, _ = _executor(
            root,
            planning,
            plan,
            resolver,
            _Process(),
            journal=journal,
            frozen_run=prepared.run,
        )
        fresh._inventory = executor._inventory
        if executor.submission_recorded(context=_context()):
            recovered = fresh.reconcile(
                prepared=fresh_prepared, resolver=resolver, context=_context()
            )
            assert recovered.state == (
                "succeeded"
                if step in {"dvc.revision", "dvc.outcome"}
                or (step == "dvc.command" and after)
                else "lost"
            )
            assert len(launcher.calls) == before_count
            assert _execute(executor, prepared, resolver) == recovered
        else:
            recovered = _execute(executor, prepared, resolver)
            assert recovered.state == "succeeded"
            assert len(launcher.calls) == 1


@pytest.mark.parametrize("mode", ["multiple", "wrong-name", "active"])
def test_unresolved_inventory_blocks_with_unknown_effect_and_no_retry(
    planning_setup, mode
):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process(), inventory_mode=mode
        )
        with pytest.raises(FrameworkFailure) as caught:
            _execute(executor, prepared, resolver)
        assert caught.value.error.error.effect == "unknown"
        with pytest.raises(FrameworkFailure):
            executor.reconcile(prepared=prepared, resolver=resolver, context=_context())
        assert len(launcher.calls) == 1


@pytest.mark.parametrize("state", ["failed", "cancelled", "timed-out", "missing"])
def test_unsuccessful_process_facts_remain_distinct(planning_setup, state):
    root, planning, plan, _ = planning_setup
    process = _Process(
        returncode=7 if state == "failed" else 0,
        running=state in {"cancelled", "timed-out"},
    )
    ticks = iter((0, 0, 100))
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root,
            planning,
            plan,
            resolver,
            process,
            inventory_mode="missing",
            monotonic=(lambda: next(ticks)) if state == "timed-out" else None,
        )
        outcome = _execute(
            executor,
            prepared,
            resolver,
            cancellation=_CancelAfterLaunch() if state == "cancelled" else None,
        )
        assert (
            outcome.state
            == {
                "failed": "failed",
                "cancelled": "cancelled",
                "timed-out": "failed",
                "missing": "lost",
            }[state]
        )
        assert (
            outcome.termination.kind
            == {
                "failed": "exit-status",
                "cancelled": "cancelled",
                "timed-out": "timeout",
                "missing": "lost",
            }[state]
        )
        assert len(launcher.calls) == 1
        if state in {"cancelled", "timed-out"}:
            assert process.terminated and process.wait_calls


@pytest.mark.parametrize(
    "path", ["programs/finite_difference.py", "dvc.yaml", ".dvc/config", "project.toml"]
)
def test_post_submission_unexpected_metadata_drift_is_not_finalized(
    planning_setup, path
):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process()
        )

        def changed(_process):
            target = root / path
            target.write_bytes(target.read_bytes() + b"\n")

        with pytest.raises(FrameworkFailure) as caught:
            _execute(executor, prepared, resolver, started=changed)
        assert caught.value.code == "conflict.concurrent-change"
        assert caught.value.error.error.effect == "unknown"
        assert len(launcher.calls) == 1


def test_new_lock_and_declared_parameter_revision_differences_are_allowed(
    planning_setup,
):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root,
            planning,
            plan,
            resolver,
            _Process(),
            git=_ExperimentGit(root),
        )

        outcome = _execute(executor, prepared, resolver)

        assert outcome.state == "succeeded"
        assert len(launcher.calls) == 1


def test_unexpected_experiment_revision_difference_is_not_finalized(planning_setup):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root,
            planning,
            plan,
            resolver,
            _Process(),
            git=_ExperimentGit(root, unexpected="unexpected.txt"),
        )

        with pytest.raises(FrameworkFailure) as caught:
            _execute(executor, prepared, resolver)

        assert caught.value.code == "conflict.concurrent-change"
        assert caught.value.error.error.effect == "unknown"
        assert len(launcher.calls) == 1


def test_recorded_live_process_is_not_mistaken_for_lost(planning_setup, monkeypatch):
    root, planning, plan, _ = planning_setup
    monkeypatch.setattr(
        "agentic_researcher.adapters.dvc.executor._process_token",
        lambda pid: "boot:start-time",
    )
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process()
        )
        with pytest.raises(FrameworkFailure) as caught:
            _execute(executor, prepared, resolver)
        assert caught.value.code == "state.not-ready"
        assert len(launcher.calls) == 1


def test_pre_submission_drift_never_launches(planning_setup):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process()
        )
        path = root / "data/analytic-reference.json"
        path.write_bytes(b"changed input")
        with pytest.raises(FrameworkFailure) as caught:
            _execute(executor, prepared, resolver)
        assert caught.value.code == "reference.stale"
        assert caught.value.error.error.effect == "none"
        assert not launcher.calls


def test_pre_launch_cancellation_does_not_invent_pid_or_revision(planning_setup):
    root, planning, plan, _ = planning_setup

    class Cancelled:
        def is_cancelled(self):
            return True

    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, launcher = _executor(
            root, planning, plan, resolver, _Process()
        )
        outcome = _execute(executor, prepared, resolver, cancellation=Cancelled())
        assert outcome.state == "cancelled"
        assert outcome.process is None
        assert not launcher.calls
        assert not any(
            item.id == "dvc-experiment-revision" for item in outcome.identities
        )
        invocation = next(
            item for item in outcome.identities if item.id == "dvc-invocation"
        )
        assert (
            json.loads(invocation.identity.value)["execution_or_cache_restore"]
            == "unavailable"
        )


def test_dvc_executor_never_accepts_argv_or_unavailable_required_capabilities(
    planning_setup,
):
    root, planning, plan, _ = planning_setup
    with AnchoredPathResolver(
        root, plan.context.project, context=_context()
    ) as resolver:
        executor, prepared, _ = _executor(root, planning, plan, resolver, _Process())
        executable = ExecutableBinding(
            id="dvc",
            path=prepared.executable_path,
            identity=prepared.executable_identity.identity,
        )
        argv_run = _local_run(_local_project())
        with pytest.raises(FrameworkFailure) as caught:
            executor.prepare(
                plan.context.project,
                argv_run,
                executor_id="dvc",
                executable=executable,
                context=_context(),
            )
        assert caught.value.code == "capability.unsupported"
        executor.inspect = lambda: tuple(
            item.model_copy(update={"level": "unavailable"})
            if item.capability == "wall-timeout"
            else item
            for item in prepared.capabilities
        )
        with pytest.raises(FrameworkFailure) as caught:
            executor.prepare(
                plan.context.project,
                prepared.run,
                executor_id="dvc",
                executable=executable,
                context=_context(),
            )
        assert caught.value.code == "capability.unavailable"


@pytest.mark.parametrize("cancel", [False, True])
def test_real_control_process_timeout_and_cancellation_stop_stage_children(
    tmp_path, cancel
):
    executable = _executable(tmp_path)
    marker = tmp_path / "child-ready"
    executable.physical_path.write_text(
        f"#!{sys.executable}\n"
        "import subprocess, sys, time, pathlib\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "print(child.pid, flush=True)\n"
        f"pathlib.Path({str(marker)!r}).touch()\n"
        "time.sleep(30)\n"
    )
    executable = replace(
        executable,
        content_digest=raw_octets_digest(executable.physical_path.read_bytes()),
    )
    admission = _admission(executable)

    class Cancellation:
        def is_cancelled(self):
            return cancel and marker.exists()

    logs = _Logs()
    started = time.monotonic()
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        working = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        result = DvcCommandRunner(termination_grace_seconds=0.1).run(
            DvcCommandFactory.experiment_run(
                attempt_name="process-fixture", parameters=(), target="solve"
            ),
            executable=executable,
            admission=admission,
            resolver=resolver,
            working_directory=working,
            logs=logs,
            cancellation=Cancellation(),
            timeout_seconds=1.0,
            context=_context(),
        )
    assert time.monotonic() - started < 5
    assert result.state == ("cancelled" if cancel else "timed-out")
    assert logs.closed
    child_pid = int(result.stdout_bytes.strip())
    child_stat = Path(f"/proc/{child_pid}/stat")

    def child_is_running():
        try:
            state = child_stat.read_text().rsplit(")", 1)[1].split()[0]
        except FileNotFoundError:
            return False
        return state != "Z"

    deadline = time.monotonic() + 1
    while child_is_running() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not child_is_running()

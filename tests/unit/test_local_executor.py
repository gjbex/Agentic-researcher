"""Acceptance tests for the shell-free local process adapter."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.adapters.local import (
    LocalProcessExecutor,
    NeverCancelled,
    SubprocessLauncher,
)
from agentic_researcher.application import AttemptWorkspaceManager
from agentic_researcher.domain import (
    ExecutableBinding,
    FilesystemBinding,
    IdentityValue,
    NamedIdentity,
    ProjectSpec,
    Run,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import _local_project, _local_run


def _context() -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000097",
        operation="execution.local",
        idempotency_key="local-execution-1",
        reconciliation_operation="execution.reconcile",
    )


def _file_identity(path: Path) -> IdentityValue:
    path = path.resolve(strict=True)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return IdentityValue(kind="raw-file-sha256", value=f"sha256:{digest}")


def _python_identity() -> IdentityValue:
    return _file_identity(Path(sys.executable))


def _binding() -> ExecutableBinding:
    return ExecutableBinding(
        id="python", path=sys.executable, identity=_python_identity()
    )


def _run(
    project: ProjectSpec,
    script: str,
    *arguments: str,
    environment: tuple[tuple[str, str, str], ...] = (),
    wall_time_seconds: int = 60,
) -> Run:
    data = _local_run(project).model_dump(mode="json")
    data["execution"]["argv"] = ["python", script, *arguments]
    data["execution"]["environment"] = [
        {"name": name, "value": value, "impact": impact}
        for name, value, impact in environment
    ]
    data["resources"]["wall_time_seconds"] = wall_time_seconds
    data["dependency_identities"].append(
        {
            "id": "bound-program",
            "identity": _python_identity().model_dump(mode="json"),
        }
    )
    experiment_ref = data["experiment_spec"]
    data["value_origins"].extend(
        {
            "category": "environment",
            "name": name,
            "source": "experiment",
            "field_path": f"/execution/environment/{name}",
            "explicit": True,
            "source_reference": experiment_ref,
        }
        for name, _value, _impact in environment
    )
    return Run.model_validate(data)


def _write_script(root: Path, name: str, source: str) -> str:
    path = root / name
    path.write_text(source, encoding="utf-8")
    return name


def _execute(
    root: Path,
    project: ProjectSpec,
    run: Run,
    executor: LocalProcessExecutor,
    *,
    cancellation=None,
):
    events: list[object] = []
    context = _context()
    with AnchoredPathResolver(root, project, context=context) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(
            run, DOMAIN_TEST_VALUES.attempt_ids[0], context=context
        )
        logs = manager.open_logs(work_area, context=context)
        outputs = tuple(
            resolver.authorize(
                output.path,
                "results",
                expected_kind="file",
                create_parents=True,
                context=context,
            )
            for output in run.expected_outputs
        )
        working_directory = resolver.authorize(
            run.execution.working_directory,
            "read",
            expected_kind="directory",
            context=context,
        )
        prepared = executor.prepare(
            project,
            run,
            executor_id="local",
            executable=_binding(),
            context=context,
        )
        outcome = executor.execute(
            prepared=prepared,
            resolver=resolver,
            working_directory=working_directory,
            confined_paths=outputs,
            logs=logs,
            cancellation=cancellation or NeverCancelled(),
            on_submitted=lambda: events.append("submitted"),
            on_started=lambda process: events.append(process),
            context=context,
        )
    return outcome, work_area, prepared, events


class _RecordingLauncher:
    def __init__(self) -> None:
        self.argv: tuple[str, ...] | None = None
        self.environment: dict[str, str] | None = None
        self._delegate = SubprocessLauncher()

    def launch(self, argv, **kwargs):
        self.argv = argv
        self.environment = dict(kwargs["environment"])
        return self._delegate.launch(argv, **kwargs)


def test_exact_argv_filtered_environment_and_byte_exact_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _local_project()
    arguments = ("two words", "*", "$HOME", "; echo not-a-command")
    script = _write_script(
        tmp_path,
        "capture.py",
        """import json, os, pathlib, sys
pathlib.Path('results').mkdir(exist_ok=True)
pathlib.Path('results/result.json').write_text(json.dumps({
    'arguments': sys.argv[1:],
    'safe': os.environ.get('SAFE_VALUE'),
    'ambient_present': 'AMBIENT_SECRET' in os.environ,
    'names': sorted(os.environ),
}), encoding='utf-8')
sys.stdout.buffer.write(b'stdout\\x00bytes\\n')
sys.stderr.buffer.write(b'stderr\\xffbytes\\n')
""",
    )
    run = _run(
        project,
        script,
        *arguments,
        environment=(("SAFE_VALUE", "declared-value", "correctness"),),
    )
    monkeypatch.setenv("AMBIENT_SECRET", "must-not-leak")
    launcher = _RecordingLauncher()

    outcome, work_area, prepared, events = _execute(
        tmp_path, project, run, LocalProcessExecutor(launcher=launcher)
    )

    assert outcome.state == "succeeded"
    assert outcome.exit_status == 0
    assert launcher.argv == run.execution.argv
    assert launcher.environment is not None
    assert launcher.environment["SAFE_VALUE"] == "declared-value"
    assert "AMBIENT_SECRET" not in launcher.environment
    result = json.loads((tmp_path / "results/result.json").read_text())
    assert result["arguments"] == list(arguments)
    assert result["safe"] == "declared-value"
    assert result["ambient_present"] is False
    assert (tmp_path / work_area.stdout_path).read_bytes() == b"stdout\x00bytes\n"
    assert (tmp_path / work_area.stderr_path).read_bytes() == b"stderr\xffbytes\n"
    assert events[0] == "submitted"
    assert events[1].pid == outcome.process.pid
    assert "declared-value" not in json.dumps(
        [item.model_dump(mode="json") for item in outcome.environment]
    )
    assert prepared.argv == run.execution.argv
    execution_context = outcome.execution_context(
        resolver=NamedIdentity(
            id="local-path-resolver",
            identity=IdentityValue(kind="implementation", value="posix-dirfd-v1"),
        ),
        bindings=(
            FilesystemBinding(
                kind="project-root",
                logical_root=".",
                physical_root=str(tmp_path),
            ),
        ),
        captured_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    assert execution_context.child_filesystem_sandbox == "not-sandboxed"
    assert execution_context.process == outcome.process


def test_nonzero_exit_status_is_a_terminal_process_fact(tmp_path: Path) -> None:
    project = _local_project()
    script = _write_script(
        tmp_path,
        "fail.py",
        "import sys; sys.stderr.buffer.write(b'failure\\n'); raise SystemExit(7)\n",
    )
    outcome, work_area, _prepared, events = _execute(
        tmp_path, project, _run(project, script), LocalProcessExecutor()
    )

    assert outcome.state == "failed"
    assert outcome.exit_status == 7
    assert outcome.termination.kind == "exit-status"
    assert (tmp_path / work_area.stderr_path).read_bytes() == b"failure\n"
    assert len(events) == 2


def test_signal_termination_is_distinct_from_an_exit_status(tmp_path: Path) -> None:
    project = _local_project()
    script = _write_script(
        tmp_path,
        "terminate_by_signal.py",
        "import os, signal\nos.kill(os.getpid(), signal.SIGTERM)\n",
    )
    outcome, _work_area, _prepared, _events = _execute(
        tmp_path, project, _run(project, script), LocalProcessExecutor()
    )

    assert outcome.state == "failed"
    assert outcome.exit_status == -15
    assert outcome.termination.kind == "signal"


class _CancelAfterPolls:
    def __init__(self, polls: int) -> None:
        self._remaining = polls

    def is_cancelled(self) -> bool:
        self._remaining -= 1
        return self._remaining <= 0


def test_cancellation_terminates_and_reaps_child(tmp_path: Path) -> None:
    project = _local_project()
    script = _write_script(tmp_path, "sleep.py", "import time; time.sleep(30)\n")
    outcome, work_area, _prepared, _events = _execute(
        tmp_path,
        project,
        _run(project, script),
        LocalProcessExecutor(termination_grace_seconds=0.05),
        cancellation=_CancelAfterPolls(3),
    )

    assert outcome.state == "cancelled"
    assert outcome.termination.kind == "cancelled"
    assert outcome.exit_status is not None
    assert (tmp_path / work_area.stdout_path).is_file()


def test_wall_timeout_escalates_when_child_ignores_termination(tmp_path: Path) -> None:
    project = _local_project()
    script = _write_script(
        tmp_path,
        "ignore.py",
        "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(30)\n",
    )
    outcome, _work_area, _prepared, _events = _execute(
        tmp_path,
        project,
        _run(project, script, wall_time_seconds=1),
        LocalProcessExecutor(termination_grace_seconds=0.05),
    )

    assert outcome.state == "failed"
    assert outcome.termination.kind == "timeout"
    assert "forced" in outcome.termination.message
    assert outcome.exit_status is not None


@pytest.mark.skipif(
    sys.platform != "linux",
    reason="Uses /proc to distinguish reaped/killed descendants",
)
@pytest.mark.parametrize("stop", ["timeout", "cancelled"])
def test_stopping_parent_also_kills_its_surviving_process_group(
    tmp_path: Path, stop: str
) -> None:
    project = _local_project()
    child = _write_script(
        tmp_path,
        "descendant.py",
        "import os, signal, time\nfrom pathlib import Path\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "Path('descendant.pid').write_text(str(os.getpid()))\n"
        "time.sleep(30)\nPath('escaped-output').write_text('still running')\n",
    )
    parent = _write_script(
        tmp_path,
        "parent.py",
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {child!r}])\n"
        "time.sleep(30)\n",
    )

    class CancelWhenReady:
        def is_cancelled(self):
            return (tmp_path / "descendant.pid").exists()

    try:
        outcome, *_ = _execute(
            tmp_path,
            project,
            _run(project, parent, wall_time_seconds=1 if stop == "timeout" else 60),
            LocalProcessExecutor(termination_grace_seconds=0.05),
            cancellation=CancelWhenReady() if stop == "cancelled" else NeverCancelled(),
        )
        assert outcome.termination.kind == stop
        pid = int((tmp_path / "descendant.pid").read_text())
        # SIGKILL completion may lag signal delivery briefly. A zombie cannot
        # execute or write; its reaping belongs to the OS's orphan adopter.
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            status = Path(f"/proc/{pid}/stat")
            if not status.exists() or status.read_text().split(") ", 1)[1][0] == "Z":
                break
            time.sleep(0.01)
        else:
            pytest.fail("Descendant remained executable after parent termination")
        assert not (tmp_path / "escaped-output").exists()
    finally:
        pid_path = tmp_path / "descendant.pid"
        if pid_path.exists():
            try:
                os.kill(int(pid_path.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass


class _FailingLauncher:
    def launch(self, _argv, **_kwargs):
        raise OSError("injected launch failure")


class _LostProcess:
    pid = 4242
    returncode = None

    def poll(self):
        raise OSError("injected status loss")

    def wait(self, timeout=None):
        self.returncode = -15
        return self.returncode

    def terminate(self):
        return None

    def kill(self):
        return None


class _LostProcessLauncher:
    def launch(self, _argv, **_kwargs):
        return _LostProcess()


def test_launch_failure_is_returned_after_submission_without_a_pid(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = _write_script(tmp_path, "unused.py", "raise AssertionError\n")
    outcome, work_area, _prepared, events = _execute(
        tmp_path,
        project,
        _run(project, script),
        LocalProcessExecutor(launcher=_FailingLauncher()),
    )

    assert outcome.state == "failed"
    assert outcome.termination.kind == "executor-error"
    assert outcome.process is None
    assert events == ["submitted"]
    assert (tmp_path / work_area.stdout_path).read_bytes() == b""
    assert (tmp_path / work_area.stderr_path).read_bytes() == b""


def test_process_status_loss_is_distinct_and_preserves_process_identity(
    tmp_path: Path,
) -> None:
    project = _local_project()
    script = _write_script(tmp_path, "unused.py", "raise AssertionError\n")
    outcome, work_area, _prepared, events = _execute(
        tmp_path,
        project,
        _run(project, script),
        LocalProcessExecutor(launcher=_LostProcessLauncher()),
    )

    assert outcome.state == "lost"
    assert outcome.exit_status is None
    assert outcome.termination.kind == "lost"
    assert outcome.process.pid == 4242
    assert len(events) == 2
    assert (tmp_path / work_area.stdout_path).read_bytes() == b""
    assert (tmp_path / work_area.stderr_path).read_bytes() == b""


@pytest.mark.parametrize(
    "shell_argv",
    [
        ("sh", "-c", "echo should-never-run"),
        ("bash", "-ec", "echo should-never-run"),
        ("bash", "--command", "echo should-never-run"),
    ],
)
def test_dvc_run_and_shell_evaluation_are_not_admitted(
    tmp_path: Path, shell_argv: tuple[str, ...]
) -> None:
    project = _local_project()
    executor = LocalProcessExecutor()
    context = _context()
    dvc_data = _local_run(project).model_dump(mode="json")
    dvc_data["execution"] = {
        "kind": "dvc-stage",
        "target": "simulate",
        "working_directory": ".",
        "parameter_overrides": [],
        "environment": [],
    }
    dvc_data["value_origins"] = [
        item for item in dvc_data["value_origins"] if item["category"] != "execution"
    ] + [
        {
            "category": "execution",
            "name": name,
            "source": "experiment",
            "field_path": f"/execution/{name}",
            "explicit": True,
            "source_reference": dvc_data["experiment_spec"],
        }
        for name in ("kind", "target", "working_directory")
    ]
    dvc_run = Run.model_validate(dvc_data)
    with pytest.raises(FrameworkFailure, match="direct argv") as caught:
        executor.prepare(
            project,
            dvc_run,
            executor_id="local",
            executable=_binding(),
            context=context,
        )
    assert caught.value.code == "capability.unsupported"

    shell_run = _run(project, *shell_argv[1:])
    shell_data = shell_run.model_dump(mode="json")
    shell_data["execution"]["argv"] = list(shell_argv)
    shell_data["dependency_identities"][-1]["identity"] = _python_identity().model_dump(
        mode="json"
    )
    shell_run = Run.model_validate(shell_data)
    shell_binding = ExecutableBinding(
        id=shell_argv[0], path=sys.executable, identity=_python_identity()
    )
    with pytest.raises(FrameworkFailure, match="Shell command") as caught:
        executor.prepare(
            project,
            shell_run,
            executor_id="local",
            executable=shell_binding,
            context=context,
        )
    assert caught.value.code == "capability.unsupported"


def test_unavailable_required_sandbox_blocks_before_launch(tmp_path: Path) -> None:
    data = _local_project().model_dump(mode="json")
    local = next(item for item in data["executors"] if item["id"] == "local")
    local["required_capabilities"].append("process-filesystem-sandbox")
    project = ProjectSpec.model_validate(data)
    run = _run(project, _write_script(tmp_path, "unused.py", "pass\n"))

    with pytest.raises(FrameworkFailure, match="required by Project") as caught:
        LocalProcessExecutor().prepare(
            project,
            run,
            executor_id="local",
            executable=_binding(),
            context=_context(),
        )
    assert caught.value.code == "capability.unavailable"


def test_prepared_executable_identity_is_rechecked_before_submission(
    tmp_path: Path,
) -> None:
    executable = tmp_path / "bound-python"
    shutil.copyfile(Path(sys.executable).resolve(strict=True), executable)
    executable.chmod(0o700)
    identity = _file_identity(executable)
    project = _local_project()
    run_data = _run(
        project, _write_script(tmp_path, "unused.py", "raise AssertionError\n")
    ).model_dump(mode="json")
    run_data["dependency_identities"][-1]["identity"] = identity.model_dump(mode="json")
    run = Run.model_validate(run_data)
    binding = ExecutableBinding(id="python", path=str(executable), identity=identity)
    executor = LocalProcessExecutor()
    context = _context()
    prepared = executor.prepare(
        project,
        run,
        executor_id="local",
        executable=binding,
        context=context,
    )
    executable.write_bytes(b"changed after preparation")
    events: list[object] = []

    with AnchoredPathResolver(tmp_path, project, context=context) as resolver:
        manager = AttemptWorkspaceManager(project, resolver)
        work_area = manager.allocate(
            run, DOMAIN_TEST_VALUES.attempt_ids[0], context=context
        )
        logs = manager.open_logs(work_area, context=context)
        working_directory = resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        with pytest.raises(
            FrameworkFailure, match="changed before process launch"
        ) as caught:
            executor.execute(
                prepared=prepared,
                resolver=resolver,
                working_directory=working_directory,
                confined_paths=(),
                logs=logs,
                cancellation=NeverCancelled(),
                on_submitted=lambda: events.append("submitted"),
                on_started=lambda process: events.append(process),
                context=context,
            )

    assert caught.value.code == "capability.incompatible"
    assert events == []
    assert (tmp_path / work_area.stdout_path).read_bytes() == b""


def test_enforcement_report_is_complete_and_unsandboxed() -> None:
    reports = LocalProcessExecutor().inspect()
    levels = {item.capability: item.level for item in reports}

    assert len(levels) == 8
    assert levels["framework-path-confinement"] == "enforced"
    assert levels["wall-timeout"] == "enforced"
    assert levels["cancellation"] == "enforced"
    assert levels["cpu-limit"] == "unavailable"
    assert levels["memory-limit"] == "unavailable"
    assert levels["gpu-limit"] == "unavailable"
    assert levels["process-filesystem-sandbox"] == "unavailable"

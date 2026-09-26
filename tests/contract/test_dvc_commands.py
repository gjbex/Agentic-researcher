"""Contract tests for closed DVC argv construction and process execution."""

from __future__ import annotations

import hashlib
import os
import subprocess
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest

from agentic_researcher.adapters.dvc.admission import (
    DVC_ADAPTER_VERSION,
    DVC_REFERENCE_VERSION,
    REQUIRED_DVC_CAPABILITIES,
    DvcAdmissionReport,
    DvcCapabilityReport,
    DvcExecutableIdentity,
    assess_dvc_version,
)
from agentic_researcher.adapters.dvc.commands import (
    DVC_CAPABILITY_SPECS,
    DvcCommand,
    DvcCommandFactory,
    DvcParameterOverride,
)
from agentic_researcher.adapters.dvc.output import MAX_TEXT_BYTES, DvcJsonObject
from agentic_researcher.adapters.dvc.runner import (
    DvcCommandRunner,
    SubprocessDvcLauncher,
)
from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.ports import FrameworkFailure, OperationContext
from agentic_researcher.ports.dvc import DvcPort
from tests.unit.test_artifact_finalization import _local_project

CORRELATION_ID = "00000000-0000-4000-8000-0000000000d3"
LEFT_OID = "1" * 40
RIGHT_OID = "2" * 40


def _context(operation: str = "dvc.command") -> OperationContext:
    return OperationContext(
        correlation_id=CORRELATION_ID,
        operation=operation,
        idempotency_key="dvc-command-1",
        reconciliation_operation="dvc.reconcile",
    )


def _executable(tmp_path: Path) -> DvcExecutableIdentity:
    path = tmp_path / "dvc"
    path.write_bytes(b"stable executable bytes")
    path.chmod(0o755)
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return DvcExecutableIdentity(
        selected_by="explicit",
        selected_path=path,
        physical_path=path,
        content_digest=digest,
    )


def _admission(
    executable: DvcExecutableIdentity, *, compatible: bool = True
) -> DvcAdmissionReport:
    version = DVC_REFERENCE_VERSION if compatible else "3.68.0"
    capabilities = tuple(
        DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=True,
            detail="available",
        )
        for spec in DVC_CAPABILITY_SPECS
    )
    return DvcAdmissionReport(
        adapter_version=DVC_ADAPTER_VERSION,
        executable=executable,
        version=assess_dvc_version(version),
        runtime_identity=None,
        runtime_detail="unavailable:test",
        capabilities=capabilities,
    )


class _Process:
    def __init__(
        self,
        *,
        stdout: bytes = b"",
        stderr: bytes = b"",
        returncode: int = 0,
        running: bool = False,
    ) -> None:
        self.pid = 4242
        self.stdout = BytesIO(stdout)
        self.stderr = BytesIO(stderr)
        self.returncode = None if running else returncode
        self._final_returncode = returncode
        self.wait_calls = 0
        self.terminated = False
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        del timeout
        self.wait_calls += 1
        if self.returncode is None:
            raise subprocess.TimeoutExpired("dvc", 0)
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


class _Launcher:
    def __init__(self, process: _Process) -> None:
        self.process = process
        self.calls: list[tuple[tuple[str, ...], dict[str, object]]] = []

    def launch(self, argv: tuple[str, ...], **kwargs) -> _Process:
        self.calls.append((argv, kwargs))
        return self.process


class _Logs:
    def __init__(self) -> None:
        self.stdout = BytesIO()
        self.stderr = BytesIO()
        self.stdout_ref = "artifact:stdout"
        self.stderr_ref = "artifact:stderr"
        self.closed = False

    def close(self, *, context: OperationContext) -> None:
        del context
        self.closed = True


class _CancelAfterLaunch:
    def __init__(self) -> None:
        self.calls = 0

    def is_cancelled(self) -> bool:
        self.calls += 1
        return self.calls > 1


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


def _run(
    tmp_path: Path,
    command: DvcCommand,
    process: _Process,
    *,
    admission: DvcAdmissionReport | None = None,
    cancellation=None,
    monotonic=None,
):
    executable = admission.executable if admission else _executable(tmp_path)
    report = admission or _admission(executable)
    launcher = _Launcher(process)
    logs = _Logs()
    project = _local_project()
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        working_directory = resolver.authorize(
            ".",
            "read",
            expected_kind="directory",
            context=_context(),
        )
        runner = DvcCommandRunner(
            launcher=launcher,
            monotonic=monotonic or (lambda: 0.0),
            sleeper=lambda _seconds: None,
            clock=lambda: datetime(2026, 9, 15, tzinfo=UTC),
        )
        result = runner.run(
            command,
            executable=executable,
            admission=report,
            resolver=resolver,
            working_directory=working_directory,
            logs=logs,
            cancellation=cancellation or _NeverCancelled(),
            timeout_seconds=10.0,
            context=_context(),
        )
    return result, launcher, logs


def test_every_admitted_surface_has_one_closed_exact_argv() -> None:
    parameters = (
        DvcParameterOverride(
            parameter_file="params.toml", key="solver.steps", encoded_value="20"
        ),
        DvcParameterOverride(parameter_file=None, key="seed", encoded_value="7"),
    )
    commands = (
        (DvcCommandFactory.initialize(), ("init",)),
        (DvcCommandFactory.add("data/input.csv"), ("add", "data/input.csv")),
        (DvcCommandFactory.repository_root(), ("root",)),
        (
            DvcCommandFactory.stage_list("pipelines/dvc.yaml"),
            ("stage", "list", "--name-only", "--fail", "pipelines/dvc.yaml"),
        ),
        (
            DvcCommandFactory.status("solve"),
            ("status", "--json", "--no-updates", "solve"),
        ),
        (
            DvcCommandFactory.checkout("solve"),
            ("checkout", "--with-deps", "solve"),
        ),
        (
            DvcCommandFactory.pull(remote="test-local", target="solve"),
            ("pull", "--with-deps", "--remote", "test-local", "solve"),
        ),
        (
            DvcCommandFactory.configure_cache(directory="/srv/dvc-cache")[0],
            ("config", "--local", "cache.dir", "/srv/dvc-cache"),
        ),
        (
            DvcCommandFactory.remote_add(name="durable", directory="/srv/dvc-remote"),
            (
                "remote",
                "add",
                "--local",
                "--force",
                "durable",
                "/srv/dvc-remote",
            ),
        ),
        (
            DvcCommandFactory.push(remote="durable", targets=("solve",)),
            ("push", "--remote", "durable", "solve"),
        ),
        (
            DvcCommandFactory.experiment_run(
                attempt_name="attempt-0001", parameters=parameters, target="solve"
            ),
            (
                "exp",
                "run",
                "--name",
                "attempt-0001",
                "--no-hydra",
                "--set-param",
                "params.toml:solver.steps=20",
                "--set-param",
                "seed=7",
                "solve",
            ),
        ),
        (
            DvcCommandFactory.experiment_show(LEFT_OID),
            ("exp", "show", "--json", "--sha", "--rev", LEFT_OID),
        ),
        (
            DvcCommandFactory.experiment_diff(LEFT_OID, RIGHT_OID),
            (
                "exp",
                "diff",
                "--json",
                "--all",
                "--param-deps",
                LEFT_OID,
                RIGHT_OID,
            ),
        ),
        (
            DvcCommandFactory.data_diff(LEFT_OID, RIGHT_OID),
            ("diff", "--json", "--show-hash", LEFT_OID, RIGHT_OID),
        ),
        (
            DvcCommandFactory.retention_branch(
                RIGHT_OID, "agentic-researcher/retained/v1/project/promotion"
            ),
            (
                "exp",
                "branch",
                RIGHT_OID,
                "agentic-researcher/retained/v1/project/promotion",
            ),
        ),
    )

    assert tuple(command.arguments for command, _expected in commands) == tuple(
        expected for _command, expected in commands
    )
    assert (
        tuple(command.required_capabilities[0] for command, _expected in commands)
        == REQUIRED_DVC_CAPABILITIES
    )


def test_application_port_names_every_planned_dvc_operation() -> None:
    methods = {
        name
        for name, value in vars(DvcPort).items()
        if callable(value) and not name.startswith("_")
    }

    assert methods == {
        "inspect_capabilities",
        "snapshot_repository",
        "resolve_stage",
        "materialize_input",
        "status",
        "run_experiment",
        "lookup_experiment",
        "retrieve_metrics",
        "compare",
        "verify_artifact",
        "create_retention_root",
        "verify_retention_root",
    }


def test_command_factory_exposes_no_queue_remove_or_gc_surface() -> None:
    methods = {
        name
        for name in dir(DvcCommandFactory)
        if not name.startswith("_") and callable(getattr(DvcCommandFactory, name))
    }

    assert methods == {
        "version",
        "capability_probe",
        "initialize",
        "add",
        "repository_root",
        "stage_list",
        "status",
        "checkout",
        "pull",
        "configure_cache",
        "remote_add",
        "push",
        "experiment_run",
        "experiment_show",
        "experiment_diff",
        "data_diff",
        "retention_branch",
    }


@pytest.mark.parametrize(
    "factory",
    [
        lambda: DvcCommandFactory.status("--all"),
        lambda: DvcCommandFactory.checkout("solve*"),
        lambda: DvcCommandFactory.pull(remote="--default", target="solve"),
        lambda: DvcCommandFactory.experiment_show("short-revision"),
        lambda: DvcCommandFactory.retention_branch(RIGHT_OID, "bad..branch"),
        lambda: DvcCommandFactory.experiment_run(
            attempt_name="attempt",
            parameters=(
                DvcParameterOverride(
                    parameter_file="../params.toml",
                    key="steps",
                    encoded_value="10",
                ),
            ),
            target="solve",
        ),
    ],
)
def test_unapproved_flags_aliases_and_mappings_are_unconstructable(factory) -> None:
    with pytest.raises(ValueError):
        factory()


def test_command_constructor_rejects_non_factory_callers() -> None:
    with pytest.raises(TypeError):
        DvcCommand(
            operation="status",
            arguments=("status", "--all"),
            output_contract="dvc-json-object-v1",
            required_capabilities=("status-json",),
            mutating=False,
            _token=object(),
        )


def test_runner_uses_pinned_executable_authorized_cwd_and_filtered_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AMBIENT_SECRET", "must-not-leak")
    process = _Process(stdout=b'{"ok":true}', stderr=b"diagnostic\n")

    result, launcher, logs = _run(tmp_path, DvcCommandFactory.status(), process)

    assert result.state == "succeeded"
    assert result.machine_output == DvcJsonObject((("ok", True),))
    assert result.stdout_ref == "artifact:stdout"
    assert result.stderr_ref == "artifact:stderr"
    assert result.effect == "none"
    assert not result.reconciliation_required
    assert result.started_at == result.finished_at
    assert result.operation_evidence().argv == result.argv
    assert result.operation_evidence().output_version == "dvc-json-object-v1"
    assert logs.stdout.getvalue() == b'{"ok":true}'
    assert logs.stderr.getvalue() == b"diagnostic\n"
    assert logs.closed
    assert process.wait_calls == 1
    argv, options = launcher.calls[0]
    assert argv[0] == "dvc"
    assert argv[1:] == ("status", "--json", "--no-updates")
    assert options["executable"] != argv[0]
    assert Path(options["executable"]).name == "dvc"
    assert options["cwd"] == os.fspath(tmp_path)
    environment = options["environment"]
    assert isinstance(environment, dict)
    assert environment["DVC_NO_ANALYTICS"] == "1"
    assert environment["DVC_SYSTEM_CONFIG_DIR"] == environment["DVC_GLOBAL_CONFIG_DIR"]
    assert not (Path(environment["DVC_GLOBAL_CONFIG_DIR"]) / "config").exists()
    assert environment["TZ"] == "UTC"
    assert "AMBIENT_SECRET" not in environment


def test_production_launcher_fixes_all_process_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    sentinel = object()

    def fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured.update(kwargs)
        return sentinel

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    launcher = SubprocessDvcLauncher()

    result = launcher.launch(
        ("/tools/dvc", "root"),
        executable="/tools/dvc",
        cwd="/repository",
        environment={"LANG": "C.UTF-8"},
    )

    assert result is sentinel
    assert captured == {
        "argv": ("/tools/dvc", "root"),
        "executable": "/tools/dvc",
        "cwd": "/repository",
        "env": {"LANG": "C.UTF-8"},
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "shell": False,
        "close_fds": True,
        "start_new_session": True,
    }


def test_stale_executable_and_incompatible_mutation_fail_before_launch(
    tmp_path: Path,
) -> None:
    executable = _executable(tmp_path)
    report = _admission(executable, compatible=False)
    executable.physical_path.write_bytes(b"changed")

    with pytest.raises(FrameworkFailure) as caught:
        _run(
            tmp_path,
            DvcCommandFactory.status(),
            _Process(stdout=b"{}"),
            admission=report,
        )
    assert caught.value.code == "reference.stale"

    executable = _executable(tmp_path)
    report = _admission(executable, compatible=False)
    with pytest.raises(FrameworkFailure) as caught:
        _run(
            tmp_path,
            DvcCommandFactory.checkout("solve"),
            _Process(),
            admission=report,
        )
    assert caught.value.code == "capability.incompatible"


def test_oversized_or_malformed_machine_output_is_rejected(tmp_path: Path) -> None:
    oversized = _Process(stdout=b"x" * (MAX_TEXT_BYTES + 1))
    result, _launcher, logs = _run(
        tmp_path, DvcCommandFactory.repository_root(), oversized
    )
    assert result.state == "output-rejected"
    assert result.output_error == "stdout-output-too-large"
    assert result.error_code == "capability.unsupported"
    assert len(result.stdout_bytes) == MAX_TEXT_BYTES
    assert len(logs.stdout.getvalue()) == MAX_TEXT_BYTES

    malformed = _Process(stdout=b'{"duplicate":1,"duplicate":2}')
    result, _launcher, _logs = _run(tmp_path, DvcCommandFactory.status(), malformed)
    assert result.state == "output-rejected"
    assert result.output_error == "json-output-duplicate-member"
    assert result.error_code == "capability.unsupported"


def test_cancellation_and_timeout_reap_mutating_processes_for_reconciliation(
    tmp_path: Path,
) -> None:
    cancelled_process = _Process(running=True)
    result, _launcher, _logs = _run(
        tmp_path,
        DvcCommandFactory.checkout("solve"),
        cancelled_process,
        cancellation=_CancelAfterLaunch(),
    )
    assert result.state == "cancelled"
    assert result.effect == "unknown"
    assert result.reconciliation_required
    assert cancelled_process.terminated
    assert cancelled_process.wait_calls >= 1

    times = iter((0.0, 11.0))
    timed_process = _Process(running=True)
    result, _launcher, _logs = _run(
        tmp_path,
        DvcCommandFactory.checkout("solve"),
        timed_process,
        monotonic=lambda: next(times),
    )
    assert result.state == "timed-out"
    assert result.effect == "unknown"
    assert result.reconciliation_required
    assert timed_process.terminated

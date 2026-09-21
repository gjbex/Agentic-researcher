"""One bounded, shell-free subprocess boundary for DVC commands."""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Literal, Protocol, TypeAlias

from agentic_researcher.adapters.dvc.commands import (
    DvcCommand,
    DvcCommandOperation,
    _require_adapter_command,
)
from agentic_researcher.adapters.dvc.output import (
    MAX_JSON_BYTES,
    MAX_TEXT_BYTES,
    MAX_VERSION_BYTES,
    DvcJsonArray,
    DvcJsonObject,
    DvcOutputError,
    decode_bounded_text,
    decode_json_array,
    decode_json_object,
    decode_version_line,
)
from agentic_researcher.domain import IdentityValue, NamedIdentity, canonical_digest
from agentic_researcher.ports.dvc import (
    DvcEffect,
    DvcLogStreamsPort,
    DvcOperationEvidence,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.executors import CancellationPort
from agentic_researcher.ports.paths import AnchoredPath, PathResolverPort

if TYPE_CHECKING:
    from agentic_researcher.adapters.dvc.admission import DvcAdmissionReport

_DEFAULT_ENVIRONMENT = {
    "DVC_NO_ANALYTICS": "1",
    "DVC_PAGER": "cat",
    "GIT_PAGER": "cat",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "PYTHONDONTWRITEBYTECODE": "1",
    "TZ": "UTC",
}
_READ_CHUNK_BYTES = 65_536
_POPEN_TYPE = subprocess.Popen

DvcCommandState: TypeAlias = Literal[
    "succeeded",
    "failed",
    "cancelled",
    "timed-out",
    "output-rejected",
    "lost",
]
DvcMachineOutput: TypeAlias = str | DvcJsonObject | DvcJsonArray | None
DvcBoundaryErrorCode: TypeAlias = Literal[
    "capability.unsupported", "storage.write-failed"
]


class DvcExecutable(Protocol):
    """Exact executable facts produced by admission."""

    physical_path: Path
    content_digest: str


class DvcProcessHandle(Protocol):
    pid: int
    returncode: int | None
    stdout: BinaryIO | None
    stderr: BinaryIO | None

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...


class DvcProcessLauncher(Protocol):
    """Fixed-options process creation boundary."""

    def launch(
        self,
        argv: tuple[str, ...],
        *,
        executable: str,
        cwd: str,
        environment: Mapping[str, str],
    ) -> DvcProcessHandle: ...


class SubprocessDvcLauncher:
    """Production launcher with no caller-controlled subprocess options."""

    def launch(
        self,
        argv: tuple[str, ...],
        *,
        executable: str,
        cwd: str,
        environment: Mapping[str, str],
    ) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            argv,
            executable=executable,
            cwd=cwd,
            env=dict(environment),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            close_fds=True,
            start_new_session=True,
        )


@dataclass(frozen=True, slots=True)
class DvcCommandResult:
    """Bounded process facts and versioned machine output."""

    operation: DvcCommandOperation
    state: DvcCommandState
    argv: tuple[str, ...]
    started_at: datetime
    finished_at: datetime
    pid: int | None
    exit_status: int | None
    stdout_bytes: bytes
    stderr_bytes: bytes
    stdout_total_bytes: int
    stderr_total_bytes: int
    stdout_ref: str
    stderr_ref: str
    output_version: str
    machine_output: DvcMachineOutput
    output_error: str | None
    error_code: DvcBoundaryErrorCode | None
    effect: DvcEffect
    reconciliation_required: bool

    def operation_evidence(self) -> DvcOperationEvidence:
        """Project adapter facts into the application-facing evidence value."""
        return DvcOperationEvidence(
            argv=self.argv,
            started_at=self.started_at,
            finished_at=self.finished_at,
            exit_status=self.exit_status,
            stdout_ref=self.stdout_ref,
            stderr_ref=self.stderr_ref,
            output_version=self.output_version,
            effect=self.effect,
            reconciliation_required=self.reconciliation_required,
        )


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


class _MemoryLogStreams:
    def __init__(self) -> None:
        self.stdout = BytesIO()
        self.stderr = BytesIO()
        self.stdout_ref = "memory:dvc-probe/stdout"
        self.stderr_ref = "memory:dvc-probe/stderr"

    def close(self, *, context: OperationContext) -> None:
        del context


class _BoundedPipeReader:
    def __init__(
        self,
        source: BinaryIO,
        destination: BinaryIO,
        *,
        capture_limit: int,
        log_limit: int,
    ) -> None:
        self._source = source
        self._destination = destination
        self._capture_limit = capture_limit
        self._log_limit = log_limit
        self._chunks: list[bytes] = []
        self._captured = 0
        self._logged = 0
        self.total = 0
        self.output_exceeded = threading.Event()
        self.write_failed = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)

    @property
    def payload(self) -> bytes:
        return b"".join(self._chunks)

    def start(self) -> None:
        self._thread.start()

    def join(self) -> None:
        self._thread.join()

    def _read(self) -> None:
        try:
            while chunk := self._source.read(_READ_CHUNK_BYTES):
                self.total += len(chunk)
                capture_remaining = self._capture_limit - self._captured
                if capture_remaining > 0:
                    captured = chunk[:capture_remaining]
                    self._chunks.append(captured)
                    self._captured += len(captured)
                if self.total > self._capture_limit:
                    self.output_exceeded.set()

                log_remaining = self._log_limit - self._logged
                if log_remaining > 0 and not self.write_failed.is_set():
                    logged = chunk[:log_remaining]
                    try:
                        self._destination.write(logged)
                    except (OSError, ValueError):
                        self.write_failed.set()
                    else:
                        self._logged += len(logged)
        except (OSError, ValueError):
            self.write_failed.set()
        finally:
            try:
                self._source.close()
            except OSError:
                pass


class DvcCommandRunner:
    """Execute only adapter-built DVC commands against a pinned executable."""

    def __init__(
        self,
        *,
        launcher: DvcProcessLauncher | None = None,
        operational_environment: Mapping[str, str] | None = None,
        termination_grace_seconds: float = 1.0,
        poll_interval_seconds: float = 0.02,
        monotonic: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if termination_grace_seconds < 0 or poll_interval_seconds <= 0:
            raise ValueError(
                "the termination grace must be non-negative and poll interval positive"
            )
        environment = dict(operational_environment or {})
        environment.update(_DEFAULT_ENVIRONMENT)
        # DVC otherwise reads account/system configuration even with a filtered
        # process environment. Bind both levels to a private empty directory.
        self._configuration_directory = tempfile.TemporaryDirectory(
            prefix="ar-dvc-config-"
        )
        environment["DVC_SYSTEM_CONFIG_DIR"] = self._configuration_directory.name
        environment["DVC_GLOBAL_CONFIG_DIR"] = self._configuration_directory.name
        if "DVC_SITE_CACHE_DIR" not in environment:
            site_cache = Path(self._configuration_directory.name) / "site-cache"
            site_cache.mkdir(mode=0o700)
            environment["DVC_SITE_CACHE_DIR"] = str(site_cache)
        self._validate_environment(environment)
        self._launcher = launcher or SubprocessDvcLauncher()
        self._environment = environment
        self._termination_grace = termination_grace_seconds
        self._poll_interval = poll_interval_seconds
        self._monotonic = monotonic
        self._sleep = sleeper
        self._clock = clock

    def run(
        self,
        command: DvcCommand,
        *,
        executable: DvcExecutable,
        admission: DvcAdmissionReport,
        resolver: PathResolverPort,
        working_directory: AnchoredPath,
        logs: DvcLogStreamsPort,
        cancellation: CancellationPort,
        timeout_seconds: float,
        context: OperationContext,
        on_submitted: Callable[[], None] | None = None,
        on_started: Callable[[int], None] | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> DvcCommandResult:
        """Run an admitted operation in one revalidated repository directory."""
        command = _require_adapter_command(command)
        try:
            cwd = self._authorized_working_directory(
                resolver, working_directory, context=context
            )
            self._admit(
                command,
                executable=executable,
                admission=admission,
                context=context,
            )
        except BaseException:
            logs.close(context=context)
            raise
        return self._run(
            command,
            executable=executable,
            cwd=cwd,
            logs=logs,
            cancellation=cancellation,
            timeout_seconds=timeout_seconds,
            context=context,
            on_submitted=on_submitted,
            on_started=on_started,
            environment=environment,
        )

    def run_probe(
        self,
        command: DvcCommand,
        *,
        executable: DvcExecutable,
        timeout_seconds: float,
        context: OperationContext,
    ) -> DvcCommandResult:
        """Run one closed executable-global version or help probe."""
        command = _require_adapter_command(command)
        if command.operation not in {"version", "capability-probe"}:
            raise ValueError("run_probe accepts only version and capability probes")
        logs = _MemoryLogStreams()
        return self._run(
            command,
            executable=executable,
            cwd=os.fspath(executable.physical_path.parent),
            logs=logs,
            cancellation=_NeverCancelled(),
            timeout_seconds=timeout_seconds,
            context=context,
        )

    def _run(
        self,
        command: DvcCommand,
        *,
        executable: DvcExecutable,
        cwd: str,
        logs: DvcLogStreamsPort,
        cancellation: CancellationPort,
        timeout_seconds: float,
        context: OperationContext,
        on_submitted: Callable[[], None] | None = None,
        on_started: Callable[[int], None] | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> DvcCommandResult:
        if timeout_seconds <= 0:
            failure = framework_failure(
                "input.invalid",
                "A DVC command timeout must be positive.",
                context=context,
                retry="never",
                effect="none",
            )
            logs.close(context=context)
            raise failure
        try:
            self._verify_executable(executable, context=context)
        except BaseException:
            logs.close(context=context)
            raise
        child_environment = self._child_environment(executable)
        if environment:
            self._validate_environment(environment)
            if any(
                name in _DEFAULT_ENVIRONMENT
                or name.startswith(("DVC_", "GIT_", "PYTHON", "LD_"))
                or name in {"HOME", "PATH"}
                for name in environment
            ):
                logs.close(context=context)
                raise framework_failure(
                    "capability.unsupported",
                    "Declared environment cannot override the DVC control plane.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            child_environment.update(environment)
        argv = ("dvc", *command.arguments)
        started_at = self._clock()
        started = self._monotonic()
        process: DvcProcessHandle | None = None
        stdout_reader: _BoundedPipeReader | None = None
        stderr_reader: _BoundedPipeReader | None = None
        try:
            if on_submitted is not None:
                on_submitted()
            if cancellation.is_cancelled():
                return self._result(
                    command,
                    state="cancelled",
                    argv=argv,
                    started_at=started_at,
                    pid=None,
                    exit_status=None,
                    stdout=b"",
                    stderr=b"",
                    stdout_total=0,
                    stderr_total=0,
                    logs=logs,
                    output_error=None,
                    launched=False,
                )
            try:
                process = self._launcher.launch(
                    argv,
                    executable=os.fspath(executable.physical_path),
                    cwd=cwd,
                    environment=child_environment,
                )
            except (OSError, ValueError) as error:
                raise framework_failure(
                    "execution.submit-failed",
                    "The admitted DVC process could not be launched.",
                    context=context,
                    retry="safe",
                    effect="none",
                    details={"reason": type(error).__name__},
                ) from error
            if process.stdout is None or process.stderr is None:
                self._stop(process)
                raise framework_failure(
                    "internal.unexpected",
                    "The DVC launcher did not provide separate output streams.",
                    context=context,
                    retry="never",
                    effect="none",
                )

            stdout_reader = _BoundedPipeReader(
                process.stdout,
                logs.stdout,
                capture_limit=self._stdout_limit(command),
                log_limit=MAX_TEXT_BYTES,
            )
            stderr_reader = _BoundedPipeReader(
                process.stderr,
                logs.stderr,
                capture_limit=MAX_TEXT_BYTES,
                log_limit=MAX_TEXT_BYTES,
            )
            stdout_reader.start()
            stderr_reader.start()
            if on_started is not None:
                on_started(process.pid)
            state, exit_status, output_error = self._wait(
                process,
                stdout_reader=stdout_reader,
                stderr_reader=stderr_reader,
                cancellation=cancellation,
                deadline=started + timeout_seconds,
            )
            # A synchronous DVC stage may itself spawn children. Reap the
            # control process and stop residual members of its private session
            # before waiting for diagnostic pipes to reach EOF.
            if isinstance(process, _POPEN_TYPE):
                self._signal_group(process, signal.SIGKILL)
            stdout_reader.join()
            stderr_reader.join()
            if output_error is None:
                output_error = self._reader_error(stdout_reader, stderr_reader)
                if output_error is not None:
                    state = "output-rejected"
            return self._result(
                command,
                state=state,
                argv=argv,
                started_at=started_at,
                pid=process.pid,
                exit_status=exit_status,
                stdout=stdout_reader.payload,
                stderr=stderr_reader.payload,
                stdout_total=stdout_reader.total,
                stderr_total=stderr_reader.total,
                logs=logs,
                output_error=output_error,
                launched=True,
            )
        finally:
            if process is not None:
                try:
                    running = process.poll() is None
                except OSError:
                    running = True
                if running:
                    self._stop(process)
                if isinstance(process, _POPEN_TYPE):
                    self._signal_group(process, signal.SIGKILL)
            if stdout_reader is not None:
                stdout_reader.join()
            if stderr_reader is not None:
                stderr_reader.join()
            logs.close(context=context)

    def _wait(
        self,
        process: DvcProcessHandle,
        *,
        stdout_reader: _BoundedPipeReader,
        stderr_reader: _BoundedPipeReader,
        cancellation: CancellationPort,
        deadline: float,
    ) -> tuple[DvcCommandState, int | None, str | None]:
        while True:
            reader_error = self._reader_error(stdout_reader, stderr_reader)
            if reader_error is not None:
                status, _forced = self._stop(process)
                return "output-rejected", status, reader_error
            try:
                status = process.poll()
            except OSError:
                self._stop(process)
                return "lost", None, None
            if status is not None:
                try:
                    status = process.wait()
                except OSError:
                    return "lost", None, None
                return ("succeeded" if status == 0 else "failed"), status, None
            if cancellation.is_cancelled():
                status, _forced = self._stop(process)
                return "cancelled", status, None
            if self._monotonic() >= deadline:
                status, _forced = self._stop(process)
                return "timed-out", status, None
            self._sleep(self._poll_interval)

    def _result(
        self,
        command: DvcCommand,
        *,
        state: DvcCommandState,
        argv: tuple[str, ...],
        started_at: datetime,
        pid: int | None,
        exit_status: int | None,
        stdout: bytes,
        stderr: bytes,
        stdout_total: int,
        stderr_total: int,
        logs: DvcLogStreamsPort,
        output_error: str | None,
        launched: bool,
    ) -> DvcCommandResult:
        machine_output: DvcMachineOutput = None
        if output_error is None:
            try:
                decode_bounded_text(stderr)
                if state == "succeeded":
                    machine_output = self._decode_success(command, stdout)
                else:
                    decode_bounded_text(stdout)
            except DvcOutputError as error:
                state = "output-rejected"
                output_error = error.reason

        effect: DvcEffect = "none"
        if command.mutating and launched:
            effect = "complete" if exit_status == 0 else "unknown"
        reconciliation_required = command.mutating and effect == "unknown"
        return DvcCommandResult(
            operation=command.operation,
            state=state,
            argv=argv,
            started_at=started_at,
            finished_at=self._clock(),
            pid=pid,
            exit_status=exit_status,
            stdout_bytes=stdout,
            stderr_bytes=stderr,
            stdout_total_bytes=stdout_total,
            stderr_total_bytes=stderr_total,
            stdout_ref=logs.stdout_ref,
            stderr_ref=logs.stderr_ref,
            output_version=command.output_contract,
            machine_output=machine_output,
            output_error=output_error,
            error_code=(
                None
                if output_error is None
                else (
                    "storage.write-failed"
                    if output_error == "diagnostic-write-failed"
                    else "capability.unsupported"
                )
            ),
            effect=effect,
            reconciliation_required=reconciliation_required,
        )

    @staticmethod
    def _decode_success(command: DvcCommand, stdout: bytes) -> DvcMachineOutput:
        if command.output_contract == "dvc-version-line-v1":
            return decode_version_line(stdout)
        if command.output_contract == "dvc-bounded-text-v1":
            return decode_bounded_text(stdout)
        if command.output_contract == "dvc-json-object-v1":
            return decode_json_object(stdout)
        if command.output_contract == "dvc-json-array-v1":
            return decode_json_array(stdout)
        decode_bounded_text(stdout)
        return None

    @staticmethod
    def _reader_error(
        stdout: _BoundedPipeReader, stderr: _BoundedPipeReader
    ) -> str | None:
        if stdout.write_failed.is_set() or stderr.write_failed.is_set():
            return "diagnostic-write-failed"
        if stdout.output_exceeded.is_set():
            return "stdout-output-too-large"
        if stderr.output_exceeded.is_set():
            return "stderr-output-too-large"
        return None

    @staticmethod
    def _stdout_limit(command: DvcCommand) -> int:
        if command.output_contract == "dvc-version-line-v1":
            return MAX_VERSION_BYTES
        if command.output_contract in {"dvc-json-object-v1", "dvc-json-array-v1"}:
            return MAX_JSON_BYTES
        return MAX_TEXT_BYTES

    def _stop(self, process: DvcProcessHandle) -> tuple[int | None, bool]:
        forced = False
        if isinstance(process, _POPEN_TYPE):
            self._signal_group(process, signal.SIGTERM)
        try:
            process.terminate()
        except OSError:
            pass
        try:
            return process.wait(timeout=self._termination_grace), forced
        except OSError:
            return process.returncode, forced
        except subprocess.TimeoutExpired:
            forced = True
            if isinstance(process, _POPEN_TYPE):
                self._signal_group(process, signal.SIGKILL)
            try:
                process.kill()
            except OSError:
                pass
            try:
                return process.wait(timeout=self._termination_grace), forced
            except (OSError, subprocess.TimeoutExpired):
                return process.returncode, forced

    @staticmethod
    def _signal_group(process, signum):
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            pass

    @staticmethod
    def _authorized_working_directory(
        resolver: PathResolverPort,
        capability: AnchoredPath,
        *,
        context: OperationContext,
    ) -> str:
        if capability.operation != "read" or capability.expected_kind != "directory":
            raise framework_failure(
                "capability.incompatible",
                "A DVC command requires a readable-directory path capability.",
                context=context,
                retry="never",
                effect="none",
            )
        resolver.revalidate(capability, context=context)
        path = Path(capability.root.physical_root)
        if capability.relative_path != ".":
            path = path.joinpath(*capability.relative_path.split("/"))
        return os.fspath(path)

    @staticmethod
    def _admit(
        command: DvcCommand,
        *,
        executable: DvcExecutable,
        admission: DvcAdmissionReport,
        context: OperationContext,
    ) -> None:
        if (
            admission.executable.content_digest != executable.content_digest
            or admission.executable.physical_path != executable.physical_path
        ):
            raise framework_failure(
                "capability.incompatible",
                "The DVC admission report belongs to another executable binding.",
                context=context,
                retry="after-change",
                effect="none",
            )
        if command.mutating:
            from agentic_researcher.adapters.dvc.admission import require_dvc_mutation

            require_dvc_mutation(
                admission,
                required_capabilities=command.required_capabilities,
                context=context,
            )
            return
        missing = tuple(
            capability_id
            for capability_id in command.required_capabilities
            if (capability := admission.capability(capability_id)) is None
            or not capability.available
        )
        if not missing:
            return
        unavailable = any(
            capability is not None
            and capability.failure_code == "capability.unavailable"
            for capability_id in missing
            if (capability := admission.capability(capability_id)) is not None
        )
        code = "capability.unavailable" if unavailable else "capability.unsupported"
        raise framework_failure(
            code,
            "The selected DVC executable lacks a required read capability.",
            context=context,
            retry="after-change",
            effect="none",
            details={"capabilities": ",".join(missing)},
        )

    @staticmethod
    def _verify_executable(
        executable: DvcExecutable, *, context: OperationContext
    ) -> None:
        try:
            digest = hashlib.sha256()
            with executable.physical_path.open("rb") as stream:
                while chunk := stream.read(1_048_576):
                    digest.update(chunk)
        except OSError as error:
            raise framework_failure(
                "capability.unavailable",
                "The pinned DVC executable is no longer readable.",
                context=context,
                retry="after-change",
                effect="none",
            ) from error
        observed = f"sha256:{digest.hexdigest()}"
        if observed != executable.content_digest:
            raise framework_failure(
                "reference.stale",
                "The pinned DVC executable changed before command launch.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "expected_digest": executable.content_digest,
                    "actual_digest": observed,
                },
            )

    def _child_environment(self, executable: DvcExecutable) -> dict[str, str]:
        environment = dict(self._environment)
        environment["PATH"] = os.pathsep.join(
            (os.fspath(executable.physical_path.parent), os.defpath)
        )
        return environment

    def child_environment_identity(self, executable, declared_environment=()):
        """Hash the explicit effective environment; never expose ambient values."""
        environment = self._child_environment(executable)
        environment.update(dict(declared_environment))
        return NamedIdentity(
            id="dvc-control-environment",
            identity=IdentityValue(
                kind="ar-jcs-v1", value=canonical_digest(environment)
            ),
        )

    @staticmethod
    def _validate_environment(environment: Mapping[str, str]) -> None:
        for name, value in environment.items():
            if not name or "=" in name or "\x00" in name or "\x00" in value:
                raise ValueError("environment names and values must be process-safe")


__all__ = [
    "DvcBoundaryErrorCode",
    "DvcCommandResult",
    "DvcCommandRunner",
    "DvcCommandState",
    "DvcExecutable",
    "DvcMachineOutput",
    "DvcProcessHandle",
    "DvcProcessLauncher",
    "SubprocessDvcLauncher",
]

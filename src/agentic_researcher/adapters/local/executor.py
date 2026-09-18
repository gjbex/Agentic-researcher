"""Shell-free local process execution with explicit provenance."""

from __future__ import annotations

import hashlib
import os
import signal
import stat
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import BinaryIO, Protocol

from agentic_researcher.domain import (
    ArgvExecution,
    CapabilityEnforcement,
    ExecutableBinding,
    ExecutorDescriptor,
    IdentityValue,
    NamedIdentity,
    ProcessIdentity,
    ProjectSpec,
    Run,
    RuntimeEnvironmentSetting,
    RuntimeResourceUsage,
    TerminationReason,
    specification_ref,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.executors import (
    CancellationPort,
    ExecutionOutcome,
    LogStreamsPort,
    PreparedExecution,
    StartedCallback,
    SubmittedCallback,
)
from agentic_researcher.ports.paths import AnchoredPath, PathResolverPort

_SHELL_PROGRAMS = frozenset({"ash", "bash", "dash", "ksh", "sh", "zsh"})
_POPEN_TYPE = subprocess.Popen
_DEFAULT_ENVIRONMENT = {
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "PATH": os.defpath,
    "TZ": "UTC",
}


class ProcessHandle(Protocol):
    """Narrow process handle used by the deterministic adapter tests."""

    pid: int
    returncode: int | None

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...


class ProcessLauncher(Protocol):
    """Fixed-options process creation boundary."""

    def launch(
        self,
        argv: tuple[str, ...],
        *,
        executable: str,
        cwd: str,
        environment: Mapping[str, str],
        stdout: BinaryIO,
        stderr: BinaryIO,
    ) -> ProcessHandle: ...


class SubprocessLauncher:
    """Production launcher; callers cannot supply subprocess options."""

    def launch(
        self,
        argv: tuple[str, ...],
        *,
        executable: str,
        cwd: str,
        environment: Mapping[str, str],
        stdout: BinaryIO,
        stderr: BinaryIO,
    ) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            argv,
            executable=executable,
            cwd=cwd,
            env=dict(environment),
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            shell=False,
            close_fds=True,
            start_new_session=True,
        )


class NeverCancelled:
    """Default cancellation signal for an uninterrupted invocation."""

    def is_cancelled(self) -> bool:
        return False


class LocalProcessExecutor:
    """Execute direct argv Runs without shell parsing or ambient environment."""

    def __init__(
        self,
        *,
        launcher: ProcessLauncher | None = None,
        operational_environment: Mapping[str, str] | None = None,
        termination_grace_seconds: float = 1.0,
        poll_interval_seconds: float = 0.02,
        monotonic: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
        adapter_version: str = "stdlib-subprocess-v1",
    ) -> None:
        if termination_grace_seconds < 0 or poll_interval_seconds <= 0:
            raise ValueError(
                "the termination grace must be non-negative and the poll interval positive"
            )
        baseline = dict(
            _DEFAULT_ENVIRONMENT
            if operational_environment is None
            else operational_environment
        )
        self._validate_environment(baseline)
        self._launcher = launcher or SubprocessLauncher()
        self._baseline = baseline
        self._termination_grace = termination_grace_seconds
        self._poll_interval = poll_interval_seconds
        self._monotonic = monotonic
        self._sleep = sleeper
        self._descriptor = ExecutorDescriptor(
            kind="local", name="local-process", version=adapter_version
        )
        self._capabilities = (
            CapabilityEnforcement(
                capability="framework-path-confinement",
                level="enforced",
                detail="Authorized anchored paths are revalidated before launch.",
            ),
            CapabilityEnforcement(
                capability="process-filesystem-sandbox",
                level="unavailable",
                detail="The ordinary local child is not filesystem-sandboxed.",
            ),
            CapabilityEnforcement(
                capability="wall-timeout",
                level="enforced",
                detail="A monotonic wall deadline terminates and then kills the child.",
            ),
            CapabilityEnforcement(
                capability="cancellation",
                level="enforced",
                detail="Cancellation terminates and then kills the child after a grace period.",
            ),
            CapabilityEnforcement(
                capability="cpu-limit",
                level="unavailable",
                detail="The ordinary local adapter does not limit or reliably measure CPU use.",
            ),
            CapabilityEnforcement(
                capability="memory-limit",
                level="unavailable",
                detail="The ordinary local adapter does not limit or reliably measure memory use.",
            ),
            CapabilityEnforcement(
                capability="gpu-limit",
                level="unavailable",
                detail="The local adapter cannot restrict or measure child GPU access.",
            ),
            CapabilityEnforcement(
                capability="atomic-output-registration",
                level="enforced",
                detail="The framework finalizer registers outputs atomically after execution.",
            ),
        )

    def inspect(self) -> tuple[CapabilityEnforcement, ...]:
        return self._capabilities

    def prepare(
        self,
        project: ProjectSpec,
        run: Run,
        *,
        executor_id: str,
        executable: ExecutableBinding,
        context: OperationContext,
    ) -> PreparedExecution:
        """Admit policy and bind the already-recorded program identity."""
        if run.project_spec != specification_ref(project):
            raise framework_failure(
                "reference.stale",
                "The Run does not bind the selected Project specification.",
                context=context,
                retry="never",
                effect="none",
            )
        if not isinstance(run.execution, ArgvExecution):
            raise framework_failure(
                "capability.unsupported",
                "The local process executor accepts direct argv Runs only.",
                context=context,
                retry="never",
                effect="none",
            )
        policy = next(
            (item for item in project.executors if item.id == executor_id), None
        )
        adapters = {item.id: item for item in project.adapters}
        if policy is None or not policy.enabled or policy.kind != "local":
            raise framework_failure(
                "capability.unavailable",
                "The selected local executor is absent, disabled, or not local.",
                context=context,
                retry="after-change",
                effect="none",
                details={"executor_id": executor_id},
            )
        adapter = adapters[policy.adapter_id]
        if not adapter.enabled or "execution" not in adapter.capabilities:
            raise framework_failure(
                "capability.unavailable",
                "The selected executor adapter cannot perform execution.",
                context=context,
                retry="after-change",
                effect="none",
                details={"adapter_id": adapter.id},
            )
        levels = {item.capability: item.level for item in self._capabilities}
        unavailable = tuple(
            capability
            for capability in policy.required_capabilities
            if levels[capability] == "unavailable"
        )
        if unavailable:
            raise framework_failure(
                "capability.unavailable",
                "The selected local executor lacks a capability required by Project policy.",
                context=context,
                retry="after-change",
                effect="none",
                details={"capabilities": ",".join(unavailable)},
            )

        argv = run.execution.argv
        if executable.id != argv[0]:
            raise framework_failure(
                "capability.incompatible",
                "The trusted executable binding does not identify argv[0].",
                context=context,
                retry="after-change",
                effect="none",
                details={"binding_id": executable.id},
            )
        if self._is_shell_command(argv):
            raise framework_failure(
                "capability.unsupported",
                "Shell command evaluation is not supported by the local executor.",
                context=context,
                retry="never",
                effect="none",
            )
        resolved_path, observed_identity = self._executable_identity(
            executable.path, context
        )
        if executable.identity != observed_identity:
            raise framework_failure(
                "capability.incompatible",
                "The trusted executable binding no longer has its planned identity.",
                context=context,
                retry="after-change",
                effect="none",
                details={"binding_id": executable.id},
            )
        if executable.identity not in tuple(
            item.identity for item in run.dependency_identities
        ):
            raise framework_failure(
                "capability.incompatible",
                "The executable identity was not recorded in the frozen Run.",
                context=context,
                retry="never",
                effect="none",
                details={"binding_id": executable.id},
            )

        environment, identities = self._environment(
            run.execution.environment,
            executable_directory=str(Path(resolved_path).parent),
        )
        return PreparedExecution(
            run=run,
            executor_id=executor_id,
            descriptor=self._descriptor,
            argv=argv,
            executable_path=resolved_path,
            executable_identity=NamedIdentity(
                id=executable.id, identity=observed_identity
            ),
            environment=tuple(sorted(environment.items())),
            environment_identities=identities,
            capabilities=self._capabilities,
        )

    def execute(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        working_directory: AnchoredPath,
        confined_paths: tuple[AnchoredPath, ...],
        logs: LogStreamsPort,
        cancellation: CancellationPort,
        on_submitted: SubmittedCallback,
        on_started: StartedCallback,
        context: OperationContext,
    ) -> ExecutionOutcome:
        """Launch once, report process failure as data, and always close logs."""
        process: ProcessHandle | None = None
        started = self._monotonic()
        try:
            self._verify_prepared(prepared, context)
            cwd = self._working_directory(
                resolver, working_directory, confined_paths, context
            )
            on_submitted()
            if cancellation.is_cancelled():
                return self._outcome(
                    prepared,
                    state="cancelled",
                    exit_status=None,
                    termination=TerminationReason(
                        kind="cancelled", message="Cancelled before process launch."
                    ),
                    process=None,
                    started=started,
                )
            try:
                process = self._launcher.launch(
                    prepared.argv,
                    executable=prepared.executable_path,
                    cwd=cwd,
                    environment=dict(prepared.environment),
                    stdout=logs.stdout,
                    stderr=logs.stderr,
                )
            except (OSError, ValueError) as error:
                return self._outcome(
                    prepared,
                    state="failed",
                    exit_status=None,
                    termination=TerminationReason(
                        kind="executor-error",
                        message=f"The local process could not be launched: {type(error).__name__}.",
                    ),
                    process=None,
                    started=started,
                )

            process_identity = ProcessIdentity(
                pid=process.pid,
                executable=prepared.executable_identity.identity,
            )
            try:
                on_started(process_identity)
            except BaseException:
                self._stop(process)
                raise
            return self._wait(
                prepared,
                process,
                process_identity,
                cancellation,
                started,
            )
        finally:
            if process is not None:
                try:
                    still_running = process.poll() is None
                except OSError:
                    still_running = True
                if still_running:
                    self._stop(process)
            logs.close(context=context)

    def _wait(
        self,
        prepared: PreparedExecution,
        process: ProcessHandle,
        process_identity: ProcessIdentity,
        cancellation: CancellationPort,
        started: float,
    ) -> ExecutionOutcome:
        deadline = started + prepared.run.resources.wall_time_seconds
        while True:
            try:
                status = process.poll()
            except OSError as error:
                self._stop(process)
                return self._outcome(
                    prepared,
                    state="lost",
                    exit_status=None,
                    termination=TerminationReason(
                        kind="lost",
                        message=f"Process status became unavailable: {type(error).__name__}.",
                    ),
                    process=process_identity,
                    started=started,
                )
            if status is not None:
                try:
                    status = process.wait()
                except OSError as error:
                    return self._outcome(
                        prepared,
                        state="lost",
                        exit_status=None,
                        termination=TerminationReason(
                            kind="lost",
                            message=f"The completed child could not be reaped: {type(error).__name__}.",
                        ),
                        process=process_identity,
                        started=started,
                    )
                if status == 0:
                    return self._outcome(
                        prepared,
                        state="succeeded",
                        exit_status=0,
                        termination=None,
                        process=process_identity,
                        started=started,
                    )
                kind = "signal" if status < 0 else "exit-status"
                message = (
                    f"Process terminated by signal {-status}."
                    if status < 0
                    else f"Process returned exit status {status}."
                )
                return self._outcome(
                    prepared,
                    state="failed",
                    exit_status=status,
                    termination=TerminationReason(kind=kind, message=message),
                    process=process_identity,
                    started=started,
                )

            if cancellation.is_cancelled():
                status, forced = self._stop(process)
                return self._outcome(
                    prepared,
                    state="cancelled",
                    exit_status=status,
                    termination=TerminationReason(
                        kind="cancelled",
                        message=(
                            "Cancellation required forced process termination."
                            if forced
                            else "Process terminated after cancellation."
                        ),
                    ),
                    process=process_identity,
                    started=started,
                )
            if self._monotonic() >= deadline:
                status, forced = self._stop(process)
                return self._outcome(
                    prepared,
                    state="failed",
                    exit_status=status,
                    termination=TerminationReason(
                        kind="timeout",
                        message=(
                            "Wall timeout required forced process termination."
                            if forced
                            else "Process terminated after reaching its wall timeout."
                        ),
                    ),
                    process=process_identity,
                    started=started,
                )
            self._sleep(self._poll_interval)

    def _stop(self, process: ProcessHandle) -> tuple[int | None, bool]:
        if isinstance(process, _POPEN_TYPE):
            return self._stop_group(process)
        forced = False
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
            try:
                process.kill()
            except OSError:
                pass
            try:
                return process.wait(timeout=self._termination_grace), forced
            except OSError:
                return process.returncode, forced
            except subprocess.TimeoutExpired:
                return None, forced

    def _stop_group(self, process: subprocess.Popen) -> tuple[int | None, bool]:
        """Stop the session we launched, including surviving descendants.

        This controls the owned process group, not children that deliberately
        escape it into another session; it is not a process sandbox.
        """

        def send(sig: int) -> bool:
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                return False
            return True

        send(signal.SIGTERM)
        deadline = time.monotonic() + self._termination_grace
        # Reap the direct child, but do not interpret its exit as group exit.
        while time.monotonic() < deadline:
            process.poll()
            if not send(0):
                return process.wait(timeout=self._termination_grace), False
            time.sleep(min(self._poll_interval, max(0, deadline - time.monotonic())))
        forced = send(signal.SIGKILL)
        try:
            return process.wait(timeout=self._termination_grace), forced
        except subprocess.TimeoutExpired:
            return None, forced

    def _outcome(
        self,
        prepared: PreparedExecution,
        *,
        state: str,
        exit_status: int | None,
        termination: TerminationReason | None,
        process: ProcessIdentity | None,
        started: float,
    ) -> ExecutionOutcome:
        return ExecutionOutcome(
            state=state,  # type: ignore[arg-type]
            exit_status=exit_status,
            termination=termination,
            process=process,
            resource_usage=RuntimeResourceUsage(
                wall_time_seconds=max(0.0, self._monotonic() - started),
                cpu_time_seconds=None,
                peak_memory_mb=None,
                gpu_count=None,
            ),
            capabilities=prepared.capabilities,
            child_filesystem_sandbox="not-sandboxed",
            environment=prepared.environment_identities,
        )

    def _verify_prepared(
        self, prepared: PreparedExecution, context: OperationContext
    ) -> None:
        _, current = self._executable_identity(prepared.executable_path, context)
        if current != prepared.executable_identity.identity:
            raise framework_failure(
                "capability.incompatible",
                "The prepared executable changed before process launch.",
                context=context,
                retry="after-change",
                effect="none",
                details={"binding_id": prepared.executable_identity.id},
            )

    @staticmethod
    def _working_directory(
        resolver: PathResolverPort,
        working_directory: AnchoredPath,
        confined_paths: Sequence[AnchoredPath],
        context: OperationContext,
    ) -> str:
        if (
            working_directory.operation != "read"
            or working_directory.expected_kind != "directory"
        ):
            raise framework_failure(
                "capability.incompatible",
                "Execution requires a readable-directory path capability.",
                context=context,
                retry="never",
                effect="none",
            )
        resolver.revalidate(working_directory, context=context)
        for capability in confined_paths:
            resolver.revalidate(capability, context=context)
        root = Path(working_directory.root.physical_root)
        if working_directory.relative_path != ".":
            root = root.joinpath(*working_directory.relative_path.split("/"))
        return str(root)

    @staticmethod
    def _is_shell_command(argv: tuple[str, ...]) -> bool:
        program = Path(argv[0]).name
        if program not in _SHELL_PROGRAMS:
            return False
        # A version-controlled script may be passed as an ordinary argument,
        # but option-led shell invocations can select command-string evaluation
        # through forms such as ``-c``, ``-ec``, or ``--command``.
        return len(argv) < 2 or argv[1].startswith(("-", "+"))

    @staticmethod
    def _validate_environment(environment: Mapping[str, str]) -> None:
        for name, value in environment.items():
            if not name or "=" in name or "\x00" in name or "\x00" in value:
                raise ValueError("environment names and values must be process-safe")

    def _environment(
        self,
        declared: tuple[RuntimeEnvironmentSetting, ...],
        *,
        executable_directory: str,
    ) -> tuple[dict[str, str], tuple[NamedIdentity, ...]]:
        values = dict(self._baseline)
        baseline_path = values.get("PATH", "")
        path_entries = baseline_path.split(os.pathsep) if baseline_path else []
        if executable_directory not in path_entries:
            values["PATH"] = os.pathsep.join((executable_directory, *path_entries))
        impacts = {name: "operations" for name in values}
        for setting in declared:
            values[setting.name] = setting.value
            impacts[setting.name] = setting.impact
        self._validate_environment(values)
        identities = tuple(
            NamedIdentity(
                id=f"environment-{index:03d}",
                identity=IdentityValue(
                    kind=f"environment-setting-{impacts[name]}",
                    value=f"{name}:sha256:{hashlib.sha256(values[name].encode()).hexdigest()}",
                ),
            )
            for index, name in enumerate(sorted(values), start=1)
        )
        return values, identities

    @staticmethod
    def _executable_identity(
        value: str, context: OperationContext
    ) -> tuple[str, IdentityValue]:
        path = Path(value)
        if not path.is_absolute():
            raise framework_failure(
                "capability.incompatible",
                "A trusted executable binding must use an absolute host path.",
                context=context,
                retry="after-change",
                effect="none",
            )
        try:
            resolved = path.resolve(strict=True)
            status = resolved.stat()
            if not stat.S_ISREG(status.st_mode):
                raise OSError("not a regular file")
            digest = hashlib.sha256()
            with resolved.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
        except (OSError, RuntimeError) as error:
            raise framework_failure(
                "capability.unavailable",
                "The trusted executable binding cannot be read as a regular file.",
                context=context,
                retry="after-change",
                effect="none",
                details={"reason": type(error).__name__},
            ) from error
        return str(resolved), IdentityValue(
            kind="raw-file-sha256", value=f"sha256:{digest.hexdigest()}"
        )


__all__ = [
    "LocalProcessExecutor",
    "NeverCancelled",
    "ProcessHandle",
    "ProcessLauncher",
    "SubprocessLauncher",
]

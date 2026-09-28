"""One synchronous, journaled DVC experiment through the common executor port."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from pydantic import TypeAdapter, ValidationError

from agentic_researcher.adapters.dvc.admission import require_dvc_mutation
from agentic_researcher.adapters.dvc.commands import (
    DvcCommandFactory,
    DvcParameterOverride,
)
from agentic_researcher.adapters.dvc.inventory import revisions, verify_parameters
from agentic_researcher.adapters.dvc.output import DvcOutputError
from agentic_researcher.adapters.dvc.parameters import (
    encode_dvc_scalar,
    parse_stage_target,
)
from agentic_researcher.adapters.dvc.repository import (
    DvcRepositoryInspector,
    named_identity,
)
from agentic_researcher.domain import (
    CapabilityEnforcement,
    DvcStageExecution,
    ExecutableBinding,
    ExecutorDescriptor,
    IdentityValue,
    NamedIdentity,
    ProcessIdentity,
    ProjectSpec,
    Run,
    RuntimeResourceUsage,
    TerminationReason,
    canonical_bytes,
    canonical_digest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports.dvc import DvcRepositoryLocation
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.executors import (
    CancellationPort,
    ExecutionOutcome,
    LogStreamsPort,
    PreparedExecution,
    StartedCallback,
    SubmittedCallback,
)
from agentic_researcher.ports.paths import AnchoredPath, PathResolverPort
from agentic_researcher.ports.repositories import IdempotencyRepository

if TYPE_CHECKING:
    from agentic_researcher.adapters.dvc.admission import DvcAdmissionReport
    from agentic_researcher.adapters.dvc.git import GitInspectionRunner
    from agentic_researcher.adapters.dvc.planning import DvcPlanningIdentityResolver
    from agentic_researcher.adapters.dvc.repository import DvcInspectionLogFactory
    from agentic_researcher.adapters.dvc.runner import DvcCommandRunner
    from agentic_researcher.application.configuration import PlanningContext


class _ExecutionLogs:
    """Attach diagnostic locators to the existing framework-owned attempt logs."""

    def __init__(self, logs, key):
        self.stdout, self.stderr = logs.stdout, logs.stderr
        self.stdout_ref, self.stderr_ref = (
            f"attempt:{key}/stdout",
            f"attempt:{key}/stderr",
        )
        self._logs = logs

    def close(self, *, context):
        self._logs.close(context=context)


def _process_token(pid):
    """A PID alone cannot prove liveness after a restart/PID reuse."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if stat[0] == "Z":
            return None
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return f"{boot}:{stat[19]}"
    except (OSError, IndexError, UnicodeError):
        return None


def dvc_attempt_name(idempotency_key: str) -> str:
    """Return the stable adapter-owned DVC experiment name for one attempt."""
    return "ar-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:32]


def dvc_experiment_ref(baseline_oid: str, attempt_name: str) -> str:
    """Return the DVC 3.67 native ref admitted by the workspace capability gate."""
    if len(baseline_oid) not in {40, 64} or any(
        character not in "0123456789abcdef" for character in baseline_oid
    ):
        raise ValueError("a full lowercase Git baseline is required")
    if not attempt_name.startswith("ar-"):
        raise ValueError("an adapter-owned attempt name is required")
    return f"refs/exps/{baseline_oid[:2]}/{baseline_oid[2:]}/{attempt_name}"


class DvcProcessExecutor(DvcRepositoryInspector):
    """Execute a frozen dvc-stage Run, preserving all ambiguous effects.

    The injected planner/context revalidate frozen declarations immediately
    before mutation. Recovery uses the saved inventory and command facts and
    never calls exp run. No DVC private Python API is used.
    """

    def __init__(
        self,
        *,
        planning: DvcPlanningIdentityResolver,
        planning_context: PlanningContext,
        journal: IdempotencyRepository,
        resolver: PathResolverPort,
        admission: DvcAdmissionReport,
        logs: DvcInspectionLogFactory,
        runner: DvcCommandRunner | None = None,
        git: GitInspectionRunner | None = None,
        isolated_workspace: bool = False,
    ) -> None:
        super().__init__(
            resolver=resolver, admission=admission, logs=logs, runner=runner, git=git
        )
        self._planning = planning
        self._planning_context = planning_context
        self._journal = journal
        self._isolated_workspace = isolated_workspace

    def inspect(self) -> tuple[CapabilityEnforcement, ...]:
        return tuple(
            CapabilityEnforcement(capability=name, level=level, detail=detail)
            for name, level, detail in (
                (
                    "framework-path-confinement",
                    "enforced",
                    "Anchored framework paths are revalidated before launch.",
                ),
                (
                    "process-filesystem-sandbox",
                    "unavailable",
                    "DVC and its stage children are not filesystem-sandboxed.",
                ),
                (
                    "wall-timeout",
                    "enforced",
                    "The DVC control process has a bounded wall deadline.",
                ),
                (
                    "cancellation",
                    "enforced",
                    "Cooperative cancellation terminates and reaps the DVC process.",
                ),
                (
                    "cpu-limit",
                    "unavailable",
                    "CPU use is not constrained or reliably measured.",
                ),
                (
                    "memory-limit",
                    "unavailable",
                    "Memory use is not constrained or reliably measured.",
                ),
                (
                    "gpu-limit",
                    "unavailable",
                    "GPU use is not constrained or reliably measured.",
                ),
                (
                    "atomic-output-registration",
                    "enforced",
                    "The common application finalizer publishes immutable output records.",
                ),
            )
        )

    def prepare(
        self,
        project: ProjectSpec,
        run: Run,
        *,
        executor_id: str,
        executable: ExecutableBinding,
        context: OperationContext,
    ) -> PreparedExecution:
        if not isinstance(run.execution, DvcStageExecution):
            raise self._failure(
                "capability.unsupported",
                "DVC accepts dvc-stage Runs only; no local fallback.",
                context,
            )
        if (
            run.project_spec != specification_ref(project)
            or project != self._planning_context.project
        ):
            raise self._failure(
                "reference.stale",
                "DVC runtime does not bind this frozen Project.",
                context,
            )
        selected = [
            item for item in project.executors if item.enabled and item.kind == "dvc"
        ]
        if len(selected) != 1 or selected[0].id != executor_id:
            raise self._failure(
                "capability.unavailable",
                "Exactly one enabled DVC executor is required.",
                context,
            )
        adapter = next(
            item for item in project.adapters if item.id == selected[0].adapter_id
        )
        if (
            not adapter.enabled
            or adapter.kind != "dvc"
            or "execution" not in adapter.capabilities
        ):
            raise self._failure(
                "capability.unavailable",
                "The selected DVC adapter cannot execute.",
                context,
            )
        owners = {item.id: item for item in project.storage.backends}
        adapters = {item.id: item for item in project.adapters}
        if any(
            output.owning_backend not in owners
            or adapters[owners[output.owning_backend].adapter_id].kind != "dvc"
            for output in run.expected_outputs
        ):
            raise self._failure(
                "integrity.ambiguous-owner",
                "DVC stage outputs require a declared DVC owner, not a second filesystem owner.",
                context,
            )
        levels = {item.capability: item.level for item in self.inspect()}
        if any(
            levels.get(name, "unavailable") == "unavailable"
            for name in selected[0].required_capabilities
        ):
            raise self._failure(
                "capability.unavailable",
                "A required execution capability is unavailable.",
                context,
            )
        require_dvc_mutation(
            self.admission,
            required_capabilities=("experiment-run", "experiment-show-json"),
            context=context,
        )
        identity = IdentityValue(
            kind="raw-file-sha256", value=self.admission.executable.content_digest
        )
        if (
            executable.id != "dvc"
            or executable.identity != identity
            or Path(executable.path).resolve()
            != self.admission.executable.physical_path
        ):
            raise self._failure(
                "capability.incompatible",
                "DVC executable does not match its admission binding.",
                context,
            )
        frozen = {item.id: item.identity for item in run.dependency_identities}
        if frozen.get("dvc-executable") != identity or frozen.get(
            "dvc-version"
        ) != IdentityValue(kind="dvc-version", value=self.admission.version.raw):
            raise self._failure(
                "reference.stale", "DVC toolchain differs from the frozen Run.", context
            )
        capability_digest = canonical_digest(
            [
                {
                    "id": item.id,
                    "surface": item.surface,
                    "output": item.machine_output,
                    "available": item.available,
                    "failure": item.failure_code,
                }
                for item in self.admission.capabilities
            ]
        )
        if frozen.get("dvc-adapter") != IdentityValue(
            kind="adapter-version", value=self.admission.adapter_version
        ) or frozen.get("dvc-capability-report") != IdentityValue(
            kind="dvc-capabilities-v1", value=capability_digest
        ):
            raise self._failure(
                "reference.stale",
                "DVC adapter/capability report differs from the frozen Run.",
                context,
            )
        environment = tuple(
            (item.name, item.value) for item in run.execution.environment
        )
        if any(
            name.startswith(("DVC_", "GIT_", "PYTHON", "LD_"))
            or name in {"PATH", "HOME", "LANG", "LC_ALL", "TZ"}
            or "\x00" in value
            for name, value in environment
        ):
            raise self._failure(
                "capability.unsupported",
                "Declared environment cannot override the DVC control plane.",
                context,
            )
        return PreparedExecution(
            run=run,
            executor_id=executor_id,
            descriptor=ExecutorDescriptor(
                kind="dvc", name="dvc-process", version=self.admission.adapter_version
            ),
            argv=(),
            executable_path=str(self.admission.executable.physical_path),
            executable_identity=named_identity(
                "dvc-control-executable", identity.kind, identity.value
            ),
            environment=environment,
            environment_identities=(
                named_identity(
                    "dvc-declared-environment",
                    "ar-jcs-v1",
                    canonical_digest(run.execution.environment),
                ),
                self._runner.child_environment_identity(
                    self.admission.executable, environment
                ),
            ),
            capabilities=self.inspect(),
        )

    def _location_for(self, run, context):
        return DvcRepositoryLocation(
            self.resolver.authorize(
                ".", "read", expected_kind="directory", context=context
            ),
            self.resolver.authorize(
                run.execution.working_directory,
                "read",
                expected_kind="directory",
                context=context,
            ),
        )

    def _inventory(self, run, context, *, submitted=False):
        try:
            result = self._run(
                DvcCommandFactory.experiment_show(run.code_identity.revision),
                self._location_for(run, context),
                context=context,
            )
        except FrameworkFailure as error:
            if not submitted:
                raise
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="unknown",
                effect="unknown",
            ) from error
        try:
            return revisions(result.machine_output, run.code_identity.revision)
        except DvcOutputError as error:
            raise framework_failure(
                "integrity.incomplete-inventory",
                "DVC experiment identities are unavailable or ambiguous.",
                context=context,
                retry="unknown" if submitted else "after-change",
                effect="unknown" if submitted else "none",
                details={
                    "reason": str(error),
                    "stdout_ref": result.stdout_ref,
                    "stderr_ref": result.stderr_ref,
                },
            ) from error

    def _paths(self, operation, context, revision=None):
        raw = self._git.run(
            operation,
            cwd=Path(self.resolver.project_root.physical_root),
            revision=revision,
            context=context,
        )
        try:
            paths = raw.decode("utf-8").split("\x00")
            return sorted(path for path in paths if path)
        except UnicodeError as error:
            raise self._failure(
                "capability.unsupported", "Git paths must be UTF-8.", context
            ) from error

    def _snapshot(self, run, context):
        hashes = {}
        modes = {}
        for path in (
            *self._paths("tracked", context),
            *self._paths("untracked", context),
            *self._planning.input_paths,
        ):
            hashes[path] = self.file_identity(
                "file", path, context=context
            ).identity.value
            cap = self.resolver.authorize(
                path, "read", expected_kind="file", context=context
            )
            modes[path] = bool(cap.entry_identity.permissions & 0o100)
        # Local configuration is ignored by Git but controls DVC behavior.
        for path in (".dvc/config", ".dvc/config.local"):
            try:
                hashes[path] = self.file_identity(
                    "file", path, context=context
                ).identity.value
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                hashes[path] = None
        return {
            "tracked": self._paths("tracked", context),
            "files": hashes,
            "modes": modes,
            "index": self._index(context),
            "inventory": [item.oid for item in self._inventory(run, context)],
        }

    def _index(self, context):
        raw = self._git.run(
            "index-state",
            cwd=Path(self.resolver.project_root.physical_root),
            context=context,
        )
        try:
            result = {}
            for entry in raw.decode("utf-8").split("\x00"):
                if not entry:
                    continue
                header, path = entry.split("\t", 1)
                mode, oid, stage = header.split(" ")
                if stage != "0" or path in result:
                    raise ValueError("unmerged or duplicate index entry")
                result[path] = {"mode": mode, "oid": oid}
            return result
        except (ValueError, UnicodeError) as error:
            raise self._failure(
                "conflict.concurrent-change",
                "Git index state is unavailable or ambiguous.",
                context,
            ) from error

    def _command(self, prepared, context):
        if context.idempotency_key is None or context.reconciliation_operation is None:
            raise self._failure(
                "input.invalid",
                "DVC execution requires an idempotency key and reconciliation operation.",
                context,
            )
        execution = prepared.run.execution
        parent = PurePosixPath(parse_stage_target(execution.target).pipeline).parent
        parameters = tuple(
            DvcParameterOverride(
                str(parent / item.parameter_file),
                item.key,
                encode_dvc_scalar(item.values[0]),
            )
            for item in execution.parameter_overrides
        )
        name = dvc_attempt_name(context.idempotency_key)
        return DvcCommandFactory.experiment_run(
            attempt_name=name, parameters=parameters, target=execution.target
        ), name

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
        if resolver is not self.resolver:
            logs.close(context=context)
            raise self._failure(
                "capability.incompatible",
                "DVC must use the pinned runtime path resolver.",
                context,
            )
        try:
            for path in (working_directory, *confined_paths):
                resolver.revalidate(path, context=context)
        except BaseException:
            logs.close(context=context)
            raise
        try:
            command, name = self._command(prepared, context)
            digest = canonical_digest(
                {
                    "run": prepared.run.exact_ref(),
                    "argv": ("dvc", *command.arguments),
                    "root": resolver.project_root.physical_root,
                }
            )
            reservation = self._journal.reserve(digest, context=context)
        except BaseException:
            logs.close(context=context)
            raise
        if "dvc.submitted" in reservation.completed_steps:
            logs.close(context=context)
            return self.reconcile(prepared=prepared, resolver=resolver, context=context)
        try:
            if (
                working_directory.logical_path
                != prepared.run.execution.working_directory
            ):
                raise self._failure(
                    "capability.incompatible",
                    "DVC working directory differs from the frozen Run.",
                    context,
                )
            if self._isolated_workspace:
                self._planning.verify_run(
                    prepared.run,
                    self._planning_context,
                    isolated_workspace=True,
                )
            else:
                self._planning.verify_run(prepared.run, self._planning_context)
            before = self._snapshot(prepared.run, context)
            before["environment"] = prepared.environment_identities
            if any(
                item.name == name for item in self._inventory(prepared.run, context)
            ):
                raise self._failure(
                    "reference.ambiguous",
                    "The attempt name already exists before submission.",
                    context,
                )
            reservation = self._step(reservation, "dvc.before", before, context)
        except BaseException:
            logs.close(context=context)
            raise

        holder = {"reservation": reservation}
        # Journal initialization can legitimately create generated-state
        # directories beneath cwd. Refresh only the same authorized logical
        # directory after frozen bindings were independently revalidated.
        working_directory = self._location_for(prepared.run, context).working_directory

        def submitted():
            holder["reservation"] = self._step(
                holder["reservation"],
                "dvc.submitted",
                {"argv": ("dvc", *command.arguments), "name": name},
                context,
            )
            on_submitted()

        def started(pid):
            holder["reservation"] = self._step(
                holder["reservation"],
                "dvc.process",
                {"pid": pid, "token": _process_token(pid)},
                context,
            )
            on_started(
                ProcessIdentity(
                    pid=pid, executable=prepared.executable_identity.identity
                )
            )

        try:
            result = self._runner.run(
                command,
                executable=self.admission.executable,
                admission=self.admission,
                resolver=resolver,
                working_directory=working_directory,
                logs=_ExecutionLogs(logs, context.idempotency_key),
                cancellation=cancellation,
                timeout_seconds=prepared.run.resources.wall_time_seconds,
                context=context,
                on_submitted=submitted,
                on_started=started,
                environment=dict(prepared.environment),
            )
        except FrameworkFailure as error:
            if error.code != "execution.submit-failed":
                raise
            holder["reservation"] = self._step(
                holder["reservation"],
                "dvc.command",
                {"state": "failed", "exit_status": None, "wall": 0.0, "pid": None},
                context,
            )
        else:
            holder["reservation"] = self._step(
                holder["reservation"],
                "dvc.command",
                {
                    "state": result.state,
                    "exit_status": result.exit_status,
                    "pid": result.pid,
                    "wall": max(
                        0.0, (result.finished_at - result.started_at).total_seconds()
                    ),
                    "started_at": result.started_at.isoformat(),
                    "finished_at": result.finished_at.isoformat(),
                    "argv": result.argv,
                    "output_error": result.output_error,
                },
                context,
            )
        return self.reconcile(prepared=prepared, resolver=resolver, context=context)

    def _step(self, reservation, step, value, context):
        return self._journal.record_step(
            reservation, step, payload=canonical_bytes(value).decode(), context=context
        )

    def _payload(self, reservation, step, context):
        try:
            return json.loads(reservation.payload_for(step))
        except (ValueError, TypeError) as error:
            raise self._failure(
                "integrity.corrupt-record",
                "DVC execution checkpoint is malformed.",
                context,
            ) from error

    def _verify_effects(self, run, before, revision, context):
        root = Path(self.resolver.project_root.physical_root)
        if (
            self._git_line("baseline", root, context=context)
            != run.code_identity.revision
        ):
            raise framework_failure(
                "conflict.concurrent-change",
                "Git baseline changed after submission.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        parent = (
            PurePosixPath(run.execution.working_directory)
            / PurePosixPath(parse_stage_target(run.execution.target).pipeline).parent
        )
        allowed = {
            str(parent / "dvc.lock"),
            *(
                str(parent / item.parameter_file)
                for item in run.execution.parameter_overrides
            ),
        }
        tracked = self._paths("tracked", context)
        index = self._index(context)
        if any(
            index.get(path) != before["index"].get(path)
            for path in set(index) | set(before["index"])
            if path not in allowed
        ):
            raise framework_failure(
                "conflict.concurrent-change",
                "Unexpected staged/index changes after DVC submission.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        if revision:
            workspace_difference = set(
                self._paths("workspace-diff", context, revision.oid)
            )
            unexpected_difference = workspace_difference - allowed
            if unexpected_difference:
                raise framework_failure(
                    "conflict.concurrent-change",
                    "Workspace differs from the exact experiment tree outside "
                    "the declared DVC lock and parameter effects.",
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"paths": ", ".join(sorted(unexpected_difference))},
                )
        unexpected_inventory = (
            set()
            if revision is None
            else set(self._paths("revision-paths", context, revision.oid))
            .symmetric_difference(tracked)
            .difference(allowed)
        )
        if tracked != before["tracked"] or unexpected_inventory:
            raise framework_failure(
                "conflict.concurrent-change",
                "Tracked repository inventory changed after submission.",
                context=context,
                retry="unknown",
                effect="unknown",
                details={"paths": ", ".join(sorted(unexpected_inventory))},
            )
        for path, expected in before["files"].items():
            try:
                observed = self.file_identity(
                    "file", path, context=context
                ).identity.value
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                observed = None
            if path not in allowed and observed != expected:
                raise framework_failure(
                    "conflict.concurrent-change",
                    "Unexpected repository changes after DVC submission.",
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"path": path},
                )
            if observed is not None and path in before["modes"]:
                cap = self.resolver.authorize(
                    path, "read", expected_kind="file", context=context
                )
                if (
                    bool(cap.entry_identity.permissions & 0o100)
                    != before["modes"][path]
                ):
                    raise framework_failure(
                        "conflict.concurrent-change",
                        "File mode changed after DVC submission.",
                        context=context,
                        retry="unknown",
                        effect="unknown",
                        details={"path": path},
                    )
            if revision and path in tracked:
                committed = raw_octets_digest(
                    self._git.run(
                        "revision-file",
                        cwd=root,
                        revision=revision.oid,
                        path=path,
                        context=context,
                    )
                )
                if committed != observed:
                    raise framework_failure(
                        "conflict.concurrent-change",
                        "Workspace does not match the exact experiment commit.",
                        context=context,
                        retry="unknown",
                        effect="unknown",
                        details={"path": path},
                    )
        if any(
            path not in before["files"] and path not in allowed
            for path in self._paths("untracked", context)
        ):
            raise framework_failure(
                "conflict.concurrent-change",
                "Unexpected untracked files after DVC submission.",
                context=context,
                retry="unknown",
                effect="unknown",
            )

    def submission_recorded(self, *, context: OperationContext) -> bool:
        reservation = self._journal.read(context=context)
        return (
            reservation is not None and "dvc.submitted" in reservation.completed_steps
        )

    def reconcile(
        self,
        *,
        prepared: PreparedExecution,
        resolver: PathResolverPort,
        context: OperationContext,
    ) -> ExecutionOutcome:
        reservation = self._journal.read(context=context)
        if reservation is None or "dvc.submitted" not in reservation.completed_steps:
            raise self._failure(
                "state.not-ready",
                "There is no recorded DVC submission to reconcile.",
                context,
            )
        command, _ = self._command(prepared, context)
        expected_digest = canonical_digest(
            {
                "run": prepared.run.exact_ref(),
                "argv": ("dvc", *command.arguments),
                "root": resolver.project_root.physical_root,
            }
        )
        if (
            resolver is not self.resolver
            or reservation.request_digest != expected_digest
        ):
            raise self._failure(
                "conflict.idempotency",
                "DVC recovery does not bind the submitted Run/repository/argv.",
                context,
            )
        cached = reservation.payload_for("dvc.outcome")
        if cached is not None:
            try:
                return TypeAdapter(ExecutionOutcome).validate_json(cached)
            except ValidationError as error:
                raise self._failure(
                    "integrity.corrupt-record", "DVC outcome is malformed.", context
                ) from error
        before = self._payload(reservation, "dvc.before", context)
        submitted = self._payload(reservation, "dvc.submitted", context)
        command = (
            self._payload(reservation, "dvc.command", context)
            if "dvc.command" in reservation.completed_steps
            else {}
        )
        process = (
            self._payload(reservation, "dvc.process", context)
            if "dvc.process" in reservation.completed_steps
            else {}
        )
        inventory = self._inventory(prepared.run, context, submitted=True)
        if (
            process.get("token") is not None
            and _process_token(process["pid"]) == process["token"]
        ):
            raise framework_failure(
                "state.not-ready",
                "The recorded DVC control process remains active; no resubmission.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        new = [item for item in inventory if item.oid not in before["inventory"]]
        if len(new) > 1 or (new and new[0].name != submitted["name"]):
            raise framework_failure(
                "reference.ambiguous",
                "DVC inventory does not identify exactly one expected new revision.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        revision = new[0] if new else None
        if revision and revision.active:
            raise framework_failure(
                "state.not-ready",
                "DVC experiment remains active; no resubmission.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        try:
            self._verify_effects(prepared.run, before, revision, context)
        except FrameworkFailure as error:
            if error.error.error.effect != "none":
                raise
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="unknown",
                effect="unknown",
                details={"cause_code": error.code},
            ) from error
        if revision:
            root = Path(resolver.project_root.physical_root)
            if (
                self._git.run(
                    "revision-type", cwd=root, revision=revision.oid, context=context
                )
                != b"commit\n"
            ):
                raise framework_failure(
                    "integrity.incomplete-inventory",
                    "Experiment revision is not a Git commit.",
                    context=context,
                    retry="unknown",
                    effect="unknown",
                )
            try:
                verify_parameters(
                    revision,
                    (
                        (
                            str(
                                PurePosixPath(
                                    parse_stage_target(
                                        prepared.run.execution.target
                                    ).pipeline
                                ).parent
                                / item.parameter_file
                            ),
                            item.key,
                            item.values[0],
                        )
                        for item in prepared.run.execution.parameter_overrides
                    ),
                )
            except DvcOutputError as error:
                raise framework_failure(
                    "integrity.incomplete-inventory",
                    "Required experiment parameter facts are unavailable.",
                    context=context,
                    retry="unknown",
                    effect="unknown",
                    details={"reason": str(error)},
                ) from error
        reservation = self._step(
            reservation,
            "dvc.revision",
            {"oid": None if revision is None else revision.oid},
            context,
        )
        state, status = command.get("state"), command.get("exit_status")
        termination = None
        if state == "succeeded" and revision is not None:
            terminal = "succeeded"
        elif state == "cancelled":
            terminal, termination = (
                "cancelled",
                TerminationReason(
                    kind="cancelled", message="DVC execution was cancelled and reaped."
                ),
            )
        elif state == "timed-out":
            terminal, termination = (
                "failed",
                TerminationReason(
                    kind="timeout",
                    message="DVC execution exceeded its wall deadline and was reaped.",
                ),
            )
        elif state in {"failed", "output-rejected"}:
            terminal, termination = (
                "failed",
                TerminationReason(
                    kind="exit-status"
                    if state == "failed" and status is not None
                    else "executor-error",
                    message="DVC command failed; diagnostic logs are preserved.",
                ),
            )
        else:
            terminal, termination = (
                "lost",
                TerminationReason(
                    kind="lost",
                    message="DVC process outcome or exact new revision is unavailable; no resubmission.",
                ),
            )
        if terminal != "succeeded" and status == 0:
            status = None  # Unknown outcome is not a fabricated failed exit code.
        frozen = {item.id: item for item in prepared.run.dependency_identities}
        identities = [
            frozen["dvc-repository-baseline"],
            frozen["dvc-version"],
            frozen["dvc-capability-report"],
            named_identity(
                "dvc-invocation",
                "dvc-invocation-v1",
                canonical_bytes(
                    {
                        "argv": submitted["argv"],
                        "parameters": prepared.run.execution.parameter_overrides,
                        "command": command,
                        "execution_or_cache_restore": "unavailable",
                    }
                ).decode(),
            ),
        ]
        if revision:
            baseline = frozen["dvc-repository-baseline"].identity.value.split("/", 1)[0]
            prefix = baseline.rsplit(":", 1)[0]
            identities.append(
                named_identity(
                    "dvc-experiment-revision",
                    "dvc-experiment-revision-v1",
                    f"{prefix}:{revision.oid}",
                )
            )
        outcome = ExecutionOutcome(
            state=terminal,
            exit_status=status,
            termination=termination,
            process=ProcessIdentity(
                pid=process["pid"], executable=prepared.executable_identity.identity
            )
            if process
            else None,
            resource_usage=RuntimeResourceUsage(
                wall_time_seconds=command.get("wall", 0.0)
            ),
            capabilities=prepared.capabilities,
            child_filesystem_sandbox="not-sandboxed",
            environment=tuple(
                NamedIdentity.model_validate(item) for item in before["environment"]
            ),
            identities=tuple(identities),
        )
        self._step(reservation, "dvc.outcome", asdict(outcome), context)
        return outcome


__all__ = ["DvcProcessExecutor", "dvc_attempt_name", "dvc_experiment_ref"]

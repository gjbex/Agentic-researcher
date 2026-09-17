"""Read-only repository and concrete-stage inspection behind the DVC port."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from agentic_researcher.adapters.dvc.admission import DvcAdmissionReport
from agentic_researcher.adapters.dvc.commands import DvcCommand, DvcCommandFactory
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.adapters.dvc.parameters import (
    DvcProjectionError,
    parse_stage_target,
    project_parameter_dependencies,
)
from agentic_researcher.adapters.dvc.runner import DvcCommandRunner
from agentic_researcher.application.paths import portable_path_parts
from agentic_researcher.domain import (
    IdentityValue,
    NamedIdentity,
    canonical_digest,
    raw_octets_digest,
)
from agentic_researcher.ports.dvc import (
    DvcLogStreamsPort,
    DvcRepositoryLocation,
    DvcRepositorySnapshotRequest,
    DvcRepositorySnapshotResult,
    DvcStageBindingRequest,
    DvcStageBindingResult,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import PathResolverPort

DvcInspectionLogFactory = Callable[[DvcCommand], DvcLogStreamsPort]


def named_identity(id: str, kind: str, value: str) -> NamedIdentity:
    return NamedIdentity(id=id, identity=IdentityValue(kind=kind, value=value))


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


class DvcRepositoryInspector:
    """Implement the repository-snapshot and stage-binding DVC port operations.

    Mutation, materialization, and experiment operations belong to subsequent
    work packages. Log destinations are supplied by the framework caller.
    """

    def __init__(
        self,
        *,
        resolver: PathResolverPort,
        admission: DvcAdmissionReport,
        logs: DvcInspectionLogFactory,
        runner: DvcCommandRunner | None = None,
        git: GitInspectionRunner | None = None,
    ) -> None:
        self.resolver = resolver
        self.admission = admission
        self._logs = logs
        self._runner = runner or DvcCommandRunner()
        self._git = git or GitInspectionRunner()

    def _failure(self, code, message: str, context: OperationContext):
        return framework_failure(
            code, message, context=context, retry="after-change", effect="none"
        )

    def _git_line(self, operation, root: Path, *, context: OperationContext) -> str:
        try:
            text = self._git.run(operation, cwd=root, context=context).decode("utf-8")
        except UnicodeError as error:
            raise self._failure(
                "capability.unsupported",
                "Git inspection requires UTF-8 paths and identities.",
                context,
            ) from error
        line = text.removesuffix("\n")
        if not line or "\n" in line or "\r" in line:
            raise self._failure(
                "capability.unsupported",
                "Git inspection requires one bounded identity line.",
                context,
            )
        return line

    def _location(
        self, location: DvcRepositoryLocation, *, context: OperationContext
    ) -> Path:
        for capability in (location.repository, location.working_directory):
            if (
                capability.operation != "read"
                or capability.expected_kind != "directory"
            ):
                raise self._failure(
                    "capability.incompatible",
                    "Repository inspection requires readable directories.",
                    context,
                )
            self.resolver.revalidate(capability, context=context)
        root = self.resolver.project_root
        if (
            location.repository.root.physical_root != root.physical_root
            or location.repository.relative_path != "."
        ):
            raise self._failure(
                "input.path-invalid",
                "The repository must be the pinned Project root.",
                context,
            )
        if location.working_directory.root.physical_root != root.physical_root:
            raise self._failure(
                "input.path-invalid",
                "The working directory must be within the Project root.",
                context,
            )
        return Path(root.physical_root)

    def _run(self, command, location, *, context):
        self._location(location, context=context)
        result = self._runner.run(
            command,
            executable=self.admission.executable,
            admission=self.admission,
            resolver=self.resolver,
            working_directory=location.working_directory,
            logs=self._logs(command),
            cancellation=_NeverCancelled(),
            timeout_seconds=10.0,
            context=context,
        )
        if result.state != "succeeded":
            code = {
                "output-rejected": result.error_code or "capability.unsupported",
                "timed-out": "execution.timeout",
                "cancelled": "execution.cancelled",
                "lost": "execution.lost",
                "failed": "reference.not-found",
            }[result.state]
            raise framework_failure(
                code,
                "DVC repository inspection did not complete successfully.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "operation": command.operation,
                    "stdout_ref": result.stdout_ref,
                    "stderr_ref": result.stderr_ref,
                },
            )
        return result

    def read_file(self, path: str, *, context: OperationContext) -> bytes:
        capability = self.resolver.authorize(
            path, "read", expected_kind="file", context=context
        )
        if capability.entry_identity.size > 1_048_576:
            raise self._failure(
                "capability.unsupported", "Inspection metadata exceeds 1 MiB.", context
            )
        payload = self.resolver.read_bytes(capability, context=context)
        if len(payload) > 1_048_576:
            raise self._failure(
                "capability.unsupported", "Inspection metadata exceeds 1 MiB.", context
            )
        return payload

    def file_identity(self, id: str, path: str, *, context: OperationContext):
        capability = self.resolver.authorize(
            path, "hash", expected_kind="file", context=context
        )
        content = self.resolver.hash_file(capability, context=context)
        return named_identity(id, "raw-file-sha256", content.digest)

    def _dirty_entry(self, root: Path, path: str, *, context: OperationContext):
        parts = portable_path_parts(path)
        if not parts:
            raise self._failure(
                "capability.unsupported", "Git returned a non-file dirty path.", context
            )
        parent = "/".join(parts[:-1]) or "."
        try:
            capability = self.resolver.authorize(
                parent, "read", expected_kind="directory", context=context
            )
        except FrameworkFailure as error:
            if error.code == "reference.not-found":
                return {"mode": "absent", "content": "absent"}
            raise
        self.resolver.revalidate(capability, context=context)
        physical = root.joinpath(*parts)
        try:
            status = physical.lstat()
        except FileNotFoundError:
            return {"mode": "absent", "content": "absent"}
        if stat.S_ISLNK(status.st_mode):
            mode = "120000"
            target = os.readlink(physical)
            target.encode("utf-8", errors="strict")
            content = {"symlink_target": target}
        elif stat.S_ISREG(status.st_mode):
            mode = "100755" if status.st_mode & stat.S_IXUSR else "100644"
            content = {
                "sha256": self.file_identity(
                    "dirty-file", path, context=context
                ).identity.value
            }
        else:
            raise self._failure(
                "capability.unsupported",
                "Dirty directories, submodules, and special files are unsupported.",
                context,
            )
        self.resolver.revalidate(capability, context=context)
        return {"mode": mode, "content": content}

    def _dirty_projection(self, payload: bytes, root: Path, *, context):
        try:
            records = payload.decode("utf-8", errors="strict").split("\x00")
            entries = []
            index = 0
            while index < len(records):
                record = records[index]
                index += 1
                if not record:
                    continue
                source = None
                if record.startswith("1 "):
                    fields = record.split(" ", 8)
                    if len(fields) != 9:
                        raise ValueError("malformed porcelain entry")
                    path = fields[-1]
                elif record.startswith("2 "):
                    fields = record.split(" ", 9)
                    if len(fields) != 10 or index >= len(records):
                        raise ValueError("malformed rename entry")
                    path, source = fields[-1], records[index]
                    portable_path_parts(source)
                    index += 1
                elif record.startswith("? "):
                    path = record[2:]
                    fields = ["?", "??"]
                else:
                    raise ValueError("unmerged or unsupported porcelain entry")
                entry = {
                    "path": path,
                    "rename_source": source,
                    "git": fields[:-1] if fields[0] != "?" else fields,
                    "worktree": self._dirty_entry(root, path, context=context),
                }
                entries.append(entry)
            return sorted(
                entries, key=lambda entry: (entry["path"], entry["rename_source"] or "")
            )
        except (UnicodeError, ValueError) as error:
            raise self._failure(
                "capability.unsupported",
                "Unsupported Git dirty-tree projection.",
                context,
            ) from error

    def snapshot_repository(
        self, request: DvcRepositorySnapshotRequest, *, context: OperationContext
    ) -> DvcRepositorySnapshotResult:
        root = self._location(request.location, context=context)
        version = self._run(
            DvcCommandFactory.version(), request.location, context=context
        )
        if version.machine_output != self.admission.version.raw:
            raise self._failure(
                "reference.stale",
                "The admitted DVC version changed before repository inspection.",
                context,
            )
        git_root = self._git_line("root", root, context=context)
        if git_root != str(root):
            raise self._failure(
                "input.path-invalid",
                "Git root differs from the pinned Project root.",
                context,
            )
        result = self._run(
            DvcCommandFactory.repository_root(), request.location, context=context
        )
        text = result.machine_output
        cwd = root / request.location.working_directory.relative_path
        expected_root = os.path.relpath(root, cwd)
        if not isinstance(text, str) or text.splitlines() not in (
            [expected_root],
            [str(root)],
        ):
            raise self._failure(
                "capability.unsupported",
                "DVC root differs from the pinned Git/Project root.",
                context,
            )
        self.resolver.authorize(
            ".dvc", "read", expected_kind="directory", context=context
        )
        baseline = self._git_line("baseline", root, context=context)
        object_format = self._git_line("object-format", root, context=context)
        length = {"sha1": 40, "sha256": 64}.get(object_format)
        if length is None or re.fullmatch(f"[0-9a-f]{{{length}}}", baseline) is None:
            raise self._failure(
                "capability.unsupported",
                "Unsupported Git object format or baseline.",
                context,
            )
        dirty = self._git.run("dirty", cwd=root, context=context)
        projection = self._dirty_projection(dirty, root, context=context)
        dirty_digest = canonical_digest(projection)
        state = (
            f"dirty-sha256:{dirty_digest.removeprefix('sha256:')}"
            if projection
            else "clean"
        )
        project_uid = request.location.repository.project_spec.project_uid
        identities = [
            named_identity(
                "dvc-repository-baseline",
                "dvc-repository-baseline-v1",
                f"{project_uid}@git-{object_format}:{baseline}/{state}",
            ),
            named_identity("git-program", "raw-file-sha256", self._git.digest),
            self.file_identity("dvc-config", ".dvc/config", context=context),
        ]
        # Local config changes can redirect future materialization and must drift.
        if (root / ".dvc/config.local").exists() or (
            root / ".dvc/config.local"
        ).is_symlink():
            identities.append(
                self.file_identity(
                    "dvc-local-config", ".dvc/config.local", context=context
                )
            )
        if projection:
            identities.append(
                named_identity("git-dirty-tree", "git-dirty-tree-v1", dirty_digest)
            )
        current_dirty = self._git.run("dirty", cwd=root, context=context)
        if (
            dirty != current_dirty
            or projection
            != self._dirty_projection(current_dirty, root, context=context)
            or baseline != self._git_line("baseline", root, context=context)
        ):
            raise self._failure(
                "conflict.concurrent-change",
                "Git state changed during inspection.",
                context,
            )
        return DvcRepositorySnapshotResult(
            git_root=git_root,
            dvc_root=str(root),
            baseline_oid=baseline,
            object_format=object_format,
            dirty=bool(projection),
            identities=tuple(identities),
            evidence=result.operation_evidence(),
        )

    def resolve_stage(
        self, request: DvcStageBindingRequest, *, context: OperationContext
    ) -> DvcStageBindingResult:
        try:
            target = parse_stage_target(request.target)
        except ValueError as error:
            raise self._failure("input.invalid", str(error), context) from error
        self._location(request.location, context=context)
        working = request.location.working_directory.relative_path
        prefix = "" if working == "." else working + "/"
        pipeline = prefix + target.pipeline
        payload = self.read_file(pipeline, context=context)
        try:
            dependencies = project_parameter_dependencies(payload, target.stage)
        except DvcProjectionError as error:
            raise self._failure(
                "capability.unsupported", str(error), context
            ) from error
        result = self._run(
            DvcCommandFactory.stage_list(target.pipeline),
            request.location,
            context=context,
        )
        text = result.machine_output
        if not isinstance(text, str):
            raise self._failure(
                "capability.unsupported", "Stage listing is not bounded text.", context
            )
        names = text.splitlines()
        try:
            for name in names:
                parse_stage_target(name)
        except ValueError as error:
            raise self._failure(
                "capability.unsupported", "Unsupported stage-list grammar.", context
            ) from error
        # DVC qualifies pipeline names relative to its operation cwd.
        selected = (
            target.stage
            if target.pipeline == "dvc.yaml"
            else f"{target.pipeline}:{target.stage}"
        )
        if len(names) != len(set(names)):
            raise self._failure(
                "capability.unsupported", "Ambiguous duplicate stage listing.", context
            )
        if selected not in names:
            raise self._failure(
                "reference.not-found",
                "The selected concrete DVC stage is unavailable.",
                context,
            )
        identities = [
            named_identity(
                "dvc-pipeline", "raw-file-sha256", raw_octets_digest(payload)
            )
        ]
        lock = str(PurePosixPath(pipeline).with_name("dvc.lock"))
        root = Path(self.resolver.project_root.physical_root)
        if (root / lock).exists() or (root / lock).is_symlink():
            identities.append(self.file_identity("dvc-lock", lock, context=context))
        else:
            identities.append(named_identity("dvc-lock", "file-availability", "absent"))
        pipeline_parent = str(PurePosixPath(pipeline).parent)
        for index, file in enumerate(
            dict.fromkeys(dep.parameter_file for dep in dependencies)
        ):
            path = file if pipeline_parent == "." else f"{pipeline_parent}/{file}"
            identities.append(
                self.file_identity(f"dvc-parameter-file-{index}", path, context=context)
            )
        projection = {
            "version": "dvc-parameter-dependencies-v1",
            "working_directory": working,
            "target": request.target,
            "pipeline": pipeline,
            "parameters": [
                {"file": dep.parameter_file, "key": dep.key} for dep in dependencies
            ],
            "files": [
                {"id": item.id, "identity": item.identity} for item in identities
            ],
        }
        identities.append(
            named_identity(
                "dvc-stage-binding",
                "dvc-parameter-dependencies-v1",
                canonical_digest(projection),
            )
        )
        if payload != self.read_file(pipeline, context=context):
            raise self._failure(
                "conflict.concurrent-change",
                "Pipeline changed during stage inspection.",
                context,
            )
        return DvcStageBindingResult(
            target=request.target,
            parameter_dependencies=dependencies,
            identities=tuple(identities),
            evidence=result.operation_evidence(),
        )

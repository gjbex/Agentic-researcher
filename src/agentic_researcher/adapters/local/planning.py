"""Production identity inspection for direct-argv execution."""

from __future__ import annotations

import hashlib
import os
import platform
import stat
from pathlib import Path

from agentic_researcher import __version__
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.application.configuration import (
    PlanningContext,
    PlanningIdentitySnapshot,
    ResolvedInputIdentity,
)
from agentic_researcher.application.input_bindings import verify_declared_inputs
from agentic_researcher.application.paths import portable_path_parts
from agentic_researcher.control_plane import control_plane_identities
from agentic_researcher.domain import (
    ArgvExecution,
    CapabilityCheck,
    CodeIdentity,
    ExecutableBinding,
    IdentityValue,
    NamedIdentity,
    canonical_digest,
    specification_ref,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.executors import ExecutorPort
from agentic_researcher.ports.inputs import InputVerificationPort
from agentic_researcher.ports.paths import PathResolverPort


def inspect_local_executable(
    binding: ExecutableBinding, *, context: OperationContext
) -> ExecutableBinding:
    """Resolve and hash one explicitly trusted executable binding."""
    path = Path(binding.path)
    if not path.is_absolute():
        raise framework_failure(
            "capability.incompatible",
            "A trusted executable binding must use an absolute host path.",
            context=context,
            retry="after-change",
            effect="none",
            details={"binding_id": binding.id},
        )
    try:
        physical = path.resolve(strict=True)
        entry = physical.stat()
        if not stat.S_ISREG(entry.st_mode) or not os.access(physical, os.X_OK):
            raise OSError("not an executable regular file")
        digest = hashlib.sha256()
        with physical.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
    except (OSError, RuntimeError) as error:
        raise framework_failure(
            "capability.unavailable",
            "The trusted executable binding is unavailable.",
            context=context,
            retry="after-change",
            effect="none",
            details={"binding_id": binding.id, "reason": type(error).__name__},
        ) from error
    observed = IdentityValue(
        kind="raw-file-sha256", value=f"sha256:{digest.hexdigest()}"
    )
    if binding.identity != observed:
        raise framework_failure(
            "integrity.digest-mismatch",
            "The trusted executable does not match its declared identity.",
            context=context,
            retry="after-change",
            effect="none",
            details={"binding_id": binding.id},
        )
    return binding.model_copy(update={"path": str(physical)})


class LocalPlanningIdentityResolver:
    """Capture exact Git, executable, input, runtime, and capability identities."""

    def __init__(
        self,
        *,
        resolver: PathResolverPort,
        executable: ExecutableBinding,
        inputs: InputVerificationPort,
        executor: ExecutorPort,
        operation_context: OperationContext,
        git: GitInspectionRunner | None = None,
    ) -> None:
        self._resolver = resolver
        self._executable = executable
        self._inputs = inputs
        self._executor = executor
        self._context = operation_context
        self._git = git or GitInspectionRunner()

    def capture(self, context: PlanningContext) -> PlanningIdentitySnapshot:
        if not isinstance(context.experiment.execution, ArgvExecution):
            raise self._failure(
                "capability.unsupported",
                "The local identity resolver accepts direct-argv Experiments only.",
            )
        root = self._resolver.project_root
        project_root = self._resolver.authorize(
            ".", "read", expected_kind="directory", context=self._context
        )
        if (
            str(Path(context.project_root).resolve()) != root.physical_root
            or specification_ref(context.project) != project_root.project_spec
        ):
            raise self._failure(
                "reference.stale",
                "The planning context differs from the pinned Project root.",
            )
        executable = inspect_local_executable(self._executable, context=self._context)
        if context.experiment.execution.argv[0] != executable.id:
            raise self._failure(
                "capability.incompatible",
                "The trusted executable binding does not identify argv[0].",
            )
        self._verify_site_binding(context, executable)
        verified = verify_declared_inputs(
            context.project,
            context.study,
            context.experiment,
            self._inputs,
            context=self._context,
        )
        baseline, dirty_digest, git_identities = self._repository_identity(
            Path(root.physical_root)
        )
        capabilities = tuple(
            CapabilityCheck(
                id=item.capability,
                available=item.level != "unavailable",
                detail=item.detail,
            )
            for item in self._executor.inspect()
        ) + (
            CapabilityCheck(
                id="local-executor",
                available=True,
                detail="The explicitly bound shell-free local executor is admitted.",
            ),
        )
        return PlanningIdentitySnapshot(
            inputs=tuple(
                ResolvedInputIdentity(
                    input_id=item.id,
                    identity=IdentityValue(kind="sha256", value=result.identity.digest),
                )
                for item, result in zip(
                    context.experiment.inputs, verified, strict=True
                )
            ),
            code=CodeIdentity(
                repository=".",
                revision=baseline,
                dirty=dirty_digest is not None,
                dirty_tree_digest=dirty_digest,
            ),
            control_plane=NamedIdentity(
                id="agentic-researcher",
                identity=IdentityValue(kind="python-package", value=__version__),
            ),
            control_plane_details=control_plane_identities(),
            program=NamedIdentity(id=executable.id, identity=executable.identity),
            dependencies=git_identities,
            environment=(
                NamedIdentity(
                    id="python-runtime",
                    identity=IdentityValue(
                        kind="interpreter",
                        value=(
                            f"{platform.python_implementation()} "
                            f"{platform.python_version()}"
                        ),
                    ),
                ),
            ),
            capabilities=capabilities,
        )

    def _repository_identity(
        self, root: Path
    ) -> tuple[str, str | None, tuple[NamedIdentity, ...]]:
        git_root = self._line("root", root)
        if Path(git_root).resolve() != root:
            raise self._failure(
                "input.path-invalid",
                "Git root differs from the pinned Project root.",
            )
        baseline = self._line("baseline", root)
        object_format = self._line("object-format", root)
        length = {"sha1": 40, "sha256": 64}.get(object_format)
        if (
            length is None
            or len(baseline) != length
            or any(character not in "0123456789abcdef" for character in baseline)
        ):
            raise self._failure(
                "capability.unsupported", "Unsupported Git object identity."
            )
        before = self._git.run("dirty", cwd=root, context=self._context)
        projection = self._dirty_projection(before, root)
        after = self._git.run("dirty", cwd=root, context=self._context)
        if before != after or projection != self._dirty_projection(after, root):
            raise self._failure(
                "conflict.concurrent-change",
                "Git state changed while local identities were captured.",
            )
        if baseline != self._line("baseline", root):
            raise self._failure(
                "conflict.concurrent-change",
                "Git baseline changed while local identities were captured.",
            )
        dirty = None
        identities = []
        if self._git.digest is not None:
            identities.append(
                NamedIdentity(
                    id="git-program",
                    identity=IdentityValue(
                        kind="raw-file-sha256", value=self._git.digest
                    ),
                )
            )
        identities.append(
            NamedIdentity(
                id="git-object-format",
                identity=IdentityValue(kind="git-object-format", value=object_format),
            )
        )
        if projection:
            dirty = canonical_digest(projection).removeprefix("sha256:")
            identities.append(
                NamedIdentity(
                    id="git-dirty-tree",
                    identity=IdentityValue(
                        kind="git-dirty-tree-v1", value=f"sha256:{dirty}"
                    ),
                )
            )
        return baseline, dirty, tuple(identities)

    def _dirty_projection(self, payload: bytes, root: Path) -> tuple[dict, ...]:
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
                        raise ValueError("malformed ordinary entry")
                    path = fields[-1]
                    status = fields[:-1]
                elif record.startswith("2 "):
                    fields = record.split(" ", 9)
                    if len(fields) != 10 or index >= len(records):
                        raise ValueError("malformed rename entry")
                    path = fields[-1]
                    source = records[index]
                    index += 1
                    portable_path_parts(source)
                    status = fields[:-1]
                elif record.startswith("? "):
                    path = record[2:]
                    status = ["?", "??"]
                else:
                    raise ValueError("unsupported Git status entry")
                portable_path_parts(path)
                entries.append(
                    {
                        "path": path,
                        "rename_source": source,
                        "git": status,
                        "worktree": self._dirty_file(root, path),
                    }
                )
        except (UnicodeError, ValueError) as error:
            raise self._failure(
                "capability.unsupported", "Unsupported Git dirty-tree projection."
            ) from error
        return tuple(
            sorted(
                entries, key=lambda item: (item["path"], item["rename_source"] or "")
            )
        )

    def _dirty_file(self, root: Path, path: str) -> dict[str, str]:
        physical = root.joinpath(*portable_path_parts(path))
        try:
            entry = physical.lstat()
        except FileNotFoundError:
            return {"mode": "absent", "content": "absent"}
        if stat.S_ISLNK(entry.st_mode) or not stat.S_ISREG(entry.st_mode):
            raise self._failure(
                "capability.unsupported",
                "Dirty symlinks and special files are unsupported.",
            )
        capability = self._resolver.authorize(
            path, "hash", expected_kind="file", context=self._context
        )
        identity = self._resolver.hash_file(capability, context=self._context)
        return {
            "mode": "100755" if entry.st_mode & stat.S_IXUSR else "100644",
            "content": identity.digest,
        }

    def _line(self, operation: str, root: Path) -> str:
        try:
            value = self._git.run(operation, cwd=root, context=self._context).decode(
                "utf-8"
            )
        except UnicodeError as error:
            raise self._failure(
                "capability.unsupported", "Git identity output must be UTF-8."
            ) from error
        value = value.removesuffix("\n")
        if not value or "\n" in value or "\r" in value:
            raise self._failure(
                "capability.unsupported", "Git identity output must be one line."
            )
        return value

    def _verify_site_binding(
        self, context: PlanningContext, executable: ExecutableBinding
    ) -> None:
        project = next(
            (
                item
                for item in (
                    ()
                    if context.site_profile is None
                    else context.site_profile.projects
                )
                if item.project_uid == context.project.project_uid
            ),
            None,
        )
        binding = (
            None
            if project is None
            else next(
                (item for item in project.executables if item.id == executable.id), None
            )
        )
        if binding is None:
            raise self._failure(
                "capability.unavailable",
                "The selected Project has no trusted binding for argv[0].",
            )
        if (
            Path(binding.path).resolve() != Path(executable.path)
            or binding.identity != executable.identity
        ):
            raise self._failure(
                "reference.stale",
                "The admitted executable differs from the selected Site binding.",
            )

    def _failure(self, code: str, message: str):
        return framework_failure(
            code,
            message,
            context=self._context,
            retry="after-change",
            effect="none",
        )


__all__ = ["LocalPlanningIdentityResolver", "inspect_local_executable"]

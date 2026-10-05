"""Real DVC identity capture for the backend-independent Run planner."""

from __future__ import annotations

import json
import platform
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import yaml

from agentic_researcher import __version__
from agentic_researcher.adapters.dvc.admission import (
    DvcAdmissionReport,
    require_dvc_mutation,
)
from agentic_researcher.adapters.dvc.commands import DvcParameterOverride
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.adapters.dvc.parameters import (
    decode_yaml_projection,
    encode_dvc_scalar,
    parameter_key,
    parameter_path,
    parse_stage_target,
)
from agentic_researcher.adapters.dvc.repository import (
    DvcInspectionLogFactory,
    DvcRepositoryInspector,
    named_identity,
)
from agentic_researcher.adapters.dvc.runner import DvcCommandRunner
from agentic_researcher.adapters.filesystem.paths import AnchoredPathResolver
from agentic_researcher.application.configuration import (
    PlanningContext,
    PlanningIdentityResolver,
    PlanningIdentitySnapshot,
    ResolvedInputIdentity,
)
from agentic_researcher.control_plane import control_plane_identities
from agentic_researcher.domain import (
    CapabilityCheck,
    CodeIdentity,
    DvcStageExecution,
    IdentityValue,
    Run,
    canonical_bytes,
    canonical_digest,
    site_profile_provenance,
    specification_ref,
)
from agentic_researcher.ports.dvc import (
    DvcParameterDependency,
    DvcRepositoryLocation,
    DvcRepositorySnapshotRequest,
    DvcStageBindingRequest,
    DvcStageBindingResult,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)


def _unique_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate parameter-file member")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class DvcPlanningInput:
    """Explicit Project-relative payload and Git-owned DVC pointer binding."""

    path: str
    pointer: str

    def __post_init__(self) -> None:
        parameter_path(self.path)
        parameter_path(self.pointer)
        if (
            not self.pointer.endswith(".dvc")
            and PurePosixPath(self.pointer).name != "dvc.lock"
        ):
            raise ValueError(
                "a DVC-owned planning input requires explicit pointer or lock metadata"
            )


def bind_parameter_overrides(
    execution: DvcStageExecution, binding: DvcStageBindingResult
) -> tuple[DvcParameterOverride, ...]:
    """Produce exactly one adapter-owned scalar argument per frozen mapping."""
    if execution.target != binding.target:
        raise ValueError("stage binding belongs to another target")
    result = []
    seen = set()
    parent = PurePosixPath(parse_stage_target(execution.target).pipeline).parent
    for override in execution.parameter_overrides:
        if override.parameter_file is None or override.key is None:
            raise ValueError("DVC overrides require an explicit parameter file and key")
        pair = DvcParameterDependency(
            parameter_path(override.parameter_file), parameter_key(override.key)
        )
        if binding.parameter_dependencies.count(pair) != 1 or pair in seen:
            raise ValueError("parameter mapping is missing, duplicate, or ambiguous")
        if len(override.values) != 1:
            raise ValueError("a frozen DVC override must select exactly one scalar")
        seen.add(pair)
        result.append(
            DvcParameterOverride(
                str(parent / pair.parameter_file),
                pair.key,
                encode_dvc_scalar(override.values[0]),
            )
        )
    return tuple(result)


class DvcPlanningIdentityResolver:
    """Inspect DVC declarations and capture exact portable planning identities.

    The admitted executable is explicitly injected. A local resolver may be
    supplied for argv Experiments; DVC never falls back to local execution.
    Dirty state requires both a Project policy opt-in and record_dirty=True.
    """

    def __init__(
        self,
        *,
        admission: DvcAdmissionReport,
        inputs: Mapping[str, DvcPlanningInput],
        logs: DvcInspectionLogFactory,
        operation_context: OperationContext,
        runner: DvcCommandRunner | None = None,
        git: GitInspectionRunner | None = None,
        local_resolver: PlanningIdentityResolver | None = None,
        record_dirty: bool = False,
    ) -> None:
        self._admission = admission
        self._inputs = dict(inputs)
        self._logs = logs
        self._context = operation_context
        self._runner = runner
        self._git = git or GitInspectionRunner()
        self._local = local_resolver
        self._record_dirty = record_dirty

    def _failure(self, code, message: str):
        return framework_failure(
            code, message, context=self._context, retry="after-change", effect="none"
        )

    @property
    def input_paths(self) -> tuple[str, ...]:
        """Explicit payload paths, including DVC-owned files ignored by Git."""
        return tuple(item.path for item in self._inputs.values())

    def capture(self, context: PlanningContext) -> PlanningIdentitySnapshot:
        execution = context.experiment.execution
        if not isinstance(execution, DvcStageExecution):
            if self._local is None:
                raise self._failure(
                    "capability.unavailable",
                    "No local planning identity resolver is bound.",
                )
            return self._local.capture(context)
        require_dvc_mutation(
            self._admission,
            required_capabilities=("repository-root", "stage-list", "experiment-run"),
            context=self._context,
        )
        self._verify_site_binding(context)
        with AnchoredPathResolver(
            Path(context.project_root), context.project, context=self._context
        ) as resolver:
            root = resolver.authorize(
                ".", "read", expected_kind="directory", context=self._context
            )
            cwd = resolver.authorize(
                execution.working_directory,
                "read",
                expected_kind="directory",
                context=self._context,
            )
            location = DvcRepositoryLocation(root, cwd)
            inspector = DvcRepositoryInspector(
                resolver=resolver,
                admission=self._admission,
                logs=self._logs,
                runner=self._runner,
                git=self._git,
            )
            repository = inspector.snapshot_repository(
                DvcRepositorySnapshotRequest(location), context=self._context
            )
            if repository.dirty and not (
                self._record_dirty and context.project.allow_dirty_dvc_execution
            ):
                raise self._failure(
                    "state.dirty-repository",
                    "Dirty DVC execution requires Project policy and an explicitly recorded dirty baseline.",
                )
            binding = inspector.resolve_stage(
                DvcStageBindingRequest(location, execution.target),
                context=self._context,
            )
            self._validate_parameters(context, execution, binding, inspector)
            if set(self._inputs) != {item.id for item in context.experiment.inputs}:
                raise self._failure(
                    "input.invalid",
                    "DVC planning inputs must exactly bind the declared Experiment inputs.",
                )
            inputs = []
            dependencies = [*repository.identities, *binding.identities]
            datasets = {item.id: item for item in context.study.datasets}
            for index, item in enumerate(context.experiment.inputs):
                bound = self._inputs[item.id]
                identity = inspector.file_identity(
                    f"dvc-input-{index}", bound.path, context=self._context
                )
                pointer = inspector.file_identity(
                    f"dvc-input-pointer-{index}", bound.pointer, context=self._context
                )
                dependencies.extend(
                    (
                        identity,
                        pointer,
                        named_identity(
                            f"dvc-input-binding-{index}",
                            "dvc-input-binding-v1",
                            canonical_digest(
                                {
                                    "id": item.id,
                                    "path": bound.path,
                                    "pointer": bound.pointer,
                                }
                            ),
                        ),
                    )
                )
                if (
                    context.study.schema_version == 2
                    or context.experiment.schema_version == 2
                ):
                    # Version-two bindings make the verified raw-octet digest
                    # authoritative.  Descriptive Study dataset identities are
                    # retained only for the legacy version-one contract.
                    resolved = IdentityValue(
                        kind="sha256", value=identity.identity.value
                    )
                elif item.kind == "study-dataset" and item.reference in datasets:
                    expected = datasets[item.reference].identity
                    resolved = IdentityValue(kind="study-dataset", value=expected)
                elif item.expected_identity.startswith("sha256:"):
                    resolved = identity.identity
                else:
                    raise self._failure(
                        "capability.unsupported",
                        "DVC input requires a declared Study dataset or exact SHA-256 identity.",
                    )
                inputs.append(ResolvedInputIdentity(item.id, resolved))
            # Verify pointers are version controlled, so clean-checkout identities
            # never rely on untracked metadata that DVC cannot retain.
            tracked = set(
                self._git.run(
                    "tracked", cwd=Path(context.project_root), context=self._context
                )
                .decode("utf-8")
                .split("\x00")
            )
            for item in self._inputs.values():
                if item.pointer not in tracked:
                    raise self._failure(
                        "reference.not-found", "DVC pointer metadata must be Git-owned."
                    )
            final_repository = inspector.snapshot_repository(
                DvcRepositorySnapshotRequest(location), context=self._context
            )
            if final_repository.identities != repository.identities:
                raise self._failure(
                    "conflict.concurrent-change",
                    "Repository state changed while planning identities were captured.",
                )
        report = self._admission
        toolchain = (
            named_identity(
                "dvc-executable", "raw-file-sha256", report.executable.content_digest
            ),
            named_identity("dvc-version", "dvc-version", report.version.raw),
            named_identity("dvc-adapter", "adapter-version", report.adapter_version),
            named_identity(
                "dvc-capability-report",
                "dvc-capabilities-v1",
                canonical_digest(
                    [
                        {
                            "id": item.id,
                            "surface": item.surface,
                            "output": item.machine_output,
                            "available": item.available,
                            "failure": item.failure_code,
                        }
                        for item in report.capabilities
                    ]
                ),
            ),
        )
        dirty = next(
            (
                item.identity.value
                for item in repository.identities
                if item.id == "git-dirty-tree"
            ),
            None,
        )
        return PlanningIdentitySnapshot(
            inputs=tuple(inputs),
            code=CodeIdentity(
                repository=".",
                revision=repository.baseline_oid,
                dirty=repository.dirty,
                dirty_tree_digest=None
                if dirty is None
                else dirty.removeprefix("sha256:"),
            ),
            control_plane=named_identity(
                "agentic-researcher", "python-package", __version__
            ),
            control_plane_details=control_plane_identities(),
            program=named_identity(
                "dvc-program",
                "dvc-parameter-dependencies-v1",
                next(
                    item.identity.value
                    for item in binding.identities
                    if item.id == "dvc-stage-binding"
                ),
            ),
            dependencies=(*dependencies, *toolchain),
            environment=(
                named_identity(
                    "python",
                    "interpreter",
                    f"{platform.python_implementation()} {platform.python_version()}",
                ),
                named_identity(
                    "dvc-runtime",
                    "runtime-identity",
                    report.runtime_identity or report.runtime_detail,
                ),
            ),
            capabilities=(
                CapabilityCheck(
                    id="dvc",
                    available=True,
                    detail="Admitted executable and inspected concrete stage.",
                ),
                CapabilityCheck(
                    id="dvc-stage-inspection",
                    available=True,
                    detail="dvc-parameter-dependencies-v1",
                ),
                CapabilityCheck(
                    id="framework-path-confinement",
                    available=True,
                    detail="posix-dirfd-nofollow-v1; child is not sandboxed",
                ),
                CapabilityCheck(
                    id="wall-timeout",
                    available=True,
                    detail="Bounded subprocess timeout.",
                ),
                CapabilityCheck(
                    id="cancellation",
                    available=True,
                    detail="Cooperative terminate-then-kill boundary.",
                ),
                CapabilityCheck(
                    id="atomic-output-registration",
                    available=True,
                    detail="Existing shared artifact finalization boundary.",
                ),
            ),
        )

    def _verify_site_binding(self, context: PlanningContext) -> None:
        if context.site_profile is None:
            return
        project = next(
            (
                item
                for item in context.site_profile.projects
                if item.project_uid == context.project.project_uid
            ),
            None,
        )
        binding = (
            None
            if project is None
            else next((item for item in project.executables if item.id == "dvc"), None)
        )
        if binding is not None and (
            Path(binding.path).resolve() != self._admission.executable.physical_path
            or binding.identity.value != self._admission.executable.content_digest
            or binding.identity.kind != "raw-file-sha256"
        ):
            raise self._failure(
                "reference.stale",
                "The admitted DVC executable does not match the explicit site binding.",
            )

    def validate_execution(self, context: PlanningContext, execution) -> None:
        """Reject unsupported selected scalars before the application freezes."""
        if not isinstance(execution, DvcStageExecution):
            return
        try:
            for item in execution.parameter_overrides:
                if len(item.values) != 1:
                    raise ValueError("a Run requires one scalar per DVC parameter")
                encode_dvc_scalar(item.values[0])
        except (ValueError, UnicodeError) as error:
            raise self._failure("capability.unsupported", str(error)) from error

    def _validate_parameters(self, context, execution, binding, inspector):
        if {item.parameter_id for item in execution.parameter_overrides} != {
            item.id for item in context.experiment.parameters
        }:
            raise self._failure(
                "input.invalid",
                "Every framework parameter requires one declared DVC mapping.",
            )
        seen = set()
        try:
            target = parse_stage_target(execution.target)
            parent = (
                PurePosixPath(execution.working_directory)
                / PurePosixPath(target.pipeline).parent
            )
            for item in execution.parameter_overrides:
                if item.parameter_file is None or item.key is None:
                    raise ValueError("DVC parameter mapping is undeclared")
                pair = DvcParameterDependency(
                    parameter_path(item.parameter_file), parameter_key(item.key)
                )
                if pair in seen or binding.parameter_dependencies.count(pair) != 1:
                    raise ValueError(
                        "DVC parameter mapping is missing, duplicate, or ambiguous"
                    )
                seen.add(pair)
                for value in item.values:
                    encode_dvc_scalar(value)
                path = str(parent / item.parameter_file)
                payload = inspector.read_file(path, context=self._context)
                if len(payload) > 1_048_576:
                    raise ValueError("parameter file exceeds its inspection bound")
                if path.endswith(".toml"):
                    document = tomllib.loads(payload.decode("utf-8"))
                elif path.endswith(".json"):
                    document = json.loads(payload, object_pairs_hook=_unique_members)
                elif path.endswith((".yaml", ".yml")):
                    decode_yaml_projection(payload)
                    document = yaml.safe_load(payload)
                else:
                    raise ValueError("unsupported parameter-file format")
                value = document
                for component in item.key.split("."):
                    if not isinstance(value, dict) or component not in value:
                        raise ValueError("declared parameter key is missing")
                    value = value[component]
                encode_dvc_scalar(value)
        except (
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
            yaml.YAMLError,
        ) as error:
            raise self._failure("capability.unsupported", str(error)) from error

    def verify_run(
        self,
        run: Run,
        context: PlanningContext,
        *,
        isolated_workspace: bool = False,
    ) -> tuple[DvcParameterOverride, ...]:
        """Re-read mutable bindings before submission, without changing the Run."""
        if not isinstance(run.execution, DvcStageExecution):
            raise self._failure(
                "capability.incompatible", "DVC revalidation requires a dvc-stage Run."
            )
        if (
            run.project_spec != specification_ref(context.project)
            or run.study_spec
            != specification_ref(context.study, project_uid=context.project.project_uid)
            or run.experiment_spec
            != specification_ref(
                context.experiment, project_uid=context.project.project_uid
            )
        ):
            raise self._failure(
                "reference.stale",
                "The planning declarations differ from the frozen Run.",
            )
        site_identity = (
            None
            if context.site_profile is None
            else site_profile_provenance(
                context.site_profile, project_uid=context.project.project_uid
            )
        )
        if run.site_profile != site_identity:
            raise self._failure(
                "reference.stale", "The site profile differs from the frozen Run."
            )
        # The frozen values are validated against the unchanged Experiment before
        # generating argv; the workspace can never rewrite the frozen selection.
        declared = context.experiment.execution
        if (
            run.execution.target,
            run.execution.working_directory,
            run.execution.environment,
        ) != (declared.target, declared.working_directory, declared.environment):
            raise self._failure(
                "reference.stale", "Run execution differs from the declared DVC stage."
            )
        mappings = {item.parameter_id: item for item in declared.parameter_overrides}
        if {item.parameter_id for item in run.execution.parameter_overrides} != set(
            mappings
        ):
            raise self._failure(
                "reference.stale", "Run parameter mappings differ from ExperimentSpec."
            )
        for item in run.execution.parameter_overrides:
            expected = mappings[item.parameter_id]
            if (
                (item.parameter_file, item.key)
                != (expected.parameter_file, expected.key)
                or len(item.values) != 1
                or not any(
                    canonical_bytes(item.values[0]) == canonical_bytes(value)
                    for value in expected.values
                )
            ):
                raise self._failure(
                    "reference.stale",
                    "Run parameter selection differs from ExperimentSpec.",
                )
        try:
            snapshot = self.capture(context)
        except FrameworkFailure as error:
            if error.code in {
                "state.dirty-repository",
                "reference.not-found",
                "capability.unsupported",
                "conflict.concurrent-change",
            }:
                raise self._failure(
                    "reference.stale",
                    "DVC bindings changed after freeze; re-plan before submission.",
                ) from error
            raise
        frozen_dependencies = (
            snapshot.control_plane,
            *snapshot.control_plane_details,
            snapshot.program,
            *snapshot.dependencies,
        )
        expected_dependencies = run.dependency_identities
        if isolated_workspace:
            # An isolated clone has allocation-local cache/remote configuration.
            # It must match every scientific and toolchain identity, but cannot
            # byte-match the source checkout's operational config.local.
            frozen_dependencies = tuple(
                item for item in frozen_dependencies if item.id != "dvc-local-config"
            )
            expected_dependencies = tuple(
                item for item in expected_dependencies if item.id != "dvc-local-config"
            )
        changed = tuple(
            label
            for label, differs in (
                ("code", run.code_identity != snapshot.code),
                ("dependencies", expected_dependencies != frozen_dependencies),
                ("environment", run.environment_identities != snapshot.environment),
                (
                    "inputs",
                    tuple((item.id, item.resolved_identity) for item in run.inputs)
                    != tuple(
                        (item.input_id, item.identity) for item in snapshot.inputs
                    ),
                ),
            )
            if differs
        )
        if changed:
            raise self._failure(
                "reference.stale",
                "DVC planning identities changed after freeze "
                f"({', '.join(changed)}); re-plan before submission.",
            )
        # Dependencies were independently checked during capture. Reuse only the
        # immutable explicit mapping to encode the already validated Run scalars.
        parent = PurePosixPath(parse_stage_target(run.execution.target).pipeline).parent
        return tuple(
            DvcParameterOverride(
                str(parent / item.parameter_file),
                item.key,
                encode_dvc_scalar(item.values[0]),
            )
            for item in run.execution.parameter_overrides
        )

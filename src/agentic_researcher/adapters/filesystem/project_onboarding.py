"""No-follow filesystem adapters for Project onboarding operations."""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from pydantic import ValidationError

from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.paths import AnchoredPathResolver
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.onboarding import (
    ProjectDoctorRequest,
    ProjectInitializationPlan,
    ProjectReadinessReport,
    ProvisioningEffect,
    ProvisioningInputIdentity,
    ProvisioningManifest,
    ProvisioningReadinessFinding,
)
from agentic_researcher.domain import (
    ExperimentSpec,
    ProjectSpec,
    StudySpec,
    canonical_bytes,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.domain.input_bindings import DvcInputLocator
from agentic_researcher.domain.versions import resolved_input_binding
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)


class FilesystemProjectDestinationInspector:
    """Admit only an absent/empty destination outside an existing Project root."""

    def inspect(
        self, destination: Path, *, context: OperationContext
    ) -> tuple[ProvisioningReadinessFinding, ...]:
        del context
        findings: list[ProvisioningReadinessFinding] = []
        boundary = _ancestor_boundary(destination)
        findings.append(
            _finding(
                "project.destination-boundary",
                boundary is None,
                (
                    "Destination is outside an existing Project boundary."
                    if boundary is None
                    else f"Destination is nested within existing {boundary[0]} boundary."
                ),
                "Choose a destination outside the existing boundary."
                if boundary is not None
                else None,
            )
        )
        safe, message = _destination_available(destination)
        findings.append(
            _finding(
                "project.destination-empty",
                safe,
                message,
                "Choose an absent or empty, symlink-free directory."
                if not safe
                else None,
            )
        )
        return tuple(findings)


class ProjectFilesystemEffectExecutor:
    """Create or verify one exact starter layout without following links."""

    def __init__(
        self,
        plan: ProjectInitializationPlan,
        *,
        allow_existing_replay: bool,
        context: OperationContext,
    ) -> None:
        self._root = Path(plan.destination_binding)
        self._documents = {
            item.logical_target: item.content.encode("utf-8") for item in plan.documents
        }
        safe, message = _destination_available(self._root)
        if not safe and not allow_existing_replay:
            raise framework_failure(
                "conflict.already-exists",
                message,
                context=context,
                retry="never",
                effect="none",
                details={"destination": str(self._root)},
            )
        boundary = _ancestor_boundary(self._root)
        if boundary is not None and not allow_existing_replay:
            raise framework_failure(
                "conflict.already-exists",
                f"The destination is nested within an existing {boundary[0]} boundary.",
                context=context,
                retry="never",
                effect="none",
                details={"boundary": str(boundary[1])},
            )
        self._files = RootedFiles(self._root)

    def apply(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        try:
            if effect.kind == "create-directory":
                created = self._create_directory(effect.logical_target, context)
                return _terminal(effect, "created" if created else "reused")
            if effect.kind == "create-file":
                payload = self._documents[effect.logical_target]
                relative = _relative(effect.logical_target, context)
                if self._files.exists(relative, context=context):
                    self._verify_payload(effect, payload, context)
                    return _terminal(effect, "reused")
                try:
                    self._files.publish(relative, payload, context=context)
                except FileExistsError:
                    self._verify_payload(effect, payload, context)
                    return _terminal(effect, "reused")
                self._verify_payload(effect, payload, context)
                return _terminal(effect, "created")
            raise ValueError(f"unsupported Project initialization effect {effect.kind}")
        except FrameworkFailure:
            raise
        except (KeyError, OSError, ValueError) as error:
            raise _effect_failure(error, effect, context) from error

    def verify(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        try:
            if effect.kind == "create-directory":
                path = (
                    self._root
                    if effect.logical_target == "."
                    else self._path(effect.logical_target, context)
                )
                entry = path.lstat()
                if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
                    raise ValueError("expected directory is absent or unsafe")
            elif effect.kind == "create-file":
                self._verify_payload(
                    effect, self._documents[effect.logical_target], context
                )
            else:
                raise ValueError("unsupported Project initialization effect")
            return _terminal(effect, "verified")
        except FrameworkFailure:
            raise
        except (KeyError, OSError, ValueError) as error:
            raise framework_failure(
                "integrity.digest-mismatch",
                "A Project initialization effect no longer matches its exact plan.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_target": effect.logical_target},
            ) from error

    def _create_directory(self, logical: str, context: OperationContext) -> bool:
        if logical == ".":
            try:
                entry = self._root.lstat()
            except FileNotFoundError:
                _mkdir_leaf(self._root, context)
                return True
            if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
                raise framework_failure(
                    "conflict.already-exists",
                    "The Project destination is not a safe directory.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            return False
        path = self._path(logical, context)
        try:
            entry = path.lstat()
        except FileNotFoundError:
            _mkdir_leaf(path, context)
            return True
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise framework_failure(
                "conflict.already-exists",
                "A planned Project directory is occupied by an unsafe entry.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_target": logical},
            )
        return False

    def _verify_payload(
        self,
        effect: ProvisioningEffect,
        expected: bytes,
        context: OperationContext,
    ) -> None:
        actual = self._files.read_bytes(
            _relative(effect.logical_target, context), context=context
        )
        identity = effect.proposed_identity
        if (
            actual != expected
            or raw_octets_digest(actual) != identity.sha256
            or len(actual) != identity.size_bytes
        ):
            raise framework_failure(
                "conflict.already-exists",
                "An occupied Project path differs from the approved exact bytes.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_target": effect.logical_target},
            )

    def _path(self, logical: str, context: OperationContext) -> Path:
        relative = _relative(logical, context)
        path = self._root.joinpath(*relative.parts)
        _require_no_links(self._root, path.parent, context)
        return path


class FileProjectManifestPublisher:
    """Publish bootstrap provenance under the new Project's durable record root."""

    def __init__(
        self, root: Path, project_uid: str, *, results_root: str = "results"
    ) -> None:
        self._files = RootedFiles(root / results_root / "records" / project_uid)

    def publish(
        self, manifest: ProvisioningManifest, *, context: OperationContext
    ) -> None:
        path = Path("provisioning-manifest", f"{manifest.id}.json")
        payload = canonical_bytes(manifest)
        try:
            if self._files.exists(path, context=context):
                if self._files.read_bytes(path, context=context) != payload:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "The stored provisioning manifest differs from its delivery.",
                        context=context,
                        retry="never",
                        effect="none",
                    )
                return
            try:
                self._files.publish(path, payload, context=context)
            except FileExistsError:
                if self._files.read_bytes(path, context=context) != payload:
                    raise framework_failure(
                        "conflict.concurrent-change",
                        "A different provisioning manifest occupied the exact path.",
                        context=context,
                        retry="never",
                        effect="partial",
                    )
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.finalization-failed",
                "The provisioning manifest could not be published.",
                context=context,
                retry="after-change",
                effect="unknown",
                details={"errno": error.errno or 0},
            ) from error


class FilesystemProjectDoctor:
    """Report independent readiness dimensions without locks, repairs, or writes."""

    def __init__(
        self,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        planning_admission: Callable[[str, str, OperationContext], tuple[bool, str]]
        | None = None,
    ) -> None:
        self._selection = project_selection
        self._site_selection = site_selection
        self._planning_admission = planning_admission
        self._loader = FilesystemConfigurationLoader()

    def diagnose(
        self, request: ProjectDoctorRequest, *, context: OperationContext
    ) -> ProjectReadinessReport:
        root = _doctor_root(self._selection)
        project: ProjectSpec | None = None
        study: StudySpec | None = None
        experiment: ExperimentSpec | None = None
        project_identity: ProvisioningInputIdentity | None = None
        schema_ready = False
        schema_message: str
        try:
            anchor = self._loader.discover_project(root)
            loaded = self._loader.load_project(anchor)
            project = loaded.value
            payload = (Path(anchor.location) / loaded.location).read_bytes()
            project_identity = ProvisioningInputIdentity(
                kind="document",
                owner="portable-git",
                logical_target="project.toml",
                sha256=raw_octets_digest(payload),
                size_bytes=len(payload),
                source_token=f"file:{loaded.location}",
            )
            if request.study_id is None:
                self._loader.load_graph(anchor)
            elif request.experiment_id is None:
                study = self._loader.load_study(anchor, study_id=request.study_id).value
            else:
                portable = self._loader.load_portable(
                    anchor,
                    study_id=request.study_id,
                    experiment_id=request.experiment_id,
                )
                study = portable.study.value
                experiment = portable.experiment.value
            schema_ready = True
            schema_message = (
                "Project and selected conventional specifications are valid."
            )
        except (ConfigurationIssue, OSError, ValidationError, ValueError) as error:
            schema_message = f"Project configuration is not ready: {error}"

        git_ready = _entry_kind(root / ".git") in {"directory", "regular-file"}
        dvc_ready = _entry_kind(root / ".dvc") == "directory"
        environment_ready = all(
            _entry_kind(root / name) == "regular-file"
            for name in ("pyproject.toml", "uv.lock")
        )
        site_ready = False
        site_message = "No valid Site profile is selected for this Project."
        if project is not None:
            try:
                selection = self._loader.discover_site(self._site_selection)
                site = self._loader.load_site(selection)
                self._loader.verify_site(site)
                site_ready = site is not None and any(
                    item.project_uid == project.project_uid
                    for item in site.profile.value.projects
                )
                if site_ready:
                    site_message = "A valid Site profile binds this exact Project UID."
            except (ConfigurationIssue, OSError, ValidationError, ValueError) as error:
                site_message = f"Site profile is not ready: {error}"

        input_ready, input_message = _input_readiness(
            root,
            project,
            study,
            experiment,
            context=OperationContext(
                correlation_id=context.correlation_id,
                operation="project.doctor",
            ),
        )
        owner_ready = project is not None and _generated_owner_ready(root, project)
        prerequisite_ready = all(
            (
                schema_ready,
                git_ready,
                dvc_ready,
                input_ready,
                environment_ready,
                site_ready,
                owner_ready,
            )
        )
        planning_ready = request.experiment_id is not None
        planning_message = (
            "Select one complete Study and Experiment to check planning admission."
        )
        if prerequisite_ready and request.experiment_id is not None:
            if self._planning_admission is None:
                planning_ready = True
                planning_message = (
                    "All checked prerequisites for the selected execution are ready."
                )
            else:
                planning_ready, planning_message = self._planning_admission(
                    request.study_id, request.experiment_id, context
                )
        execution_ready = prerequisite_ready and planning_ready
        findings = (
            _finding(
                "project.schema",
                schema_ready,
                schema_message,
                "Complete or correct project.toml and the selected strict specifications."
                if not schema_ready
                else None,
            ),
            _finding(
                "project.git",
                git_ready,
                "Git repository metadata is present."
                if git_ready
                else "Git repository metadata is absent.",
                "Initialize and review the repository with Git."
                if not git_ready
                else None,
            ),
            _finding(
                "project.dvc",
                dvc_ready,
                "DVC repository metadata is present."
                if dvc_ready
                else "DVC repository metadata is absent.",
                "Initialize DVC through the later data-registration workflow."
                if not dvc_ready
                else None,
            ),
            _finding(
                "project.inputs",
                input_ready,
                input_message,
                "Supply --study and --experiment after installing complete reviewed specifications."
                if not input_ready
                else None,
            ),
            _finding(
                "project.environment",
                environment_ready,
                (
                    "pyproject.toml and uv.lock are present as regular files."
                    if environment_ready
                    else "A locked Python environment declaration is incomplete."
                ),
                "Add reviewed pyproject.toml and uv.lock files, then prepare the environment."
                if not environment_ready
                else None,
            ),
            _finding(
                "project.site",
                site_ready,
                site_message,
                "Create or select a Site profile for this Project UID."
                if not site_ready
                else None,
            ),
            _finding(
                "project.owner",
                owner_ready,
                (
                    "The generated-record owner exists and is safely local."
                    if owner_ready
                    else "The generated-record owner is not yet available."
                ),
                "Complete Project initialization or repair the declared local owner."
                if not owner_ready
                else None,
            ),
            _finding(
                "project.execution",
                execution_ready,
                (
                    planning_message
                    if execution_ready
                    else planning_message
                    if prerequisite_ready
                    else "Execution remains blocked by one or more independent prerequisites."
                ),
                "Resolve the blocked findings above before planning execution."
                if not execution_ready
                else None,
            ),
        )
        return ProjectReadinessReport(
            schema_version=1,
            project_uid=None if project is None else project.project_uid,
            status=(
                "blocked"
                if any(item.status == "blocked" for item in findings)
                else "unsupported"
                if any(item.status == "unsupported" for item in findings)
                else "ready"
            ),
            inputs=() if project_identity is None else (project_identity,),
            findings=findings,
        )


def _doctor_root(selection: str | Path | None) -> Path:
    if selection is None:
        current = Path.cwd().resolve(strict=True)
        for candidate in (current, *current.parents):
            if (candidate / "project.toml").exists():
                return candidate
        return current
    path = Path(selection).absolute()
    if path.name == "project.toml":
        path = path.parent
    return path


def _generated_owner_ready(root: Path, project: ProjectSpec) -> bool:
    backend = next(
        (
            item
            for item in project.storage.backends
            if item.id == project.storage.generated_records_backend
        ),
        None,
    )
    if (
        backend is None
        or backend.durability != "durable"
        or not backend.uri.startswith("file:")
    ):
        return False
    records = root / project.paths.results_root / "records" / project.project_uid
    try:
        _require_existing_prefix_no_links(records)
    except (OSError, ValueError):
        return False
    return _entry_kind(records) == "directory"


def _input_readiness(
    root: Path,
    project: ProjectSpec | None,
    study: StudySpec | None,
    experiment: ExperimentSpec | None,
    *,
    context: OperationContext,
) -> tuple[bool, str]:
    if project is None or study is None or experiment is None:
        return (
            False,
            "Exact input readiness requires a selected complete Study and Experiment.",
        )
    study_ref = specification_ref(study, project_uid=project.project_uid)
    experiment_ref = specification_ref(experiment, project_uid=project.project_uid)
    backends = {item.id for item in project.storage.backends}
    try:
        with AnchoredPathResolver(root, project, context=context) as resolver:
            for item in experiment.inputs:
                binding = resolved_input_binding(
                    item.id, study, experiment, study_ref, experiment_ref
                )
                if binding is None:
                    return False, f"Input {item.id!r} has no exact content binding."
                content = binding.content
                if content.backend_id not in backends:
                    return False, f"Input {item.id!r} names an undeclared owner."
                if isinstance(content.locator, DvcInputLocator):
                    resolver.authorize(
                        content.locator.metadata_path,
                        "read",
                        expected_kind="file",
                        context=context,
                    )
                capability = resolver.authorize(
                    content.logical_path,
                    "hash",
                    expected_kind="file",
                    context=context,
                )
                identity = resolver.hash_file(capability, context=context)
                if (
                    identity.digest != content.sha256
                    or identity.size_bytes != content.size_bytes
                ):
                    return False, f"Input {item.id!r} differs from its exact binding."
    except FrameworkFailure as error:
        return (
            False,
            f"Exact input verification is blocked: {error.error.error.message}",
        )
    return True, "All selected input payloads match their exact declared bindings."


def _destination_available(destination: Path) -> tuple[bool, str]:
    try:
        _require_absolute_clean(destination)
        _require_existing_prefix_no_links(destination)
        entry = destination.lstat()
    except FileNotFoundError:
        if not destination.parent.exists():
            return False, "The destination parent directory does not exist."
        return (
            True,
            "The destination is absent and its existing prefix is symlink-free.",
        )
    except (OSError, ValueError) as error:
        return False, f"The destination is unsafe: {error}"
    if stat.S_ISLNK(entry.st_mode) or not stat.S_ISDIR(entry.st_mode):
        return False, "The destination is a symlink or non-directory entry."
    try:
        occupied = next(destination.iterdir(), None) is not None
    except OSError as error:
        return False, f"The destination cannot be inspected: {error}"
    if occupied:
        return False, "The destination directory is occupied."
    return True, "The destination is an existing empty, symlink-free directory."


def _ancestor_boundary(destination: Path) -> tuple[str, Path] | None:
    absolute = destination.absolute()
    start = absolute.parent if not absolute.exists() else absolute.parent
    for candidate in (start, *start.parents):
        if _entry_kind(candidate / "project.toml") != "absent":
            return "Project", candidate
    return None


def _entry_kind(path: Path) -> str:
    try:
        entry = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return "absent"
    except OSError:
        return "unsafe"
    if stat.S_ISLNK(entry.st_mode):
        return "symlink"
    if stat.S_ISDIR(entry.st_mode):
        return "directory"
    if stat.S_ISREG(entry.st_mode):
        return "regular-file"
    return "special"


def _require_absolute_clean(path: Path) -> None:
    if (
        not path.is_absolute()
        or ".." in path.parts
        or path != Path(os.path.abspath(path))
    ):
        raise ValueError("destination must be an absolute normalized path")


def _require_existing_prefix_no_links(path: Path) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            entry = current.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(entry.st_mode):
            raise ValueError(f"symbolic-link path component: {current}")
        if current != path and not stat.S_ISDIR(entry.st_mode):
            raise ValueError(f"non-directory path component: {current}")


def _require_no_links(root: Path, parent: Path, context: OperationContext) -> None:
    try:
        relative = parent.relative_to(root)
    except ValueError as error:
        raise framework_failure(
            "input.path-invalid",
            "Project initialization target escapes its exact destination.",
            context=context,
            retry="never",
            effect="none",
        ) from error
    current = root
    for part in relative.parts:
        current /= part
        entry = current.lstat()
        if stat.S_ISLNK(entry.st_mode) or not stat.S_ISDIR(entry.st_mode):
            raise framework_failure(
                "input.path-invalid",
                "Project initialization encountered an unsafe path component.",
                context=context,
                retry="never",
                effect="none",
                details={"path": str(current)},
            )


def _mkdir_leaf(path: Path, context: OperationContext) -> None:
    parent = path.parent
    _require_existing_prefix_no_links(parent)
    try:
        parent_entry = parent.lstat()
        if not stat.S_ISDIR(parent_entry.st_mode) or stat.S_ISLNK(parent_entry.st_mode):
            raise ValueError("directory parent is unsafe")
        os.mkdir(path, mode=0o755)
    except FileExistsError:
        entry = path.lstat()
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise framework_failure(
                "conflict.concurrent-change",
                "A planned directory path was occupied concurrently.",
                context=context,
                retry="after-change",
                effect="none",
                details={"path": str(path)},
            )
    except OSError as error:
        if error.errno in {errno.ELOOP, errno.ENOTDIR}:
            raise framework_failure(
                "input.path-invalid",
                "A planned directory path contains an unsafe component.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        raise


def _relative(logical: str, context: OperationContext) -> Path:
    value = PurePosixPath(logical)
    if value.is_absolute() or logical in {"", "."} or ".." in value.parts:
        raise framework_failure(
            "input.path-invalid",
            "A Project initialization effect has an unsafe logical target.",
            context=context,
            retry="never",
            effect="none",
        )
    return Path(*value.parts)


def _terminal(effect: ProvisioningEffect, status: str) -> ProvisioningEffect:
    return ProvisioningEffect.model_validate(
        {
            **effect.model_dump(mode="python"),
            "status": status,
            "observed_identity": effect.proposed_identity,
        }
    )


def _effect_failure(
    error: Exception, effect: ProvisioningEffect, context: OperationContext
) -> FrameworkFailure:
    code = (
        "conflict.already-exists"
        if isinstance(error, FileExistsError)
        else "storage.write-failed"
    )
    return framework_failure(
        code,
        "A Project initialization effect could not be completed safely.",
        context=context,
        retry="never" if code.startswith("conflict") else "after-change",
        effect="none",
        details={"logical_target": effect.logical_target},
    )


def _finding(
    code: str, ready: bool, message: str, remedy: str | None
) -> ProvisioningReadinessFinding:
    return ProvisioningReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        remedy=remedy,
    )


__all__ = [
    "FileProjectManifestPublisher",
    "FilesystemProjectDestinationInspector",
    "FilesystemProjectDoctor",
    "ProjectFilesystemEffectExecutor",
]

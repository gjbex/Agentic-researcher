"""Read-only strict TOML loading from the conventional local Project layout."""

from __future__ import annotations

import os
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from agentic_researcher.application.configuration import (
    ConfigurationIssue,
    LoadedDocument,
    LoadedStudy,
    PortableConfiguration,
    PortableProjectGraph,
    ProjectAnchor,
    SiteConfiguration,
)
from agentic_researcher.domain import (
    ErrorCode,
    ExperimentSpec,
    HumanSlug,
    ProjectSpec,
    SiteProfile,
    StudySpec,
    canonical_digest,
    raw_octets_digest,
    validate_experiment_membership,
    validate_experiment_policy,
    validate_study_membership,
)
from agentic_researcher.domain.versions import ExperimentSpecV2, StudySpecV2

ModelT = TypeVar("ModelT", bound=BaseModel)
_SLUG_ADAPTER = TypeAdapter(HumanSlug)
_SITE_CONFIG_ENVIRONMENT = "AGENTIC_RESEARCHER_SITE_CONFIG"
_SITE_CONFIG_DIRECTORY = "agentic-researcher"
_SITE_CONFIG_FILENAME = "site.toml"


@dataclass(frozen=True, slots=True)
class _DirectoryToken:
    path: Path
    device: int
    inode: int


@dataclass(frozen=True, slots=True)
class _FileToken:
    path: Path
    device: int
    inode: int
    size: int
    modified_ns: int
    changed_ns: int


class FilesystemConfigurationLoader:
    """Discover and load exact UTF-8 TOML documents without editing them."""

    def discover_site(self, selection: str | Path | None) -> Path | None:
        """Resolve ADR 0009's explicit, environment, and default Site precedence."""
        if selection is not None:
            return Path(selection)

        environment_selection = os.environ.get(_SITE_CONFIG_ENVIRONMENT)
        if environment_selection is not None:
            # Preserve even an empty or relative explicit environment selection so
            # ``load_site`` rejects it instead of silently falling back.
            return Path(environment_selection)

        config_home = os.environ.get("XDG_CONFIG_HOME")
        if config_home:
            root = Path(config_home)
            if not root.is_absolute():
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "XDG_CONFIG_HOME must be absolute for Site profile discovery.",
                    details={"path": config_home},
                )
        else:
            root = Path.home() / ".config"
        default = root / _SITE_CONFIG_DIRECTORY / _SITE_CONFIG_FILENAME
        try:
            default.lstat()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise ConfigurationIssue(
                "storage.unavailable",
                "The conventional Site profile path cannot be inspected.",
                details={"path": str(default)},
            ) from error
        return default.absolute()

    def discover_project(self, selection: str | Path | None) -> ProjectAnchor:
        if selection is None:
            root = self._discover_from(Path.cwd().resolve(strict=True))
        else:
            root = self._select_exact(Path(selection))
        token = self._directory_token(root)
        self._read_path(root, Path("project.toml"))
        return ProjectAnchor(location=str(root), verification_token=token)

    def load_portable(
        self,
        anchor: ProjectAnchor,
        *,
        study_id: str,
        experiment_id: str,
    ) -> PortableConfiguration:
        study_slug = self._slug(study_id, "study")
        experiment_slug = self._slug(experiment_id, "experiment")

        project = self.load_project(anchor)
        study = self.load_study(anchor, study_id=study_slug)
        experiment = self.load_experiment(
            anchor, study_id=study_slug, experiment_id=experiment_slug
        )

        return PortableConfiguration(
            anchor=anchor,
            project=project,
            study=study,
            experiment=experiment,
        )

    def load_study(
        self, anchor: ProjectAnchor, *, study_id: str
    ) -> LoadedDocument[StudySpec]:
        root = self._root_from_anchor(anchor)
        study_slug = self._slug(study_id, "study")
        study = self._load_model(
            root,
            Path("research", "studies", study_slug, "study.toml"),
            StudySpec,
        )
        if study.value.id != study_slug:
            raise ConfigurationIssue(
                "input.path-invalid",
                "The Study identifier does not match its conventional directory.",
                details={"path_id": study_slug, "document_id": study.value.id},
            )
        return study

    def load_experiment(
        self, anchor: ProjectAnchor, *, study_id: str, experiment_id: str
    ) -> LoadedDocument[ExperimentSpec]:
        root = self._root_from_anchor(anchor)
        study_slug = self._slug(study_id, "study")
        experiment_slug = self._slug(experiment_id, "experiment")
        experiment = self._load_model(
            root,
            Path(
                "research",
                "studies",
                study_slug,
                "experiments",
                f"{experiment_slug}.toml",
            ),
            ExperimentSpec,
        )
        if experiment.value.id != experiment_slug:
            raise ConfigurationIssue(
                "input.path-invalid",
                "The Experiment identifier does not match its conventional filename.",
                details={
                    "path_id": experiment_slug,
                    "document_id": experiment.value.id,
                },
            )
        if experiment.value.study_id != study_slug:
            raise ConfigurationIssue(
                "input.path-invalid",
                "The Experiment study_id does not match its containing Study directory.",
                details={
                    "path_id": study_slug,
                    "document_id": experiment.value.study_id,
                },
            )
        return experiment

    def load_graph(self, anchor: ProjectAnchor) -> PortableProjectGraph:
        """Load the complete conventional graph in deterministic identifier order."""
        root = self._root_from_anchor(anchor)
        project = self.load_project(anchor)
        studies_root = root / "research" / "studies"
        studies: list[LoadedStudy] = []
        for study_id in self._directory_members(studies_root, suffix=None):
            study = self.load_study(anchor, study_id=study_id)
            experiments_root = studies_root / study_id / "experiments"
            experiments = tuple(
                self.load_experiment(
                    anchor, study_id=study_id, experiment_id=experiment_id
                )
                for experiment_id in self._directory_members(
                    experiments_root, suffix=".toml"
                )
            )
            try:
                validate_study_membership(project.value, study.value)
                for experiment in experiments:
                    validate_experiment_membership(study.value, experiment.value)
                    validate_experiment_policy(project.value, experiment.value)
            except ValueError as error:
                raise ConfigurationIssue(
                    "input.invalid",
                    f"The configuration graph is inconsistent: {error}",
                ) from error
            declared = {item.id for item in study.value.planned_experiments}
            actual = {item.value.id for item in experiments}
            if declared != actual:
                raise ConfigurationIssue(
                    "input.invalid",
                    "The Study's planned Experiments do not match its configuration files.",
                    details={"study_id": study_id},
                )
            studies.append(LoadedStudy(study=study, experiments=experiments))
        return PortableProjectGraph(
            anchor=anchor, project=project, studies=tuple(studies)
        )

    def load_project(self, anchor: ProjectAnchor) -> LoadedDocument[ProjectSpec]:
        """Load only the root Project marker for trusted bootstrap."""
        root = self._root_from_anchor(anchor)
        project = self._load_model(root, Path("project.toml"), ProjectSpec)
        if project.value.paths.repository_root != ".":
            raise ConfigurationIssue(
                "input.path-invalid",
                "A discovered root-level project.toml must declare repository_root '.'.",
                details={"path": project.location},
            )
        return project

    def load_site(self, selection: str | Path | None) -> SiteConfiguration | None:
        if selection is None:
            return None
        path = Path(selection)
        if not path.is_absolute():
            raise ConfigurationIssue(
                "input.path-invalid",
                "An explicitly selected site profile path must be absolute.",
                details={"path": str(path)},
            )
        try:
            parent = path.parent.resolve(strict=True)
        except FileNotFoundError as error:
            raise ConfigurationIssue(
                "reference.not-found",
                "The selected site profile directory does not exist.",
                details={"path": str(path)},
            ) from error
        source = self._load_model(parent, Path(path.name), SiteProfile)
        return SiteConfiguration(profile=source)

    def verify_portable(self, configuration: PortableConfiguration) -> None:
        root = self._root_from_anchor(configuration.anchor)
        for document in (
            configuration.project,
            configuration.study,
            configuration.experiment,
        ):
            self._verify_document(root, document)

    def verify_site(self, configuration: SiteConfiguration | None) -> None:
        if configuration is None:
            return
        token = self._file_token(configuration.profile)
        self._verify_document(token.path.parent, configuration.profile)

    def _discover_from(self, start: Path) -> Path:
        current = start if start.is_dir() else start.parent
        for candidate in (current, *current.parents):
            marker = candidate / "project.toml"
            try:
                marker_status = marker.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(marker_status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "The Project marker cannot be a symbolic link.",
                    details={"path": str(marker)},
                )
            if not stat.S_ISREG(marker_status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "The Project marker must be a regular file.",
                    details={"path": str(marker)},
                )
            return candidate
        raise ConfigurationIssue(
            "reference.not-found",
            "No project.toml was found from the bootstrap directory to the filesystem root.",
            details={"start": str(start)},
        )

    def _select_exact(self, selection: Path) -> Path:
        absolute = selection.absolute()
        try:
            selected_status = absolute.lstat()
        except FileNotFoundError as error:
            raise ConfigurationIssue(
                "reference.not-found",
                "The explicitly selected Project path does not exist.",
                details={"path": str(absolute)},
            ) from error
        if stat.S_ISLNK(selected_status.st_mode):
            resolved = absolute.resolve(strict=True)
            if resolved.is_dir():
                return resolved
            raise ConfigurationIssue(
                "input.path-invalid",
                "The Project marker cannot be a symbolic link.",
                details={"path": str(absolute)},
            )
        if stat.S_ISREG(selected_status.st_mode):
            if absolute.name != "project.toml":
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "An explicit Project file must be named project.toml.",
                    details={"path": str(absolute)},
                )
            return absolute.parent.resolve(strict=True)
        if not stat.S_ISDIR(selected_status.st_mode):
            raise ConfigurationIssue(
                "input.path-invalid",
                "An explicit Project selection must be a directory or project.toml.",
                details={"path": str(absolute)},
            )
        return absolute.resolve(strict=True)

    def _load_model(
        self,
        root: Path,
        logical_path: Path,
        model_type: type[ModelT],
    ) -> LoadedDocument[ModelT]:
        payload, token = self._read_path(root, logical_path)
        location = logical_path.as_posix()
        try:
            text = payload.decode("utf-8", errors="strict")
            parsed = tomllib.loads(text)
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise ConfigurationIssue(
                "input.invalid",
                f"Invalid UTF-8 TOML in {location}: {error}",
                details={"path": location},
            ) from error

        versions = (1, 2) if model_type in {StudySpec, ExperimentSpec} else (1,)
        self._validate_root_version(parsed, location, versions)
        if parsed["schema_version"] == 2:
            model_type = StudySpecV2 if model_type is StudySpec else ExperimentSpecV2
        try:
            value = model_type.model_validate(parsed)
        except ValidationError as error:
            code: ErrorCode = (
                "input.unknown-field"
                if any(item["type"] == "extra_forbidden" for item in error.errors())
                else "input.invalid"
            )
            raise ConfigurationIssue(
                code,
                f"Invalid {model_type.__name__} in {location} "
                f"({error.error_count()} validation errors).",
                details={"path": location},
            ) from error
        return LoadedDocument(
            location=location,
            source_digest=raw_octets_digest(payload),
            model_digest=canonical_digest(value),
            present_fields=frozenset(_present_field_paths(parsed)),
            value=value,
            verification_token=token,
        )

    def _read_path(self, root: Path, logical_path: Path) -> tuple[bytes, _FileToken]:
        current = root
        parts = logical_path.parts
        for index, part in enumerate(parts):
            current = current / part
            try:
                path_status = current.lstat()
            except FileNotFoundError as error:
                raise ConfigurationIssue(
                    "reference.not-found",
                    "A required configuration source does not exist.",
                    details={"path": logical_path.as_posix()},
                ) from error
            if stat.S_ISLNK(path_status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "Configuration paths cannot contain symbolic links below the Project root.",
                    details={"path": logical_path.as_posix()},
                )
            final = index == len(parts) - 1
            expected = stat.S_ISREG if final else stat.S_ISDIR
            if not expected(path_status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "Configuration path components have the wrong filesystem type.",
                    details={"path": logical_path.as_posix()},
                )

        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(current, flags)
        except OSError as error:
            raise ConfigurationIssue(
                "conflict.concurrent-change",
                "A configuration source changed before it could be opened.",
                details={"path": logical_path.as_posix()},
            ) from error
        try:
            opened_status = os.fstat(descriptor)
            if not stat.S_ISREG(opened_status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "A configuration source must be a regular file.",
                    details={"path": logical_path.as_posix()},
                )
            if (opened_status.st_dev, opened_status.st_ino) != (
                path_status.st_dev,
                path_status.st_ino,
            ):
                raise ConfigurationIssue(
                    "conflict.concurrent-change",
                    "A configuration source changed while it was opened.",
                    details={"path": logical_path.as_posix()},
                )
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                payload = stream.read()
            final_status = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        if (
            final_status.st_size != opened_status.st_size
            or final_status.st_mtime_ns != opened_status.st_mtime_ns
        ):
            raise ConfigurationIssue(
                "conflict.concurrent-change",
                "A configuration source changed while it was read.",
                details={"path": logical_path.as_posix()},
            )
        return payload, _FileToken(
            path=current,
            device=opened_status.st_dev,
            inode=opened_status.st_ino,
            size=opened_status.st_size,
            modified_ns=opened_status.st_mtime_ns,
            changed_ns=opened_status.st_ctime_ns,
        )

    def _verify_document(
        self,
        root: Path,
        document: LoadedDocument[BaseModel],
    ) -> None:
        token = self._file_token(document)
        try:
            logical_path = token.path.relative_to(root)
        except ValueError as error:
            raise ConfigurationIssue(
                "state.path-changed",
                "The configuration source is no longer below its pinned root.",
                details={"path": document.location},
            ) from error
        payload, current = self._read_path(root, logical_path)
        if (current.device, current.inode) != (token.device, token.inode):
            raise ConfigurationIssue(
                "conflict.concurrent-change",
                "A configuration source was replaced or moved during planning.",
                details={"path": document.location},
            )
        if raw_octets_digest(payload) != document.source_digest:
            raise ConfigurationIssue(
                "reference.stale",
                "Configuration source bytes changed during planning.",
                details={"path": document.location},
            )
        if current != token:
            raise ConfigurationIssue(
                "conflict.concurrent-change",
                "A configuration source was replaced or moved during planning.",
                details={"path": document.location},
            )

    @staticmethod
    def _validate_root_version(
        parsed: dict[str, object], location: str, versions: tuple[int, ...] = (1,)
    ) -> None:
        if "schema_version" not in parsed:
            raise ConfigurationIssue(
                "input.invalid",
                "A TOML document must declare root schema_version before interpretation.",
                details={"path": location},
            )
        version = parsed["schema_version"]
        if type(version) is not int:
            raise ConfigurationIssue(
                "input.invalid",
                "Root schema_version must be an integer.",
                details={"path": location},
            )
        if version not in versions:
            raise ConfigurationIssue(
                "capability.unsupported",
                f"Unsupported schema_version {version} in {location}.",
                details={"path": location, "schema_version": version},
            )

    @staticmethod
    def _directory_token(path: Path) -> _DirectoryToken:
        path_status = path.stat()
        if not stat.S_ISDIR(path_status.st_mode):
            raise ConfigurationIssue(
                "input.path-invalid",
                "The Project anchor must resolve to a directory.",
                details={"path": str(path)},
            )
        return _DirectoryToken(path, path_status.st_dev, path_status.st_ino)

    def _root_from_anchor(self, anchor: ProjectAnchor) -> Path:
        token = anchor.verification_token
        if not isinstance(token, _DirectoryToken):
            raise ConfigurationIssue(
                "input.invalid",
                "The Project anchor was not created by this filesystem adapter.",
            )
        try:
            current = self._directory_token(token.path)
        except FileNotFoundError as error:
            raise ConfigurationIssue(
                "state.path-changed",
                "The pinned Project root no longer exists.",
                details={"path": anchor.location},
            ) from error
        if current != token:
            raise ConfigurationIssue(
                "state.path-changed",
                "The pinned Project root changed during planning.",
                details={"path": anchor.location},
            )
        return token.path

    @staticmethod
    def _file_token(document: LoadedDocument[BaseModel]) -> _FileToken:
        token = document.verification_token
        if not isinstance(token, _FileToken):
            raise ConfigurationIssue(
                "input.invalid",
                "The configuration source was not loaded by this filesystem adapter.",
            )
        return token

    @staticmethod
    def _directory_members(root: Path, *, suffix: str | None) -> tuple[str, ...]:
        try:
            entries = tuple(root.iterdir())
        except FileNotFoundError as error:
            raise ConfigurationIssue(
                "reference.not-found",
                "A required configuration directory does not exist.",
                details={"path": str(root)},
            ) from error
        selected: list[str] = []
        for entry in entries:
            try:
                status = entry.lstat()
            except OSError as error:
                raise ConfigurationIssue(
                    "storage.unavailable",
                    "A configuration directory could not be inspected.",
                    details={"path": str(entry)},
                ) from error
            if stat.S_ISLNK(status.st_mode):
                raise ConfigurationIssue(
                    "input.path-invalid",
                    "Configuration discovery does not follow symbolic links.",
                    details={"path": str(entry)},
                )
            if suffix is None:
                if stat.S_ISDIR(status.st_mode):
                    selected.append(entry.name)
            elif stat.S_ISREG(status.st_mode) and entry.name.endswith(suffix):
                selected.append(entry.name.removesuffix(suffix))
        return tuple(sorted(selected))

    @staticmethod
    def _slug(value: str, label: str) -> str:
        try:
            return _SLUG_ADAPTER.validate_python(value)
        except ValidationError as error:
            raise ConfigurationIssue(
                "input.path-invalid",
                f"The selected {label} identifier is not a safe path segment.",
                details={f"{label}_id": value},
            ) from error


def _present_field_paths(value: object, prefix: str = "") -> tuple[str, ...]:
    paths: list[str] = []
    if isinstance(value, Mapping):
        for name, member in value.items():
            path = f"{prefix}/{name}"
            paths.append(path)
            paths.extend(_present_field_paths(member, path))
    elif isinstance(value, list):
        for index, member in enumerate(value):
            paths.extend(_present_field_paths(member, f"{prefix}/{index}"))
    return tuple(paths)


__all__ = ["FilesystemConfigurationLoader"]

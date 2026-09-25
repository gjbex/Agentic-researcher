"""No-follow filesystem adapters for local SiteProfile onboarding."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from pydantic import ValidationError

from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.adapters.local import inspect_local_executable
from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.onboarding import (
    ProvisioningDocumentProjection,
    ProvisioningEffect,
    ProvisioningInputIdentity,
    ProvisioningManifest,
    ProvisioningReadinessFinding,
    ProvisioningToolIdentity,
    SiteInitializationPlan,
    SiteInitPreviewRequest,
    SiteVerificationReport,
    SiteVerifyRequest,
)
from agentic_researcher.application.site_onboarding import SiteInspection
from agentic_researcher.domain import (
    DvcWorkspaceBinding,
    ExecutableBinding,
    IdentityValue,
    ProjectSiteProfile,
    ProjectSpec,
    SiteProfile,
    raw_octets_digest,
    site_profile_provenance,
    specification_ref,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

_MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
_MAX_EXECUTABLE_BYTES = 512 * 1024 * 1024
_DIRECTORY_MODE = 0o700
_FILE_MODE = 0o600


class FilesystemSiteInspector:
    """Pin one Project, explicit executables, output, and optional local roots."""

    def __init__(self, project_selection: str | Path | None) -> None:
        self._selection = project_selection
        self._loader = FilesystemConfigurationLoader()

    def inspect(
        self, request: SiteInitPreviewRequest, *, context: OperationContext
    ) -> SiteInspection:
        try:
            anchor = self._loader.discover_project(self._selection)
            loaded = self._loader.load_project(anchor)
        except ConfigurationIssue as error:
            raise _configuration_failure(error, context) from error
        root = Path(anchor.location)
        project = loaded.value
        project_identity, _ = _regular_file_identity(
            root / "project.toml",
            logical="project.toml",
            owner="portable-git",
            maximum=_MAX_DOCUMENT_BYTES,
            context=context,
        )
        tools = tuple(
            _tool_identity(item.executable_id, Path(item.path), context)
            for item in request.executables
        )
        profile = _site_profile(request, project, tools)
        content = _site_toml(profile)
        payload = content.encode("utf-8")
        document = ProvisioningDocumentProjection(
            logical_target=request.output,
            content=content,
            sha256=raw_octets_digest(payload),
            size_bytes=len(payload),
        )

        output_ready, output_message = _absent_leaf(
            Path(request.output), kind="Site profile", context=context
        )
        outside_project = not _paths_overlap(Path(request.output), root)
        roots = tuple(
            Path(item)
            for item in (request.allocation_root, request.object_remote_root)
            if item is not None
        )
        roots_ready = True
        root_messages: list[str] = []
        for selected in roots:
            available, message = _absent_leaf(
                selected, kind="Site root", context=context
            )
            roots_ready = roots_ready and available
            root_messages.append(message)
        disjoint = _disjoint((root, Path(request.output), *roots))
        if not disjoint:
            roots_ready = False
            root_messages.append(
                "The Project, Site output, and optional DVC roots must not overlap."
            )

        findings = (
            _finding(
                "site.project",
                True,
                "The exact Project marker and Project UID are pinned.",
                None,
            ),
            _finding(
                "site.executables",
                True,
                f"{len(tools)} explicit executable binding(s) have exact byte identities.",
                None,
            ),
            _finding(
                "site.output",
                output_ready and outside_project,
                (
                    output_message
                    if outside_project
                    else "The Site output is inside the portable Project boundary."
                ),
                (
                    "Choose an absent absolute Site file outside the Project."
                    if not output_ready or not outside_project
                    else None
                ),
            ),
            _finding(
                "site.roots",
                roots_ready,
                (
                    "No DVC roots were requested."
                    if not roots
                    else " ".join(root_messages)
                ),
                (
                    "Choose absent, symlink-free, mutually disjoint roots outside the Project."
                    if not roots_ready
                    else None
                ),
            ),
            _finding(
                "site.schema",
                True,
                "The proposed bytes round-trip as a complete strict SiteProfile v1.",
                None,
            ),
        )
        return SiteInspection(
            project_root=root,
            project_uid=project.project_uid,
            project_reference=specification_ref(project),
            generated_records_owner=project.storage.generated_records_backend,
            results_root=project.paths.results_root,
            inputs=(project_identity,),
            tools=tools,
            document=document,
            findings=findings,
        )


class SiteFilesystemEffectExecutor:
    """Create or verify the exact approved Site file and private roots."""

    def __init__(
        self,
        plan: SiteInitializationPlan,
        *,
        allow_existing_replay: bool,
        context: OperationContext,
    ) -> None:
        self._plan = plan
        self._allow_existing = allow_existing_replay
        self._effects = {item.logical_target: item for item in plan.effects}
        self._payload = plan.site_document.content.encode("utf-8")
        if not allow_existing_replay:
            for effect in plan.effects:
                path = Path(effect.logical_target)
                _require_safe_parent(path, context)
                try:
                    path.lstat()
                except FileNotFoundError:
                    continue
                raise _occupied(path, context)

    def apply(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        self._require_effect(effect, context)
        self._verify_tools(context)
        path = Path(effect.logical_target)
        if effect.kind == "create-directory":
            created = self._create_directory(path, context)
            return _terminal(effect, "created" if created else "reused")
        if effect.kind == "create-file":
            created = self._create_file(path, context)
            return _terminal(effect, "created" if created else "reused")
        raise framework_failure(
            "input.invalid",
            "The Site executor received an unsupported effect kind.",
            context=context,
            retry="never",
            effect="none",
        )

    def verify(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        self._require_effect(effect, context)
        self._verify_tools(context)
        path = Path(effect.logical_target)
        if effect.kind == "create-directory":
            _verify_private_directory(path, context)
        elif effect.kind == "create-file":
            self._verify_file(path, context)
        else:  # pragma: no cover - closed by _require_effect
            raise ValueError("unsupported Site effect")
        return _terminal(effect, "verified")

    def _create_directory(self, path: Path, context: OperationContext) -> bool:
        _require_safe_parent(path, context)
        try:
            entry = path.lstat()
        except FileNotFoundError:
            try:
                os.mkdir(path, _DIRECTORY_MODE)
            except FileExistsError:
                if not self._allow_existing:
                    raise _occupied(path, context)
            _verify_private_directory(path, context)
            return True
        if not self._allow_existing:
            raise _occupied(path, context)
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise _occupied(path, context)
        _verify_private_directory(path, context)
        return False

    def _create_file(self, path: Path, context: OperationContext) -> bool:
        _require_safe_parent(path, context)
        try:
            path.lstat()
        except FileNotFoundError:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            try:
                descriptor = os.open(path, flags, _FILE_MODE)
            except FileExistsError:
                if not self._allow_existing:
                    raise _occupied(path, context)
            else:
                try:
                    with os.fdopen(descriptor, "wb", closefd=False) as stream:
                        stream.write(self._payload)
                        stream.flush()
                        os.fsync(descriptor)
                finally:
                    os.close(descriptor)
                self._verify_file(path, context)
                return True
        if not self._allow_existing:
            raise _occupied(path, context)
        self._verify_file(path, context)
        return False

    def _verify_file(self, path: Path, context: OperationContext) -> None:
        identity, payload = _regular_file_identity(
            path,
            logical=str(path),
            owner="site-local",
            maximum=_MAX_DOCUMENT_BYTES,
            context=context,
        )
        expected = self._plan.site_document
        try:
            entry = path.lstat()
        except OSError as error:  # pragma: no cover - identity already checked
            raise _integrity(path, context) from error
        if (
            payload != self._payload
            or identity.sha256 != expected.sha256
            or identity.size_bytes != expected.size_bytes
            or stat.S_IMODE(entry.st_mode) != _FILE_MODE
            or entry.st_uid != os.geteuid()
        ):
            raise _integrity(path, context)

    def _verify_tools(self, context: OperationContext) -> None:
        for tool in self._plan.tools:
            if _tool_identity(tool.tool_id, Path(tool.path), context) != tool:
                raise framework_failure(
                    "reference.stale",
                    "A Site executable changed after preview.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"tool_id": tool.tool_id},
                )

    def _require_effect(
        self, effect: ProvisioningEffect, context: OperationContext
    ) -> None:
        planned = effect.model_copy(
            update={"status": "planned", "observed_identity": None}
        )
        if self._effects.get(effect.logical_target) != planned:
            raise framework_failure(
                "input.invalid",
                "The Site executor received an effect outside the approved plan.",
                context=context,
                retry="never",
                effect="none",
            )


class FilesystemSiteVerifier:
    """Read-only verification of one selected Site profile and its bindings."""

    def __init__(
        self,
        project_selection: str | Path | None,
        site_selection: str | Path | None,
    ) -> None:
        self._project_selection = project_selection
        self._site_selection = site_selection
        self._loader = FilesystemConfigurationLoader()

    def verify(
        self, request: SiteVerifyRequest, *, context: OperationContext
    ) -> SiteVerificationReport:
        del request
        try:
            anchor = self._loader.discover_project(self._project_selection)
            project_document = self._loader.load_project(anchor)
            selection = self._loader.discover_site(self._site_selection)
            if selection is None:
                raise ConfigurationIssue(
                    "reference.not-found", "No Site profile was selected or discovered."
                )
            configuration = self._loader.load_site(selection)
            self._loader.verify_site(configuration)
        except ConfigurationIssue as error:
            raise _configuration_failure(error, context) from error
        if configuration is None:  # pragma: no cover - guarded above
            raise AssertionError("selected Site unexpectedly absent")
        root = Path(anchor.location)
        project = project_document.value
        site_path = Path(selection)
        profile = configuration.profile.value
        project_site = _selected_project(profile, project, context)
        manifest = _latest_site_manifest(root, project, site_path, context)

        site_effect = next(
            (
                item
                for item in manifest.effects
                if item.kind == "create-file" and item.logical_target == str(site_path)
            ),
            None,
        )
        if site_effect is None or site_effect.observed_identity is None:
            raise framework_failure(
                "integrity.incomplete-inventory",
                "The Site manifest has no exact Site document effect.",
                context=context,
                retry="never",
                effect="none",
            )
        identity, _ = _regular_file_identity(
            site_path,
            logical=str(site_path),
            owner="site-local",
            maximum=_MAX_DOCUMENT_BYTES,
            context=context,
        )
        if (
            identity.sha256 != site_effect.observed_identity.sha256
            or identity.size_bytes != site_effect.observed_identity.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The selected Site bytes differ from the durable initialization manifest.",
                context=context,
                retry="never",
                effect="none",
            )
        _verify_private_file(site_path, context)

        tools = tuple(
            _tool_identity(item.id, Path(item.path), context)
            for item in project_site.executables
        )
        expected_bindings = tuple(
            ExecutableBinding(
                id=item.tool_id,
                path=item.path,
                identity=IdentityValue(kind="raw-file-sha256", value=item.sha256),
            )
            for item in tools
        )
        if project_site.executables != expected_bindings or manifest.tools != tools:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The Site executable bindings differ from their initialization identities.",
                context=context,
                retry="never",
                effect="none",
            )
        for binding in project_site.executables:
            inspect_local_executable(binding, context=context)

        roots = _profile_roots(project_site)
        if not _disjoint((root, site_path, *roots)):
            raise framework_failure(
                "input.path-invalid",
                "The selected Site contains overlapping Project, output, or DVC roots.",
                context=context,
                retry="never",
                effect="none",
            )
        for path in roots:
            _verify_private_directory(path, context)
            if not any(
                item.kind == "create-directory"
                and item.logical_target == str(path)
                and item.observed_identity is not None
                for item in manifest.effects
            ):
                raise framework_failure(
                    "integrity.incomplete-inventory",
                    "A Site DVC root has no durable initialization effect.",
                    context=context,
                    retry="never",
                    effect="none",
                )

        provenance = site_profile_provenance(profile, project_uid=project.project_uid)
        findings = (
            _ready(
                "site.manifest",
                "The Site profile matches its latest durable initialization manifest.",
            ),
            _ready(
                "site.schema",
                f"SiteProfile v1 {profile.profile_id!r} is strict and selects the exact Project UID.",
            ),
            _ready(
                "site.projection",
                f"The non-secret site-provenance-v1 digest is {provenance.digest}.",
            ),
            _ready(
                "site.executables",
                f"{len(tools)} executable binding(s) retain exact byte identities.",
            ),
            _ready(
                "site.roots",
                "All declared DVC roots are private, symlink-free, and non-overlapping."
                if roots
                else "No DVC workspace roots are declared.",
            ),
            _ready("site.secrets", "SiteProfile v1 contains no secret-bearing fields."),
        )
        return SiteVerificationReport(
            schema_version=1,
            project_uid=project.project_uid,
            status="ready",
            inputs=(project_document_identity(root, context), identity),
            tools=tools,
            findings=findings,
        )


def project_document_identity(
    root: Path, context: OperationContext
) -> ProvisioningInputIdentity:
    identity, _ = _regular_file_identity(
        root / "project.toml",
        logical="project.toml",
        owner="portable-git",
        maximum=_MAX_DOCUMENT_BYTES,
        context=context,
    )
    return identity


def _site_profile(
    request: SiteInitPreviewRequest,
    project: ProjectSpec,
    tools: tuple[ProvisioningToolIdentity, ...],
) -> SiteProfile:
    workspace = (
        None
        if request.allocation_root is None
        else DvcWorkspaceBinding(
            allocation_root=request.allocation_root,
            object_remote_root=request.object_remote_root,
            remote_name=request.remote_name,
        )
    )
    return SiteProfile(
        schema_version=1,
        profile_id=request.profile_id,
        projects=(
            ProjectSiteProfile(
                project_uid=project.project_uid,
                executables=tuple(
                    ExecutableBinding(
                        id=item.tool_id,
                        path=item.path,
                        identity=IdentityValue(
                            kind="raw-file-sha256", value=item.sha256
                        ),
                    )
                    for item in tools
                ),
                dvc_workspace=workspace,
                resource_limits=None,
                approval_rules=(),
            ),
        ),
    )


def _site_toml(profile: SiteProfile) -> str:
    project = profile.projects[0]
    lines = [
        "# Generated local trust bindings; do not commit this file.",
        f"schema_version = {profile.schema_version}",
        f"profile_id = {_toml_string(profile.profile_id)}",
        "",
        "[[projects]]",
        f"project_uid = {_toml_string(project.project_uid)}",
        "approval_rules = []",
    ]
    if project.dvc_workspace is not None:
        workspace = project.dvc_workspace
        lines.extend(
            (
                "",
                "[projects.dvc_workspace]",
                f"allocation_root = {_toml_string(workspace.allocation_root)}",
                f"object_remote_root = {_toml_string(workspace.object_remote_root)}",
                f"remote_name = {_toml_string(workspace.remote_name)}",
            )
        )
    for executable in project.executables:
        lines.extend(
            (
                "",
                "[[projects.executables]]",
                f"id = {_toml_string(executable.id)}",
                f"path = {_toml_string(executable.path)}",
                "",
                "[projects.executables.identity]",
                f"kind = {_toml_string(executable.identity.kind)}",
                f"value = {_toml_string(executable.identity.value)}",
            )
        )
    content = "\n".join((*lines, ""))
    # Exercise the production parser/model before returning reviewed bytes.
    import tomllib

    if SiteProfile.model_validate(tomllib.loads(content)) != profile:
        raise ValueError("generated SiteProfile TOML did not round-trip exactly")
    return content


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def _tool_identity(
    tool_id: str, selected: Path, context: OperationContext
) -> ProvisioningToolIdentity:
    try:
        physical = selected.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise framework_failure(
            "capability.unavailable",
            "A selected Site executable cannot be resolved.",
            context=context,
            retry="after-change",
            effect="none",
            details={"tool_id": tool_id, "path": str(selected)},
        ) from error
    identity, _ = _regular_file_identity(
        physical,
        logical=tool_id,
        owner="site-local",
        maximum=_MAX_EXECUTABLE_BYTES,
        context=context,
        source_token=f"selected:{selected};physical:{physical}",
    )
    if not os.access(physical, os.X_OK):
        raise framework_failure(
            "capability.unavailable",
            "A selected Site executable is not executable.",
            context=context,
            retry="after-change",
            effect="none",
            details={"tool_id": tool_id, "path": str(selected)},
        )
    return ProvisioningToolIdentity(
        tool_id=tool_id,
        path=str(selected),
        sha256=identity.sha256,
        size_bytes=identity.size_bytes,
        observed_version="unreported; exact-byte-identity-only",
        compatibility="admitted",
    )


def _regular_file_identity(
    path: Path,
    *,
    logical: str,
    owner: str,
    maximum: int,
    context: OperationContext,
    source_token: str | None = None,
) -> tuple[ProvisioningInputIdentity, bytes]:
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
            raise OSError("not a regular non-symlink file")
        if before.st_size > maximum:
            raise OSError("file exceeds the admitted size bound")
        descriptor = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK
        )
        try:
            opened = os.fstat(descriptor)
            chunks: list[bytes] = []
            total = 0
            while chunk := os.read(descriptor, 1024 * 1024):
                total += len(chunk)
                if total > maximum:
                    raise OSError("file exceeded the admitted size bound")
                chunks.append(chunk)
            after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        at_path = path.lstat()
        if not (
            _same_file(before, opened)
            and _same_file(opened, after)
            and _same_file(after, at_path)
        ):
            raise OSError("file changed while read")
        payload = b"".join(chunks)
    except OSError as error:
        raise framework_failure(
            "input.path-invalid",
            "A Site source is unavailable as an exact regular file.",
            context=context,
            retry="after-change",
            effect="none",
            details={"path": str(path)},
        ) from error
    return (
        ProvisioningInputIdentity(
            kind="document" if logical == "project.toml" else "regular-file",
            owner=owner,
            logical_target=logical,
            sha256=raw_octets_digest(payload),
            size_bytes=len(payload),
            source_token=source_token or f"file:{path}",
        ),
        payload,
    )


def _same_file(left: os.stat_result, right: os.stat_result) -> bool:
    return (
        left.st_dev,
        left.st_ino,
        left.st_size,
        left.st_mtime_ns,
        left.st_ctime_ns,
    ) == (
        right.st_dev,
        right.st_ino,
        right.st_size,
        right.st_mtime_ns,
        right.st_ctime_ns,
    )


def _absent_leaf(
    path: Path, *, kind: str, context: OperationContext
) -> tuple[bool, str]:
    try:
        _require_safe_parent(path, context)
    except FrameworkFailure as error:
        return False, error.error.error.message
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return True, f"The {kind} destination is absent with a symlink-free parent."
    return False, f"The {kind} destination is occupied by {_entry_kind(entry)}."


def _require_safe_parent(path: Path, context: OperationContext) -> None:
    if not path.is_absolute():
        raise framework_failure(
            "input.path-invalid",
            "A Site-local path must be absolute.",
            context=context,
            retry="never",
            effect="none",
        )
    current = Path(path.anchor)
    for part in path.parts[1:-1]:
        current /= part
        try:
            entry = current.lstat()
        except OSError as error:
            raise framework_failure(
                "input.path-invalid",
                "Every parent of a Site-local destination must already exist.",
                context=context,
                retry="after-change",
                effect="none",
                details={"path": str(current)},
            ) from error
        if stat.S_ISLNK(entry.st_mode) or not stat.S_ISDIR(entry.st_mode):
            raise framework_failure(
                "input.path-invalid",
                "Site-local destination parents must be symlink-free directories.",
                context=context,
                retry="never",
                effect="none",
                details={"path": str(current)},
            )


def _paths_overlap(left: Path, right: Path) -> bool:
    return left == right or left in right.parents or right in left.parents


def _disjoint(paths: tuple[Path, ...]) -> bool:
    return all(
        not _paths_overlap(left, right)
        for index, left in enumerate(paths)
        for right in paths[index + 1 :]
    )


def _verify_private_directory(path: Path, context: OperationContext) -> None:
    _require_safe_parent(path, context)
    try:
        entry = path.lstat()
    except OSError as error:
        raise _integrity(path, context) from error
    if (
        not stat.S_ISDIR(entry.st_mode)
        or stat.S_ISLNK(entry.st_mode)
        or stat.S_IMODE(entry.st_mode) != _DIRECTORY_MODE
        or entry.st_uid != os.geteuid()
    ):
        raise _integrity(path, context)


def _verify_private_file(path: Path, context: OperationContext) -> None:
    _require_safe_parent(path, context)
    try:
        entry = path.lstat()
    except OSError as error:
        raise _integrity(path, context) from error
    if (
        not stat.S_ISREG(entry.st_mode)
        or stat.S_ISLNK(entry.st_mode)
        or stat.S_IMODE(entry.st_mode) != _FILE_MODE
        or entry.st_uid != os.geteuid()
    ):
        raise _integrity(path, context)


def _selected_project(
    profile: SiteProfile, project: ProjectSpec, context: OperationContext
) -> ProjectSiteProfile:
    if (
        len(profile.projects) != 1
        or profile.projects[0].project_uid != project.project_uid
    ):
        raise framework_failure(
            "reference.stale",
            "The selected Site profile is not the single exact Project binding created by site init.",
            context=context,
            retry="never",
            effect="none",
        )
    return profile.projects[0]


def _profile_roots(project: ProjectSiteProfile) -> tuple[Path, ...]:
    if project.dvc_workspace is None:
        return ()
    return (
        Path(project.dvc_workspace.allocation_root),
        Path(project.dvc_workspace.object_remote_root),
    )


def _latest_site_manifest(
    root: Path,
    project: ProjectSpec,
    site_path: Path,
    context: OperationContext,
) -> ProvisioningManifest:
    manifest_root = (
        root
        / project.paths.results_root
        / "records"
        / project.project_uid
        / "provisioning-manifest"
    )
    candidates: list[ProvisioningManifest] = []
    try:
        entry = manifest_root.lstat()
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise OSError("unsafe manifest owner")
        files = RootedFiles(manifest_root)
        for path in manifest_root.iterdir():
            status = path.lstat()
            if not stat.S_ISREG(status.st_mode) or stat.S_ISLNK(status.st_mode):
                raise OSError("unsafe manifest entry")
            payload = files.read_bytes(Path(path.name), context=context)
            if len(payload) > _MAX_DOCUMENT_BYTES:
                raise OSError("manifest exceeds size bound")
            manifest = ProvisioningManifest.model_validate_json(payload)
            if (
                manifest.operation == "site.init"
                and manifest.project_uid == project.project_uid
                and manifest.local_bindings
                and manifest.local_bindings[0] == str(site_path)
            ):
                candidates.append(manifest)
    except (OSError, ValidationError, ValueError) as error:
        raise framework_failure(
            "integrity.corrupt-record",
            "Site initialization manifests are unavailable or invalid.",
            context=context,
            retry="after-change",
            effect="none",
        ) from error
    if not candidates:
        raise framework_failure(
            "reference.not-found",
            "No durable initialization manifest exists for the selected Site profile.",
            context=context,
            retry="after-change",
            effect="none",
        )
    return max(candidates, key=lambda item: (item.completed_at, item.id))


def _finding(
    code: str, ready: bool, message: str, remedy: str | None
) -> ProvisioningReadinessFinding:
    return ProvisioningReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        remedy=remedy,
    )


def _ready(code: str, message: str) -> ProvisioningReadinessFinding:
    return _finding(code, True, message, None)


def _terminal(effect: ProvisioningEffect, status: str) -> ProvisioningEffect:
    return effect.model_copy(
        update={"status": status, "observed_identity": effect.proposed_identity}
    )


def _occupied(path: Path, context: OperationContext) -> FrameworkFailure:
    return framework_failure(
        "conflict.already-exists",
        "A Site-local destination became occupied after preview.",
        context=context,
        retry="never",
        effect="unknown",
        details={"path": str(path)},
    )


def _integrity(path: Path, context: OperationContext) -> FrameworkFailure:
    return framework_failure(
        "integrity.digest-mismatch",
        "A Site-local file or root no longer matches its exact private binding.",
        context=context,
        retry="never",
        effect="none",
        details={"path": str(path)},
    )


def _entry_kind(entry: os.stat_result) -> str:
    if stat.S_ISLNK(entry.st_mode):
        return "symbolic link"
    if stat.S_ISDIR(entry.st_mode):
        return "directory"
    if stat.S_ISREG(entry.st_mode):
        return "regular file"
    return "special entry"


def _configuration_failure(
    error: ConfigurationIssue, context: OperationContext
) -> FrameworkFailure:
    return framework_failure(
        error.code,
        str(error),
        context=context,
        retry="after-change",
        effect="none",
        details=error.details,
    )


__all__ = [
    "FilesystemSiteInspector",
    "FilesystemSiteVerifier",
    "SiteFilesystemEffectExecutor",
]

"""No-follow local dataset onboarding backed by the admitted DVC CLI."""

from __future__ import annotations

import json
import os
import stat
from io import BytesIO
from pathlib import Path, PurePosixPath

from agentic_researcher.adapters.dvc.admission import (
    inspect_dvc_executable,
    require_dvc_mutation,
)
from agentic_researcher.adapters.dvc.commands import DvcCommandFactory
from agentic_researcher.adapters.dvc.data import (
    DvcProjectionError,
    file_objects,
    read_local_remote_object,
    storage_config,
    verify_payload,
)
from agentic_researcher.adapters.dvc.materialization import DvcInputMaterializer
from agentic_researcher.adapters.dvc.runner import DvcCommandRunner
from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.paths import AnchoredPathResolver
from agentic_researcher.adapters.filesystem.repositories import (
    FileIdempotencyRepository,
)
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.data_onboarding import (
    DataMaterializationInspection,
    DataRegistrationInspection,
)
from agentic_researcher.application.onboarding import (
    DataMaterializationPlan,
    DataMaterializeRequest,
    DataRegisterPreviewRequest,
    DataRegistrationPlan,
    ProvisioningEffect,
    ProvisioningInputIdentity,
    ProvisioningReadinessFinding,
    ProvisioningToolIdentity,
)
from agentic_researcher.domain import (
    ExperimentSpecificationRef,
    InputContentContract,
    PortableInputBinding,
    StudySpecificationRef,
    canonical_digest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.domain.input_bindings import DvcInputLocator, FileInputLocator
from agentic_researcher.domain.versions import (
    ExperimentSpecV2,
    StudySpecV2,
    resolved_input_binding,
)
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcInputMaterializationRequest,
    DvcRepositoryLocation,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

_MAX_SOURCE_BYTES = 64 * 1024 * 1024 * 1024


class _Logs:
    def __init__(self, effect: str) -> None:
        self.stdout = BytesIO()
        self.stderr = BytesIO()
        self.stdout_ref = f"memory:data-onboarding/{effect}/stdout"
        self.stderr_ref = f"memory:data-onboarding/{effect}/stderr"

    def close(self, *, context: OperationContext) -> None:
        del context


class _NeverCancelled:
    def is_cancelled(self) -> bool:
        return False


class FilesystemDataInspector:
    """Resolve exact Project, source, Site, backend, and declaration facts."""

    def __init__(
        self,
        project_selection: str | Path | None,
        site_selection: str | Path | None,
    ) -> None:
        self._project_selection = project_selection
        self._site_selection = site_selection
        self._loader = FilesystemConfigurationLoader()

    def inspect_registration(
        self, request: DataRegisterPreviewRequest, *, context: OperationContext
    ) -> DataRegistrationInspection:
        root, project, project_input = self._project(context)
        source_payload, source_identity = _read_external_source(
            Path(request.source), context
        )
        backend, adapter = _backend(project, request.backend_id, context)
        backend_kind = _backend_kind(adapter.kind, context)
        metadata = request.dvc_metadata
        if backend_kind == "dvc":
            expected = f"{request.target}.dvc"
            if metadata is None:
                raise _failure(
                    "input.invalid",
                    "DVC registration requires an explicit --dvc-metadata pointer.",
                    context,
                )
            if metadata != expected:
                raise _failure(
                    "capability.unsupported",
                    "Standalone DVC registration requires TARGET.dvc metadata.",
                    context,
                )
            metadata = expected
            locator = DvcInputLocator(
                kind="dvc", metadata_path=metadata, member_path=request.target
            )
        else:
            if metadata is not None:
                raise _failure(
                    "input.invalid",
                    "A filesystem-owned input cannot declare DVC metadata.",
                    context,
                )
            locator = FileInputLocator(kind="file", path=request.target)
        content = InputContentContract(
            schema_version=1,
            kind="regular-file",
            logical_path=request.target,
            backend_id=backend.id,
            sha256=raw_octets_digest(source_payload),
            size_bytes=len(source_payload),
            locator=locator,
        )
        target_status = _target_status(root, content, context)
        tools, remote_name, remote_path = self._dvc_site(project, backend_kind, context)
        findings = (
            _finding(
                "data.source",
                True,
                "The explicit source is a pinned regular file with exact SHA-256 and size.",
            ),
            _finding(
                "data.target",
                target_status != "different",
                (
                    "The portable target is absent or contains the exact planned bytes."
                    if target_status != "different"
                    else "The portable target is occupied by different or unsafe content."
                ),
                "Choose an absent portable target; differing content is never overwritten.",
            ),
            _finding(
                "data.owner",
                True,
                f"Storage backend {backend.id!r} resolves to the enabled {adapter.kind!r} adapter.",
            ),
            _finding(
                "data.site",
                backend_kind != "dvc" or bool(tools and remote_path),
                (
                    "The exact DVC executable and local filesystem remote are Site-bound."
                    if backend_kind == "dvc"
                    else "The filesystem input requires no DVC Site binding."
                ),
                "Create or select a Site profile with a dvc executable and DVC workspace roots.",
            ),
        )
        inputs = (
            project_input,
            ProvisioningInputIdentity(
                kind="regular-file",
                owner="researcher-source",
                logical_target=request.source,
                sha256=content.sha256,
                size_bytes=content.size_bytes,
                source_token=source_identity,
            ),
        )
        return DataRegistrationInspection(
            project_root=root,
            project_uid=project.project_uid,
            project_reference=specification_ref(project),
            generated_records_owner=project.storage.generated_records_backend,
            results_root=project.paths.results_root,
            content=content,
            proposed_toml_fragment=_binding_fragment(request, content),
            inputs=inputs,
            tools=tools,
            findings=findings,
            backend_kind=backend_kind,
            remote_name=remote_name,
            remote_path=remote_path,
        )

    def inspect_materialization(
        self, request: DataMaterializeRequest, *, context: OperationContext
    ) -> DataMaterializationInspection:
        root, project, project_input = self._project(context)
        anchor = self._loader.discover_project(self._project_selection)
        try:
            study_loaded = self._loader.load_study(
                anchor, study_id=request.selection.study_id
            )
            study = study_loaded.value
            study_ref = specification_ref(study, project_uid=project.project_uid)
            if not isinstance(study_ref, StudySpecificationRef):
                raise TypeError("Study reference dispatch failed")
            if request.selection.kind == "dataset":
                if not isinstance(study, StudySpecV2):
                    raise ValueError("materialization requires a v2 Study declaration")
                dataset = next(
                    item
                    for item in study.datasets
                    if item.id == request.selection.dataset_id
                )
                if dataset.binding is None:
                    raise ValueError("the selected dataset has no exact binding")
                binding = PortableInputBinding(
                    schema_version=1,
                    member={
                        "owner": study_ref,
                        "kind": "dataset",
                        "member_id": dataset.id,
                    },
                    content=dataset.binding,
                )
                declaration_inputs = (_loaded_identity(study_loaded, study_ref),)
            else:
                experiment_loaded = self._loader.load_experiment(
                    anchor,
                    study_id=request.selection.study_id,
                    experiment_id=request.selection.experiment_id,
                )
                experiment = experiment_loaded.value
                if not isinstance(experiment, ExperimentSpecV2):
                    raise ValueError(
                        "materialization requires a v2 Experiment declaration"
                    )
                experiment_ref = specification_ref(
                    experiment, project_uid=project.project_uid
                )
                if not isinstance(experiment_ref, ExperimentSpecificationRef):
                    raise TypeError("Experiment reference dispatch failed")
                binding = resolved_input_binding(
                    request.selection.input_id,
                    study,
                    experiment,
                    study_ref,
                    experiment_ref,
                )
                if binding is None:
                    raise ValueError("the selected input has no exact binding")
                declaration_inputs = (
                    _loaded_identity(study_loaded, study_ref),
                    _loaded_identity(experiment_loaded, experiment_ref),
                )
        except (ConfigurationIssue, StopIteration, ValueError) as error:
            raise _failure(
                "input.invalid",
                "The selected v2 declaration does not provide one exact input binding.",
                context,
            ) from error
        backend, adapter = _backend(project, binding.content.backend_id, context)
        backend_kind = _backend_kind(adapter.kind, context)
        if backend_kind == "dvc" and not isinstance(
            binding.content.locator, DvcInputLocator
        ):
            raise _failure(
                "capability.unsupported",
                "The declared backend and input locator disagree.",
                context,
            )
        if backend_kind == "file" and not isinstance(
            binding.content.locator, FileInputLocator
        ):
            raise _failure(
                "capability.unsupported",
                "The declared backend and input locator disagree.",
                context,
            )
        tools, remote_name, remote_path = self._dvc_site(project, backend_kind, context)
        target_status = _target_status(root, binding.content, context)
        findings = (
            _finding(
                "data.declaration",
                True,
                "The selected v2 declaration resolves to one exact member-owned binding.",
            ),
            _finding(
                "data.target",
                target_status != "different"
                and (backend_kind == "dvc" or target_status == "exact"),
                (
                    "The declared target is absent or already has the exact reviewed bytes."
                    if backend_kind == "dvc" and target_status != "different"
                    else "The file-owned target already has the exact reviewed bytes."
                    if target_status == "exact"
                    else "The declared target is occupied by differing or unsafe content."
                ),
                "A file-owned binding must already be present and exact; DVC restoration never overwrites differing content.",
            ),
            _finding(
                "data.owner",
                True,
                f"The exact binding owner resolves to backend {backend.id!r}.",
            ),
            _finding(
                "data.site",
                backend_kind != "dvc" or bool(tools and remote_path),
                (
                    "The DVC executable and local object remote are exactly Site-bound."
                    if backend_kind == "dvc"
                    else "The file binding can only verify already-present exact bytes."
                ),
            ),
        )
        return DataMaterializationInspection(
            project_root=root,
            project_uid=project.project_uid,
            project_reference=specification_ref(project),
            generated_records_owner=project.storage.generated_records_backend,
            results_root=project.paths.results_root,
            binding=binding,
            inputs=(project_input, *declaration_inputs),
            tools=tools,
            findings=findings,
            backend_kind=backend_kind,
            remote_name=remote_name,
            remote_path=remote_path,
        )

    def _project(self, context):
        try:
            anchor = self._loader.discover_project(self._project_selection)
            loaded = self._loader.load_project(anchor)
        except ConfigurationIssue as error:
            raise _failure(error.code, str(error), context) from error
        project = loaded.value
        return (
            Path(anchor.location),
            project,
            ProvisioningInputIdentity(
                kind="document",
                owner="portable-git",
                logical_target="project.toml",
                sha256=loaded.source_digest,
                size_bytes=(Path(anchor.location) / "project.toml").stat().st_size,
                reference=specification_ref(project),
            ),
        )

    def _dvc_site(self, project, backend_kind, context):
        if backend_kind != "dvc":
            return (), None, None
        try:
            selection = self._loader.discover_site(self._site_selection)
            site = self._loader.load_site(selection)
        except ConfigurationIssue as error:
            raise _failure(error.code, str(error), context) from error
        if site is None:
            raise _failure(
                "reference.not-found",
                "DVC data onboarding requires an explicit or discovered Site profile.",
                context,
            )
        selected = next(
            (
                item
                for item in site.profile.value.projects
                if item.project_uid == project.project_uid
            ),
            None,
        )
        if selected is None or selected.dvc_workspace is None:
            raise _failure(
                "capability.unavailable",
                "The Site profile has no DVC workspace binding for this Project.",
                context,
            )
        executable = next(
            (item for item in selected.executables if item.id == "dvc"), None
        )
        if executable is None or executable.identity.kind != "raw-file-sha256":
            raise _failure(
                "capability.unavailable",
                "The Site profile has no exact dvc executable binding.",
                context,
            )
        report = inspect_dvc_executable(
            explicit_executable=executable.path,
            expected_content_digest=executable.identity.value,
            context=context,
        )
        require_dvc_mutation(
            report,
            required_capabilities=(
                "initialize",
                "add",
                "remote-add",
                "push",
                "checkout",
                "pull",
            ),
            context=context,
        )
        remote = Path(selected.dvc_workspace.object_remote_root)
        _safe_directory(remote, context)
        status = Path(report.executable.physical_path).stat()
        tool = ProvisioningToolIdentity(
            tool_id="dvc",
            path=str(report.executable.physical_path),
            sha256=report.executable.content_digest,
            size_bytes=status.st_size,
            observed_version=report.version.raw,
            compatibility="admitted",
        )
        return (
            (tool,),
            selected.dvc_workspace.remote_name,
            str(remote),
        )


class DataFilesystemEffectExecutor:
    """Reconcile exact copy, DVC metadata, local binding, and restoration effects."""

    def __init__(
        self,
        plan: DataRegistrationPlan | DataMaterializationPlan,
        inspection: DataRegistrationInspection | DataMaterializationInspection,
        *,
        allow_existing_replay: bool,
        state_root: Path,
        context: OperationContext,
    ) -> None:
        self._plan = plan
        self._inspection = inspection
        self._allow_existing = allow_existing_replay
        self._state_root = state_root
        self._loader = FilesystemConfigurationLoader()
        self._context = context
        self._effects = {item.effect_id: item for item in plan.effects}
        if isinstance(plan, DataRegistrationPlan) and not allow_existing_replay:
            _require_initial_destinations(plan, inspection, context)

    def apply(self, effect: ProvisioningEffect, *, context: OperationContext):
        self._require_effect(effect, context)
        if effect.effect_id == "data.dvc-repository":
            self._ensure_dvc_repository(context)
        elif effect.effect_id == "data.local-remote":
            self._ensure_remote_binding(context)
        elif effect.effect_id == "data.payload":
            if isinstance(self._plan, DataRegistrationPlan):
                self._copy_payload(context)
            elif self._inspection.backend_kind == "dvc":
                self._materialize(context)
            else:
                self._verify_payload(context)
        elif effect.effect_id == "data.dvc-pointer":
            self._ensure_pointer(context)
        elif effect.effect_id == "data.remote-object":
            self._ensure_remote_object(context)
        else:  # pragma: no cover - closed by plan reconstruction
            raise ValueError("unsupported data-onboarding effect")
        self._verify_effect(effect, context)
        return effect.model_copy(
            update={
                "status": "reused" if self._allow_existing else "created",
                "observed_identity": effect.proposed_identity,
            }
        )

    def verify(self, effect: ProvisioningEffect, *, context: OperationContext):
        self._require_effect(effect, context)
        self._verify_effect(effect, context)
        return effect.model_copy(
            update={
                "status": "verified",
                "observed_identity": effect.proposed_identity,
            }
        )

    def _verify_effect(self, effect, context):
        if effect.effect_id == "data.dvc-repository":
            self._verify_dvc_repository(context)
        elif effect.effect_id == "data.local-remote":
            self._verify_remote_binding(context)
        elif effect.effect_id == "data.payload":
            self._verify_payload(context)
        elif effect.effect_id == "data.dvc-pointer":
            self._verify_pointer(context)
        elif effect.effect_id == "data.remote-object":
            self._verify_remote_object(context)

    def _copy_payload(self, context):
        plan = self._plan
        payload, token = _read_external_source(Path(plan.request.source), context)
        source = next(item for item in plan.inputs if item.owner == "researcher-source")
        if (
            raw_octets_digest(payload) != source.sha256
            or len(payload) != source.size_bytes
            or token != source.source_token
        ):
            raise _failure(
                "reference.stale", "The external source changed after preview.", context
            )
        files = RootedFiles(self._inspection.project_root)
        target = Path(plan.content_contract.logical_path)
        if files.exists(target, context=context):
            if not self._allow_existing:
                raise _failure(
                    "conflict.occupied", "The data target is already occupied.", context
                )
            self._verify_payload(context)
            return
        files.publish(target, payload, context=context)
        self._verify_payload(context)
        after, after_token = _read_external_source(Path(plan.request.source), context)
        if after != payload or after_token != token:
            raise _failure(
                "reference.stale",
                "The external source changed during registration.",
                context,
            )

    def _ensure_dvc_repository(self, context):
        config = self._inspection.project_root / ".dvc" / "config"
        if _regular_path(config):
            self._verify_dvc_repository(context)
            return
        if (self._inspection.project_root / ".dvc").exists():
            raise _failure(
                "conflict.occupied",
                "Incomplete or unsafe DVC metadata exists.",
                context,
            )
        self._run(DvcCommandFactory.initialize(), context)
        self._verify_dvc_repository(context)

    def _verify_dvc_repository(self, context):
        root = self._inspection.project_root
        _safe_directory(root / ".dvc", context)
        if not _regular_path(root / ".dvc" / "config"):
            raise _failure(
                "integrity.incomplete-inventory",
                "The DVC repository metadata is incomplete.",
                context,
            )
        result = self._run(DvcCommandFactory.repository_root(), context)
        raw_root = result.machine_output.removesuffix("\n")
        if not raw_root or "\n" in raw_root or "\r" in raw_root:
            raise _failure(
                "capability.unsupported", "DVC reported an invalid root path.", context
            )
        reported = Path(raw_root)
        if not reported.is_absolute():
            reported = root / reported
        if reported.resolve(strict=True) != root.resolve(strict=True):
            raise _failure(
                "reference.stale", "DVC resolved a different Project root.", context
            )

    def _ensure_remote_binding(self, context):
        self._verify_dvc_repository(context)
        try:
            self._verify_remote_binding(context)
            return
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
        self._run(
            DvcCommandFactory.remote_add(
                name=self._inspection.remote_name,
                directory=self._inspection.remote_path,
            ),
            context,
        )
        self._verify_remote_binding(context)

    def _verify_remote_binding(self, context):
        self._verify_dvc_repository(context)
        remote = Path(self._inspection.remote_path)
        _safe_directory(remote, context)
        config = self._inspection.project_root / ".dvc" / "config.local"
        if not _regular_path(config):
            raise _failure(
                "reference.not-found",
                "The local DVC remote is not configured.",
                context,
            )
        try:
            payload = RootedFiles(self._inspection.project_root).read_bytes(
                Path(".dvc/config.local"), context=context
            )
            parsed = storage_config((payload,))
        except (OSError, ValueError) as error:
            raise _failure(
                "input.path-invalid", "The local DVC configuration is unsafe.", context
            ) from error
        section = f'remote "{self._inspection.remote_name}"'
        if not parsed.has_section(section) or not parsed.has_option(section, "url"):
            raise _failure(
                "reference.not-found", "The selected local remote is absent.", context
            )
        if Path(parsed.get(section, "url")) != remote:
            raise _failure(
                "reference.stale",
                "The configured local remote differs from the Site binding.",
                context,
            )

    def _ensure_pointer(self, context):
        locator = self._plan.content_contract.locator
        metadata = self._inspection.project_root / locator.metadata_path
        if _regular_path(metadata):
            self._verify_pointer(context)
            return
        self._run(
            DvcCommandFactory.add(self._plan.content_contract.logical_path), context
        )
        self._verify_pointer(context)

    def _verify_pointer(self, context):
        content = (
            self._plan.content_contract
            if isinstance(self._plan, DataRegistrationPlan)
            else self._plan.binding.content
        )
        locator = content.locator
        if not isinstance(locator, DvcInputLocator):
            raise _failure(
                "capability.unsupported", "A DVC pointer was not declared.", context
            )
        metadata = RootedFiles(self._inspection.project_root).read_bytes(
            Path(locator.metadata_path), context=context
        )
        try:
            objects = file_objects(metadata, locator.metadata_path)
        except (DvcProjectionError, UnicodeError, ValueError) as error:
            raise _failure(
                "integrity.corrupt-record", "The DVC pointer is unsupported.", context
            ) from error
        if len(objects) != 1 or objects[0].path != content.logical_path:
            raise _failure(
                "integrity.digest-mismatch",
                "The DVC pointer selects a different payload.",
                context,
            )
        payload = RootedFiles(self._inspection.project_root).read_bytes(
            Path(content.logical_path), context=context
        )
        try:
            verify_payload(payload, objects[0], content.sha256)
        except ValueError as error:
            raise _failure(
                "integrity.digest-mismatch",
                "The DVC pointer contradicts the exact payload bytes.",
                context,
            ) from error
        ignore = Path(PurePosixPath(content.logical_path).parent / ".gitignore")
        try:
            ignore_lines = (
                RootedFiles(self._inspection.project_root)
                .read_bytes(ignore, context=context)
                .decode("utf-8", errors="strict")
                .splitlines()
            )
        except (FileNotFoundError, UnicodeError):
            ignore_lines = []
        if f"/{PurePosixPath(content.logical_path).name}" not in ignore_lines:
            raise _failure(
                "integrity.incomplete-inventory",
                "DVC did not record the payload ignore rule.",
                context,
            )

    def _ensure_remote_object(self, context):
        try:
            self._verify_remote_object(context)
            return
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
        locator = self._plan.content_contract.locator
        self._run(
            DvcCommandFactory.push(
                remote=self._inspection.remote_name,
                targets=(locator.metadata_path,),
            ),
            context,
        )
        self._verify_remote_object(context)

    def _verify_remote_object(self, context):
        content = self._plan.content_contract
        locator = content.locator
        metadata = RootedFiles(self._inspection.project_root).read_bytes(
            Path(locator.metadata_path), context=context
        )
        try:
            obj = file_objects(metadata, locator.metadata_path)[0]
            payload = read_local_remote_object(Path(self._inspection.remote_path), obj)
            verify_payload(payload, obj, content.sha256)
        except FileNotFoundError as error:
            raise _failure(
                "reference.not-found",
                "The exact object is absent from the Site-bound local remote.",
                context,
            ) from error
        except (OSError, ValueError, DvcProjectionError) as error:
            raise _failure(
                "integrity.digest-mismatch",
                "The local remote object contradicts the registered input.",
                context,
            ) from error

    def _materialize(self, context):
        content = self._plan.binding.content
        locator = content.locator
        self._verify_pointer_metadata_only(content, context)
        with self._resolver(context) as resolver:
            root = resolver.authorize(
                ".", "read", expected_kind="directory", context=context
            )
            metadata = RootedFiles(self._inspection.project_root).read_bytes(
                Path(locator.metadata_path), context=context
            )
            obj = file_objects(metadata, locator.metadata_path)[0]
            materializer = DvcInputMaterializer(
                resolver=resolver,
                admission=self._admission(context),
                logs=lambda command: _Logs(command.operation),
                runner=DvcCommandRunner(),
                journal=FileIdempotencyRepository(
                    self._state_root / "dvc-materialization"
                ),
                local_remotes={
                    self._inspection.remote_name: Path(self._inspection.remote_path)
                },
            )
            materializer.materialize_input(
                DvcInputMaterializationRequest(
                    location=DvcRepositoryLocation(root, root),
                    target=locator.metadata_path,
                    remote=self._inspection.remote_name,
                    expected_artifacts=(
                        DvcArtifactIdentity(
                            path=content.logical_path,
                            dvc_object_id=obj.object_id,
                            content_digest=content.sha256,
                            size_bytes=content.size_bytes,
                        ),
                    ),
                ),
                context=context,
            )
        self._verify_payload(context)

    def _verify_pointer_metadata_only(self, content, context):
        locator = content.locator
        metadata = RootedFiles(self._inspection.project_root).read_bytes(
            Path(locator.metadata_path), context=context
        )
        try:
            objects = file_objects(metadata, locator.metadata_path)
        except (DvcProjectionError, ValueError, UnicodeError) as error:
            raise _failure(
                "integrity.corrupt-record", "The DVC pointer is unsupported.", context
            ) from error
        if (
            len(objects) != 1
            or objects[0].path != content.logical_path
            or objects[0].size_bytes != content.size_bytes
        ):
            raise _failure(
                "reference.stale", "The DVC pointer contradicts the binding.", context
            )

    def _verify_payload(self, context):
        content = (
            self._plan.content_contract
            if isinstance(self._plan, DataRegistrationPlan)
            else self._plan.binding.content
        )
        try:
            payload = RootedFiles(self._inspection.project_root).read_bytes(
                Path(content.logical_path), context=context
            )
        except FileNotFoundError as error:
            raise _failure(
                "reference.not-found", "The exact input payload is absent.", context
            ) from error
        if (
            raw_octets_digest(payload) != content.sha256
            or len(payload) != content.size_bytes
        ):
            raise _failure(
                "integrity.digest-mismatch",
                "The input payload differs from its exact binding.",
                context,
            )

    def _run(self, command, context):
        report = self._admission(context)
        require_dvc_mutation(
            report,
            required_capabilities=command.required_capabilities,
            context=context,
        )
        with self._resolver(context) as resolver:
            root = resolver.authorize(
                ".", "read", expected_kind="directory", context=context
            )
            result = DvcCommandRunner().run(
                command,
                executable=report.executable,
                admission=report,
                resolver=resolver,
                working_directory=root,
                logs=_Logs(command.operation),
                cancellation=_NeverCancelled(),
                timeout_seconds=60.0,
                context=context,
            )
        if result.state != "succeeded":
            raise _failure(
                result.error_code or "storage.write-failed",
                f"DVC {command.operation} did not complete successfully.",
                context,
                effect="partial",
            )
        return result

    def _admission(self, context):
        tool = self._plan.tools[0]
        return inspect_dvc_executable(
            explicit_executable=tool.path,
            expected_content_digest=tool.sha256,
            context=context,
        )

    def _resolver(self, context):
        anchor = self._loader.discover_project(self._inspection.project_root)
        project = self._loader.load_project(anchor).value
        return AnchoredPathResolver(
            self._inspection.project_root, project, context=context
        )

    def _require_effect(self, effect, context):
        planned = self._effects.get(effect.effect_id)
        if planned is None or (
            planned.model_copy(
                update={
                    "status": effect.status,
                    "observed_identity": effect.observed_identity,
                }
            )
            != effect
        ):
            raise _failure(
                "input.invalid",
                "The data executor received an unknown effect.",
                context,
            )


def _read_external_source(path: Path, context):
    if not path.is_absolute() or ".." in path.parts:
        raise _failure(
            "input.path-invalid", "The data source must be an absolute path.", context
        )
    for parent in (path, *path.parents):
        if parent.is_symlink():
            raise _failure(
                "input.path-invalid",
                "Data source paths cannot contain symlinks.",
                context,
            )
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        raise _failure(
            "reference.not-found", "The data source is unavailable.", context
        ) from error
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_size > _MAX_SOURCE_BYTES:
            raise _failure(
                "input.path-invalid",
                "The data source must be a bounded regular file.",
                context,
            )
        chunks = []
        total = 0
        while chunk := os.read(descriptor, 1024 * 1024):
            total += len(chunk)
            if total > before.st_size:
                raise _failure(
                    "state.path-changed", "The data source grew while read.", context
                )
            chunks.append(chunk)
        after = os.fstat(descriptor)
        at_path = path.lstat()
    finally:
        os.close(descriptor)

    def identity(value):
        return (
            value.st_dev,
            value.st_ino,
            value.st_mode,
            value.st_size,
            value.st_mtime_ns,
            value.st_ctime_ns,
        )

    if identity(before) != identity(after) or identity(after) != identity(at_path):
        raise _failure(
            "state.path-changed", "The data source changed while read.", context
        )
    payload = b"".join(chunks)
    token = "source:" + canonical_digest(
        {
            "path": str(path),
            "identity": tuple(str(item) for item in identity(after)),
            "sha256": raw_octets_digest(payload),
        }
    )
    return payload, token


def _backend(project, backend_id, context):
    backend = next(
        (item for item in project.storage.backends if item.id == backend_id), None
    )
    if backend is None:
        raise _failure(
            "reference.not-found",
            "The selected storage backend is undeclared.",
            context,
        )
    adapter = next(
        (item for item in project.adapters if item.id == backend.adapter_id), None
    )
    if adapter is None or not adapter.enabled:
        raise _failure(
            "capability.unavailable",
            "The owning storage adapter is unavailable.",
            context,
        )
    return backend, adapter


def _backend_kind(kind, context):
    if kind == "dvc":
        return "dvc"
    if kind == "filesystem":
        return "file"
    raise _failure(
        "capability.unsupported",
        "Data onboarding supports only filesystem and DVC storage adapters.",
        context,
    )


def _target_status(root, content, context):
    path = root / content.logical_path
    current = root
    for part in PurePosixPath(content.logical_path).parts[:-1]:
        current /= part
        try:
            entry = current.lstat()
        except FileNotFoundError:
            break
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            return "different"
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISREG(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
        return "different"
    try:
        payload = RootedFiles(root).read_bytes(
            Path(content.logical_path), context=context
        )
    except (OSError, FrameworkFailure):
        return "different"
    return (
        "exact"
        if raw_octets_digest(payload) == content.sha256
        and len(payload) == content.size_bytes
        else "different"
    )


def _loaded_identity(loaded, reference):
    return ProvisioningInputIdentity(
        kind="document",
        owner="portable-git",
        logical_target=loaded.location,
        sha256=loaded.source_digest,
        size_bytes=Path(loaded.verification_token.path).stat().st_size,
        reference=reference,
    )


def _binding_fragment(request, content):
    table = (
        "datasets.binding" if request.selection.kind == "dataset" else "inputs.binding"
    )
    locator = content.locator
    lines = [
        f'# Proposed exact binding for {request.selection.kind} "{request.selection.dataset_id if request.selection.kind == "dataset" else request.selection.input_id}".',
        f"# origin = {json.dumps(request.origin)}",
        *(
            (f"# license_access = {json.dumps(request.license_access)}",)
            if request.license_access is not None
            else ()
        ),
        f"[{table}]",
        "schema_version = 1",
        'kind = "regular-file"',
        f"logical_path = {json.dumps(content.logical_path)}",
        f"backend_id = {json.dumps(content.backend_id)}",
        f"sha256 = {json.dumps(content.sha256)}",
        f"size_bytes = {content.size_bytes}",
    ]
    lines.extend(
        (
            f"[{table}.locator]",
            f"kind = {json.dumps(locator.kind)}",
        )
    )
    if isinstance(locator, DvcInputLocator):
        lines.extend(
            (
                f"metadata_path = {json.dumps(locator.metadata_path)}",
                f"member_path = {json.dumps(locator.member_path)}",
            )
        )
    else:
        lines.append(f"path = {json.dumps(locator.path)}")
    return "\n".join(lines) + "\n"


def _finding(code, ready, message, remedy=None):
    return ProvisioningReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        remedy=None if ready else remedy,
    )


def _safe_directory(path, context):
    if not path.is_absolute():
        raise _failure(
            "input.path-invalid", "A Site-bound directory must be absolute.", context
        )
    for parent in (path, *path.parents):
        if parent.is_symlink():
            raise _failure(
                "input.path-invalid",
                "Site-bound roots cannot contain symlinks.",
                context,
            )
    try:
        entry = path.lstat()
    except FileNotFoundError as error:
        raise _failure(
            "reference.not-found", "A Site-bound directory is unavailable.", context
        ) from error
    if not stat.S_ISDIR(entry.st_mode):
        raise _failure(
            "input.path-invalid", "A Site-bound root is not a directory.", context
        )


def _regular_path(path):
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISREG(entry.st_mode) and not stat.S_ISLNK(entry.st_mode)


def _require_initial_destinations(plan, inspection, context):
    content = plan.content_contract
    for logical in (content.logical_path,):
        try:
            (inspection.project_root / logical).lstat()
        except FileNotFoundError:
            continue
        raise _failure(
            "conflict.occupied",
            "The approved data target is already occupied.",
            context,
        )
    if isinstance(content.locator, DvcInputLocator):
        try:
            (inspection.project_root / content.locator.metadata_path).lstat()
        except FileNotFoundError:
            return
        raise _failure(
            "conflict.occupied", "The approved DVC pointer path is occupied.", context
        )


def _failure(code, message, context, *, effect="none"):
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change",
        effect=effect,
    )


__all__ = ["DataFilesystemEffectExecutor", "FilesystemDataInspector"]

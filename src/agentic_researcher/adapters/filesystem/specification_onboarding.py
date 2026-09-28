"""No-follow inspection and exact publication of reviewed specifications."""

from __future__ import annotations

import os
import stat
import tomllib
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from agentic_researcher.adapters.dvc.inputs import DvcInputVerifier
from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.inputs import FileInputVerifier
from agentic_researcher.adapters.filesystem.paths import AnchoredPathResolver
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.input_bindings import (
    InputVerifierRouter,
    verify_declared_inputs,
)
from agentic_researcher.application.onboarding import (
    ExperimentAddPreviewRequest,
    ExperimentInstallationPlan,
    ProvisioningDocumentProjection,
    ProvisioningEffect,
    ProvisioningInputIdentity,
    ProvisioningReadinessFinding,
    StudyAddPreviewRequest,
    StudyInstallationPlan,
)
from agentic_researcher.application.specification_onboarding import (
    ExperimentInstallationInspection,
    StudyInstallationInspection,
)
from agentic_researcher.domain import (
    ExperimentSpecification,
    ExperimentSpecV2,
    PortableInputBinding,
    SpecificationMemberRef,
    StudySpecification,
    StudySpecV2,
    raw_octets_digest,
    specification_ref,
    validate_experiment_membership,
    validate_experiment_policy,
    validate_study_membership,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

_MAX_SPECIFICATION_BYTES = 4 * 1024 * 1024


class FilesystemSpecificationInspector:
    """Parse exact source bytes and validate conventional ancestry and bindings."""

    def __init__(self, project_selection: str | Path | None) -> None:
        self._selection = project_selection
        self._loader = FilesystemConfigurationLoader()

    def inspect_study(
        self, request: StudyAddPreviewRequest, *, context: OperationContext
    ) -> StudyInstallationInspection:
        root, anchor, project_loaded, project_input = self._project(context)
        payload, source_token = _read_source(Path(request.source), context)
        study = _parse(payload, StudySpecification, "Study", context)
        try:
            validate_study_membership(project_loaded.value, study)
        except ValueError as error:
            raise _invalid(
                "The Study does not belong to the selected Project.", error, context
            )
        target = f"research/studies/{study.id}/study.toml"
        document = _document(target, payload, context)
        version_ready = isinstance(study, StudySpecV2)
        binding_ready, binding_message = self._study_bindings(
            root, project_loaded.value, study, context
        )
        directory = root / "research" / "studies" / study.id
        destination_ready = _destination_ready(root / target, directory=directory)
        findings = (
            _finding(
                "spec.source", True, "The exact UTF-8 TOML source is a regular file."
            ),
            _finding(
                "spec.version",
                version_ready,
                _version_message("Study", version_ready),
                "Use schema_version = 2 with exact input bindings.",
            ),
            _finding(
                "spec.relationships",
                True,
                "Study ancestry matches the selected Project.",
            ),
            _finding(
                "spec.bindings",
                binding_ready,
                binding_message,
                "Register and bind every declared dataset before installation.",
            ),
            _finding(
                "spec.destination",
                destination_ready,
                _destination_message(target, destination_ready),
                "Choose a new Study identifier or remove the conflicting file outside this command.",
            ),
        )
        return StudyInstallationInspection(
            project_root=root,
            project_uid=project_loaded.value.project_uid,
            project_reference=specification_ref(project_loaded.value),
            generated_records_owner=project_loaded.value.storage.generated_records_backend,
            results_root=project_loaded.value.paths.results_root,
            study=study,
            document=document,
            directory_preexisting=_path_exists(directory),
            inputs=(
                project_input,
                _source_identity(request.source, payload, source_token),
            ),
            findings=findings,
        )

    def inspect_experiment(
        self, request: ExperimentAddPreviewRequest, *, context: OperationContext
    ) -> ExperimentInstallationInspection:
        root, anchor, project_loaded, project_input = self._project(context)
        try:
            study_loaded = self._loader.load_study(anchor, study_id=request.study_id)
            validate_study_membership(project_loaded.value, study_loaded.value)
        except (ConfigurationIssue, ValueError) as error:
            raise _invalid("The selected Study is absent or invalid.", error, context)
        payload, source_token = _read_source(Path(request.source), context)
        experiment = _parse(payload, ExperimentSpecification, "Experiment", context)
        try:
            validate_experiment_membership(study_loaded.value, experiment)
            validate_experiment_policy(project_loaded.value, experiment)
        except ValueError as error:
            raise _invalid(
                "The Experiment relationships or Project policy are invalid.",
                error,
                context,
            )
        target = f"research/studies/{request.study_id}/experiments/{experiment.id}.toml"
        document = _document(target, payload, context)
        version_ready = isinstance(study_loaded.value, StudySpecV2) and isinstance(
            experiment, ExperimentSpecV2
        )
        binding_ready, binding_message = self._experiment_bindings(
            root,
            project_loaded.value,
            study_loaded.value,
            experiment,
            context,
        )
        directory = root / "research" / "studies" / request.study_id / "experiments"
        destination_ready = _destination_ready(
            root / target,
            directory=directory,
            allow_directory=True,
        )
        findings = (
            _finding(
                "spec.source", True, "The exact UTF-8 TOML source is a regular file."
            ),
            _finding(
                "spec.version",
                version_ready,
                _version_message("Experiment and Study", version_ready),
                "Use schema_version = 2 for both declarations.",
            ),
            _finding(
                "spec.relationships",
                True,
                "Experiment ancestry, revision, claims, outputs, and Project policy are valid.",
            ),
            _finding(
                "spec.bindings",
                binding_ready,
                binding_message,
                "Install exact bindings and materialize every selected input.",
            ),
            _finding(
                "spec.destination",
                destination_ready,
                _destination_message(target, destination_ready),
                "Choose a new Experiment identifier or remove the conflicting file outside this command.",
            ),
        )
        study_payload = _stable_loaded_payload(root, study_loaded, context)
        return ExperimentInstallationInspection(
            project_root=root,
            project_uid=project_loaded.value.project_uid,
            project_reference=specification_ref(project_loaded.value),
            generated_records_owner=project_loaded.value.storage.generated_records_backend,
            results_root=project_loaded.value.paths.results_root,
            study=study_loaded.value,
            experiment=experiment,
            document=document,
            directory_preexisting=_path_exists(directory),
            inputs=(
                project_input,
                ProvisioningInputIdentity(
                    kind="document",
                    owner="portable-git",
                    logical_target=f"research/studies/{request.study_id}/study.toml",
                    sha256=study_loaded.source_digest,
                    size_bytes=len(study_payload),
                    reference=specification_ref(
                        study_loaded.value,
                        project_uid=project_loaded.value.project_uid,
                    ),
                ),
                _source_identity(request.source, payload, source_token),
            ),
            findings=findings,
        )

    def _project(self, context):
        try:
            anchor = self._loader.discover_project(self._selection)
            loaded = self._loader.load_project(anchor)
            root = Path(anchor.location)
            payload = _stable_loaded_payload(root, loaded, context)
        except (ConfigurationIssue, OSError) as error:
            code = (
                error.code
                if isinstance(error, ConfigurationIssue)
                else "storage.unavailable"
            )
            raise framework_failure(
                code,
                f"The selected Project cannot be loaded: {error}",
                context=context,
                retry="after-change",
                effect="none",
            ) from error
        return (
            root,
            anchor,
            loaded,
            ProvisioningInputIdentity(
                kind="document",
                owner="portable-git",
                logical_target="project.toml",
                sha256=loaded.source_digest,
                size_bytes=len(payload),
                reference=specification_ref(loaded.value),
            ),
        )

    def _study_bindings(self, root, project, study, context):
        if not isinstance(study, StudySpecV2):
            return (
                False,
                "Only version-two Studies can carry executable exact bindings.",
            )
        study_ref = specification_ref(study, project_uid=project.project_uid)
        bindings = []
        for dataset in study.datasets:
            if dataset.binding is None:
                return False, f"Dataset {dataset.id!r} has no exact content binding."
            bindings.append(
                PortableInputBinding(
                    schema_version=1,
                    member=SpecificationMemberRef(
                        owner=study_ref, kind="dataset", member_id=dataset.id
                    ),
                    content=dataset.binding,
                )
            )
        return self._verify_bindings(root, project, bindings, context)

    def _experiment_bindings(self, root, project, study, experiment, context):
        if not isinstance(study, StudySpecV2) or not isinstance(
            experiment, ExperimentSpecV2
        ):
            return False, "Only version-two declarations provide executable bindings."
        try:
            with AnchoredPathResolver(root, project, context=context) as resolver:
                verify_declared_inputs(
                    project,
                    study,
                    experiment,
                    _verifier_router(project, resolver),
                    context=context,
                )
        except FrameworkFailure as error:
            return False, error.error.error.message
        return (
            True,
            "Every selected input uses the shared exact-binding verifier and matches current bytes.",
        )

    @staticmethod
    def _verify_bindings(root, project, bindings, context):
        try:
            with AnchoredPathResolver(root, project, context=context) as resolver:
                router = _verifier_router(project, resolver)
                for binding in bindings:
                    router.verify(binding, context=context)
        except FrameworkFailure as error:
            return False, error.error.error.message
        return True, "Every declared dataset binding matches current bytes."


class SpecificationFilesystemEffectExecutor:
    """Create one reviewed document and verify exact byte identity on replay."""

    def __init__(
        self,
        plan: StudyInstallationPlan | ExperimentInstallationPlan,
        inspection: StudyInstallationInspection | ExperimentInstallationInspection,
        *,
        allow_existing_replay: bool,
        context: OperationContext,
    ) -> None:
        self._plan = plan
        self._inspection = inspection
        self._allow_existing = allow_existing_replay
        self._files = RootedFiles(inspection.project_root)
        self._relative = Path(plan.document.logical_target)
        self._payload = plan.document.content.encode("utf-8")
        self._effects = {item.effect_id: item for item in plan.effects}
        directory = next(
            item for item in plan.effects if item.kind == "create-directory"
        )
        self._directory = Path(directory.logical_target)
        if (
            isinstance(plan, StudyInstallationPlan)
            and _path_exists(inspection.project_root / self._directory)
            and not allow_existing_replay
        ):
            raise _failure(
                "conflict.occupied",
                "The conventional Study directory is already occupied.",
                context,
            )
        if (
            self._files.exists(self._relative, context=context)
            and not allow_existing_replay
        ):
            raise _failure(
                "conflict.occupied",
                "The conventional specification destination is already occupied.",
                context,
            )

    def apply(self, effect: ProvisioningEffect, *, context: OperationContext):
        self._require_effect(effect, context)
        if effect.kind == "create-directory":
            created = self._files.ensure_directory(self._directory, context=context)
            status = "created" if created else "reused"
        elif self._files.exists(self._relative, context=context):
            if not self._allow_existing:
                raise _failure(
                    "conflict.occupied",
                    "The specification destination became occupied.",
                    context,
                )
            self._verify(context)
            status = "reused"
        else:
            try:
                self._files.publish(self._relative, self._payload, context=context)
            except FileExistsError as error:
                raise _failure(
                    "conflict.concurrent-change",
                    "The specification destination was occupied concurrently.",
                    context,
                ) from error
            self._verify(context)
            status = "created"
        return effect.model_copy(
            update={"status": status, "observed_identity": effect.proposed_identity}
        )

    def verify(self, effect: ProvisioningEffect, *, context: OperationContext):
        self._require_effect(effect, context)
        if effect.kind == "create-directory":
            self._files.verify_directory(self._directory, context=context)
        else:
            self._verify(context)
        return effect.model_copy(
            update={"status": "verified", "observed_identity": effect.proposed_identity}
        )

    def _require_effect(self, effect, context):
        expected = self._effects.get(effect.effect_id)
        if expected is None or (
            effect.effect_id != expected.effect_id
            or effect.kind != expected.kind
            or effect.logical_target != expected.logical_target
            or effect.proposed_identity != expected.proposed_identity
        ):
            raise _failure(
                "input.invalid",
                "The specification effect is not the approved exact effect.",
                context,
            )

    def _verify(self, context):
        try:
            payload = self._files.read_bytes(self._relative, context=context)
        except OSError as error:
            raise _failure(
                "storage.unavailable",
                "The installed specification cannot be read.",
                context,
            ) from error
        if payload != self._payload:
            raise _failure(
                "integrity.digest-mismatch",
                "The installed specification differs from the reviewed bytes.",
                context,
            )
        document = self._plan.document
        if (
            raw_octets_digest(payload) != document.sha256
            or len(payload) != document.size_bytes
        ):
            raise _failure(
                "integrity.digest-mismatch",
                "The installed specification identity is invalid.",
                context,
            )


def _verifier_router(project, resolver):
    verifiers = {}
    for backend in project.storage.backends:
        if backend.uri.startswith("file:"):
            verifiers[backend.id] = FileInputVerifier(resolver, backend_id=backend.id)
        elif backend.uri.startswith("dvc://"):
            verifiers[backend.id] = DvcInputVerifier(resolver, backend_id=backend.id)
    return InputVerifierRouter(verifiers)


def _read_source(path: Path, context: OperationContext) -> tuple[bytes, str]:
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        descriptor = os.open(path, flags)
        try:
            before = os.fstat(descriptor)
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("source is not a regular file")
            if before.st_size > _MAX_SPECIFICATION_BYTES:
                raise ValueError("source exceeds the bounded specification size")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                payload = stream.read(_MAX_SPECIFICATION_BYTES + 1)
            after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        stable_before = (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
            before.st_ctime_ns,
        )
        stable_after = (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
            after.st_ctime_ns,
        )
        if len(payload) > _MAX_SPECIFICATION_BYTES or stable_before != stable_after:
            raise ValueError("source changed while it was read")
    except (OSError, ValueError) as error:
        raise _invalid(
            "The reviewed source must be one stable regular file.", error, context
        )
    token = f"file:{before.st_dev}:{before.st_ino}:{before.st_size}:{before.st_mtime_ns}:{before.st_ctime_ns}"
    return payload, token


def _stable_loaded_payload(root, loaded, context):
    try:
        payload = (root / loaded.location).read_bytes()
    except OSError as error:
        raise _failure(
            "storage.unavailable",
            "A pinned specification input can no longer be read.",
            context,
        ) from error
    if raw_octets_digest(payload) != loaded.source_digest:
        raise _failure(
            "conflict.concurrent-change",
            "A pinned specification input changed during inspection.",
            context,
        )
    return payload


def _parse(payload, model, label, context):
    try:
        document = tomllib.loads(payload.decode("utf-8", errors="strict"))
        return TypeAdapter(model).validate_python(document)
    except (
        UnicodeError,
        tomllib.TOMLDecodeError,
        ValidationError,
        ValueError,
    ) as error:
        raise _invalid(f"The reviewed {label} TOML is invalid.", error, context)


def _document(target, payload, context):
    try:
        content = payload.decode("utf-8", errors="strict")
    except UnicodeError as error:  # pragma: no cover - parsed immediately before
        raise _invalid("The reviewed specification is not UTF-8.", error, context)
    return ProvisioningDocumentProjection(
        logical_target=target,
        content=content,
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
    )


def _source_identity(source, payload, token):
    return ProvisioningInputIdentity(
        kind="document",
        owner="researcher-source",
        logical_target=Path(source).name,
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
        source_token=token,
    )


def _path_exists(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _destination_ready(path, *, directory, allow_directory=False):
    if _path_exists(path):
        return False
    try:
        entry = directory.lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return (
        allow_directory
        and stat.S_ISDIR(entry.st_mode)
        and not stat.S_ISLNK(entry.st_mode)
    )


def _destination_message(target, ready):
    return (
        f"The conventional destination {target!r} is absent."
        if ready
        else f"The conventional destination {target!r} is occupied."
    )


def _version_message(label, ready):
    return (
        f"{label} uses the supported version-two model dispatch."
        if ready
        else f"{label} does not use the version-two exact-binding schema."
    )


def _finding(code, ready, message, remedy=None):
    return ProvisioningReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        remedy=None if ready else remedy,
    )


def _invalid(message, error, context):
    return framework_failure(
        "input.invalid",
        f"{message} {error}",
        context=context,
        retry="never",
        effect="none",
    )


def _failure(code, message, context):
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change",
        effect="none",
    )


__all__ = [
    "FilesystemSpecificationInspector",
    "SpecificationFilesystemEffectExecutor",
]

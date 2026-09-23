"""Exact-revision DVC artifact registration and verified cache readback."""

from __future__ import annotations

import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from agentic_researcher.adapters.dvc.data import (
    file_objects,
    read_local_remote_object,
    storage_config,
    verify_payload,
)
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.adapters.dvc.parameters import (
    DvcProjectionError,
    parameter_path,
)
from agentic_researcher.domain import (
    ArtifactRef,
    ExecutionAttempt,
    StorageBackendSpec,
)
from agentic_researcher.ports.artifacts import (
    ArtifactCaptureRequest,
    BoundArtifactCaptureRequest,
)
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcArtifactLocator,
    DvcArtifactVerificationRequest,
    DvcArtifactVerificationResult,
    DvcOperationEvidence,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import FileContentIdentity, PathResolverPort


def _failure(code, message, context):
    return framework_failure(
        code, message, context=context, retry="after-change", effect="none"
    )


def _evidence(*, effect="none"):
    now = datetime.now(UTC)
    return DvcOperationEvidence(
        (), now, now, None, "", "", "dvc-file-object-v1", effect, False
    )


class DvcArtifactStore:
    """Register existing DVC-owned files, without copying or rewriting metadata.

    A full commit and an explicit path -> (metadata file, stage) mapping are
    required. Readback always uses metadata at that commit and its cache object,
    not the workspace. Materialization is a separate, explicitly admitted port
    operation. The cache is a local replica, not another authoritative owner.
    """

    def __init__(
        self,
        backend: StorageBackendSpec,
        resolver: PathResolverPort,
        *,
        revision_oid: str,
        bindings: dict[str, tuple[str, str | None]],
        local_remote: Path | None = None,
        git: GitInspectionRunner | None = None,
    ) -> None:
        if not backend.uri.startswith("dvc://"):
            raise ValueError("a DVC artifact backend is required")
        if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision_oid) is None:
            raise ValueError("a full exact Git revision is required")
        for path, (metadata, stage) in bindings.items():
            parameter_path(path)
            parameter_path(metadata)
            if (
                stage is not None
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", stage) is None
            ):
                raise ValueError("one concrete stage name is required")
        self.owner_id = backend.id
        self.durability = backend.durability
        self.resolver = resolver
        self.revision_oid = revision_oid
        self.bindings = dict(bindings)
        self.local_remote = local_remote
        self._local_remote_identity = None
        if local_remote is not None:
            remote_status = local_remote.lstat()
            if not stat.S_ISDIR(remote_status.st_mode):
                raise ValueError("the bound local DVC remote must be a directory")
            self._local_remote_identity = (
                remote_status.st_dev,
                remote_status.st_ino,
                remote_status.st_mode,
            )
        self._git = git or GitInspectionRunner()

    def _uid(self, context):
        root = self.resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        return root.project_spec.project_uid

    def _uri(self, path, metadata, stage, revision, context):
        fields = {"path": path, "metadata": metadata}
        if stage is not None:
            fields["stage"] = stage
        return f"dvc+artifact://{self._uid(context)}/{revision}?{urlencode(fields)}"

    def _locator(self, artifact, context):
        parsed = urlsplit(artifact.uri)
        try:
            fields = parse_qs(parsed.query, strict_parsing=True)
            if set(fields) not in ({"path", "metadata"}, {"path", "metadata", "stage"}):
                raise ValueError("invalid locator members")
            if any(len(values) != 1 for values in fields.values()):
                raise ValueError("duplicate locator member")
            path, metadata = fields["path"][0], fields["metadata"][0]
            stage = fields.get("stage", [None])[0]
            parameter_path(path)
            parameter_path(metadata)
            revision = parsed.path.removeprefix("/")
            if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) is None:
                raise ValueError("invalid revision")
            if parsed.fragment or artifact.uri != self._uri(
                path, metadata, stage, revision, context
            ):
                raise ValueError("noncanonical locator")
        except ValueError as error:
            raise _failure(
                "input.path-invalid", "Invalid exact DVC artifact locator.", context
            ) from error
        if artifact.owning_backend != self.owner_id or parsed.netloc != self._uid(
            context
        ):
            raise _failure(
                "integrity.ambiguous-owner",
                "DVC artifact belongs to another owner or Project.",
                context,
            )
        return path, metadata, stage, revision

    def _object(self, path, metadata, stage, revision, context):
        root = self.resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        physical = Path(self.resolver.project_root.physical_root)
        if self._git.run("root", cwd=physical, context=context).decode().strip() != str(
            physical
        ):
            raise _failure(
                "input.path-invalid",
                "Git root differs from the pinned Project.",
                context,
            )
        payload = self._git.run(
            "revision-file",
            cwd=physical,
            revision=revision,
            path=metadata,
            context=context,
        )
        if (
            self._git.run(
                "revision-type", cwd=physical, revision=revision, context=context
            )
            != b"commit\n"
        ):
            raise _failure(
                "input.invalid",
                "Artifact revision must identify a Git commit.",
                context,
            )
        self.resolver.revalidate(root, context=context)
        try:
            objects = file_objects(payload, metadata, stage)
        except (ValueError, DvcProjectionError) as error:
            raise _failure(
                "capability.unsupported",
                "Unsupported exact-revision DVC object metadata.",
                context,
            ) from error
        selected = [obj for obj in objects if obj.path == path]
        if len(selected) != 1:
            raise _failure(
                "reference.not-found",
                "Artifact path is not owned by the selected DVC metadata.",
                context,
            )
        return selected[0]

    def _cache_bytes(self, obj, context):
        payloads = []
        for path in (".dvc/config", ".dvc/config.local"):
            try:
                cap = self.resolver.authorize(
                    path, "read", expected_kind="file", context=context
                )
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
            else:
                if cap.entry_identity.size > 1_048_576:
                    raise _failure(
                        "capability.unsupported",
                        "DVC config exceeds its bound.",
                        context,
                    )
                payloads.append(self.resolver.read_bytes(cap, context=context))
        try:
            storage_config(tuple(payloads))
        except (ValueError, UnicodeError) as error:
            raise _failure(
                "capability.unsupported",
                "Unsupported DVC local-storage configuration.",
                context,
            ) from error
        try:
            cap = self.resolver.authorize(
                obj.cache_path, "read", expected_kind="file", context=context
            )
        except FrameworkFailure as error:
            if error.code != "reference.not-found" or self.local_remote is None:
                raise
            try:
                remote_status = self.local_remote.lstat()
                if (
                    remote_status.st_dev,
                    remote_status.st_ino,
                    remote_status.st_mode,
                ) != self._local_remote_identity:
                    raise ValueError("bound local remote root changed")
                return read_local_remote_object(self.local_remote, obj)
            except (OSError, ValueError) as remote_error:
                raise _failure(
                    "storage.unavailable",
                    "The exact DVC object is unavailable from cache and bound remote.",
                    context,
                ) from remote_error
        if cap.entry_identity.size != obj.size_bytes:
            raise _failure(
                "integrity.digest-mismatch",
                "DVC cache size contradicts metadata.",
                context,
            )
        return self.resolver.read_bytes(cap, context=context)

    def capture(
        self, request: ArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef:
        path = request.source.logical_path
        binding = self.bindings.get(path)
        if binding is None:
            raise _failure(
                "reference.not-found",
                "Capture requires an explicitly DVC-owned path.",
                context,
            )
        payload = self.resolver.read_bytes(request.source, context=context)
        obj = self._object(path, *binding, self.revision_oid, context)
        if request.expected_size_bytes != obj.size_bytes:
            raise _failure(
                "integrity.digest-mismatch",
                "Capture size contradicts DVC metadata.",
                context,
            )
        try:
            verify_payload(payload, obj, request.expected_digest)
        except ValueError as error:
            raise _failure(
                "integrity.digest-mismatch",
                "Capture bytes contradict their planned or DVC identity.",
                context,
            ) from error
        artifact = ArtifactRef(
            schema_version=1,
            id=request.artifact_id,
            uri=self._uri(path, *binding, self.revision_oid, context),
            content_digest=request.expected_digest,
            size_bytes=request.expected_size_bytes,
            media_type=request.media_type,
            role=request.role,
            owning_backend=self.owner_id,
        )
        self.verify(artifact, context=context)
        self.resolver.revalidate(request.source, context=context)
        return artifact

    def read_bytes(self, artifact: ArtifactRef, *, context: OperationContext) -> bytes:
        obj = self._object(*self._locator(artifact, context), context)
        payload = self._cache_bytes(obj, context)
        try:
            verify_payload(payload, obj, artifact.content_digest)
            if len(payload) != artifact.size_bytes:
                raise ValueError("artifact size mismatch")
        except ValueError as error:
            raise _failure(
                "integrity.digest-mismatch",
                "DVC artifact bytes contradict their recorded identities.",
                context,
            ) from error
        return payload

    def inspect_locator(
        self, artifact: ArtifactRef, *, context: OperationContext
    ) -> DvcArtifactLocator:
        """Validate and expose the exact locator without adapter-private access."""
        path, metadata, stage, revision = self._locator(artifact, context)
        return DvcArtifactLocator(path, metadata, stage, revision)

    def verify(self, artifact: ArtifactRef, *, context: OperationContext) -> None:
        self.read_bytes(artifact, context=context)

    def verify_artifact(
        self, request: DvcArtifactVerificationRequest, *, context: OperationContext
    ) -> DvcArtifactVerificationResult:
        for cap in (request.location.repository, request.location.working_directory):
            self.resolver.revalidate(cap, context=context)
        if request.location.repository.logical_path != ".":
            raise _failure(
                "input.path-invalid",
                "Artifact verification requires the Project repository.",
                context,
            )
        locator = self._locator(request.artifact, context)
        if locator[3] != request.revision_oid:
            raise _failure(
                "reference.stale",
                "Requested revision contradicts artifact locator.",
                context,
            )
        obj = self._object(*locator, context)
        try:
            self.verify(request.artifact, context=context)
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
            return DvcArtifactVerificationResult(
                request.artifact, None, False, _evidence()
            )
        observed = DvcArtifactIdentity(
            obj.path, obj.object_id, request.artifact.content_digest, obj.size_bytes
        )
        return DvcArtifactVerificationResult(
            request.artifact, observed, True, _evidence()
        )


class DvcAttemptArtifactStore(DvcArtifactStore):
    """Bind output capture to the exact revision recorded on a terminal attempt.

    Wire ``bind_attempt`` into RunRuntime.prepare_artifacts. Reads remain tied
    to each immutable ArtifactRef locator, including reads after a restart.
    Attempts without a proven revision retain logs, not speculative outputs.
    """

    def __init__(self, backend, resolver, *, bindings, local_remote=None, git=None):
        super().__init__(
            backend,
            resolver,
            revision_oid="0" * 40,
            bindings=bindings,
            local_remote=local_remote,
            git=git,
        )
        self._bound_revision = None

    def bind_attempt(self, attempt: ExecutionAttempt) -> tuple[str, ...]:
        identities = [
            item for item in attempt.identities if item.id == "dvc-experiment-revision"
        ]
        self._bound_revision = None
        if not identities:
            return (self.owner_id,)
        identity = identities[0].identity
        # The Project namespace is checked again through the authenticated root
        # when capturing/reading; do not accept an arbitrary identity kind.
        match = re.fullmatch(
            r"([0-9a-f-]{36})@git-(sha1|sha256):([0-9a-f]+)", identity.value
        )
        if (
            identity.kind != "dvc-experiment-revision-v1"
            or match is None
            or len(match[3]) != {"sha1": 40, "sha256": 64}[match[2]]
        ):
            raise ValueError("a namespaced full DVC experiment revision is required")
        self.revision_oid = self._bound_revision = match[3]
        self._bound_uid = match[1]
        return ()

    def capture(self, request, *, context):
        if self._bound_revision is None:
            raise _failure(
                "reference.not-found",
                "No exact DVC attempt revision is available for output capture.",
                context,
            )
        if self._bound_uid != self._uid(context):
            raise _failure(
                "integrity.ambiguous-owner",
                "Attempt revision belongs to another Project.",
                context,
            )
        return super().capture(request, context=context)

    def bound_identity(
        self, logical_path: str, *, context: OperationContext
    ) -> FileContentIdentity:
        """Read exact bytes from the transferred revision without a workspace."""
        if self._bound_revision is None:
            raise _failure(
                "reference.not-found",
                "No exact DVC attempt revision is available for output capture.",
                context,
            )
        binding = self.bindings.get(logical_path)
        if binding is None:
            raise _failure(
                "reference.not-found",
                "The transferred revision does not bind this output path.",
                context,
            )
        obj = self._object(logical_path, *binding, self._bound_revision, context)
        payload = self._cache_bytes(obj, context)
        try:
            digest = verify_payload(payload, obj)
        except ValueError as error:
            raise _failure(
                "integrity.digest-mismatch",
                "Transferred DVC bytes contradict exact revision metadata.",
                context,
            ) from error
        return FileContentIdentity(digest=digest, size_bytes=len(payload))

    def capture_bound(
        self, request: BoundArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef:
        artifact = self.plan_bound(request, context=context)
        self.verify(artifact, context=context)
        return artifact

    def plan_bound(
        self, request: BoundArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef:
        """Compute an exact revision-bound ArtifactRef without creating state."""
        identity = self.bound_identity(request.logical_path, context=context)
        if (
            identity.digest != request.expected_digest
            or identity.size_bytes != request.expected_size_bytes
        ):
            raise _failure(
                "integrity.digest-mismatch",
                "Transferred DVC bytes contradict the finalization plan.",
                context,
            )
        metadata, stage = self.bindings[request.logical_path]
        return ArtifactRef(
            schema_version=1,
            id=request.artifact_id,
            uri=self._uri(
                request.logical_path,
                metadata,
                stage,
                self._bound_revision,
                context,
            ),
            content_digest=identity.digest,
            size_bytes=identity.size_bytes,
            media_type=request.media_type,
            role=request.role,
            owning_backend=self.owner_id,
        )

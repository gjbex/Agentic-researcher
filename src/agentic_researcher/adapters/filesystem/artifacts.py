"""Content-addressed artifact storage on an anchored local filesystem."""

from __future__ import annotations

from collections.abc import Callable

from agentic_researcher.application.paths import portable_path_parts
from agentic_researcher.domain import ArtifactRef, StorageBackendSpec, raw_octets_digest
from agentic_researcher.ports.artifacts import ArtifactCaptureRequest
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import (
    FileContentIdentity,
    PathOperation,
    PathResolverPort,
)

ArtifactFaultInjector = Callable[[str, str], None]


class LocalArtifactStore:
    """One authoritative ``file:`` backend with immutable object paths."""

    def __init__(
        self,
        backend: StorageBackendSpec,
        resolver: PathResolverPort,
        *,
        fault_injector: ArtifactFaultInjector | None = None,
    ) -> None:
        if not backend.uri.startswith("file:"):
            raise ValueError("a local artifact backend URI must use the file: scheme")
        logical_root = backend.uri.removeprefix("file:")
        portable_path_parts(logical_root)
        self.owner_id = backend.id
        self.durability = backend.durability
        self._logical_root = logical_root
        self._resolver = resolver
        self._operation: PathOperation = (
            "results" if backend.durability == "durable" else "generated-state"
        )
        self._fault_injector = fault_injector

    def capture(
        self, request: ArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef:
        """Copy exact source bytes to their immutable content address."""
        artifact = self.plan_capture(request, context=context)
        expected = FileContentIdentity(
            digest=request.expected_digest,
            size_bytes=request.expected_size_bytes,
        )
        if self._resolver.hash_file(request.source, context=context) != expected:
            raise framework_failure(
                "state.path-changed",
                "The artifact source changed after finalization planning.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": request.source.logical_path},
            )
        digest = expected.digest
        hexadecimal = digest.removeprefix("sha256:")
        logical_path = (
            f"{self._logical_root}/objects/sha256/{hexadecimal[:2]}/{hexadecimal}"
        )
        if artifact.uri != f"file:{logical_path}":
            raise AssertionError("planned artifact locator changed during capture")
        published_by_call = False
        self._inject("before-publish", logical_path)
        try:
            self._resolver.authorize(
                logical_path,
                "read",
                expected_kind="file",
                context=context,
            )
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
            destination = self._resolver.authorize(
                logical_path,
                self._operation,
                expected_kind="file",
                create_parents=True,
                context=context,
            )
            # Creating destination parents may legitimately update an ancestor
            # shared with the source. Rebind the source only after those
            # framework-owned changes, then require the planned identity again.
            copy_source = self._resolver.authorize(
                request.source.logical_path,
                "hash",
                expected_kind="file",
                context=context,
            )
            if self._resolver.hash_file(copy_source, context=context) != expected:
                raise framework_failure(
                    "state.path-changed",
                    "The artifact source changed after destination preparation.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"logical_path": request.source.logical_path},
                )
            try:
                self._resolver.atomic_copy(
                    copy_source,
                    destination,
                    expected,
                    context=context,
                )
                published_by_call = True
            except FrameworkFailure as create_error:
                if create_error.code != "state.path-changed":
                    raise
                # A concurrent writer may have published the same content
                # address. Do not mistake a changed source for that race.
                try:
                    concurrent = self._read_owner_identity(logical_path, context)
                except FrameworkFailure as read_error:
                    if read_error.code == "reference.not-found":
                        raise create_error
                    raise
                if concurrent != expected:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "An existing content address has contradictory bytes.",
                        context=context,
                        retry="never",
                        effect="none",
                        details={
                            "owning_backend": self.owner_id,
                            "expected_digest": digest,
                            "actual_digest": concurrent.digest,
                        },
                    )
        self._inject("after-publish", logical_path)
        verified = self._read_owner_identity(logical_path, context)
        if verified != expected:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The authoritative artifact does not match the captured bytes.",
                context=context,
                retry="unknown",
                effect="partial" if published_by_call else "none",
                details={
                    "owning_backend": self.owner_id,
                    "expected_digest": digest,
                    "actual_digest": verified.digest,
                },
            )
        return artifact

    def plan_capture(
        self, request: ArtifactCaptureRequest, *, context: OperationContext
    ) -> ArtifactRef:
        """Compute and verify an exact capture result without writing payloads."""
        expected = FileContentIdentity(
            digest=request.expected_digest,
            size_bytes=request.expected_size_bytes,
        )
        if self._resolver.hash_file(request.source, context=context) != expected:
            raise framework_failure(
                "state.path-changed",
                "The artifact source changed after its immutable binding was frozen.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": request.source.logical_path},
            )
        hexadecimal = expected.digest.removeprefix("sha256:")
        logical_path = (
            f"{self._logical_root}/objects/sha256/{hexadecimal[:2]}/{hexadecimal}"
        )
        return ArtifactRef(
            schema_version=1,
            id=request.artifact_id,
            uri=f"file:{logical_path}",
            content_digest=expected.digest,
            size_bytes=expected.size_bytes,
            media_type=request.media_type,
            role=request.role,
            owning_backend=self.owner_id,
        )

    def verify(self, artifact: ArtifactRef, *, context: OperationContext) -> None:
        """Verify metadata against exact bytes reread from this owner."""
        logical_path = self._artifact_logical_path(artifact, context)
        actual = self._read_owner_identity(logical_path, context)
        if (
            actual.digest != artifact.content_digest
            or actual.size_bytes != artifact.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The authoritative artifact bytes contradict their recorded identity.",
                context=context,
                retry="never",
                effect="none",
                details={
                    "owning_backend": self.owner_id,
                    "expected_digest": artifact.content_digest,
                    "actual_digest": actual.digest,
                },
            )

    def read_bytes(self, artifact: ArtifactRef, *, context: OperationContext) -> bytes:
        """Read exact authoritative bytes and verify their recorded identity."""
        logical_path = self._artifact_logical_path(artifact, context)
        capability = self._resolver.authorize(
            logical_path,
            "read",
            expected_kind="file",
            context=context,
        )
        payload = self._resolver.read_bytes(capability, context=context)
        actual_digest = raw_octets_digest(payload)
        if (
            actual_digest != artifact.content_digest
            or len(payload) != artifact.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The authoritative artifact bytes contradict their recorded identity.",
                context=context,
                retry="never",
                effect="none",
                details={
                    "owning_backend": self.owner_id,
                    "expected_digest": artifact.content_digest,
                    "actual_digest": actual_digest,
                },
            )
        return payload

    def _artifact_logical_path(
        self, artifact: ArtifactRef, context: OperationContext
    ) -> str:
        prefix = f"file:{self._logical_root}/objects/sha256/"
        if artifact.owning_backend != self.owner_id or not artifact.uri.startswith(
            prefix
        ):
            raise framework_failure(
                "integrity.ambiguous-owner",
                "The artifact locator does not belong to the selected owner.",
                context=context,
                retry="never",
                effect="none",
                details={"owning_backend": artifact.owning_backend},
            )
        logical_path = artifact.uri.removeprefix("file:")
        hexadecimal = artifact.content_digest.removeprefix("sha256:")
        expected_path = (
            f"{self._logical_root}/objects/sha256/{hexadecimal[:2]}/{hexadecimal}"
        )
        if logical_path != expected_path:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The artifact locator does not match its content identity.",
                context=context,
                retry="never",
                effect="none",
                details={"owning_backend": self.owner_id},
            )
        return logical_path

    def _read_owner_identity(
        self, logical_path: str, context: OperationContext
    ) -> FileContentIdentity:
        capability = self._resolver.authorize(
            logical_path,
            "read",
            expected_kind="file",
            context=context,
        )
        return self._resolver.hash_file(capability, context=context)

    def _inject(self, stage: str, logical_path: str) -> None:
        if self._fault_injector is not None:
            self._fault_injector(stage, logical_path)


__all__ = ["ArtifactFaultInjector", "LocalArtifactStore"]

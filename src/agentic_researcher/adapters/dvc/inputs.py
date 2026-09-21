"""Verify explicitly bound DVC-owned regular-file inputs."""

from agentic_researcher.domain.input_bindings import (
    DvcInputLocator,
    PortableInputBinding,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.inputs import VerifiedInput
from agentic_researcher.ports.paths import PathResolverPort


class DvcInputVerifier:
    """Verify current materialized bytes without inferring DVC metadata paths."""

    def __init__(self, resolver: PathResolverPort, *, backend_id: str) -> None:
        self._resolver = resolver
        self._backend_id = backend_id

    def verify(
        self, binding: PortableInputBinding, *, context: OperationContext
    ) -> VerifiedInput:
        content = binding.content
        if content.backend_id != self._backend_id or not isinstance(
            content.locator, DvcInputLocator
        ):
            raise framework_failure(
                "capability.unsupported",
                "Input binding requires another owning adapter.",
                context=context,
                retry="after-change",
                effect="none",
            )
        metadata = self._resolver.authorize(
            content.locator.metadata_path,
            "hash",
            expected_kind="file",
            context=context,
        )
        payload = self._resolver.authorize(
            content.logical_path, "hash", expected_kind="file", context=context
        )
        if (
            metadata.project_spec.project_uid != binding.member.owner.project_uid
            or payload.project_spec.project_uid != binding.member.owner.project_uid
        ):
            raise framework_failure(
                "reference.stale",
                "Input binding belongs to a different Project.",
                context=context,
                retry="never",
                effect="none",
            )
        # Hashing the explicit metadata closes path races here; the DVC planner
        # separately records that identity and proves the metadata is Git-owned.
        self._resolver.hash_file(metadata, context=context)
        identity = self._resolver.hash_file(payload, context=context)
        if (
            identity.digest != content.sha256
            or identity.size_bytes != content.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "Input bytes do not match the declared SHA-256 and size.",
                context=context,
                retry="never",
                effect="none",
            )
        return VerifiedInput(binding, identity)


__all__ = ["DvcInputVerifier"]

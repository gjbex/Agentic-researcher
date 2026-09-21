"""Verify regular files using existing anchored, race-checked path capabilities."""

from agentic_researcher.domain.input_bindings import (
    FileInputLocator,
    PortableInputBinding,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.inputs import VerifiedInput
from agentic_researcher.ports.paths import PathResolverPort


class FileInputVerifier:
    def __init__(self, resolver: PathResolverPort, *, backend_id: str) -> None:
        self._resolver = resolver
        self._backend_id = backend_id

    def verify(
        self, binding: PortableInputBinding, *, context: OperationContext
    ) -> VerifiedInput:
        content = binding.content
        if content.backend_id != self._backend_id or not isinstance(
            content.locator, FileInputLocator
        ):
            raise framework_failure(
                "capability.unsupported",
                "Input binding requires another owning adapter.",
                context=context,
                retry="after-change",
                effect="none",
            )
        capability = self._resolver.authorize(
            content.logical_path, "hash", expected_kind="file", context=context
        )
        if capability.project_spec.project_uid != binding.member.owner.project_uid:
            raise framework_failure(
                "reference.stale",
                "Input binding belongs to a different Project.",
                context=context,
                retry="never",
                effect="none",
            )
        identity = self._resolver.hash_file(capability, context=context)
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

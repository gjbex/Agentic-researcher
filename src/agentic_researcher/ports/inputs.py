"""Explicit input verification behind the configured owning adapter."""

from dataclasses import dataclass
from typing import Protocol

from agentic_researcher.domain.input_bindings import PortableInputBinding
from agentic_researcher.ports.errors import OperationContext
from agentic_researcher.ports.paths import FileContentIdentity


@dataclass(frozen=True, slots=True)
class VerifiedInput:
    binding: PortableInputBinding
    identity: FileContentIdentity


class InputVerificationPort(Protocol):
    def verify(
        self, binding: PortableInputBinding, *, context: OperationContext
    ) -> VerifiedInput: ...

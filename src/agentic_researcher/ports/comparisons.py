"""Backend-neutral read-only evidence queries for Run comparison."""

from dataclasses import dataclass
from typing import Protocol

from agentic_researcher.domain import ArtifactRef, ExecutionAttempt, Run
from agentic_researcher.ports.errors import OperationContext


@dataclass(frozen=True, slots=True)
class NativeQueryEvidence:
    argv: tuple[str, ...]
    output_version: str
    projection_digest: str
    stdout_ref: str
    stderr_ref: str


@dataclass(frozen=True, slots=True)
class NativeComparisonEvidence:
    queries: tuple[NativeQueryEvidence, ...]
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RunMetricEvidence:
    """Verified outputs and a bounded native query projection, not copied state."""

    run: Run
    attempt: ExecutionAttempt
    outputs: tuple[tuple[str, ArtifactRef], ...]
    queries: tuple[NativeQueryEvidence, ...]


class RunComparisonPort(Protocol):
    """Retrieve exact attempt evidence and validate its backend-native diff."""

    def retrieve(
        self, run: Run, attempt: ExecutionAttempt, *, context: OperationContext
    ) -> RunMetricEvidence: ...

    def compare_evidence(
        self,
        left: RunMetricEvidence,
        right: RunMetricEvidence,
        *,
        context: OperationContext,
    ) -> NativeComparisonEvidence: ...

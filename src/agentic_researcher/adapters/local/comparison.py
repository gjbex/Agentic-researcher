"""Exact local-artifact evidence queries for backend-neutral comparison."""

from __future__ import annotations

from agentic_researcher.ports.comparisons import (
    NativeComparisonEvidence,
    RunMetricEvidence,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure


class LocalEvidenceQueries:
    """Verify finalized local outputs without inventing native metric facts."""

    def __init__(self, stores) -> None:
        self._stores = dict(stores)

    def retrieve(self, run, attempt, *, context: OperationContext) -> RunMetricEvidence:
        if run.execution.kind != "argv":
            raise self._failure(
                "input.invalid", "Exact frozen local Run/attempt required.", context
            )
        if (
            attempt.run != run.exact_ref()
            or not attempt.is_finalized
            or attempt.state != "succeeded"
        ):
            raise self._failure(
                "state.not-ready",
                "Local comparison requires an exact finalized successful attempt.",
                context,
            )
        artifacts = tuple(item for item in attempt.artifacts if item.role == "output")
        if len(artifacts) != len(run.expected_outputs):
            raise self._failure(
                "reference.not-found",
                "Declared exact local attempt output is missing.",
                context,
            )
        outputs = []
        for output, artifact in zip(run.expected_outputs, artifacts, strict=True):
            store = self._stores.get(artifact.owning_backend)
            if (
                store is None
                or output.owning_backend != artifact.owning_backend
                or output.id in {name for name, _artifact in outputs}
            ):
                raise self._failure(
                    "integrity.ambiguous-owner",
                    "Local attempt output inventory contradicts the frozen Run.",
                    context,
                )
            store.read_bytes(artifact, context=context)
            outputs.append((output.id, artifact))
        return RunMetricEvidence(run, attempt, tuple(outputs), ())

    def compare_evidence(
        self,
        left: RunMetricEvidence,
        right: RunMetricEvidence,
        *,
        context: OperationContext,
    ) -> NativeComparisonEvidence:
        if tuple(name for name, _artifact in left.outputs) != tuple(
            name for name, _artifact in right.outputs
        ):
            raise self._failure(
                "capability.incompatible",
                "Local comparison output inventories differ.",
                context,
            )
        return NativeComparisonEvidence(
            (),
            (
                "No backend-native metric projection is available for local argv Runs; scientific differences use re-evaluated verified artifact bytes.",
                "Local artifact-to-output association follows the immutable finalization declaration order.",
            ),
        )

    @staticmethod
    def _failure(code: str, message: str, context: OperationContext):
        return framework_failure(
            code,
            message,
            context=context,
            retry="after-change",
            effect="none",
        )


__all__ = ["LocalEvidenceQueries"]

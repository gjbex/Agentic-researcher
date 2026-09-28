"""Admission of exact input declarations without inferring backend metadata."""

from agentic_researcher.domain import (
    ExperimentSpec,
    PortableInputBinding,
    ProjectSpec,
    StudySpec,
)
from agentic_researcher.domain.references import specification_ref
from agentic_researcher.domain.versions import resolved_input_binding
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.inputs import InputVerificationPort, VerifiedInput


class InputVerifierRouter:
    """Select the verifier owned by an exact declared storage backend."""

    def __init__(self, verifiers: dict[str, InputVerificationPort]) -> None:
        self._verifiers = dict(verifiers)

    def verify(
        self, binding: PortableInputBinding, *, context: OperationContext
    ) -> VerifiedInput:
        verifier = self._verifiers.get(binding.content.backend_id)
        if verifier is None:
            raise framework_failure(
                "capability.unavailable",
                "No verifier is bound for the declared input owner.",
                context=context,
                retry="after-change",
                effect="none",
                details={"backend_id": binding.content.backend_id},
            )
        return verifier.verify(binding, context=context)


def verify_declared_inputs(
    project: ProjectSpec,
    study: StudySpec,
    experiment: ExperimentSpec,
    verifier: InputVerificationPort,
    *,
    context: OperationContext,
) -> tuple[VerifiedInput, ...]:
    """Missing legacy bindings fail before any materialization/execution effect."""
    study_ref = specification_ref(study, project_uid=project.project_uid)
    experiment_ref = specification_ref(experiment, project_uid=project.project_uid)
    bindings = []
    backends = {backend.id for backend in project.storage.backends}
    for item in experiment.inputs:
        binding = resolved_input_binding(
            item.id, study, experiment, study_ref, experiment_ref
        )
        if binding is None:
            raise framework_failure(
                "capability.unsupported",
                "Input has no executable content binding.",
                context=context,
                retry="after-change",
                effect="none",
                details={"input_id": item.id},
            )
        if binding.content.backend_id not in backends:
            raise framework_failure(
                "input.invalid",
                "Input binding names an undeclared storage owner.",
                context=context,
                retry="after-change",
                effect="none",
            )
        bindings.append(binding)
    results = []
    for binding in bindings:
        result = verifier.verify(binding, context=context)
        if result.binding != binding or (
            result.identity.digest != binding.content.sha256
            or result.identity.size_bytes != binding.content.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "Verified input differs from its exact content contract.",
                context=context,
                retry="never",
                effect="none",
            )
        results.append(result)
    return tuple(results)

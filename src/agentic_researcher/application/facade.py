"""Public command-oriented facade over application services."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from agentic_researcher.application.contracts import (
    ExperimentPlanRequest,
    ExperimentValidateRequest,
    ProjectInspectRequest,
    RunCompareRequest,
    RunPromoteRequest,
    RunReproduceRequest,
    RunStatusRequest,
    RunSubmitIntent,
    StudyGetRequest,
    StudyPlanRequest,
    StudySynthesizeRequest,
    StudyValidateRequest,
)
from agentic_researcher.ports.errors import OperationContext, framework_failure


class ConfigurationCommands(Protocol):
    def inspect(self, request, *, context: OperationContext): ...

    def validate_study(self, request, *, context: OperationContext): ...

    def plan_study(self, request, *, context: OperationContext): ...

    def validate_experiment(self, request, *, context: OperationContext): ...


class ProjectProvisioningCommands(Protocol):
    def project_init(self, request, *, context: OperationContext): ...

    def project_doctor(self, request, *, context: OperationContext): ...

    def environment_prepare(self, request, *, context: OperationContext): ...

    def environment_verify(self, request, *, context: OperationContext): ...

    def site_init(self, request, *, context: OperationContext): ...

    def site_verify(self, request, *, context: OperationContext): ...

    def data_register(self, request, *, context: OperationContext): ...

    def data_materialize(self, request, *, context: OperationContext): ...

    def study_add(self, request, *, context: OperationContext): ...

    def experiment_add(self, request, *, context: OperationContext): ...


class StudyCommands(Protocol):
    def get(self, request, *, context: OperationContext): ...


class ExperimentCommands(Protocol):
    def plan(self, request, *, context: OperationContext): ...


class SubmissionCommands(Protocol):
    def preview(self, request, *, context: OperationContext): ...

    def submit(self, request, *, context: OperationContext): ...


class EvidenceCommands(Protocol):
    def run_status(self, request, *, context: OperationContext): ...


class ComparisonCommands(Protocol):
    def preview(self, request, *, context: OperationContext): ...

    def compare(self, request, *, context: OperationContext): ...


class ReproductionCommands(Protocol):
    def preview(self, request, *, context: OperationContext): ...

    def reproduce(self, request, *, context: OperationContext): ...


class PromotionCommands(Protocol):
    def preview(self, request, *, context: OperationContext): ...

    def promote(self, request, *, context: OperationContext): ...


class StudyReviewCommands(Protocol):
    def synthesize(self, request, *, context: OperationContext): ...


class ResearchApplication:
    """Delegate stable operation methods without exposing adapters to interfaces."""

    def __init__(
        self,
        *,
        configuration: ConfigurationCommands | None = None,
        onboarding: ProjectProvisioningCommands | None = None,
        studies: StudyCommands | None = None,
        experiments: ExperimentCommands | None = None,
        submissions: SubmissionCommands | None = None,
        evidence: EvidenceCommands | None = None,
        comparisons: ComparisonCommands | None = None,
        reproductions: ReproductionCommands | None = None,
        promotions: PromotionCommands | None = None,
        reviews: StudyReviewCommands | None = None,
    ) -> None:
        self._configuration = configuration
        self._onboarding = onboarding
        self._studies = studies
        self._experiments = experiments
        self._submissions = submissions
        self._evidence = evidence
        self._comparisons = comparisons
        self._reproductions = reproductions
        self._promotions = promotions
        self._reviews = reviews

    def project_init(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.project_init(request, context=context)

    def project_doctor(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.project_doctor(request, context=context)

    def environment_prepare(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.environment_prepare(request, context=context)

    def environment_verify(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.environment_verify(request, context=context)

    def site_init(self, request: BaseModel, *, context: OperationContext) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.site_init(request, context=context)

    def site_verify(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.site_verify(request, context=context)

    def data_register(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.data_register(request, context=context)

    def data_materialize(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.data_materialize(request, context=context)

    def study_add(self, request: BaseModel, *, context: OperationContext) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.study_add(request, context=context)

    def experiment_add(
        self, request: BaseModel, *, context: OperationContext
    ) -> BaseModel:
        if self._onboarding is None:
            _unavailable(context)
        return self._onboarding.experiment_add(request, context=context)

    def project_inspect(
        self, request: ProjectInspectRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._configuration is None:
            _unavailable(context)
        return self._configuration.inspect(request, context=context)

    def study_validate(
        self, request: StudyValidateRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._configuration is None:
            _unavailable(context)
        return self._configuration.validate_study(request, context=context)

    def study_plan(
        self, request: StudyPlanRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._configuration is None:
            _unavailable(context)
        return self._configuration.plan_study(request, context=context)

    def study_get(
        self, request: StudyGetRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._studies is None:
            _unavailable(context)
        return self._studies.get(request, context=context)

    def experiment_validate(
        self, request: ExperimentValidateRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._configuration is None:
            _unavailable(context)
        return self._configuration.validate_experiment(request, context=context)

    def experiment_plan(
        self, request: ExperimentPlanRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._experiments is None:
            _unavailable(context)
        return self._experiments.plan(request, context=context)

    def run_submit(
        self, request: RunSubmitIntent, *, context: OperationContext
    ) -> BaseModel:
        if self._submissions is None:
            _unavailable(context)
        if request.preview:
            return self._submissions.preview(request, context=context)
        return self._submissions.submit(request, context=context)

    def run_status(
        self, request: RunStatusRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._evidence is None:
            _unavailable(context)
        return self._evidence.run_status(request, context=context)

    def run_compare(
        self, request: RunCompareRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._comparisons is None:
            _unavailable(context)
        if request.preview:
            return self._comparisons.preview(request, context=context)
        return self._comparisons.compare(request, context=context)

    def run_reproduce(
        self, request: RunReproduceRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._reproductions is None:
            _unavailable(context)
        if request.preview:
            return self._reproductions.preview(request, context=context)
        return self._reproductions.reproduce(request, context=context)

    def run_promote(
        self, request: RunPromoteRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._promotions is None:
            _unavailable(context)
        if request.preview:
            return self._promotions.preview(request, context=context)
        return self._promotions.promote(request, context=context)

    def study_synthesize(
        self, request: StudySynthesizeRequest, *, context: OperationContext
    ) -> BaseModel:
        if self._reviews is None:
            _unavailable(context)
        return self._reviews.synthesize(request, context=context)


def _unavailable(context: OperationContext) -> None:
    raise framework_failure(
        "capability.unavailable",
        f"Operation {context.operation!r} is not wired in this application composition.",
        context=context,
        retry="after-change",
        effect="none",
    )


__all__ = ["ResearchApplication"]

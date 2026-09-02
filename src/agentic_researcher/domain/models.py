"""Typed, backend-independent domain specifications."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

NonEmptyString = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, strict=True),
]
PositiveRevision = Annotated[int, Field(strict=True, ge=1)]


class _SpecModel(BaseModel):
    """Common behavior for immutable, human-authored specification values."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ClaimSpec(_SpecModel):
    """A claim whose disposition will be assessed during study synthesis."""

    id: NonEmptyString
    statement: NonEmptyString
    role: Literal["primary", "secondary", "exploratory"]


class DatasetSpec(_SpecModel):
    """A shared dataset named by the study design."""

    id: NonEmptyString
    description: NonEmptyString
    identity: NonEmptyString


class TermDefinition(_SpecModel):
    """A study-specific term and its agreed meaning."""

    term: NonEmptyString
    definition: NonEmptyString


class PlannedExperiment(_SpecModel):
    """An experiment identity and its relationship to other planned work."""

    id: NonEmptyString
    description: NonEmptyString
    depends_on: tuple[NonEmptyString, ...]


class StudyLink(_SpecModel):
    """A stable link to context outside this StudySpec revision."""

    id: NonEmptyString
    relationship: Literal[
        "prior-study", "protocol", "registration", "publication", "other"
    ]
    target: NonEmptyString
    citation: NonEmptyString | None = None


class EvidenceRequirement(_SpecModel):
    """Evidence and decision rules required to assess one claim."""

    id: NonEmptyString
    claim_id: NonEmptyString
    description: NonEmptyString
    experiment_ids: tuple[NonEmptyString, ...]
    reference_ids: tuple[NonEmptyString, ...]
    supports_when: tuple[NonEmptyString, ...] = Field(min_length=1)
    rejects_when: tuple[NonEmptyString, ...] = Field(min_length=1)
    limitations: tuple[NonEmptyString, ...]

    @model_validator(mode="after")
    def require_evidence_source(self) -> Self:
        """Require evidence to come from an experiment or external reference."""
        if not self.experiment_ids and not self.reference_ids:
            raise ValueError(
                "an evidence requirement must name an experiment or reference"
            )
        return self


class SynthesisPlan(_SpecModel):
    """The comparison and synthesis methods chosen before results are known."""

    experiment_ids: tuple[NonEmptyString, ...] = Field(min_length=1)
    comparison_methods: tuple[NonEmptyString, ...] = Field(min_length=1)
    synthesis_method: NonEmptyString
    conflict_handling: NonEmptyString
    limitations: tuple[NonEmptyString, ...]


class StoppingCriteria(_SpecModel):
    """Conditions under which further planned evidence collection may stop."""

    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class CompletionCriteria(_SpecModel):
    """Conditions required before a synthesis may complete the study."""

    required_claim_ids: tuple[NonEmptyString, ...] = Field(min_length=1)
    criteria: tuple[NonEmptyString, ...] = Field(min_length=1)


class StudySpec(_SpecModel):
    """An immutable revision of a coherent scientific study design.

    Lifecycle status deliberately does not belong here. Study state is projected
    from lifecycle events, while completed evidence keeps referencing this exact
    specification revision.
    """

    schema_version: Literal[1]
    id: NonEmptyString
    revision: PositiveRevision
    project_id: NonEmptyString
    title: NonEmptyString
    owners: tuple[NonEmptyString, ...] = Field(min_length=1)
    research_questions: tuple[NonEmptyString, ...] = Field(min_length=1)
    claims: tuple[ClaimSpec, ...] = Field(min_length=1)
    scope: tuple[NonEmptyString, ...] = Field(min_length=1)
    out_of_scope: tuple[NonEmptyString, ...]
    datasets: tuple[DatasetSpec, ...]
    terminology: tuple[TermDefinition, ...]
    assumptions: tuple[NonEmptyString, ...]
    constraints: tuple[NonEmptyString, ...]
    planned_experiments: tuple[PlannedExperiment, ...] = Field(min_length=1)
    evidence_requirements: tuple[EvidenceRequirement, ...] = Field(min_length=1)
    synthesis: SynthesisPlan
    stopping: StoppingCriteria
    completion: CompletionCriteria
    publication_criteria: tuple[NonEmptyString, ...]
    links: tuple[StudyLink, ...]

    @model_validator(mode="after")
    def validate_relationships(self) -> Self:
        """Reject ambiguous identities and dangling or cyclic relationships."""
        claim_ids = _unique_ids("claim", self.claims)
        _unique_ids("dataset", self.datasets)
        _unique_terms(self.terminology)
        experiment_ids = _unique_ids("planned experiment", self.planned_experiments)
        _unique_ids("evidence requirement", self.evidence_requirements)
        link_ids = _unique_ids("link", self.links)

        for experiment in self.planned_experiments:
            _reject_duplicates(
                f"dependencies for experiment {experiment.id!r}",
                experiment.depends_on,
            )
            _require_known(
                f"dependencies for experiment {experiment.id!r}",
                experiment.depends_on,
                experiment_ids,
            )
            if experiment.id in experiment.depends_on:
                raise ValueError(
                    f"experiment {experiment.id!r} cannot depend on itself"
                )
        _require_acyclic_experiments(self.planned_experiments)

        covered_claims: set[str] = set()
        for requirement in self.evidence_requirements:
            _require_known("evidence claim", (requirement.claim_id,), claim_ids)
            covered_claims.add(requirement.claim_id)
            _reject_duplicates(
                f"experiments for evidence requirement {requirement.id!r}",
                requirement.experiment_ids,
            )
            _require_known(
                f"experiments for evidence requirement {requirement.id!r}",
                requirement.experiment_ids,
                experiment_ids,
            )
            _reject_duplicates(
                f"references for evidence requirement {requirement.id!r}",
                requirement.reference_ids,
            )
            _require_known(
                f"references for evidence requirement {requirement.id!r}",
                requirement.reference_ids,
                link_ids,
            )

        missing_evidence = claim_ids - covered_claims
        if missing_evidence:
            missing = ", ".join(sorted(missing_evidence))
            raise ValueError(f"claims without evidence requirements: {missing}")

        _reject_duplicates("synthesis experiments", self.synthesis.experiment_ids)
        _require_known(
            "synthesis experiments", self.synthesis.experiment_ids, experiment_ids
        )
        _reject_duplicates("completion claims", self.completion.required_claim_ids)
        _require_known(
            "completion claims", self.completion.required_claim_ids, claim_ids
        )
        return self


def _unique_ids(label: str, values: tuple[object, ...]) -> set[str]:
    identifiers = tuple(getattr(value, "id") for value in values)
    _reject_duplicates(f"{label} identifiers", identifiers)
    return set(identifiers)


def _unique_terms(values: tuple[TermDefinition, ...]) -> None:
    _reject_duplicates("terminology entries", tuple(value.term for value in values))


def _reject_duplicates(label: str, values: tuple[str, ...]) -> None:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    if duplicates:
        duplicate_list = ", ".join(sorted(duplicates))
        raise ValueError(f"duplicate {label}: {duplicate_list}")


def _require_known(label: str, references: tuple[str, ...], known: set[str]) -> None:
    unknown = set(references) - known
    if unknown:
        unknown_list = ", ".join(sorted(unknown))
        raise ValueError(f"unknown {label}: {unknown_list}")


def _require_acyclic_experiments(experiments: tuple[PlannedExperiment, ...]) -> None:
    dependencies = {
        experiment.id: set(experiment.depends_on) for experiment in experiments
    }
    remaining = set(dependencies)
    while remaining:
        ready = {identifier for identifier in remaining if not dependencies[identifier]}
        if not ready:
            cycle = ", ".join(sorted(remaining))
            raise ValueError(f"cyclic experiment dependencies: {cycle}")
        remaining -= ready
        for identifier in remaining:
            dependencies[identifier] -= ready

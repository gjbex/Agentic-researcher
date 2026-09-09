"""Immutable Run evidence snapshots and their resolved graph invariants."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar, Literal, Self, TypeVar

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    field_validator,
    model_validator,
)

from agentic_researcher.domain.evidence import (
    Comparison,
    Observation,
    ValidationResult,
    validate_observation_provenance,
    validate_validation_result,
)
from agentic_researcher.domain.identifiers import SupportedSchemaVersion, UUIDv4String
from agentic_researcher.domain.models import (
    ArtifactRef,
    ExecutionAttempt,
    Run,
    validate_attempt_sequence,
)
from agentic_researcher.domain.references import RecordRef, record_ref


class RunEvidenceManifest(BaseModel):
    """One immutable, citable snapshot of the evidence for an exact Run."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    record_kind: ClassVar[Literal["run-evidence-manifest"]] = "run-evidence-manifest"

    schema_version: SupportedSchemaVersion
    id: UUIDv4String
    run: RecordRef
    predecessor: RecordRef | None = None
    attempts: tuple[RecordRef, ...] = ()
    observations: tuple[RecordRef, ...] = ()
    validation_results: tuple[RecordRef, ...] = ()
    comparisons: tuple[RecordRef, ...] = ()
    artifacts: tuple[RecordRef, ...] = ()
    created_at: AwareDatetime

    @field_validator("created_at")
    @classmethod
    def require_utc_created_at(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("created_at must use UTC")
        return value

    @model_validator(mode="after")
    def require_exact_ordered_references(self) -> Self:
        _require_kind("RunEvidenceManifest.run", self.run, "run")
        if self.predecessor is not None:
            _require_kind(
                "RunEvidenceManifest.predecessor",
                self.predecessor,
                "run-evidence-manifest",
            )
            if self.predecessor.id == self.id:
                raise ValueError("a manifest cannot name itself as predecessor")

        collections = (
            ("attempts", self.attempts, "execution-attempt"),
            ("observations", self.observations, "observation"),
            ("validation_results", self.validation_results, "validation-result"),
            ("comparisons", self.comparisons, "comparison"),
            ("artifacts", self.artifacts, "artifact-ref"),
        )
        for name, references, kind in collections:
            _require_reference_collection(name, references, kind)
        return self

    def exact_ref(self) -> RecordRef:
        """Return the manifest digest in an external exact reference."""
        return record_ref(self)


def validate_run_evidence_manifest(
    run: Run,
    manifest: RunEvidenceManifest,
    *,
    attempts: Sequence[ExecutionAttempt] = (),
    observations: Sequence[Observation] = (),
    validation_results: Sequence[ValidationResult] = (),
    comparisons: Sequence[Comparison] = (),
    artifacts: Sequence[ArtifactRef] = (),
    predecessor: RunEvidenceManifest | None = None,
) -> None:
    """Resolve and validate one manifest's complete, exact evidence graph."""
    expected_run = record_ref(run)
    if manifest.run != expected_run:
        raise ValueError("RunEvidenceManifest is attributed to the wrong Run")
    _validate_predecessor(manifest, predecessor)

    resolved_attempts = _resolve_collection(
        manifest.attempts,
        attempts,
        ExecutionAttempt,
        "manifest attempt",
    )
    for attempt in resolved_attempts:
        if not attempt.is_finalized:
            raise ValueError("manifest attempts must be finalized")
        if attempt.run != expected_run:
            raise ValueError("manifest attempt belongs to the wrong Run")
    if resolved_attempts:
        validate_attempt_sequence(run, resolved_attempts)

    resolved_artifacts = _resolve_collection(
        manifest.artifacts,
        artifacts,
        ArtifactRef,
        "manifest artifact",
    )
    resolved_observations = _resolve_collection(
        manifest.observations,
        observations,
        Observation,
        "manifest observation",
    )
    for observation in resolved_observations:
        if observation.run != expected_run:
            raise ValueError("manifest observation belongs to the wrong Run")
        validate_observation_provenance(
            run,
            observation,
            attempts=resolved_attempts,
            artifacts=resolved_artifacts,
            related_observations=resolved_observations,
        )

    resolved_comparisons = _resolve_collection(
        manifest.comparisons,
        comparisons,
        Comparison,
        "manifest comparison",
    )
    for comparison in resolved_comparisons:
        if expected_run not in {item.run for item in comparison.inputs}:
            raise ValueError("manifest comparison does not include its Run")

    resolved_results = _resolve_collection(
        manifest.validation_results,
        validation_results,
        ValidationResult,
        "manifest validation result",
    )
    evidence_records: tuple[BaseModel, ...] = (
        run,
        *resolved_attempts,
        *resolved_artifacts,
        *resolved_observations,
        *resolved_comparisons,
    )
    if predecessor is not None:
        evidence_records = (*evidence_records, predecessor)
    for result in resolved_results:
        if result.run != expected_run:
            raise ValueError("manifest validation result belongs to the wrong Run")
        validate_validation_result(
            run,
            result,
            evidence_records=evidence_records,
            prior_results=resolved_results,
        )


_RecordT = TypeVar("_RecordT", bound=BaseModel)


def _resolve_collection(
    references: Sequence[RecordRef],
    records: Sequence[_RecordT],
    expected_type: type[_RecordT],
    label: str,
) -> tuple[_RecordT, ...]:
    resolved: dict[tuple[str, str], BaseModel] = {}
    exact_references: dict[tuple[str, str], RecordRef] = {}
    for record in records:
        if not isinstance(record, expected_type):
            raise ValueError(f"{label} resolved to the wrong record type")
        if isinstance(record, ExecutionAttempt) and not record.is_finalized:
            raise ValueError("manifest attempts must be finalized")
        reference = record_ref(record)
        key = (reference.kind, reference.id)
        if key in exact_references and exact_references[key] != reference:
            raise ValueError("resolved records contain conflicting exact identities")
        exact_references[key] = reference
        resolved[key] = record

    result: list[_RecordT] = []
    for reference in references:
        record = resolved.get((reference.kind, reference.id))
        if record is None:
            raise ValueError(f"{label} is absent from the supplied records")
        if record_ref(record) != reference:
            raise ValueError(f"{label} does not match its exact reference")
        if not isinstance(record, expected_type):
            raise ValueError(f"{label} resolved to the wrong record type")
        result.append(record)
    return tuple(result)


def _validate_predecessor(
    manifest: RunEvidenceManifest,
    predecessor: RunEvidenceManifest | None,
) -> None:
    if manifest.predecessor is None:
        if predecessor is not None:
            raise ValueError("a supplied predecessor must be named by the manifest")
        return
    if predecessor is None:
        raise ValueError("manifest predecessor is absent from the supplied records")
    if manifest.predecessor != record_ref(predecessor):
        raise ValueError("manifest predecessor does not match its exact reference")
    if predecessor.run != manifest.run:
        raise ValueError("manifest predecessor belongs to the wrong Run")
    if manifest.created_at < predecessor.created_at:
        raise ValueError("manifest creation time cannot precede its predecessor")

    for name in (
        "attempts",
        "observations",
        "validation_results",
        "comparisons",
        "artifacts",
    ):
        prior = set(getattr(predecessor, name))
        current = set(getattr(manifest, name))
        if not prior.issubset(current):
            raise ValueError(f"a successor manifest cannot remove or replace {name}")


def _require_reference_collection(
    name: str,
    references: Sequence[RecordRef],
    kind: str,
) -> None:
    if any(reference.kind != kind for reference in references):
        raise ValueError(f"{name} must contain only {kind} references")
    identities = tuple((reference.kind, reference.id) for reference in references)
    if len(identities) != len(set(identities)):
        raise ValueError(f"duplicate {name} references are not allowed")
    if tuple(references) != tuple(sorted(references, key=_reference_order_key)):
        raise ValueError(f"{name} references must use deterministic order")


def _reference_order_key(reference: RecordRef) -> tuple[str, str, int, str, str]:
    return (
        reference.kind,
        reference.id,
        reference.schema_version,
        reference.canonicalization,
        reference.digest,
    )


def _require_kind(label: str, reference: RecordRef, kind: str) -> None:
    if reference.kind != kind:
        raise ValueError(f"{label} must reference a {kind} record")


__all__ = ["RunEvidenceManifest", "validate_run_evidence_manifest"]

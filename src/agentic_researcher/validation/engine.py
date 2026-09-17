"""Create immutable observations and validation results from finalized evidence."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from agentic_researcher.domain import (
    ArtifactExistsCheck,
    ArtifactRef,
    ChecksumMatchesCheck,
    ConvergenceOrderRangeCheck,
    EvidenceValue,
    ExecutionAttempt,
    ExpectedExitStatusCheck,
    FiniteValuesCheck,
    MonotonicSequenceCheck,
    NumericalComparisonCheck,
    Observation,
    ScalarRangeCheck,
    ScientificFinding,
    SpecificationMemberRef,
    ValidationResult,
    ValidationTolerance,
    canonical_bytes,
    raw_octets_digest,
)
from agentic_researcher.domain.models import Run, ValidationCheck
from agentic_researcher.ports.artifacts import ArtifactStorePort
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.validation.checks import (
    JsonValue,
    MetricJsonError,
    MetricValueError,
    Numeric,
    as_evidence_value,
    in_inclusive_range,
    monotonic,
    numeric_scalar,
    numeric_sequence,
    numeric_values,
    numerically_close,
    parse_metric_json,
    select_member,
)


@dataclass(frozen=True, slots=True)
class ValidationBatch:
    """Records produced in deterministic Run-check order."""

    observations: tuple[Observation, ...]
    results: tuple[ValidationResult, ...]

    @property
    def all_required_passed(self) -> bool:
        return all(
            finding.status == "passed"
            for result in self.results
            for finding in result.findings
            if finding.severity == "error"
        )


class ValidationEngine:
    """Evaluate the closed M2 check vocabulary over exact attempt evidence."""

    def __init__(
        self,
        stores: Mapping[str, ArtifactStorePort],
        *,
        uuid_factory: Callable[[], object] = uuid.uuid4,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._stores = dict(stores)
        self._uuid_factory = uuid_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def evaluate(
        self,
        run: Run,
        attempt: ExecutionAttempt,
        *,
        output_artifacts: Mapping[str, ArtifactRef],
        context: OperationContext,
        evaluated_at: datetime | None = None,
        identity_seed: str | None = None,
    ) -> ValidationBatch:
        """Evaluate every frozen check and return immutable evidence records."""
        artifacts = dict(output_artifacts)
        self._validate_scope(run, attempt, artifacts, context)
        evaluated_at = evaluated_at or self._clock()
        attempt_ref = attempt.exact_ref()
        run_ref = run.exact_ref()
        documents: dict[str, dict[str, JsonValue]] = {}
        observations: list[Observation] = []
        observation_refs: dict[tuple[str, str], tuple[Observation, ...]] = {}
        results: list[ValidationResult] = []

        for check in run.validation_checks:
            condition = _condition(check)
            limitation: str | None = None
            observed: EvidenceValue | None
            evidence = ()
            tolerance = None
            method: str

            if isinstance(check, ArtifactExistsCheck):
                artifact = artifacts.get(check.output_id)
                passed = artifact is not None
                observed = passed
                evidence = (
                    (attempt_ref,)
                    if artifact is None
                    else (attempt_ref, artifact.exact_ref())
                )
                method = (
                    "Resolve the declared output in the finalized attempt inventory."
                )
                if artifact is not None:
                    self._read_exact(artifact, context)
            elif isinstance(check, ChecksumMatchesCheck):
                artifact = self._artifact_for(
                    run, attempt, artifacts, check.output_id, context
                )
                if artifact is None:
                    limitation = _process_limitation(attempt)
                    observed = None
                    passed = False
                    evidence = (attempt_ref,)
                    method = (
                        "Checksum evaluation was blocked by absent output evidence."
                    )
                else:
                    self._read_exact(artifact, context)
                    observed = artifact.content_digest.removeprefix("sha256:")
                    passed = observed == check.expected_digest
                    evidence = (artifact.exact_ref(),)
                    method = (
                        "Compare SHA-256 over the authoritative exact stored octets."
                    )
            elif isinstance(check, ExpectedExitStatusCheck):
                observed = attempt.exit_status
                evidence = (attempt_ref,)
                method = "Compare the finalized process exit status as an integer."
                if observed is None:
                    limitation = (
                        "The finalized attempt has no process exit status: "
                        f"{attempt.termination.kind if attempt.termination else 'unknown'}."
                    )
                    passed = False
                else:
                    passed = observed == check.expected_status
            else:
                if attempt.state != "succeeded":
                    limitation = _process_limitation(attempt)
                    observed = None
                    passed = False
                    evidence = (attempt_ref,)
                    method = "Metric evaluation requires a succeeded source attempt."
                else:
                    artifact = self._artifact_for(
                        run, attempt, artifacts, check.output_id, context
                    )
                    if artifact is None:
                        raise AssertionError(
                            "succeeded attempt returned no required artifact"
                        )
                    document = documents.get(check.output_id)
                    if document is None:
                        document = self._metric_document(
                            check.output_id, artifact, context
                        )
                        documents[check.output_id] = document
                    try:
                        selected = select_member(document, check.selector)
                        values = _check_values(check, selected)
                    except MetricValueError as error:
                        raise framework_failure(
                            "integrity.corrupt-record",
                            "Metric evidence is incompatible with its frozen validation check.",
                            context=context,
                            retry="never",
                            effect="none",
                            details={
                                "check_id": check.id,
                                "output_id": check.output_id,
                                "reason": str(error),
                            },
                        ) from error
                    key = (check.output_id, check.selector)
                    selected_observations = observation_refs.get(key)
                    if selected_observations is None:
                        selected_observations = tuple(
                            self._observation(
                                run,
                                attempt,
                                artifact,
                                output_id=check.output_id,
                                selector=check.selector,
                                value=value,
                                index=index if len(values) > 1 else None,
                                recorded_at=evaluated_at,
                                identity_seed=identity_seed,
                            )
                            for index, value in enumerate(values)
                        )
                        observation_refs[key] = selected_observations
                        observations.extend(selected_observations)
                    evidence = tuple(item.exact_ref() for item in selected_observations)
                    passed, observed, method, tolerance = _evaluate_metric_check(
                        check, values
                    )

            status = (
                "unavailable"
                if limitation is not None
                else ("passed" if passed else "failed")
            )
            limitations = () if limitation is None else (limitation,)
            finding = ScientificFinding(
                id=check.id,
                severity="error" if check.required_for_acceptance else "warning",
                status=status,
                observed_value=observed,
                expected_condition=condition,
                evidence=evidence,
                method=method,
                tolerance=tolerance,
                limitations=limitations,
            )
            results.append(
                ValidationResult(
                    schema_version=1,
                    id=self._identity(f"validation-result:{check.id}", identity_seed),
                    run=run_ref,
                    check=SpecificationMemberRef(
                        owner=run_ref,
                        kind="validation-check",
                        member_id=check.id,
                    ),
                    condition=condition,
                    findings=(finding,),
                    limitations=limitations,
                    evaluated_at=evaluated_at,
                )
            )

        return ValidationBatch(
            observations=tuple(observations),
            results=tuple(results),
        )

    def _validate_scope(
        self,
        run: Run,
        attempt: ExecutionAttempt,
        artifacts: Mapping[str, ArtifactRef],
        context: OperationContext,
    ) -> None:
        if not attempt.is_finalized or attempt.run != run.exact_ref():
            raise framework_failure(
                "state.precondition-failed",
                "Validation requires a finalized attempt for the exact Run.",
                context=context,
                retry="after-change",
                effect="none",
            )
        outputs = {output.id: output for output in run.expected_outputs}
        unknown = sorted(set(artifacts) - outputs.keys())
        if unknown:
            raise framework_failure(
                "integrity.incomplete-inventory",
                "The output artifact inventory contains an undeclared output.",
                context=context,
                retry="never",
                effect="none",
                details={"output_ids": ",".join(unknown)},
            )
        attempt_artifacts = set(attempt.artifacts)
        for output_id, artifact in artifacts.items():
            output = outputs[output_id]
            if (
                artifact not in attempt_artifacts
                or artifact.role != "output"
                or artifact.owning_backend != output.owning_backend
            ):
                raise framework_failure(
                    "integrity.incomplete-inventory",
                    "An output artifact does not match the finalized attempt and Run.",
                    context=context,
                    retry="never",
                    effect="none",
                    details={"output_id": output_id},
                )

    def _artifact_for(
        self,
        run: Run,
        attempt: ExecutionAttempt,
        artifacts: Mapping[str, ArtifactRef],
        output_id: str,
        context: OperationContext,
    ) -> ArtifactRef | None:
        artifact = artifacts.get(output_id)
        if artifact is None and attempt.state == "succeeded":
            raise framework_failure(
                "integrity.incomplete-inventory",
                "A succeeded attempt is missing a declared output artifact.",
                context=context,
                retry="never",
                effect="none",
                details={"output_id": output_id, "run_id": run.id},
            )
        return artifact

    def _read_exact(self, artifact: ArtifactRef, context: OperationContext) -> bytes:
        store = self._stores.get(artifact.owning_backend)
        if store is None or store.owner_id != artifact.owning_backend:
            raise framework_failure(
                "storage.unavailable",
                "The authoritative artifact owner is unavailable for validation.",
                context=context,
                retry="after-change",
                effect="none",
                details={"owning_backend": artifact.owning_backend},
            )
        try:
            payload = store.read_bytes(artifact, context=context)
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
            raise framework_failure(
                "integrity.incomplete-inventory",
                "A recorded artifact is absent from its authoritative owner.",
                context=context,
                retry="never",
                effect="none",
                details={"owning_backend": artifact.owning_backend},
            ) from error
        actual_digest = raw_octets_digest(payload)
        if (
            actual_digest != artifact.content_digest
            or len(payload) != artifact.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "Artifact bytes changed while validation evidence was read.",
                context=context,
                retry="never",
                effect="none",
                details={
                    "expected_digest": artifact.content_digest,
                    "actual_digest": actual_digest,
                },
            )
        return payload

    def _metric_document(
        self,
        output_id: str,
        artifact: ArtifactRef,
        context: OperationContext,
    ) -> dict[str, JsonValue]:
        if artifact.media_type.split(";", 1)[0].strip() != "application/json":
            raise framework_failure(
                "integrity.corrupt-record",
                "A metric output is not recorded as JSON evidence.",
                context=context,
                retry="never",
                effect="none",
                details={"output_id": output_id, "media_type": artifact.media_type},
            )
        payload = self._read_exact(artifact, context)
        try:
            return parse_metric_json(payload)
        except MetricJsonError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "Metric output is not strict UTF-8 I-JSON.",
                context=context,
                retry="never",
                effect="none",
                details={"output_id": output_id, "reason": str(error)},
            ) from error

    def _observation(
        self,
        run: Run,
        attempt: ExecutionAttempt,
        artifact: ArtifactRef,
        *,
        output_id: str,
        selector: str,
        value: Numeric,
        index: int | None,
        recorded_at: datetime,
        identity_seed: str | None,
    ) -> Observation:
        return Observation(
            schema_version=1,
            id=self._identity(
                f"observation:{output_id}:{selector}:{index}", identity_seed
            ),
            run=run.exact_ref(),
            output=SpecificationMemberRef(
                owner=run.exact_ref(), kind="output", member_id=output_id
            ),
            quantity=selector,
            value=as_evidence_value(value),
            unit=None,
            uncertainty=None,
            context=None if index is None else {"step": index},
            method=f"Read top-level JSON member {selector!r} from exact artifact bytes.",
            source_attempt=attempt.exact_ref(),
            source_artifact=artifact.exact_ref(),
            derived_from=(),
            limitations=(),
            recorded_at=recorded_at,
        )

    def _identity(self, label: str, seed: str | None) -> str:
        if seed is None:
            return str(self._uuid_factory())
        return _stable_uuid4(seed, label)


def _check_values(
    check: ValidationCheck,
    selected: JsonValue,
) -> tuple[Numeric, ...]:
    if isinstance(check, (ScalarRangeCheck, NumericalComparisonCheck)):
        return (numeric_scalar(selected),)
    if isinstance(check, FiniteValuesCheck):
        return numeric_values(selected)
    if isinstance(check, (MonotonicSequenceCheck, ConvergenceOrderRangeCheck)):
        values = numeric_sequence(selected)
        if isinstance(check, MonotonicSequenceCheck) and len(values) < 2:
            raise MetricValueError("a monotonic sequence requires at least two values")
        return values
    raise TypeError(f"unsupported metric check type: {type(check).__name__}")


def _evaluate_metric_check(
    check: ValidationCheck,
    values: Sequence[Numeric],
) -> tuple[bool, EvidenceValue, str, ValidationTolerance | None]:
    if isinstance(check, ScalarRangeCheck):
        actual = values[0]
        return (
            in_inclusive_range(actual, minimum=check.minimum, maximum=check.maximum),
            as_evidence_value(actual),
            "Apply inclusive lower and upper scalar bounds.",
            None,
        )
    if isinstance(check, NumericalComparisonCheck):
        actual = values[0]
        return (
            numerically_close(
                actual,
                check.reference_value,
                absolute_tolerance=check.absolute_tolerance,
                relative_tolerance=check.relative_tolerance,
            ),
            as_evidence_value(actual),
            "Apply abs(actual-reference) <= atol + rtol*abs(reference).",
            ValidationTolerance(
                absolute=check.absolute_tolerance,
                relative=check.relative_tolerance,
            ),
        )
    if isinstance(check, FiniteValuesCheck):
        return True, True, "Require every selected JSON number to be finite.", None
    if isinstance(check, MonotonicSequenceCheck):
        passed = monotonic(values, check.direction)
        return (
            passed,
            passed,
            f"Compare each adjacent pair using {check.direction!r} ordering.",
            None,
        )
    if isinstance(check, ConvergenceOrderRangeCheck):
        passed = all(
            in_inclusive_range(value, minimum=check.minimum, maximum=check.maximum)
            for value in values
        )
        decisive = next(
            (
                value
                for value in values
                if not in_inclusive_range(
                    value, minimum=check.minimum, maximum=check.maximum
                )
            ),
            values[-1],
        )
        return (
            passed,
            as_evidence_value(decisive),
            "Require every observed order to lie within inclusive bounds.",
            None,
        )
    raise TypeError(f"unsupported metric check type: {type(check).__name__}")


def _condition(check: ValidationCheck) -> str:
    if isinstance(check, ArtifactExistsCheck):
        return f"Declared output {check.output_id!r} exists in the attempt inventory."
    if isinstance(check, ChecksumMatchesCheck):
        return f"SHA-256 equals {check.expected_digest}."
    if isinstance(check, ScalarRangeCheck):
        bounds = []
        if check.minimum is not None:
            bounds.append(f"value >= {_number(check.minimum)}")
        if check.maximum is not None:
            bounds.append(f"value <= {_number(check.maximum)}")
        return " and ".join(bounds)
    if isinstance(check, NumericalComparisonCheck):
        return (
            f"abs(value - {_number(check.reference_value)}) <= "
            f"{_number(check.absolute_tolerance)} + {_number(check.relative_tolerance)} * "
            f"abs({_number(check.reference_value)})."
        )
    if isinstance(check, FiniteValuesCheck):
        return "Every selected numeric value is finite."
    if isinstance(check, ExpectedExitStatusCheck):
        return f"Process exit status equals {check.expected_status}."
    if isinstance(check, MonotonicSequenceCheck):
        return f"Selected values are {check.direction}."
    if isinstance(check, ConvergenceOrderRangeCheck):
        return f"Every selected order is in [{_number(check.minimum)}, {_number(check.maximum)}]."
    raise TypeError(f"unsupported validation check type: {type(check).__name__}")


def _number(value: Numeric) -> str:
    """Canonical numbers keep validation narrative stable after record reload."""
    return canonical_bytes(value).decode("utf-8")


def _process_limitation(attempt: ExecutionAttempt) -> str:
    reason = (
        attempt.termination.kind if attempt.termination is not None else attempt.state
    )
    return (
        "Metric evidence was not evaluated because the source attempt did not "
        f"succeed ({reason})."
    )


def _stable_uuid4(seed: str, label: str) -> str:
    """Create a replay-stable UUID with RFC 4122 version/variant bits."""
    import hashlib

    raw = bytearray(hashlib.sha256(f"{seed}\0{label}".encode()).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


__all__ = ["ValidationBatch", "ValidationEngine"]

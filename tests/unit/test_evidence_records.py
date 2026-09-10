"""Tests for atomic evidence records and their resolved graph invariants.

Compact schema sketches used by this module:

- ArtifactRef has no parent, may supersede only an ArtifactRef, and has no
  ordered collections.
- Observation has exact Run, output-member, finalized-attempt, and artifact
  parents; it may supersede/derive from Observations; ``derived_from`` and
  ``limitations`` preserve declared order.
- ValidationResult has an exact Run and check-member parent, may supersede only
  the same Run/check result, and preserves finding, evidence, and limitation
  order.
- Comparison contains at least two ordered Run/manifest inputs, may supersede
  only a Comparison over the same Runs, and preserves compatibility, changed
  variable, observed-difference, criterion, and limitation order.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    ArtifactRef,
    ChangedVariable,
    ComparedValue,
    Comparison,
    ComparisonInput,
    CompatibilityFinding,
    ExecutionAttempt,
    Observation,
    ObservedDifference,
    RecordRef,
    Run,
    ScientificFinding,
    SpecificationMemberRef,
    ValidationResult,
    ValidationTolerance,
    canonical_digest,
    validate_artifact_supersession,
    validate_comparison,
    validate_observation_provenance,
    validate_validation_result,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_execution_attempts import _execution_context

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = {
    ArtifactRef: REPOSITORY_ROOT / "schemas" / "artifact-ref-v1.schema.json",
    Observation: REPOSITORY_ROOT / "schemas" / "observation-v1.schema.json",
    ValidationResult: REPOSITORY_ROOT / "schemas" / "validation-result-v1.schema.json",
    Comparison: REPOSITORY_ROOT / "schemas" / "comparison-v1.schema.json",
}
RECORDED_AT = DOMAIN_TEST_VALUES.utc_timestamp


def _uuid(suffix: int) -> str:
    return f"00000000-0000-4000-8000-{suffix:012d}"


def _record_ref(kind: str, suffix: int, digit: str = "0") -> RecordRef:
    return RecordRef.model_validate(
        {
            "kind": kind,
            "id": _uuid(suffix),
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": "sha256:" + digit * 64,
        }
    )


def _run(*, ordinal: int, parameter: float) -> Run:
    data = {
        "schema_version": 1,
        "id": DOMAIN_TEST_VALUES.run_ids[ordinal - 1],
        "plan_id": DOMAIN_TEST_VALUES.run_plan_ids[ordinal - 1],
        "project_spec": {
            "kind": "project",
            "project_uid": DOMAIN_TEST_VALUES.project_uid,
            "project_id": "project-1",
            "revision": 1,
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": "sha256:" + "0" * 64,
        },
        "study_spec": {
            "kind": "study",
            "project_uid": DOMAIN_TEST_VALUES.project_uid,
            "study_id": "study-1",
            "revision": 1,
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": "sha256:" + "1" * 64,
        },
        "experiment_spec": {
            "kind": "experiment",
            "project_uid": DOMAIN_TEST_VALUES.project_uid,
            "study_id": "study-1",
            "experiment_id": "experiment-1",
            "revision": 1,
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": "sha256:" + "2" * 64,
        },
        "parameters": [{"id": "step-size", "value": parameter}],
        "inputs": [],
        "determinism": {
            "mode": "deterministic",
            "seeds": [],
            "expectation": "Repeated execution has the same outputs.",
            "variability_sources": [],
        },
        "execution": {
            "kind": "argv",
            "argv": ["python", "solve.py"],
            "working_directory": ".",
            "environment": [],
        },
        "resources": {
            "cpu_cores": 1,
            "gpu_count": 0,
            "memory_mb": 512,
            "wall_time_seconds": 60,
            "scientifically_relevant": [],
        },
        "value_origins": [
            {
                "category": "parameter",
                "name": "step-size",
                "source": "run-override",
            },
            {"category": "execution", "name": "kind", "source": "experiment"},
            {"category": "execution", "name": "argv", "source": "experiment"},
            {
                "category": "execution",
                "name": "working_directory",
                "source": "experiment",
            },
            {
                "category": "resource",
                "name": "cpu_cores",
                "source": "experiment",
            },
            {
                "category": "resource",
                "name": "gpu_count",
                "source": "experiment",
            },
            {
                "category": "resource",
                "name": "memory_mb",
                "source": "experiment",
            },
            {
                "category": "resource",
                "name": "wall_time_seconds",
                "source": "experiment",
            },
            {
                "category": "resource",
                "name": "scientifically_relevant",
                "source": "experiment",
            },
        ],
        "code_identity": {
            "repository": ".",
            "revision": "0123456789abcdef0123456789abcdef01234567",
            "dirty": False,
        },
        "dependency_identities": [
            {
                "id": "python-environment",
                "identity": {"kind": "lockfile-sha256", "value": "lock-digest"},
            }
        ],
        "environment_identities": [
            {
                "id": "python",
                "identity": {"kind": "interpreter", "value": "CPython 3.11"},
            }
        ],
        "site_profile": None,
        "expected_outputs": [
            {
                "id": "result",
                "description": "Computed result",
                "kind": "metric",
                "path": "results/result.json",
                "owning_backend": "dvc",
                "observed_variable_ids": [],
            }
        ],
        "validation_checks": [
            {
                "kind": "scalar-range",
                "id": "result-range",
                "description": "Result lies in its expected range.",
                "required_for_acceptance": True,
                "output_id": "result",
                "selector": "value",
                "minimum": 0.0,
                "maximum": 2.0,
            }
        ],
        "frozen_at": RECORDED_AT - timedelta(minutes=1),
    }
    experiment_reference = data["experiment_spec"]
    origins = data["value_origins"]
    assert isinstance(origins, list)
    data["value_origins"] = [
        {
            **origin,
            "field_path": f"/{origin['category']}/{origin['name']}",
            "explicit": True,
            **(
                {
                    "request_id": "00000000-0000-4000-8000-000000000091",
                    "request_idempotency_key": "evidence-record-test-request",
                }
                if origin["source"] == "run-override"
                else {"source_reference": experiment_reference}
            ),
        }
        for origin in origins
    ]
    return Run.model_validate(data)


def _artifact(*, ordinal: int, role: str = "output") -> ArtifactRef:
    artifact_ids = (
        DOMAIN_TEST_VALUES.artifact_ids["result"],
        _uuid(43),
    )
    return ArtifactRef(
        schema_version=1,
        id=artifact_ids[ordinal - 1],
        uri=f"dvc://cache/result-{ordinal}.json",
        content_digest="sha256:" + str(ordinal) * 64,
        size_bytes=12,
        media_type="application/json",
        role=role,
        owning_backend="dvc",
    )


def _successful_attempt(
    run: Run, artifact: ArtifactRef, *, ordinal: int
) -> ExecutionAttempt:
    attempt = ExecutionAttempt.stage(
        attempt_id=DOMAIN_TEST_VALUES.attempt_ids[ordinal - 1],
        run=run,
        ordinal=1,
        purpose="initial",
        executor={"kind": "local", "name": "subprocess", "version": "3.11"},
        assigned_resources=run.resources,
        occurred_at=RECORDED_AT,
        idempotency_key=f"attempt-{ordinal}:staged",
    )
    submitted = attempt.transition(
        "submitted",
        occurred_at=RECORDED_AT + timedelta(seconds=1),
        idempotency_key=f"attempt-{ordinal}:submitted",
    )
    running = submitted.transition(
        "running",
        occurred_at=RECORDED_AT + timedelta(seconds=2),
        idempotency_key=f"attempt-{ordinal}:running",
    )
    return running.transition(
        "succeeded",
        occurred_at=RECORDED_AT + timedelta(seconds=3),
        idempotency_key=f"attempt-{ordinal}:succeeded",
        exit_status=0,
        artifacts=(artifact,),
        execution_context=_execution_context(
            captured_at=RECORDED_AT + timedelta(seconds=3)
        ),
    )


def _output_member(run: Run) -> SpecificationMemberRef:
    return SpecificationMemberRef(
        owner=run.exact_ref(),
        kind="output",
        member_id="result",
    )


def _check_member(run: Run, member_id: str = "result-range") -> SpecificationMemberRef:
    return SpecificationMemberRef(
        owner=run.exact_ref(),
        kind="validation-check",
        member_id=member_id,
    )


def _observation(
    run: Run,
    attempt: ExecutionAttempt,
    artifact: ArtifactRef,
    *,
    ordinal: int,
    value: float,
) -> Observation:
    return Observation(
        schema_version=1,
        id=_uuid(60 + ordinal),
        run=run.exact_ref(),
        output=_output_member(run),
        quantity="computed-result",
        value=value,
        unit="dimensionless",
        uncertainty={"kind": "absolute", "value": 0.01, "unit": "dimensionless"},
        context={"step": ordinal, "case": f"case-{ordinal}"},
        method="Read selector 'value' from the JSON result.",
        source_attempt=attempt.exact_ref(),
        source_artifact=artifact.exact_ref(),
        derived_from=(),
        limitations=("Fixture precision is intentionally small.",),
        recorded_at=RECORDED_AT + timedelta(seconds=4),
    )


def _validation_result(
    run: Run, observation: Observation, *, ordinal: int
) -> ValidationResult:
    return ValidationResult(
        schema_version=1,
        id=_uuid(70 + ordinal),
        run=run.exact_ref(),
        check=_check_member(run),
        condition="0.0 <= result <= 2.0",
        findings=(
            ScientificFinding(
                id="result-in-range",
                severity="error",
                status="passed",
                observed_value=observation.value,
                expected_condition="The result is between 0.0 and 2.0.",
                evidence=(observation.exact_ref(),),
                method="Inclusive scalar range comparison.",
                tolerance=ValidationTolerance(absolute=0.01),
                limitations=(),
            ),
        ),
        limitations=(),
        evaluated_at=RECORDED_AT + timedelta(seconds=5),
    )


def _comparison(
    first_run: Run,
    second_run: Run,
    first_observation: Observation,
    second_observation: Observation,
    *,
    supersedes: RecordRef | None = None,
) -> Comparison:
    inputs = (
        ComparisonInput(
            id="baseline",
            run=first_run.exact_ref(),
            evidence_manifest=_record_ref("run-evidence-manifest", 80, "8"),
        ),
        ComparisonInput(
            id="candidate",
            run=second_run.exact_ref(),
            evidence_manifest=_record_ref("run-evidence-manifest", 81, "9"),
        ),
    )
    return Comparison(
        schema_version=1,
        id=_uuid(82 if supersedes is None else 83),
        inputs=inputs,
        compatibility_findings=(
            CompatibilityFinding(
                id="same-environment",
                dimension="environment",
                severity="warning",
                status="passed",
                observed_value=True,
                expected_condition="The interpreter and dependency identities match.",
                evidence=(first_run.exact_ref(), second_run.exact_ref()),
                method="Compare frozen environment identities.",
                limitations=(),
            ),
        ),
        changed_variables=(
            ChangedVariable(
                id="step-size",
                description="The numerical step size differs.",
                values=(
                    ComparedValue(
                        input_id="baseline",
                        member=SpecificationMemberRef(
                            owner=first_run.exact_ref(),
                            kind="parameter",
                            member_id="step-size",
                        ),
                        value=first_run.parameters[0].value,
                    ),
                    ComparedValue(
                        input_id="candidate",
                        member=SpecificationMemberRef(
                            owner=second_run.exact_ref(),
                            kind="parameter",
                            member_id="step-size",
                        ),
                        value=second_run.parameters[0].value,
                    ),
                ),
            ),
        ),
        observed_differences=(
            ObservedDifference(
                id="result-difference",
                quantity="computed-result",
                observations=(
                    first_observation.exact_ref(),
                    second_observation.exact_ref(),
                ),
                description="The candidate result differs from the baseline.",
                magnitude=abs(second_observation.value - first_observation.value),
                unit="dimensionless",
            ),
        ),
        interpretation_criteria=(
            "Interpret the difference only when environment compatibility passes.",
        ),
        limitations=("This fixture compares two points only.",),
        compared_at=RECORDED_AT + timedelta(seconds=6),
        supersedes=supersedes,
    )


def test_artifact_completion_supports_exact_transfer_provenance() -> None:
    original = _artifact(ordinal=1)
    transferred = ArtifactRef(
        **{
            **original.model_dump(mode="python"),
            "id": _uuid(44),
            "uri": "dvc://archive/result.json",
            "supersedes": original.exact_ref(),
        }
    )

    assert transferred.supersedes == original.exact_ref()
    assert transferred.exact_ref().digest == canonical_digest(transferred)
    validate_artifact_supersession(transferred, original)
    with pytest.raises(ValidationError, match="cannot supersede itself"):
        ArtifactRef.model_validate(
            {**original.model_dump(mode="python"), "supersedes": original.exact_ref()}
        )
    with pytest.raises(ValidationError, match="must reference an ArtifactRef"):
        ArtifactRef.model_validate(
            {
                **original.model_dump(mode="python"),
                "id": _uuid(45),
                "supersedes": _record_ref("observation", 60),
            }
        )


def test_all_supersession_fields_reject_the_wrong_record_kind() -> None:
    run = _run(ordinal=1, parameter=0.1)
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    observation = _observation(run, attempt, artifact, ordinal=1, value=1.0)
    result = _validation_result(run, observation, ordinal=1)
    other_run = _run(ordinal=2, parameter=0.05)
    other_artifact = _artifact(ordinal=2)
    other_attempt = _successful_attempt(other_run, other_artifact, ordinal=2)
    other_observation = _observation(
        other_run,
        other_attempt,
        other_artifact,
        ordinal=2,
        value=1.1,
    )
    comparison = _comparison(run, other_run, observation, other_observation)

    cases = (
        (ArtifactRef, artifact, "observation"),
        (Observation, observation, "comparison"),
        (ValidationResult, result, "observation"),
        (Comparison, comparison, "validation-result"),
    )
    for model, record, wrong_kind in cases:
        data = record.model_dump(mode="python")
        data["supersedes"] = _record_ref(wrong_kind, 90)
        with pytest.raises(ValidationError, match="supersede|supersedes"):
            model.model_validate(data)


def test_observation_is_immutable_citable_and_has_resolved_provenance() -> None:
    run = _run(ordinal=1, parameter=0.1)
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    observation = _observation(run, attempt, artifact, ordinal=1, value=1.0)

    validate_observation_provenance(
        run,
        observation,
        attempts=(attempt,),
        artifacts=(artifact,),
    )
    assert observation.exact_ref().kind == "observation"
    assert Observation.model_validate_json(observation.model_dump_json()) == observation
    with pytest.raises(ValidationError, match="Instance is frozen"):
        observation.value = 2.0


def test_observation_rejects_absent_incompatible_or_wrong_run_sources() -> None:
    run = _run(ordinal=1, parameter=0.1)
    other_run = _run(ordinal=2, parameter=0.05)
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    observation = _observation(run, attempt, artifact, ordinal=1, value=1.0)

    with pytest.raises(ValueError, match="source artifact is absent"):
        validate_observation_provenance(
            run,
            observation,
            attempts=(attempt,),
            artifacts=(),
        )

    diagnostic = _artifact(ordinal=2, role="diagnostic")
    diagnostic_attempt = _successful_attempt(run, diagnostic, ordinal=2)
    diagnostic_observation = _observation(
        run,
        diagnostic_attempt,
        diagnostic,
        ordinal=2,
        value=1.0,
    )
    with pytest.raises(ValueError, match="must have the output role"):
        validate_observation_provenance(
            run,
            diagnostic_observation,
            attempts=(diagnostic_attempt,),
            artifacts=(diagnostic,),
        )

    other_artifact = _artifact(ordinal=2)
    other_attempt = _successful_attempt(other_run, other_artifact, ordinal=2)
    wrong_attempt = observation.model_copy(
        update={"source_attempt": other_attempt.exact_ref()}
    )
    with pytest.raises(ValueError, match="belongs to the wrong Run"):
        validate_observation_provenance(
            run,
            wrong_attempt,
            attempts=(other_attempt,),
            artifacts=(artifact,),
        )


@pytest.mark.parametrize("status", ["passed", "failed"])
def test_findings_require_observed_values_and_exact_evidence(status: str) -> None:
    with pytest.raises(ValidationError, match="requires an observed value"):
        ScientificFinding(
            id="finding",
            severity="error",
            status=status,
            observed_value=None,
            expected_condition="A condition was evaluated.",
            evidence=(_record_ref("observation", 61),),
            method="A deterministic method.",
            limitations=(),
        )


def test_unavailable_findings_preserve_the_reason_without_false_observation() -> None:
    finding = ScientificFinding(
        id="missing-source",
        severity="warning",
        status="unavailable",
        observed_value=None,
        expected_condition="The source is available.",
        evidence=(),
        method="Attempt to resolve the declared source.",
        limitations=("The source artifact was unavailable.",),
    )

    assert finding.status == "unavailable"
    with pytest.raises(ValidationError, match="explicit limitation"):
        ScientificFinding.model_validate(
            {**finding.model_dump(mode="python"), "limitations": ()}
        )


def test_validation_result_resolves_check_evidence_and_correction_scope() -> None:
    run = _run(ordinal=1, parameter=0.1)
    artifact = _artifact(ordinal=1)
    attempt = _successful_attempt(run, artifact, ordinal=1)
    observation = _observation(run, attempt, artifact, ordinal=1, value=1.0)
    result = _validation_result(run, observation, ordinal=1)

    validate_validation_result(
        run,
        result,
        evidence_records=(observation,),
    )
    assert result.exact_ref().kind == "validation-result"

    outside_check = ValidationResult.model_validate(
        {
            **result.model_dump(mode="python"),
            "id": _uuid(74),
            "check": _check_member(run, "not-declared"),
        }
    )
    with pytest.raises(ValueError, match="outside the frozen Run"):
        validate_validation_result(
            run,
            outside_check,
            evidence_records=(observation,),
        )

    other_run = _run(ordinal=2, parameter=0.05)
    other_artifact = _artifact(ordinal=2)
    other_attempt = _successful_attempt(other_run, other_artifact, ordinal=2)
    other_observation = _observation(
        other_run,
        other_attempt,
        other_artifact,
        ordinal=2,
        value=1.1,
    )
    wrong_evidence = ValidationResult.model_validate(
        {
            **result.model_dump(mode="python"),
            "id": _uuid(75),
            "findings": [
                {
                    **result.findings[0].model_dump(mode="python"),
                    "evidence": [other_observation.exact_ref()],
                }
            ],
        }
    )
    with pytest.raises(ValueError, match="evidence belongs to the wrong Run"):
        validate_validation_result(
            run,
            wrong_evidence,
            evidence_records=(other_observation,),
        )


def test_comparison_resolves_runs_changed_values_and_observations() -> None:
    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    comparison = _comparison(
        first_run,
        second_run,
        first_observation,
        second_observation,
    )

    validate_comparison(
        comparison,
        runs=(first_run, second_run),
        observations=(first_observation, second_observation),
    )
    assert comparison.exact_ref().kind == "comparison"


def test_comparison_rejects_wrong_run_members_and_incomplete_observation_sets() -> None:
    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    comparison = _comparison(
        first_run,
        second_run,
        first_observation,
        second_observation,
    )

    wrong_member = comparison.model_copy(
        update={
            "changed_variables": (
                comparison.changed_variables[0].model_copy(
                    update={
                        "values": (
                            comparison.changed_variables[0]
                            .values[0]
                            .model_copy(
                                update={
                                    "member": comparison.changed_variables[0]
                                    .values[1]
                                    .member
                                }
                            ),
                            comparison.changed_variables[0].values[1],
                        )
                    }
                ),
            )
        }
    )
    with pytest.raises(ValueError, match="belongs to the wrong Run"):
        validate_comparison(
            wrong_member,
            runs=(first_run, second_run),
            observations=(first_observation, second_observation),
        )

    wrong_value = comparison.model_copy(
        update={
            "changed_variables": (
                comparison.changed_variables[0].model_copy(
                    update={
                        "values": (
                            comparison.changed_variables[0]
                            .values[0]
                            .model_copy(update={"value": 0.2}),
                            comparison.changed_variables[0].values[1],
                        )
                    }
                ),
            )
        }
    )
    with pytest.raises(ValueError, match="does not match its frozen Run"):
        validate_comparison(
            wrong_value,
            runs=(first_run, second_run),
            observations=(first_observation, second_observation),
        )

    repeated_run_observation = Observation.model_validate(
        {
            **first_observation.model_dump(mode="python"),
            "id": _uuid(64),
            "value": 1.01,
        }
    )
    incomplete = comparison.model_copy(
        update={
            "observed_differences": (
                comparison.observed_differences[0].model_copy(
                    update={
                        "observations": (
                            first_observation.exact_ref(),
                            repeated_run_observation.exact_ref(),
                        )
                    }
                ),
            )
        }
    )
    with pytest.raises(ValueError, match="cover every compared Run"):
        validate_comparison(
            incomplete,
            runs=(first_run, second_run),
            observations=(first_observation, repeated_run_observation),
        )


def test_comparison_rejects_duplicate_or_insufficient_inputs() -> None:
    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    comparison = _comparison(
        first_run,
        second_run,
        first_observation,
        second_observation,
    )
    data = comparison.model_dump(mode="python")
    data["inputs"] = data["inputs"][:1]
    with pytest.raises(ValidationError):
        Comparison.model_validate(data)

    duplicate = comparison.inputs[1].model_copy(update={"run": first_run.exact_ref()})
    data = comparison.model_dump(mode="python")
    data["inputs"] = (comparison.inputs[0], duplicate)
    with pytest.raises(ValidationError, match="duplicate Comparison Run inputs"):
        Comparison.model_validate(data)


@pytest.mark.parametrize(("model", "schema_path"), SCHEMAS.items())
def test_atomic_records_round_trip_are_citable_and_match_committed_schemas(
    model: type, schema_path: Path
) -> None:
    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    records = {
        ArtifactRef: first_artifact,
        Observation: first_observation,
        ValidationResult: _validation_result(first_run, first_observation, ordinal=1),
        Comparison: _comparison(
            first_run,
            second_run,
            first_observation,
            second_observation,
        ),
    }
    record = records[model]

    assert model.model_validate_json(record.model_dump_json()) == record
    assert record.exact_ref().digest == canonical_digest(record)
    with pytest.raises(ValidationError, match="Instance is frozen"):
        record.id = _uuid(99)
    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert committed_schema == model.model_json_schema()


@pytest.mark.parametrize("model", SCHEMAS)
def test_atomic_records_reject_unsupported_schema_versions(model: type) -> None:
    first_run = _run(ordinal=1, parameter=0.1)
    second_run = _run(ordinal=2, parameter=0.05)
    first_artifact = _artifact(ordinal=1)
    second_artifact = _artifact(ordinal=2)
    first_attempt = _successful_attempt(first_run, first_artifact, ordinal=1)
    second_attempt = _successful_attempt(second_run, second_artifact, ordinal=2)
    first_observation = _observation(
        first_run,
        first_attempt,
        first_artifact,
        ordinal=1,
        value=1.0,
    )
    second_observation = _observation(
        second_run,
        second_attempt,
        second_artifact,
        ordinal=2,
        value=1.1,
    )
    records = {
        ArtifactRef: first_artifact,
        Observation: first_observation,
        ValidationResult: _validation_result(first_run, first_observation, ordinal=1),
        Comparison: _comparison(
            first_run,
            second_run,
            first_observation,
            second_observation,
        ),
    }
    data = records[model].model_dump(mode="python")
    data["schema_version"] = 2

    with pytest.raises(ValidationError):
        model.model_validate(data)

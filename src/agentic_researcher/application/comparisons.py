"""Recoverable, transport-neutral comparisons of two exact evidence graphs."""

import math
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from pydantic import TypeAdapter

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
    RunEvidenceManifest,
    SpecificationMemberRef,
    ValidationResult,
    canonical_bytes,
    canonical_digest,
    validate_comparison,
    validate_run_evidence_manifest,
)
from agentic_researcher.ports.comparisons import (
    NativeComparisonEvidence,
    RunComparisonPort,
)
from agentic_researcher.ports.errors import FrameworkFailure, framework_failure
from agentic_researcher.ports.repositories import (
    IdempotencyRepository,
    ImmutableRecordRepository,
)


@dataclass(frozen=True, slots=True)
class ComparisonSelection:
    run: RecordRef
    manifest: RecordRef
    attempt: RecordRef


@dataclass(frozen=True, slots=True)
class ComparisonResult:
    comparison: RecordRef
    manifests: tuple[RecordRef, RecordRef]


@dataclass(frozen=True, slots=True)
class _Graph:
    run: Run
    manifest: RunEvidenceManifest
    attempt: ExecutionAttempt
    attempts: tuple[ExecutionAttempt, ...]
    observations: tuple[Observation, ...]
    results: tuple[ValidationResult, ...]
    comparisons: tuple[Comparison, ...]
    artifacts: tuple[ArtifactRef, ...]


def _stable_id(seed, label):
    digest = canonical_digest((seed, label)).removeprefix("sha256:")
    return str(uuid.UUID(hex=digest[:32], version=4))


def _variable_id(kind, member_id):
    value = f"{kind}-{member_id}"
    if len(value) <= 63:
        return value
    # Valid authored member IDs can already occupy all 63 slug characters.
    digest = canonical_digest((kind, member_id)).removeprefix("sha256:")
    return f"{kind}-{digest[:32]}"


def _refs(records):
    return tuple(
        sorted(
            {item.exact_ref() for item in records},
            key=lambda ref: (ref.kind, ref.id, ref.digest),
        )
    )


class RunComparisonApplication:
    """Publish one Comparison and two append-only successor manifests.

    Native queries are supporting provenance. The injected common validator
    creates scientific records from exact verified output bytes. This service
    has no DVC, transport, queue, or retention implementation dependency.
    """

    def __init__(
        self,
        *,
        records: ImmutableRecordRepository,
        operations: IdempotencyRepository,
        queries: RunComparisonPort,
        validator,
        clock=None,
    ):
        self._records, self._operations = records, operations
        self._queries, self._validator = queries, validator
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _failure(code, message, context, *, effect="none"):
        return framework_failure(
            code, message, context=context, retry="after-change", effect=effect
        )

    def compare_runs(
        self, left: ComparisonSelection, right: ComparisonSelection, *, context
    ) -> ComparisonResult:
        if context.idempotency_key is None or context.reconciliation_operation is None:
            raise self._failure(
                "input.invalid",
                "Comparison needs an idempotency key and reconciliation operation.",
                context,
            )
        if left.run == right.run:
            raise self._failure(
                "input.invalid", "Comparison requires two distinct exact Runs.", context
            )
        digest = canonical_digest(
            {
                "protocol": "run-comparison-v1",
                "operation": context.operation,
                "idempotency_key": context.idempotency_key,
                "left": asdict(left),
                "right": asdict(right),
            }
        )
        reservation = self._operations.reserve(digest, context=context)
        try:
            if reservation.state == "completed":
                return self._result(reservation, context)
            graphs = tuple(
                self._load(selection, context) for selection in (left, right)
            )
            self._compatible_scope(graphs, context)
            stamp = reservation.payload_for("comparison.started")
            if stamp is None:
                compared_at = max(
                    self._clock(), *(graph.manifest.created_at for graph in graphs)
                )
                reservation = self._operations.record_step(
                    reservation,
                    "comparison.started",
                    payload=compared_at.isoformat(),
                    context=context,
                )
            else:
                compared_at = datetime.fromisoformat(stamp)
            evidence = tuple(
                self._queries.retrieve(graph.run, graph.attempt, context=context)
                for graph in graphs
            )
            native_payload = reservation.payload_for("native.verified")
            if native_payload is None:
                native = self._queries.compare_evidence(*evidence, context=context)
                native = NativeComparisonEvidence(
                    tuple(query for item in evidence for query in item.queries)
                    + native.queries,
                    native.limitations,
                )
                reservation = self._operations.record_step(
                    reservation,
                    "native.verified",
                    payload=canonical_bytes(asdict(native)).decode(),
                    context=context,
                )
            else:
                native = TypeAdapter(NativeComparisonEvidence).validate_json(
                    native_payload
                )
            batches = tuple(
                self._validator.evaluate(
                    graph.run,
                    graph.attempt,
                    output_artifacts=dict(item.outputs),
                    context=context,
                    evaluated_at=compared_at,
                    identity_seed=f"{digest}:comparison:{index}",
                )
                for index, (graph, item) in enumerate(
                    zip(graphs, evidence, strict=True)
                )
            )
            comparison = self._comparison(
                graphs, batches, native, digest, compared_at, context
            )
            validate_comparison(
                comparison,
                runs=tuple(graph.run for graph in graphs),
                observations=tuple(
                    item for batch in batches for item in batch.observations
                ),
                evidence_records=tuple(
                    record
                    for graph in graphs
                    for record in (graph.manifest, *graph.attempts, *graph.artifacts)
                )
                + tuple(item for batch in batches for item in batch.results),
            )
            # Intent precedes immutable publication. Retry uses stable IDs/time
            # and the saved native provenance, including diagnostic locators.
            if "publication.started" not in reservation.completed_steps:
                reservation = self._operations.record_step(
                    reservation, "publication.started", context=context
                )
            for batch in batches:
                for record in (*batch.observations, *batch.results):
                    self._records.create(record, context=context)
            comparison_ref = self._records.create(comparison, context=context)
            manifests = []
            for index, (graph, batch) in enumerate(zip(graphs, batches, strict=True)):
                observations = graph.observations + batch.observations
                results = graph.results + batch.results
                comparisons = graph.comparisons + (comparison,)
                manifest = RunEvidenceManifest(
                    schema_version=1,
                    id=_stable_id(digest, f"manifest-{index}"),
                    run=graph.run.exact_ref(),
                    predecessor=graph.manifest.exact_ref(),
                    attempts=graph.manifest.attempts,
                    observations=_refs(observations),
                    validation_results=_refs(results),
                    comparisons=_refs(comparisons),
                    artifacts=graph.manifest.artifacts,
                    created_at=compared_at,
                )
                validate_run_evidence_manifest(
                    graph.run,
                    manifest,
                    attempts=graph.attempts,
                    observations=observations,
                    validation_results=results,
                    comparisons=comparisons,
                    artifacts=graph.artifacts,
                    predecessor=graph.manifest,
                )
                ref = self._records.create(manifest, context=context)
                manifests.append(ref)
                reservation = self._operations.record_step(
                    reservation,
                    f"manifest.{index}",
                    payload=ref.model_dump_json(),
                    context=context,
                )
            self._operations.complete(reservation, comparison_ref, context=context)
            return ComparisonResult(comparison_ref, tuple(manifests))
        except FrameworkFailure as error:
            saved = self._saved_reservation(reservation, context)
            if (
                saved is not None
                and "publication.started" in saved.completed_steps
                and saved.state != "completed"
                and error.error.error.effect in {"none", "complete"}
            ):
                raise framework_failure(
                    error.code,
                    str(error),
                    context=context,
                    retry=error.error.error.retry,
                    effect="partial",
                    details=error.error.error.details,
                ) from error
            raise
        except (ValueError, OSError, TypeError) as error:
            saved = self._saved_reservation(reservation, context)
            effect = (
                "partial"
                if saved is not None and "publication.started" in saved.completed_steps
                else "none"
            )
            raise self._failure(
                "integrity.corrupt-record"
                if isinstance(error, ValueError)
                else "internal.unexpected",
                str(error),
                context,
                effect=effect,
            ) from error

    def verify_runs(
        self, left: ComparisonSelection, right: ComparisonSelection, *, context
    ) -> NativeComparisonEvidence:
        """Verify exact selections, artifact bytes, and native projections read-only."""
        if left.run == right.run:
            raise self._failure(
                "input.invalid", "Comparison requires two distinct exact Runs.", context
            )
        graphs = tuple(self._load(selection, context) for selection in (left, right))
        self._compatible_scope(graphs, context)
        evidence = tuple(
            self._queries.retrieve(graph.run, graph.attempt, context=context)
            for graph in graphs
        )
        native = self._queries.compare_evidence(*evidence, context=context)
        verified = NativeComparisonEvidence(
            tuple(query for item in evidence for query in item.queries)
            + native.queries,
            native.limitations,
        )
        compared_at = max(
            self._clock(), *(graph.manifest.created_at for graph in graphs)
        )
        batches = tuple(
            self._validator.evaluate(
                graph.run,
                graph.attempt,
                output_artifacts=dict(item.outputs),
                context=context,
                evaluated_at=compared_at,
                identity_seed=f"preview:{index}:{selection.run.digest}",
            )
            for index, (graph, item, selection) in enumerate(
                zip(graphs, evidence, (left, right), strict=True)
            )
        )
        self._comparison(
            graphs,
            batches,
            verified,
            canonical_digest(("comparison-preview-v1", asdict(left), asdict(right))),
            compared_at,
            context,
        )
        return verified

    def _saved_reservation(self, reservation, context):
        try:
            return self._operations.read(context=context) or reservation
        except FrameworkFailure:
            # A second journal failure must not mask the original failure or
            # erase publication intent already known to this invocation.
            return reservation

    def _result(self, reservation, context):
        comparison = self._records.read(reservation.result, Comparison, context=context)
        refs = tuple(
            RecordRef.model_validate_json(reservation.payload_for(f"manifest.{index}"))
            for index in range(2)
        )
        for ref in refs:
            manifest = self._records.read(ref, RunEvidenceManifest, context=context)
            if comparison.exact_ref() not in manifest.comparisons:
                raise self._failure(
                    "integrity.corrupt-record",
                    "Completed comparison is absent from its successor manifest.",
                    context,
                )
        return ComparisonResult(comparison.exact_ref(), refs)

    def _load(self, selection, context):
        for ref, kind in (
            (selection.run, "run"),
            (selection.manifest, "run-evidence-manifest"),
            (selection.attempt, "execution-attempt"),
        ):
            if ref.kind != kind:
                raise self._failure(
                    "input.invalid",
                    "Comparison selection has the wrong record kind.",
                    context,
                )
        run = self._records.read(selection.run, Run, context=context)
        manifest = self._records.read(
            selection.manifest, RunEvidenceManifest, context=context
        )

        def load(refs, model):
            return tuple(
                self._records.read(ref, model, context=context) for ref in refs
            )

        attempts = load(manifest.attempts, ExecutionAttempt)
        observations = load(manifest.observations, Observation)
        results = load(manifest.validation_results, ValidationResult)
        comparisons = load(manifest.comparisons, Comparison)
        artifacts = load(manifest.artifacts, ArtifactRef)
        predecessor = (
            None
            if manifest.predecessor is None
            else self._records.read(
                manifest.predecessor, RunEvidenceManifest, context=context
            )
        )
        validate_run_evidence_manifest(
            run,
            manifest,
            attempts=attempts,
            observations=observations,
            validation_results=results,
            comparisons=comparisons,
            artifacts=artifacts,
            predecessor=predecessor,
        )
        selected = [item for item in attempts if item.exact_ref() == selection.attempt]
        if len(selected) != 1 or selected[0].state != "succeeded":
            raise self._failure(
                "state.not-ready",
                "Selected successful attempt must belong to the exact manifest.",
                context,
            )
        return _Graph(
            run,
            manifest,
            selected[0],
            attempts,
            observations,
            results,
            comparisons,
            artifacts,
        )

    def _compatible_scope(self, graphs, context):
        left, right = (graph.run for graph in graphs)
        for run in (left, right):
            if set(run.resources.scientifically_relevant) - set(
                type(run.resources).model_fields
            ):
                raise self._failure(
                    "capability.unsupported",
                    "Unknown scientifically relevant resource dimension.",
                    context,
                )
        if (
            left.project_spec != right.project_spec
            or left.study_spec != right.study_spec
            or left.experiment_spec != right.experiment_spec
            or left.expected_outputs != right.expected_outputs
            or left.validation_checks != right.validation_checks
            or left.execution.kind != right.execution.kind
            or left.execution.working_directory != right.execution.working_directory
        ):
            raise self._failure(
                "capability.incompatible",
                "Comparison requires identical scientific specification/output/check semantics.",
                context,
            )

    def _comparison(self, graphs, batches, native, digest, compared_at, context):
        runs = tuple(graph.run for graph in graphs)
        run_refs = tuple(run.exact_ref() for run in runs)
        findings = []
        for dimension, values in (
            ("code", tuple(run.code_identity for run in runs)),
            ("dependencies", tuple(run.dependency_identities for run in runs)),
            ("inputs", tuple(run.inputs for run in runs)),
            (
                "environment",
                tuple(
                    (run.environment_identities, run.execution.environment)
                    for run in runs
                ),
            ),
            ("determinism", tuple(run.determinism for run in runs)),
            (
                "resources",
                tuple(
                    {
                        name: getattr(run.resources, name)
                        for name in run.resources.scientifically_relevant
                    }
                    for run in runs
                ),
            ),
        ):
            equal = canonical_bytes(values[0]) == canonical_bytes(values[1])
            findings.append(
                CompatibilityFinding(
                    id=dimension,
                    dimension=dimension,
                    severity="warning",
                    status="passed" if equal else "failed",
                    observed_value=equal,
                    expected_condition=f"Frozen {dimension} are identical apart from declared parameter changes.",
                    evidence=run_refs,
                    method="Compare canonical frozen contract identities.",
                    limitations=(),
                )
            )
        accepted = all(batch.all_required_passed for batch in batches)
        findings.append(
            CompatibilityFinding(
                id="scientific-acceptance",
                dimension="scientific-acceptance",
                severity="warning",
                status="passed" if accepted else "failed",
                observed_value=accepted,
                expected_condition="Both Runs pass all frozen required scientific checks.",
                evidence=_refs(
                    tuple(item for batch in batches for item in batch.results)
                ),
                method="Re-evaluate the shared scientific checks on verified exact artifact bytes.",
                limitations=(),
            )
        )
        native_available = bool(native.queries)
        findings.append(
            CompatibilityFinding(
                id="native-query",
                dimension="native-query",
                severity="info",
                status="passed" if native_available else "unavailable",
                observed_value=True if native_available else None,
                expected_condition="Native projections agree with exact frozen inputs and verified artifact bytes.",
                evidence=tuple(graph.attempt.exact_ref() for graph in graphs),
                method=canonical_bytes(asdict(native)).decode(),
                limitations=native.limitations,
            )
        )
        changed = []
        for kind, members in (
            (
                "parameter",
                tuple({item.id: item.value for item in run.parameters} for run in runs),
            ),
            (
                "input",
                tuple(
                    {item.id: item.resolved_identity.value for item in run.inputs}
                    for run in runs
                ),
            ),
            (
                "seed",
                tuple(
                    {item.id: item.value for item in run.determinism.seeds}
                    for run in runs
                ),
            ),
        ):
            if members[0].keys() != members[1].keys():
                raise self._failure(
                    "capability.incompatible",
                    "Frozen member inventories differ.",
                    context,
                )
            for member_id in sorted(members[0]):
                if canonical_bytes(members[0][member_id]) != canonical_bytes(
                    members[1][member_id]
                ):
                    changed.append(
                        ChangedVariable(
                            id=_variable_id(kind, member_id),
                            description=f"Changed frozen {kind} {member_id}.",
                            values=tuple(
                                ComparedValue(
                                    input_id=input_id,
                                    member=SpecificationMemberRef(
                                        owner=run_ref, kind=kind, member_id=member_id
                                    ),
                                    value=member[member_id],
                                )
                                for input_id, run_ref, member in zip(
                                    ("left", "right"), run_refs, members, strict=True
                                )
                            ),
                        )
                    )
        observations = []
        for batch in batches:
            observations.append(
                {
                    (
                        item.output.member_id,
                        item.quantity,
                        canonical_bytes(item.context),
                    ): item
                    for item in batch.observations
                }
            )
        if not observations[0] or observations[0].keys() != observations[1].keys():
            raise self._failure(
                "capability.incompatible",
                "Scientific observation quantities/sequence positions differ or are absent.",
                context,
            )
        differences = []
        for index, key in enumerate(sorted(observations[0])):
            before, after = (side[key] for side in observations)
            magnitude = (
                after.value - before.value
                if type(before.value) in (int, float)
                and type(after.value) in (int, float)
                else None
            )
            if magnitude is not None and not math.isfinite(magnitude):
                raise self._failure(
                    "integrity.corrupt-record",
                    "Scientific difference is not finite.",
                    context,
                )
            differences.append(
                ObservedDifference(
                    id=f"difference-{index + 1}",
                    quantity=f"{key[0]}/{key[1]}",
                    observations=(before.exact_ref(), after.exact_ref()),
                    description=f"Right minus left at sequence context {canonical_bytes(before.context).decode()}.",
                    magnitude=magnitude,
                    unit=before.unit,
                )
            )
        limitations = (
            *native.limitations,
            "Pointwise differences imply neither statistical significance nor scientific acceptance.",
        )
        if not accepted:
            limitations += (
                "At least one Run has failed required scientific findings; process success is not acceptance.",
            )
        if any(item.status == "failed" for item in findings[:-2]):
            limitations += (
                "Frozen compatibility dimensions differ; interpret differences with the recorded findings.",
            )
        return Comparison(
            schema_version=1,
            id=_stable_id(digest, "comparison"),
            inputs=tuple(
                ComparisonInput(
                    id=input_id,
                    run=graph.run.exact_ref(),
                    evidence_manifest=graph.manifest.exact_ref(),
                )
                for input_id, graph in zip(("left", "right"), graphs, strict=True)
            ),
            compatibility_findings=tuple(findings),
            changed_variables=tuple(changed),
            observed_differences=tuple(differences),
            interpretation_criteria=(
                "Match exact ExperimentSpec, outputs, checks, and observation quantity/sequence positions.",
                "Report pointwise right-minus-left values; apply each Run's own frozen scientific criteria separately.",
            ),
            limitations=limitations,
            compared_at=compared_at,
        )

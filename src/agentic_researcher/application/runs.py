"""Transport-neutral orchestration for one recoverable Run request."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from agentic_researcher.application.artifacts import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
    FinalizedAttemptResult,
)
from agentic_researcher.application.configuration import RunConfigurationService
from agentic_researcher.domain import (
    ArtifactRef,
    EvidenceSelection,
    ExecutableBinding,
    ExecutionAttempt,
    FilesystemBinding,
    FrameworkErrorRelated,
    IdentityValue,
    NamedIdentity,
    Observation,
    PolicyDecision,
    ProcessIdentity,
    ProjectSpec,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunRequest,
    RunState,
    RuntimeResourceUsage,
    TerminationReason,
    ValidationResult,
    canonical_bytes,
    canonical_digest,
    project_run_state,
    specification_ref,
    validate_observation_provenance,
    validate_run_evidence_manifest,
    validate_validation_result,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.executors import (
    CancellationPort,
    ExecutorPort,
    PreparedExecution,
)
from agentic_researcher.ports.paths import (
    AnchoredPath,
    FileContentIdentity,
    PathResolverPort,
)
from agentic_researcher.ports.policies import PolicyAdmissionPort
from agentic_researcher.ports.repositories import (
    AttemptOrdinalRepository,
    IdempotencyRepository,
    IdempotencyReservation,
    ImmutableRecordRepository,
    LifecycleJournal,
)
from agentic_researcher.validation import ValidationBatch, ValidationEngine


@dataclass(frozen=True, slots=True)
class ValidationSummary:
    """Transport-neutral counts for the selected terminal attempt."""

    total: int
    passed: int
    failed: int
    unavailable: int
    all_required_passed: bool


@dataclass(frozen=True, slots=True)
class RunResult:
    """Exact durable outcome of one canonical execution request."""

    run: RecordRef
    policy_decision: RecordRef
    attempts: tuple[RecordRef, ...]
    evidence_manifest: RecordRef
    run_state: RunState
    attempt_state: Literal["succeeded", "failed", "cancelled", "lost"]
    validation: ValidationSummary
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RunRuntime:
    """Project-scoped ports and trusted bindings used by the application service."""

    project: ProjectSpec
    resolver: PathResolverPort
    records: ImmutableRecordRepository
    operations: IdempotencyRepository
    attempt_ordinals: AttemptOrdinalRepository
    run_lifecycle: LifecycleJournal[RunLifecycleEvent]
    workspaces: AttemptWorkspaceManager
    finalizer: ArtifactFinalizationService
    executor: ExecutorPort
    validator: ValidationEngine
    policy: PolicyAdmissionPort
    executable: ExecutableBinding
    generated_records_owner: str
    available_storage_owners: tuple[str, ...]
    cancellation: CancellationPort
    prepare_artifacts: Callable[[ExecutionAttempt], tuple[str, ...]] | None = None


@dataclass(frozen=True, slots=True)
class _EvidenceGraph:
    manifest: RunEvidenceManifest | None = None
    attempts: tuple[ExecutionAttempt, ...] = ()
    observations: tuple[Observation, ...] = ()
    results: tuple[ValidationResult, ...] = ()
    artifacts: tuple[ArtifactRef, ...] = ()


class RunApplication:
    """Coordinate planning, policy, execution, evidence, and crash recovery."""

    def __init__(
        self,
        configuration: RunConfigurationService,
        runtime: RunRuntime,
        *,
        clock=None,
    ) -> None:
        self._configuration = configuration
        self._runtime = runtime
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute_local_run(
        self,
        request: RunRequest,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        reproduction_source: EvidenceSelection | None = None,
    ) -> RunResult:
        """Execute or reconcile one request with accurate aggregate effects."""
        # Ownership is separate from checkpoint locks. A busy delivery has no
        # effects of its own, even if the live owner already persisted records.
        with self._runtime.operations.hold(context=_context(request)):
            return self._execute_owned_run(
                request,
                project_selection=project_selection,
                site_selection=site_selection,
                reproduction_source=reproduction_source,
            )

    def _execute_owned_run(
        self,
        request: RunRequest,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        reproduction_source: EvidenceSelection | None = None,
    ) -> RunResult:
        context = _context(request)
        try:
            return self._execute_local_run(
                request,
                project_selection=project_selection,
                site_selection=site_selection,
                reproduction_source=reproduction_source,
            )
        except FrameworkFailure as error:
            try:
                reservation = self._runtime.operations.read(context=context)
            except FrameworkFailure:
                raise error
            effect = error.error.error.effect
            durable_effect = reservation is not None and any(
                step == "run.persisted"
                or step.startswith(
                    ("attempt.", "execution.", "validation.", "manifest.")
                )
                for step in reservation.completed_steps
            )
            policy_rejection = (
                reservation is not None
                and reservation.state == "completed"
                and reservation.result is not None
                and reservation.result.kind == "policy-decision"
            )
            if not durable_effect or policy_rejection or effect != "none":
                raise
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="unknown",
                effect="partial",
                details={
                    "cause_code": error.code,
                    "recovery_handle": reservation.recovery_handle,
                },
            ) from error

    def execute_run(self, request: RunRequest, **selections) -> RunResult:
        """Execute through the selected runtime backend; never choose a fallback."""
        return self.execute_local_run(request, **selections)

    def execute_reproduction(
        self,
        request: RunRequest,
        *,
        reproduction_source: EvidenceSelection,
        **selections,
    ) -> RunResult:
        """Execute a distinct Run whose immutable contract names exact source evidence."""
        return self.execute_local_run(
            request,
            reproduction_source=reproduction_source,
            **selections,
        )

    def _execute_local_run(
        self,
        request: RunRequest,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        reproduction_source: EvidenceSelection | None = None,
    ) -> RunResult:
        """Implement the shared checkpointed execution state machine."""
        context = _context(request)
        request_digest = canonical_digest(
            {
                "schema_version": 1,
                "request": request,
                "project_selection": (
                    None if project_selection is None else str(project_selection)
                ),
                "site_selection": (
                    None if site_selection is None else str(site_selection)
                ),
                "reproduction_source": reproduction_source,
            }
        )
        reservation = self._runtime.operations.reserve(request_digest, context=context)
        if reservation.state == "completed":
            return self._replay_completed(request, reservation, context)

        started_at, reservation = self._started_at(reservation, context)
        if "run.persisted" in reservation.completed_steps:
            # Execution may legitimately alter parameters/lock metadata. Recovery
            # must reload the frozen contract, not replan against that workspace.
            run_ref = _decode_ref(reservation.payload_for("run.persisted"), context)
            run = self._runtime.records.read(run_ref, Run, context=context)
            decision_ref = _decode_ref(
                reservation.payload_for("policy.persisted"), context
            )
            decision = self._runtime.records.read(
                decision_ref, PolicyDecision, context=context
            )
            project = self._runtime.project
            if run.project_spec != specification_ref(project):
                raise framework_failure(
                    "reference.stale",
                    "Recovery runtime differs from the frozen Project.",
                    context=context,
                    retry="after-change",
                    effect="partial",
                )
        else:
            run, decision, decision_ref, reservation, project = self._plan_and_admit(
                request,
                project_selection,
                site_selection,
                request_digest,
                started_at,
                reservation,
                context,
                reproduction_source,
            )
        if getattr(run, "reproduction_source", None) != reproduction_source:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Recovered Run reproduction linkage differs from the request.",
                context=context,
                retry="never",
                effect="none",
            )
        if decision.outcome != "allow":
            self._runtime.operations.complete(
                reservation, decision_ref, context=context
            )
            _raise_policy(decision, context)

        run_ref = self._persist(run, Run, context)
        reservation = self._checkpoint(reservation, "run.persisted", run_ref, context)
        self._advance_run(run, "frozen", context, occurred_at=started_at)

        prepared_execution = self._runtime.executor.prepare(
            project,
            run,
            executor_id=_executor_id(project, run),
            executable=self._runtime.executable,
            context=context,
        )
        maximum_attempts = project.resources.limits.automatic_retries + 1
        graph = _EvidenceGraph()
        final_attempt: ExecutionAttempt | None = None
        final_batch: ValidationBatch | None = None

        for ordinal in range(1, maximum_attempts + 1):
            manifest_step = f"manifest.{ordinal}.created"
            if manifest_step in reservation.completed_steps:
                manifest_ref = _decode_ref(
                    reservation.payload_for(manifest_step), context
                )
                graph = self._load_graph(run, manifest_ref, context)
                attempt_id = _attempt_uuid4(request_digest, ordinal)
                final_attempt = next(
                    attempt for attempt in graph.attempts if attempt.id == attempt_id
                )
                final_batch = self._load_validation_batch(
                    reservation, ordinal, graph, context
                )
            else:
                final_attempt, finalized, reservation = self._obtain_attempt(
                    run,
                    prepared_execution,
                    request_digest,
                    ordinal,
                    reservation,
                    context,
                )
                final_batch = self._runtime.validator.evaluate(
                    run,
                    final_attempt,
                    output_artifacts={
                        item.name: item.artifact
                        for item in finalized.artifacts
                        if item.artifact.role == "output"
                    },
                    context=context,
                    evaluated_at=final_attempt.execution_context.captured_at,
                    identity_seed=f"{request_digest}:{ordinal}",
                )
                self._validate_and_persist_batch(
                    run, final_attempt, final_batch, context
                )
                reservation = self._checkpoint_refs(
                    reservation,
                    f"validation.{ordinal}.created",
                    tuple(result.exact_ref() for result in final_batch.results),
                    context,
                )
                graph = self._create_manifest(
                    run,
                    graph,
                    final_attempt,
                    final_batch,
                    finalized,
                    request_digest,
                    ordinal,
                    context,
                )
                assert graph.manifest is not None
                reservation = self._checkpoint(
                    reservation, manifest_step, graph.manifest.exact_ref(), context
                )

            if final_attempt.state in {"succeeded", "cancelled"}:
                break
            # A DVC effect without a proven outcome/revision is never retried.
            # Even definitive DVC failures can leave parameter/lock effects;
            # this bounded package requires a new explicitly planned request.
            if (
                prepared_execution.descriptor.kind == "dvc"
                or ordinal == maximum_attempts
            ):
                break

        assert graph.manifest is not None
        assert final_attempt is not None
        assert final_batch is not None
        attempt_refs = tuple(attempt.exact_ref() for attempt in graph.attempts)
        if final_attempt.state == "succeeded":
            self._advance_run(
                run, "executed", context, successful_attempt=final_attempt.exact_ref()
            )
            self._advance_run(
                run,
                "verified",
                context,
                validation_results=tuple(
                    result.exact_ref() for result in final_batch.results
                ),
            )
            run_state: RunState = "verified"
        else:
            self._advance_run(run, "failed", context, failed_attempts=attempt_refs)
            run_state = "failed"
        manifest_ref = graph.manifest.exact_ref()
        self._runtime.operations.complete(reservation, manifest_ref, context=context)
        return _result(run, decision_ref, graph, final_attempt, final_batch, run_state)

    def _plan_and_admit(
        self,
        request,
        project_selection,
        site_selection,
        request_digest,
        started_at,
        reservation,
        context,
        reproduction_source,
    ):
        prepared = self._configuration.prepare(
            request,
            project_selection=project_selection,
            site_selection=site_selection,
            plan_id=_stable_uuid4(request_digest, "run-plan"),
            created_at=started_at,
            reproduction_source=reproduction_source,
        )
        run = prepared.freeze(
            run_id=_stable_uuid4(request_digest, "run"),
            frozen_at=started_at,
        )
        project = prepared.context.project
        if project != self._runtime.project:
            raise framework_failure(
                "reference.stale",
                "The selected Project does not match the configured runtime.",
                context=context,
                retry="after-change",
                effect="none",
            )

        capabilities = self._runtime.executor.inspect()
        executable_id = (
            "dvc" if run.execution.kind == "dvc-stage" else run.execution.argv[0]
        )
        executable_available = (
            self._runtime.executable.id == executable_id
            and self._runtime.executable.identity
            in tuple(item.identity for item in run.dependency_identities)
        )
        decision = self._runtime.policy.evaluate(
            project,
            run=run,
            action="execute",
            subject=run.exact_ref(),
            request_digest=request_digest,
            executor_id=_executor_id(project, run),
            executable_available=executable_available,
            capabilities=capabilities,
            generated_records_owner=self._runtime.generated_records_owner,
            available_storage_owners=self._runtime.available_storage_owners,
            site_profile=prepared.context.site_profile,
            actor=request.actor,
            decision_id=_stable_uuid4(request_digest, "policy-decision"),
            request_id=_stable_uuid4(request_digest, "policy-request"),
            decided_at=started_at,
            context=context,
        )
        decision_ref = self._persist(decision, PolicyDecision, context)
        reservation = self._checkpoint(
            reservation, "policy.persisted", decision_ref, context
        )
        return run, decision, decision_ref, reservation, project

    def _obtain_attempt(
        self,
        run: Run,
        prepared_execution: PreparedExecution,
        request_digest: str,
        ordinal: int,
        reservation: IdempotencyReservation,
        context: OperationContext,
    ) -> tuple[ExecutionAttempt, FinalizedAttemptResult, IdempotencyReservation]:
        attempt_id = _attempt_uuid4(request_digest, ordinal)
        attempt_context = _child_context(
            context,
            operation="attempt.reserve",
            key=f"attempt-{attempt_id}",
        )
        ordinal_reservation = self._runtime.attempt_ordinals.reserve(
            run.id, request_digest, context=attempt_context
        )
        if ordinal_reservation.ordinal != ordinal:
            raise framework_failure(
                "conflict.idempotency",
                "The recovered attempt ordinal does not match its request.",
                context=context,
                retry="never",
                effect="none",
            )
        work_area = self._runtime.workspaces.allocate(run, attempt_id, context=context)
        finalization_context = _child_context(
            context,
            operation="artifact.finalize",
            key=f"finalize-{attempt_id}",
        )
        recovered = self._runtime.finalizer.recover_sealed_attempt(
            run, work_area, context=finalization_context
        )
        if recovered is not None:
            attempt, finalized = recovered
            reservation = self._checkpoint(
                reservation,
                f"attempt.{ordinal}.sealed",
                finalized.attempt,
                context,
            )
            return attempt, finalized, reservation

        snapshot_step = f"execution.{ordinal}.completed"
        snapshot_payload = reservation.payload_for(snapshot_step)
        if snapshot_payload is not None:
            attempt = _decode_attempt(snapshot_payload, context)
        else:
            attempt, reservation = self._execute_or_reconcile(
                run,
                prepared_execution,
                work_area,
                request_digest,
                ordinal,
                reservation,
                context,
            )

        unavailable = (
            ()
            if self._runtime.prepare_artifacts is None
            else self._runtime.prepare_artifacts(attempt)
        )
        extra = {"unavailable_output_owners": unavailable} if unavailable else {}
        captured = self._runtime.finalizer.finalize_artifacts(
            run,
            work_area,
            attempt_state=attempt.state,
            context=finalization_context,
            **extra,
        )
        attempt = _with_artifacts(
            attempt, tuple(item.artifact for item in captured.artifacts)
        )
        finalized = self._runtime.finalizer.seal_attempt(
            attempt, captured, context=finalization_context
        )
        reservation = self._checkpoint(
            reservation,
            f"attempt.{ordinal}.sealed",
            finalized.attempt,
            context,
        )
        return attempt, finalized, reservation

    def _execute_or_reconcile(
        self,
        run: Run,
        prepared_execution: PreparedExecution,
        work_area,
        request_digest: str,
        ordinal: int,
        reservation: IdempotencyReservation,
        context: OperationContext,
    ) -> tuple[ExecutionAttempt, IdempotencyReservation]:
        stage_step = f"attempt.{ordinal}.staged"
        staged_payload = reservation.payload_for(stage_step)
        if staged_payload is None:
            attempt = ExecutionAttempt.stage(
                attempt_id=work_area.attempt_id,
                run=run,
                ordinal=ordinal,
                purpose="initial" if ordinal == 1 else "retry",
                executor=prepared_execution.descriptor,
                assigned_resources=run.resources,
                occurred_at=self._clock(),
                idempotency_key=f"attempt-{ordinal}-staged",
            )
            reservation = self._checkpoint_model(
                reservation, stage_step, attempt, context
            )
        else:
            attempt = _decode_attempt(staged_payload, context)

        self._advance_run(run, "staged", context)
        latest = _latest_attempt_snapshot(reservation, ordinal, context) or attempt
        execution_context = _child_context(
            context, operation="executor.execute", key=f"execute-{work_area.attempt_id}"
        )
        submission_recorded = getattr(
            self._runtime.executor, "submission_recorded", None
        )
        if latest.state in {"submitted", "running"} or (
            submission_recorded is not None
            and submission_recorded(context=execution_context)
        ):
            if latest.state == "staged":
                latest = latest.transition(
                    "submitted",
                    occurred_at=self._clock(),
                    idempotency_key=f"attempt-{ordinal}-submitted-recovery",
                )
            self._advance_run(run, "executing", context)
            reconcile = getattr(self._runtime.executor, "reconcile", None)
            if reconcile is not None:
                working, confined, bindings = self._paths(
                    run, work_area, context, recovery=True
                )
                outcome = reconcile(
                    prepared=prepared_execution,
                    resolver=self._runtime.resolver,
                    context=execution_context,
                )
                if latest.state == "submitted" and outcome.state == "succeeded":
                    latest = latest.transition(
                        "running",
                        occurred_at=self._clock(),
                        idempotency_key=f"attempt-{ordinal}-running-recovery",
                        detail="Structured reconciliation found the exact completed experiment.",
                    )
                ended = self._clock()
                terminal = latest.transition(
                    outcome.state,
                    occurred_at=ended,
                    idempotency_key=f"attempt-{ordinal}-{outcome.state}",
                    exit_status=outcome.exit_status,
                    termination=outcome.termination,
                    identities=outcome.identities,
                    execution_context=outcome.execution_context(
                        resolver=_resolver_identity(),
                        bindings=bindings,
                        captured_at=ended,
                    ),
                )
                reservation = self._checkpoint_model(
                    reservation, f"execution.{ordinal}.completed", terminal, context
                )
                return terminal, reservation
            terminal = _lost_attempt(
                latest,
                prepared_execution,
                self._runtime.resolver,
                run,
                self._clock(),
                "Execution was interrupted after submission; the child was not rerun.",
            )
            reservation = self._checkpoint_model(
                reservation,
                f"execution.{ordinal}.completed",
                terminal,
                context,
            )
            return terminal, reservation

        retry_outputs = (
            self._retry_output_identities(run, request_digest, ordinal, context)
            if run.execution.kind == "argv" and ordinal > 1
            else {}
        )
        working_directory, confined, bindings = self._paths(
            run, work_area, context, retry_outputs=retry_outputs
        )
        holder = {"attempt": latest, "reservation": reservation}

        def on_submitted() -> None:
            current = holder["attempt"].transition(
                "submitted",
                occurred_at=self._clock(),
                idempotency_key=f"attempt-{ordinal}-submitted",
            )
            holder["attempt"] = current
            holder["reservation"] = self._checkpoint_model(
                holder["reservation"],
                f"execution.{ordinal}.submitted",
                current,
                context,
            )
            self._advance_run(run, "executing", context)

        def on_started(process: ProcessIdentity) -> None:
            current = holder["attempt"].transition(
                "running",
                occurred_at=self._clock(),
                idempotency_key=f"attempt-{ordinal}-running",
                detail=f"Control process {process.pid} started.",
                identities=(prepared_execution.executable_identity,),
            )
            holder["attempt"] = current
            holder["reservation"] = self._checkpoint_model(
                holder["reservation"],
                f"execution.{ordinal}.running",
                current,
                context,
            )

        try:
            logs = self._runtime.workspaces.open_logs(work_area, context=context)
        except FrameworkFailure as error:
            if error.code != "conflict.already-exists":
                raise
            terminal = _lost_attempt(
                latest,
                prepared_execution,
                self._runtime.resolver,
                run,
                self._clock(),
                "Existing logs make prior submission ambiguous; the child was not rerun.",
            )
            reservation = self._checkpoint_model(
                reservation,
                f"execution.{ordinal}.completed",
                terminal,
                context,
            )
            return terminal, reservation

        outcome = self._runtime.executor.execute(
            prepared=prepared_execution,
            resolver=self._runtime.resolver,
            working_directory=working_directory,
            confined_paths=confined,
            logs=logs,
            cancellation=self._runtime.cancellation,
            on_submitted=on_submitted,
            on_started=on_started,
            context=execution_context,
        )
        ended_at = self._clock()
        current = holder["attempt"]
        execution_context = outcome.execution_context(
            resolver=_resolver_identity(),
            bindings=bindings,
            captured_at=ended_at,
        )
        terminal = current.transition(
            outcome.state,
            occurred_at=ended_at,
            idempotency_key=f"attempt-{ordinal}-{outcome.state}",
            exit_status=outcome.exit_status,
            termination=outcome.termination,
            execution_context=execution_context,
            identities=outcome.identities,
        )
        reservation = self._checkpoint_model(
            holder["reservation"],
            f"execution.{ordinal}.completed",
            terminal,
            context,
        )
        return terminal, reservation

    def _retry_output_identities(
        self, run: Run, request_digest: str, ordinal: int, context: OperationContext
    ) -> dict[str, FileContentIdentity]:
        """Allow replacement only of exact outputs sealed by the failed predecessor."""
        previous_id = _attempt_uuid4(request_digest, ordinal - 1)
        previous_work = self._runtime.workspaces.allocate(
            run, previous_id, context=context
        )
        recovered = self._runtime.finalizer.recover_sealed_attempt(
            run,
            previous_work,
            context=_child_context(
                context, operation="artifact.finalize", key=f"finalize-{previous_id}"
            ),
        )
        if recovered is None or recovered[0].state not in {"failed", "lost"}:
            raise framework_failure(
                "state.not-ready",
                "Retry requires a sealed failed predecessor.",
                context=context,
                retry="after-change",
                effect="none",
            )
        by_name = {item.name: item.artifact for item in recovered[1].artifacts}
        return {
            output.path: FileContentIdentity(
                digest=by_name[output.id].content_digest,
                size_bytes=by_name[output.id].size_bytes,
            )
            for output in run.expected_outputs
            if output.id in by_name
        }

    def _paths(
        self,
        run: Run,
        work_area,
        context: OperationContext,
        *,
        recovery=False,
        retry_outputs: dict[str, FileContentIdentity] | None = None,
    ):
        working = self._runtime.resolver.authorize(
            run.execution.working_directory,
            "read",
            expected_kind="directory",
            context=context,
        )
        outputs = []
        for output in run.expected_outputs:
            retry_identity = (retry_outputs or {}).get(output.path)
            if (
                recovery
                or run.execution.kind == "dvc-stage"
                or retry_identity is not None
            ):
                try:
                    existing = self._runtime.resolver.authorize(
                        output.path, "read", expected_kind="file", context=context
                    )
                except FrameworkFailure as error:
                    if error.code != "reference.not-found":
                        raise
                    if recovery:
                        continue
                else:
                    if (
                        retry_identity is not None
                        and self._runtime.resolver.hash_file(existing, context=context)
                        != retry_identity
                    ):
                        raise framework_failure(
                            "state.path-changed",
                            "A failed attempt's output changed before retry; it will not be overwritten.",
                            context=context,
                            retry="after-change",
                            effect="none",
                        )
                    replacement = (
                        existing
                        if recovery
                        else self._runtime.resolver.authorize(
                            output.path,
                            "results",
                            expected_kind="file",
                            replacement="exact",
                            context=context,
                        )
                    )
                    if (
                        retry_identity is not None
                        and replacement.entry_identity != existing.entry_identity
                    ):
                        raise framework_failure(
                            "state.path-changed",
                            "Retry output identity changed during authorization.",
                            context=context,
                            retry="after-change",
                            effect="none",
                        )
                    self._runtime.resolver.revalidate(existing, context=context)
                    outputs.append(replacement)
                    continue
            outputs.append(
                self._runtime.resolver.authorize(
                    output.path,
                    "results",
                    expected_kind="file",
                    create_parents=True,
                    context=context,
                )
            )
        work = self._runtime.resolver.authorize(
            work_area.logical_path,
            "read",
            expected_kind="directory",
            context=context,
        )
        bindings = _filesystem_bindings((working, *outputs, work))
        return working, tuple(outputs), bindings

    def _create_manifest(
        self,
        run: Run,
        graph: _EvidenceGraph,
        attempt: ExecutionAttempt,
        batch: ValidationBatch,
        finalized: FinalizedAttemptResult,
        request_digest: str,
        ordinal: int,
        context: OperationContext,
    ) -> _EvidenceGraph:
        attempts = _unique_records((*graph.attempts, attempt))
        observations = _unique_records((*graph.observations, *batch.observations))
        results = _unique_records((*graph.results, *batch.results))
        artifacts = _unique_records(
            (*graph.artifacts, *(item.artifact for item in finalized.artifacts))
        )
        created_at = attempt.execution_context.captured_at
        if graph.manifest is not None:
            created_at = max(created_at, graph.manifest.created_at)
        manifest = RunEvidenceManifest(
            schema_version=1,
            id=_stable_uuid4(request_digest, f"manifest:{ordinal}"),
            run=run.exact_ref(),
            predecessor=(
                None if graph.manifest is None else graph.manifest.exact_ref()
            ),
            attempts=_sorted_refs(attempts),
            observations=_sorted_refs(observations),
            validation_results=_sorted_refs(results),
            comparisons=(),
            artifacts=_sorted_refs(artifacts),
            created_at=created_at,
        )
        validate_run_evidence_manifest(
            run,
            manifest,
            attempts=attempts,
            observations=observations,
            validation_results=results,
            artifacts=artifacts,
            predecessor=graph.manifest,
        )
        self._persist(manifest, RunEvidenceManifest, context)
        return _EvidenceGraph(
            manifest=manifest,
            attempts=attempts,
            observations=observations,
            results=results,
            artifacts=artifacts,
        )

    def _load_graph(
        self, run: Run, reference: RecordRef, context: OperationContext
    ) -> _EvidenceGraph:
        manifest = self._runtime.records.read(
            reference, RunEvidenceManifest, context=context
        )
        attempts = tuple(
            self._runtime.records.read(ref, ExecutionAttempt, context=context)
            for ref in manifest.attempts
        )
        observations = tuple(
            self._runtime.records.read(ref, Observation, context=context)
            for ref in manifest.observations
        )
        results = tuple(
            self._runtime.records.read(ref, ValidationResult, context=context)
            for ref in manifest.validation_results
        )
        artifacts = tuple(
            self._runtime.records.read(ref, ArtifactRef, context=context)
            for ref in manifest.artifacts
        )
        predecessor = (
            None
            if manifest.predecessor is None
            else self._runtime.records.read(
                manifest.predecessor, RunEvidenceManifest, context=context
            )
        )
        validate_run_evidence_manifest(
            run,
            manifest,
            attempts=attempts,
            observations=observations,
            validation_results=results,
            artifacts=artifacts,
            predecessor=predecessor,
        )
        return _EvidenceGraph(manifest, attempts, observations, results, artifacts)

    def _validate_and_persist_batch(
        self,
        run: Run,
        attempt: ExecutionAttempt,
        batch: ValidationBatch,
        context: OperationContext,
    ) -> None:
        artifacts = attempt.artifacts
        for observation in batch.observations:
            validate_observation_provenance(
                run,
                observation,
                attempts=(attempt,),
                artifacts=artifacts,
                related_observations=batch.observations,
            )
            self._persist(observation, Observation, context)
        evidence: tuple[BaseModel, ...] = (
            attempt,
            *artifacts,
            *batch.observations,
        )
        for result in batch.results:
            validate_validation_result(run, result, evidence_records=evidence)
            self._persist(result, ValidationResult, context)

    def _load_validation_batch(
        self,
        reservation: IdempotencyReservation,
        ordinal: int,
        graph: _EvidenceGraph,
        context: OperationContext,
    ) -> ValidationBatch:
        refs = _decode_refs(
            reservation.payload_for(f"validation.{ordinal}.created"), context
        )
        by_ref = {result.exact_ref(): result for result in graph.results}
        try:
            results = tuple(by_ref[ref] for ref in refs)
        except KeyError as error:
            raise framework_failure(
                "integrity.incomplete-inventory",
                "The recovered manifest omits a checkpointed validation result.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        observation_refs = {
            evidence
            for result in results
            for finding in result.findings
            for evidence in finding.evidence
            if evidence.kind == "observation"
        }
        observations = tuple(
            observation
            for observation in graph.observations
            if observation.exact_ref() in observation_refs
        )
        return ValidationBatch(observations=observations, results=results)

    def _replay_completed(
        self,
        request: RunRequest,
        reservation: IdempotencyReservation,
        context: OperationContext,
    ) -> RunResult:
        assert reservation.result is not None
        if reservation.result.kind == "policy-decision":
            decision = self._runtime.records.read(
                reservation.result, PolicyDecision, context=context
            )
            _raise_policy(decision, context)
        if reservation.result.kind != "run-evidence-manifest":
            raise framework_failure(
                "integrity.corrupt-record",
                "The completed local Run operation has an invalid result kind.",
                context=context,
                retry="never",
                effect="none",
            )
        run_ref = _decode_ref(reservation.payload_for("run.persisted"), context)
        run = self._runtime.records.read(run_ref, Run, context=context)
        graph = self._load_graph(run, reservation.result, context)
        decision_ref = _decode_ref(reservation.payload_for("policy.persisted"), context)
        self._runtime.records.read(decision_ref, PolicyDecision, context=context)
        final_attempt = max(graph.attempts, key=lambda attempt: attempt.ordinal)
        batch = self._load_validation_batch(
            reservation, final_attempt.ordinal, graph, context
        )
        history = self._runtime.run_lifecycle.read(run.id, context=context)
        state = project_run_state(history)
        if state not in {"verified", "failed"}:
            raise framework_failure(
                "integrity.corrupt-record",
                "The completed operation has no terminal Run lifecycle projection.",
                context=context,
                retry="never",
                effect="none",
            )
        del request
        return _result(run, decision_ref, graph, final_attempt, batch, state)

    def _advance_run(
        self,
        run: Run,
        state: RunState,
        context: OperationContext,
        *,
        occurred_at: datetime | None = None,
        successful_attempt: RecordRef | None = None,
        failed_attempts: tuple[RecordRef, ...] = (),
        validation_results: tuple[RecordRef, ...] = (),
    ) -> tuple[RunLifecycleEvent, ...]:
        history = self._runtime.run_lifecycle.read(run.id, context=context)
        if any(event.state == state for event in history):
            return history
        timestamp = occurred_at or self._clock()
        if history:
            timestamp = max(timestamp, history[-1].occurred_at)
        event = RunLifecycleEvent(
            schema_version=1,
            sequence=len(history) + 1,
            occurred_at=timestamp,
            idempotency_key=f"run-{run.id}-{state}",
            detail=f"Run orchestration reached {state}.",
            run=run.exact_ref(),
            state=state,
            successful_attempt=successful_attempt,
            failed_attempts=failed_attempts,
            validation_results=validation_results,
        )
        return self._runtime.run_lifecycle.append(run.id, event, context=context)

    def _started_at(
        self,
        reservation: IdempotencyReservation,
        context: OperationContext,
    ) -> tuple[datetime, IdempotencyReservation]:
        payload = reservation.payload_for("operation.started")
        if payload is None:
            started = self._clock()
            reservation = self._runtime.operations.record_step(
                reservation,
                "operation.started",
                payload=started.isoformat(),
                context=context,
            )
            return started, reservation
        try:
            started = datetime.fromisoformat(payload)
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The operation start checkpoint is not a datetime.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if started.utcoffset() is None or started.utcoffset().total_seconds() != 0:
            raise framework_failure(
                "integrity.corrupt-record",
                "The operation start checkpoint is not UTC.",
                context=context,
                retry="never",
                effect="none",
            )
        return started, reservation

    def _persist(self, record, model_type, context: OperationContext) -> RecordRef:
        reference = self._runtime.records.create(record, context=context)
        if self._runtime.records.read(reference, model_type, context=context) != record:
            raise framework_failure(
                "integrity.digest-mismatch",
                "An immutable orchestration record changed after reload.",
                context=context,
                retry="never",
                effect="partial",
            )
        return reference

    def _checkpoint(
        self,
        reservation: IdempotencyReservation,
        step: str,
        reference: RecordRef,
        context: OperationContext,
    ) -> IdempotencyReservation:
        return self._runtime.operations.record_step(
            reservation,
            step,
            payload=canonical_bytes(reference).decode("utf-8"),
            context=context,
        )

    def _checkpoint_refs(
        self,
        reservation: IdempotencyReservation,
        step: str,
        references: tuple[RecordRef, ...],
        context: OperationContext,
    ) -> IdempotencyReservation:
        return self._runtime.operations.record_step(
            reservation,
            step,
            payload=canonical_bytes(references).decode("utf-8"),
            context=context,
        )

    def _checkpoint_model(
        self,
        reservation: IdempotencyReservation,
        step: str,
        model: BaseModel,
        context: OperationContext,
    ) -> IdempotencyReservation:
        return self._runtime.operations.record_step(
            reservation,
            step,
            payload=canonical_bytes(model).decode("utf-8"),
            context=context,
        )


def _context(request: RunRequest) -> OperationContext:
    return OperationContext(
        correlation_id=request.id,
        operation="run.execute-local",
        idempotency_key=request.idempotency_key,
        reconciliation_operation="run.reconcile-local",
        related=FrameworkErrorRelated(experiment_spec=request.experiment_spec),
    )


def _child_context(
    parent: OperationContext, *, operation: str, key: str
) -> OperationContext:
    return OperationContext(
        correlation_id=parent.correlation_id,
        operation=operation,
        idempotency_key=key,
        reconciliation_operation=parent.reconciliation_operation,
        related=parent.related,
    )


def _executor_id(project: ProjectSpec, run: Run) -> str:
    kind = "dvc" if run.execution.kind == "dvc-stage" else "local"
    candidates = tuple(
        executor
        for executor in project.executors
        if executor.enabled and executor.kind == kind
    )
    default = next(
        (
            executor.id
            for executor in candidates
            if executor.id == project.default_executor_id
        ),
        None,
    )
    if default is not None:
        return default
    if len(candidates) == 1:
        return candidates[0].id
    raise ValueError(f"the prepared Run must select one {kind} executor")


# Public backend-neutral names; retain the proven local API and journal namespace.
LocalRunApplication = RunApplication
LocalRunRuntime = RunRuntime
LocalRunResult = RunResult


def _stable_uuid4(seed: str, label: str) -> str:
    raw = bytearray(hashlib.sha256(f"{seed}\0{label}".encode()).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


def _attempt_uuid4(seed: str, ordinal: int) -> str:
    raw = bytearray(hashlib.sha256(f"{seed}\0attempt".encode()).digest()[:16])
    raw[12:16] = ordinal.to_bytes(4, "big")
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


def _resolver_identity() -> NamedIdentity:
    return NamedIdentity(
        id="path-resolver",
        identity=IdentityValue(kind="adapter", value="anchored-local-path-resolver-v1"),
    )


def _filesystem_bindings(
    paths: tuple[AnchoredPath, ...],
) -> tuple[FilesystemBinding, ...]:
    roots = {}
    for path in paths:
        roots[path.root.root_id] = path.root
    return tuple(
        FilesystemBinding(
            kind=root.kind,
            logical_root=root.logical_root,
            physical_root=root.physical_root,
            identity=IdentityValue(
                kind="filesystem-root",
                value=f"device:{root.identity.device}:inode:{root.identity.inode}",
            ),
        )
        for root in sorted(roots.values(), key=lambda item: item.root_id)
    )


def _lost_attempt(
    attempt: ExecutionAttempt,
    prepared_execution: PreparedExecution,
    resolver: PathResolverPort,
    run: Run,
    occurred_at: datetime,
    message: str,
) -> ExecutionAttempt:
    del run
    if attempt.state == "staged":
        attempt = attempt.transition(
            "submitted",
            occurred_at=occurred_at,
            idempotency_key=f"attempt-{attempt.ordinal}-submitted-recovery",
        )
    root = resolver.project_root
    outcome_context = {
        "resolver": _resolver_identity(),
        "bindings": (
            FilesystemBinding(
                kind="project-root",
                logical_root=root.logical_root,
                physical_root=root.physical_root,
                identity=IdentityValue(
                    kind="filesystem-root",
                    value=(
                        f"device:{root.identity.device}:inode:{root.identity.inode}"
                    ),
                ),
            ),
        ),
        "capabilities": prepared_execution.capabilities,
        "child_filesystem_sandbox": "not-sandboxed",
        "process": None,
        "environment": prepared_execution.environment_identities,
        "resource_usage": RuntimeResourceUsage(wall_time_seconds=0.0),
        "captured_at": occurred_at,
    }
    return attempt.transition(
        "lost",
        occurred_at=occurred_at,
        idempotency_key=f"attempt-{attempt.ordinal}-lost-recovery",
        termination=TerminationReason(kind="lost", message=message),
        execution_context=outcome_context,
    )


def _with_artifacts(
    attempt: ExecutionAttempt, artifacts: tuple[ArtifactRef, ...]
) -> ExecutionAttempt:
    data = attempt.model_dump(mode="python")
    terminal = data["events"][-1]
    terminal["artifacts"] = artifacts
    return ExecutionAttempt.model_validate(data)


def _latest_attempt_snapshot(
    reservation: IdempotencyReservation,
    ordinal: int,
    context: OperationContext,
) -> ExecutionAttempt | None:
    for suffix in ("completed", "running", "submitted"):
        payload = reservation.payload_for(f"execution.{ordinal}.{suffix}")
        if payload is not None:
            return _decode_attempt(payload, context)
    return None


def _decode_attempt(payload: str, context: OperationContext) -> ExecutionAttempt:
    try:
        return ExecutionAttempt.model_validate_json(payload)
    except ValidationError as error:
        raise _corrupt_checkpoint("attempt", context, error) from error


def _decode_ref(payload: str | None, context: OperationContext) -> RecordRef:
    if payload is None:
        raise _corrupt_checkpoint("exact reference", context)
    try:
        return RecordRef.model_validate_json(payload)
    except ValidationError as error:
        raise _corrupt_checkpoint("exact reference", context, error) from error


def _decode_refs(
    payload: str | None, context: OperationContext
) -> tuple[RecordRef, ...]:
    if payload is None:
        raise _corrupt_checkpoint("exact reference collection", context)
    try:
        import json

        value = json.loads(payload)
        return tuple(RecordRef.model_validate(item) for item in value)
    except (ValueError, TypeError, ValidationError) as error:
        raise _corrupt_checkpoint(
            "exact reference collection", context, error
        ) from error


def _corrupt_checkpoint(
    label: str,
    context: OperationContext,
    error: Exception | None = None,
) -> FrameworkFailure:
    del error
    return framework_failure(
        "integrity.corrupt-record",
        f"The {label} recovery checkpoint is absent or invalid.",
        context=context,
        retry="never",
        effect="none",
    )


def _unique_records(records):
    by_reference = {record.exact_ref(): record for record in records}
    return tuple(
        by_reference[reference]
        for reference in sorted(by_reference, key=_reference_key)
    )


def _sorted_refs(records) -> tuple[RecordRef, ...]:
    return tuple(sorted((record.exact_ref() for record in records), key=_reference_key))


def _reference_key(reference: RecordRef):
    return (
        reference.kind,
        reference.id,
        reference.schema_version,
        reference.canonicalization,
        reference.digest,
    )


def _summary(batch: ValidationBatch) -> ValidationSummary:
    statuses = tuple(
        finding.status for result in batch.results for finding in result.findings
    )
    return ValidationSummary(
        total=len(statuses),
        passed=statuses.count("passed"),
        failed=statuses.count("failed"),
        unavailable=statuses.count("unavailable"),
        all_required_passed=batch.all_required_passed,
    )


def _result(
    run: Run,
    decision_ref: RecordRef,
    graph: _EvidenceGraph,
    final_attempt: ExecutionAttempt,
    batch: ValidationBatch,
    run_state: RunState,
) -> RunResult:
    assert graph.manifest is not None
    warnings = tuple(
        limitation for result in batch.results for limitation in result.limitations
    )
    if final_attempt.state != "succeeded":
        warnings = (
            f"The selected attempt ended in state {final_attempt.state}.",
            *warnings,
        )
    return RunResult(
        run=run.exact_ref(),
        policy_decision=decision_ref,
        attempts=tuple(attempt.exact_ref() for attempt in graph.attempts),
        evidence_manifest=graph.manifest.exact_ref(),
        run_state=run_state,
        attempt_state=final_attempt.state,
        validation=_summary(batch),
        warnings=warnings,
    )


def _raise_policy(decision: PolicyDecision, context: OperationContext) -> None:
    code = (
        "policy.approval-required"
        if decision.outcome == "require-approval"
        else "policy.denied"
    )
    raise framework_failure(
        code,
        "Project or site policy did not admit execution.",
        context=context,
        retry="after-change",
        effect="none",
        details={"policy_decision_id": decision.id},
    )


__all__ = [
    "LocalRunApplication",
    "LocalRunResult",
    "LocalRunRuntime",
    "RunApplication",
    "RunRuntime",
    "RunResult",
    "ValidationSummary",
]

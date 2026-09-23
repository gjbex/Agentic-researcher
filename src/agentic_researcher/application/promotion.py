"""Policy-controlled, restart-safe promotion of complete local Run evidence."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

from agentic_researcher.application.contracts import (
    NativeProtectionDestination,
    OwnerSummary,
    PromotionPlan,
    PromotionPreview,
    ProposedEffect,
    ProtectedClosure,
    ReadinessFinding,
    RunPromoteRequest,
    RunPromotionResult,
    semantic_intent_projection,
)
from agentic_researcher.application.evidence_selection import (
    validate_evidence_selection,
)
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    EvidenceSelection,
    ExecutionAttempt,
    ExperimentSpec,
    Observation,
    PolicyDecision,
    ProjectSpec,
    Promotion,
    PromotionClosure,
    PromotionValidationSummary,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    SiteProfile,
    SiteProfileProvenance,
    StudySpec,
    ValidationResult,
    canonical_bytes,
    canonical_digest,
    project_run_state,
    specification_ref,
    validate_run_evidence_manifest,
)
from agentic_researcher.ports.deliveries import DeliveryDescriptor, DeliveryRepository
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.promotions import PromotionProtectionPort
from agentic_researcher.ports.queries import ImmutableRecordQueryRepository
from agentic_researcher.ports.repositories import (
    ImmutableRecordRepository,
    LifecycleJournal,
    SpecificationRepository,
)


class _StoredPromotionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: RunPromoteRequest
    promotion_id: str
    decision_id: str
    promoted_at: datetime
    approved_plan: str


class _Graph:
    def __init__(
        self,
        run,
        manifest,
        attempt,
        attempts,
        observations,
        results,
        comparisons,
        artifacts,
        predecessors,
        lifecycle,
    ):
        self.run = run
        self.manifest = manifest
        self.attempt = attempt
        self.attempts = attempts
        self.observations = observations
        self.results = results
        self.comparisons = comparisons
        self.artifacts = artifacts
        self.predecessors = predecessors
        self.lifecycle = lifecycle


class RunPromotionService:
    """Promote exact verified evidence without equating selection with success."""

    def __init__(
        self,
        *,
        project: ProjectSpec,
        site_profile: SiteProfile | None,
        site_provenance: SiteProfileProvenance | None,
        records: ImmutableRecordRepository,
        record_queries: ImmutableRecordQueryRepository,
        specifications: SpecificationRepository,
        lifecycle: LifecycleJournal[RunLifecycleEvent],
        deliveries: DeliveryRepository,
        protection: PromotionProtectionPort,
        owners: tuple[OwnerSummary, ...],
        generated_records_owner: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._project = project
        self._site_profile = site_profile
        self._site_provenance = site_provenance
        self._records = records
        self._record_queries = record_queries
        self._specifications = specifications
        self._lifecycle = lifecycle
        self._deliveries = deliveries
        self._protection = protection
        self._owners = owners
        self._generated_records_owner = generated_records_owner
        self._clock = clock

    def preview(self, request: RunPromoteRequest, *, context: OperationContext):
        promotion_id = _stable_uuid4(
            canonical_digest(semantic_intent_projection(request)), "promotion"
        )
        graph = self._graph(request.selection, context)
        self._require_available_selection(graph.run.exact_ref(), promotion_id, context)
        protection = self._protection.plan(
            promotion_id,
            graph.run,
            graph.manifest,
            graph.attempt,
            graph.artifacts,
            context=context,
        )
        plan, readiness = self._plan(request, graph, protection, context)
        return PromotionPreview(
            schema_version=1,
            plan=plan,
            plan_digest=canonical_digest(plan),
            readiness=readiness,
        )

    def promote(self, request: RunPromoteRequest, *, context: OperationContext):
        if request.preview or request.approve_plan is None:
            raise framework_failure(
                "input.invalid",
                "Promotion execution requires an exact approved preview digest.",
                context=context,
                retry="never",
                effect="none",
            )
        delivery_context = OperationContext(
            context.correlation_id,
            RunPromoteRequest.operation,
            request.idempotency_key,
            RunPromoteRequest.operation,
        )
        intent = semantic_intent_projection(request)
        intent_payload = canonical_bytes(intent).decode()
        intent_digest = canonical_digest(intent)
        with self._deliveries.hold(context=delivery_context):
            descriptor = self._deliveries.read(context=delivery_context)
            if descriptor is not None:
                self._require_same_intent(
                    descriptor, intent_digest, intent_payload, delivery_context
                )
            graph = self._graph(request.selection, delivery_context)
            promotion_id = _stable_uuid4(intent_digest, "promotion")
            self._require_available_selection(
                graph.run.exact_ref(), promotion_id, delivery_context
            )
            protection = self._protection.plan(
                promotion_id,
                graph.run,
                graph.manifest,
                graph.attempt,
                graph.artifacts,
                context=delivery_context,
            )
            plan, readiness = self._plan(request, graph, protection, delivery_context)
            approved_plan = canonical_digest(plan)
            if request.approve_plan != approved_plan:
                raise framework_failure(
                    "policy.denied",
                    "Approval does not bind the current complete promotion plan.",
                    context=delivery_context,
                    retry="after-change",
                    effect="none",
                    details={"current_plan": approved_plan},
                )
            self._require_ready(readiness, delivery_context)
            stored = (
                self._stored_request(descriptor, delivery_context)
                if descriptor is not None
                else _StoredPromotionRequest(
                    request=request,
                    promotion_id=promotion_id,
                    decision_id=_stable_uuid4(intent_digest, "policy-decision"),
                    promoted_at=self._clock(),
                    approved_plan=approved_plan,
                )
            )
            if descriptor is None:
                descriptor = self._deliveries.create(
                    DeliveryDescriptor(
                        schema_version=1,
                        project_uid=self._project.project_uid,
                        operation=RunPromoteRequest.operation,
                        idempotency_key=request.idempotency_key,
                        intent_digest=intent_digest,
                        intent_payload=intent_payload,
                        resolved_targets=(
                            request.selection.run,
                            request.selection.manifest,
                            request.selection.attempt,
                            graph.run.project_spec,
                            graph.run.study_spec,
                            graph.run.experiment_spec,
                        ),
                        request_digest=canonical_digest(stored),
                        request_payload=canonical_bytes(stored).decode(),
                        state="in-progress",
                        revision=1,
                    ),
                    context=delivery_context,
                )
            elif (
                stored.promotion_id != promotion_id
                or stored.approved_plan != approved_plan
                or stored.request != request
            ):
                raise framework_failure(
                    "conflict.idempotency",
                    "Durable promotion request differs from the current exact plan.",
                    context=delivery_context,
                    retry="never",
                    effect="none",
                )

            decision = self._decision(stored, graph, protection)
            decision_ref = self._records.create(decision, context=delivery_context)
            protected = self._protection.protect(
                protection, decision, context=delivery_context
            )
            closure = self._promotion_closure(graph, protected.artifacts, decision_ref)
            promotion = Promotion(
                schema_version=1,
                id=promotion_id,
                selection=request.selection,
                actor=request.actor,
                promoted_at=stored.promoted_at,
                rationale=request.rationale,
                intended_use=request.intended_use,
                validation=_validation_summary(graph.results),
                run_lifecycle=graph.lifecycle,
                closure=closure,
                project=graph.run.project_spec,
                policy_decision=decision_ref,
                approved_plan=approved_plan,
                backend_references=protected.native_evidence,
                related=(),
            )
            self._require_no_conflict(promotion, delivery_context)
            promotion_ref = self._records.create(promotion, context=delivery_context)
            self._append_lifecycle(graph, promotion_ref, stored, delivery_context)
            verified = self._verify_promotion(
                promotion, protection, decision, delivery_context
            )
            result = RunPromotionResult(
                schema_version=1,
                selection=request.selection,
                promotion=promotion_ref,
                approved_plan=approved_plan,
                closure=ProtectedClosure.model_validate(
                    closure.model_dump(mode="python")
                ),
                native_evidence=protected.native_evidence,
                verification=verified,
            )
            if descriptor.state == "completed":
                prior = self._stored_result(descriptor, delivery_context)
                if prior != result:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "Replayed promotion differs from its durable result.",
                        context=delivery_context,
                        retry="never",
                        effect="none",
                    )
                return prior
            self._deliveries.complete(
                descriptor,
                result_digest=canonical_digest(result),
                result_payload=canonical_bytes(result).decode(),
                context=delivery_context,
            )
            return result

    def _graph(self, selection: EvidenceSelection, context):
        run = self._records.read(selection.run, Run, context=context)
        manifest = self._records.read(
            selection.manifest, RunEvidenceManifest, context=context
        )
        attempt = self._records.read(
            selection.attempt, ExecutionAttempt, context=context
        )
        try:
            validate_evidence_selection(
                selection,
                run=run,
                manifest=manifest,
                attempt=attempt,
                require_succeeded=True,
            )
            attempts = self._load(manifest.attempts, ExecutionAttempt, context)
            observations = self._load(manifest.observations, Observation, context)
            results = self._load(manifest.validation_results, ValidationResult, context)
            comparisons = self._load(manifest.comparisons, Comparison, context)
            artifacts = self._load(manifest.artifacts, ArtifactRef, context)
            predecessors = self._predecessors(manifest, context)
            validate_run_evidence_manifest(
                run,
                manifest,
                attempts=attempts,
                observations=observations,
                validation_results=results,
                comparisons=comparisons,
                artifacts=artifacts,
                predecessor=predecessors[0] if predecessors else None,
            )
            if comparisons:
                raise framework_failure(
                    "capability.unsupported",
                    "Comparison-bearing manifest closure is not yet supported; select an execution-only snapshot.",
                    context=context,
                    retry="after-change",
                    effect="none",
                )
            if {item.check.member_id for item in results} != {
                item.id for item in run.validation_checks
            }:
                raise ValueError("every frozen validation check must be recorded")
            if not {
                artifact.exact_ref()
                for candidate in attempts
                for artifact in candidate.artifacts
            }.issubset(manifest.artifacts):
                raise ValueError("manifest omits finalized attempt artifacts")
            self._historical_specs(run, context)
            history = self._lifecycle.read(run.id, context=context)
            state = project_run_state(history)
            if any(event.run != run.exact_ref() for event in history):
                raise ValueError("lifecycle names another exact Run")
            if state not in {"verified", "promoted"}:
                raise ValueError("promotion requires a VERIFIED Run")
            executed = next(item for item in history if item.state == "executed")
            verified = next(item for item in history if item.state == "verified")
            if executed.successful_attempt != selection.attempt or not set(
                verified.validation_results
            ).issubset(manifest.validation_results):
                raise ValueError("lifecycle evidence is absent from the manifest")
        except ValueError as error:
            raise framework_failure(
                "integrity.incomplete-inventory",
                f"Promotion evidence is incomplete or inconsistent: {error}",
                context=context,
                retry="never",
                effect="none",
            ) from error
        return _Graph(
            run,
            manifest,
            attempt,
            attempts,
            observations,
            results,
            comparisons,
            artifacts,
            predecessors,
            history[:-1] if state == "promoted" else history,
        )

    def _plan(self, request, graph, protection, context):
        policy, reason = self._effective_policy()
        checks = (
            ReadinessFinding(
                code="promotion.verified-run",
                status="ready",
                message="Exact VERIFIED Run and SUCCEEDED selected attempt verified.",
                reference=graph.run.exact_ref(),
            ),
            ReadinessFinding(
                code="promotion.complete-validation",
                status="ready",
                message="Every frozen validation check has a finalized result; failed science remains eligible.",
                reference=graph.manifest.exact_ref(),
            ),
            ReadinessFinding(
                code="promotion.payloads",
                status="ready",
                message="All declared artifact and input payload identities verified in durable owners.",
                reference=graph.attempt.exact_ref(),
            ),
        )
        policy_finding = ReadinessFinding(
            code="promotion.policy",
            status="blocked" if policy == "deny" else "ready",
            message=(
                reason
                if policy == "deny"
                else f"{reason} Execution additionally requires approval of this exact plan digest."
            ),
            reference=graph.run.project_spec,
        )
        closure = self._planned_closure(graph, protection.artifacts)
        native = tuple(
            NativeProtectionDestination(
                backend_id=item.backend_id,
                repository_identity=item.repository_identity,
                reference_name=item.reference_name,
                expected_revision=item.expected_revision,
            )
            for item in protection.destinations
        )
        effects = [
            ProposedEffect(
                kind="delivery-create",
                owner=self._generated_records_owner,
                description="Create the durable promotion delivery and allocated identity.",
                references=(request.selection.run,),
            ),
            ProposedEffect(
                kind="record-create",
                owner=self._generated_records_owner,
                description="Create the exact PolicyDecision, input ArtifactRefs, and Promotion record.",
                references=closure.records,
            ),
        ]
        effects.extend(
            ProposedEffect(
                kind="native-protection",
                owner=item.backend_id,
                description=f"Create and verify local protected reference {item.reference_name}.",
                references=(request.selection.run,),
            )
            for item in native
        )
        effects.append(
            ProposedEffect(
                kind="lifecycle-append",
                owner=self._generated_records_owner,
                description="Append the Run VERIFIED to PROMOTED transition.",
                references=(request.selection.run,),
            )
        )
        plan = PromotionPlan(
            selection=request.selection,
            actor=request.actor,
            rationale=request.rationale,
            intended_use=request.intended_use,
            closure=closure,
            owners=self._owners,
            checks=checks,
            policy_project=specification_ref(self._project),
            site_profile=self._site_provenance,
            policy_decision=None,
            policy_findings=(policy_finding,),
            proposed_effects=tuple(effects),
            native_destinations=native,
        )
        return plan, (*checks, policy_finding)

    def _decision(self, stored, graph, protection):
        _policy, reason = self._effective_policy()
        return PolicyDecision(
            schema_version=1,
            id=stored.decision_id,
            project=graph.run.project_spec,
            action="artifact-promotion",
            subject=graph.run.exact_ref(),
            request={
                "id": stored.promotion_id,
                "schema_version": 1,
                "canonicalization": "ar-jcs-v1",
                "digest": protection.authorization_digest,
            },
            outcome="allow",
            reasons=(
                {
                    "code": "caller-approval",
                    "detail": "The operator approved the exact complete promotion plan.",
                },
            ),
            constraints=(
                {
                    "id": "approval-policy",
                    "satisfied": True,
                    "detail": reason,
                },
                {
                    "id": "approved-plan",
                    "satisfied": True,
                    "detail": stored.approved_plan,
                },
            ),
            capabilities=(),
            actor=stored.request.actor,
            decided_at=stored.promoted_at,
        )

    def _effective_policy(self):
        project_rule = next(
            (
                item
                for item in self._project.approvals.rules
                if item.action == "artifact-promotion"
            ),
            None,
        )
        decision = self._project.approvals.decision_for("artifact-promotion")
        reason = (
            project_rule.reason
            if project_rule is not None
            else "The Project approval fallback applies."
        )
        site_project = next(
            (
                item
                for item in (
                    () if self._site_profile is None else self._site_profile.projects
                )
                if item.project_uid == self._project.project_uid
            ),
            None,
        )
        site_rule = next(
            (
                item
                for item in (
                    () if site_project is None else site_project.approval_rules
                )
                if item.action == "artifact-promotion"
            ),
            None,
        )
        ranks = {"allow": 0, "require-approval": 1, "deny": 2}
        if site_rule is not None and ranks[site_rule.decision] > ranks[decision]:
            decision, reason = site_rule.decision, site_rule.reason
        return decision, reason

    def _historical_specs(self, run, context):
        if run.project_spec != specification_ref(self._project):
            raise ValueError("current policy Project differs from the source Project")
        for reference, model in (
            (run.project_spec, ProjectSpec),
            (run.study_spec, StudySpec),
            (run.experiment_spec, ExperimentSpec),
        ):
            if not isinstance(
                self._specifications.read(reference, context=context), model
            ):
                raise ValueError("historical specification has the wrong type")

    def _predecessors(self, manifest, context):
        result = []
        current = manifest
        while current.predecessor is not None:
            current = self._records.read(
                current.predecessor, RunEvidenceManifest, context=context
            )
            result.append(current)
        return tuple(result)

    def _load(self, references, model, context):
        return tuple(
            self._records.read(item, model, context=context) for item in references
        )

    def _planned_closure(self, graph, artifacts):
        records = _record_refs(
            (
                graph.run,
                graph.manifest,
                graph.attempt,
                *graph.attempts,
                *graph.observations,
                *graph.results,
                *graph.comparisons,
                *graph.predecessors,
                *artifacts,
            )
        )
        return ProtectedClosure(
            specifications=tuple(
                sorted(
                    {
                        graph.run.project_spec,
                        graph.run.study_spec,
                        graph.run.experiment_spec,
                    },
                    key=lambda item: (item.kind, item.digest),
                )
            ),
            records=records,
            artifacts=tuple(item.exact_ref() for item in artifacts),
        )

    def _promotion_closure(self, graph, artifacts, decision):
        planned = self._planned_closure(graph, artifacts)
        return PromotionClosure(
            specifications=planned.specifications,
            records=tuple(
                sorted(
                    {*planned.records, decision},
                    key=lambda item: (item.kind, item.id, item.digest),
                )
            ),
            artifacts=planned.artifacts,
        )

    def _require_no_conflict(self, promotion, context):
        for _reference, existing in self._record_queries.find(
            "promotion", Promotion, context=context
        ):
            if existing.selection.run != promotion.selection.run:
                continue
            if existing != promotion:
                raise framework_failure(
                    "conflict.already-exists",
                    "This Run already has a different effective promotion selection.",
                    context=context,
                    retry="never",
                    effect="partial",
                )

    def _require_available_selection(self, run, promotion_id, context):
        for reference, existing in self._record_queries.find(
            "promotion", Promotion, context=context
        ):
            if existing.selection.run == run and reference.id != promotion_id:
                raise framework_failure(
                    "conflict.already-exists",
                    "This Run already has a different effective promotion selection.",
                    context=context,
                    retry="never",
                    effect="none",
                )

    def _append_lifecycle(self, graph, promotion, stored, context):
        history = self._lifecycle.read(graph.run.id, context=context)
        state = project_run_state(history)
        event = RunLifecycleEvent(
            schema_version=1,
            sequence=len(history) + (0 if state == "promoted" else 1),
            occurred_at=stored.promoted_at,
            idempotency_key=f"promotion:{stored.promotion_id}",
            detail="Exact approved local evidence closure retained.",
            run=graph.run.exact_ref(),
            state="promoted",
            selection=promotion,
        )
        if state == "promoted":
            existing = history[-1]
            if existing != event:
                raise framework_failure(
                    "conflict.already-exists",
                    "Run lifecycle is promoted by another selection.",
                    context=context,
                    retry="never",
                    effect="partial",
                )
            return
        self._lifecycle.append(graph.run.id, event, context=context)

    def _verify_promotion(self, promotion, protection, decision, context):
        stored = self._records.read(promotion.exact_ref(), Promotion, context=context)
        if stored != promotion:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Promotion record failed immutable readback verification.",
                context=context,
                retry="never",
                effect="partial",
            )
        protected = self._protection.verify(protection, decision, context=context)
        if protected.native_evidence != promotion.backend_references:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Backend protection evidence differs from the Promotion record.",
                context=context,
                retry="never",
                effect="none",
            )
        return (
            ReadinessFinding(
                code="promotion.closure-verified",
                status="ready",
                message="Complete declared local closure and backend roots verified.",
                reference=promotion.exact_ref(),
            ),
        )

    @staticmethod
    def _require_ready(findings, context):
        if any(item.status != "ready" for item in findings):
            raise framework_failure(
                "policy.denied",
                "Effective policy denies this promotion plan.",
                context=context,
                retry="never",
                effect="none",
            )

    def _require_same_intent(self, descriptor, digest, payload, context):
        if (
            descriptor.project_uid != self._project.project_uid
            or descriptor.intent_digest != digest
            or descriptor.intent_payload != payload
        ):
            raise framework_failure(
                "conflict.idempotency",
                "Promotion delivery key is bound to different caller intent.",
                context=context,
                retry="never",
                effect="none",
            )

    @staticmethod
    def _stored_request(descriptor, context):
        try:
            value = _StoredPromotionRequest.model_validate_json(
                descriptor.request_payload
            )
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "Durable promotion request is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if canonical_digest(value) != descriptor.request_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Durable promotion request digest differs from its payload.",
                context=context,
                retry="never",
                effect="none",
            )
        return value

    @staticmethod
    def _stored_result(descriptor, context):
        try:
            result = RunPromotionResult.model_validate_json(descriptor.result_payload)
        except ValueError as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "Durable promotion result is invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if canonical_digest(result) != descriptor.result_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Durable promotion result digest differs from its payload.",
                context=context,
                retry="never",
                effect="none",
            )
        return result


def _validation_summary(results):
    statuses = [finding.status for result in results for finding in result.findings]
    return PromotionValidationSummary(
        results=tuple(item.exact_ref() for item in results),
        passed=statuses.count("passed"),
        failed=statuses.count("failed"),
        unavailable=statuses.count("unavailable"),
    )


def _record_refs(records):
    values = {item.exact_ref() for item in records}
    return tuple(sorted(values, key=lambda item: (item.kind, item.id, item.digest)))


def _stable_uuid4(seed, label):
    raw = bytearray(hashlib.sha256(f"{seed}\0{label}".encode()).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


__all__ = ["RunPromotionService"]

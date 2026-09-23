"""Create-once, read-back-verified local DVC retention roots.

The trusted caller supplies authorization and an allocated promotion ID. This
primitive neither makes a curation decision nor publishes, deletes, or runs GC.
"""

import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter

from agentic_researcher.adapters.dvc.admission import require_dvc_mutation
from agentic_researcher.adapters.dvc.commands import DvcCommandFactory
from agentic_researcher.adapters.dvc.comparison import DvcEvidenceQueries
from agentic_researcher.adapters.dvc.repository import _NeverCancelled
from agentic_researcher.adapters.dvc.retention_names import retention_ref
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    Observation,
    PolicyDecision,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    ValidationResult,
    canonical_bytes,
    canonical_digest,
    project_run_state,
    raw_octets_digest,
    validate_run_evidence_manifest,
)
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcOperationEvidence,
    DvcRetainedObject,
    DvcRetentionReceipt,
    DvcRetentionRootRequest,
    DvcRetentionRootResult,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.repositories import (
    IdempotencyRepository,
    ImmutableRecordRepository,
    LifecycleJournal,
    SpecificationRepository,
)


def retention_request_digest(request: DvcRetentionRootRequest) -> str:
    """Policy-request identity, excluding the authorization record itself.

    Compute this before persisting the allowed decision, then attach its exact
    ref. Inventory ordering is immaterial; duplicate members are not accepted.
    """
    selected = request.selection
    if selected is None:
        raise ValueError("exact retention selection is required")
    return canonical_digest(
        {
            "protocol": "dvc-retention-v1",
            "promotion_id": selected.promotion_id,
            "run": selected.run,
            "manifest": selected.manifest,
            "attempt": selected.attempt,
            "experiment_oid": request.experiment_oid,
            "branch_name": request.branch_name,
            "protected_artifacts": sorted(
                (
                    artifact.exact_ref().model_dump(mode="json")
                    for artifact in request.protected_artifacts
                ),
                key=lambda ref: (ref["id"], ref["digest"]),
            ),
        }
    )


@dataclass(frozen=True, slots=True)
class _Proof:
    run: Run
    manifest: RunEvidenceManifest
    attempt: ExecutionAttempt
    full_ref: str
    object_format: str
    objects: tuple[DvcRetainedObject, ...]


class DvcRetentionRoots(DvcEvidenceQueries):
    """The typed retention operations, backed by exact records and journals."""

    def __init__(
        self,
        *,
        records: ImmutableRecordRepository,
        specifications: SpecificationRepository,
        lifecycle: LifecycleJournal[RunLifecycleEvent],
        journal: IdempotencyRepository,
        clock=None,
        **configuration,
    ):
        super().__init__(**configuration)
        self._records, self._specifications = records, specifications
        self._lifecycle, self._journal = lifecycle, journal
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _error(
        code, message, context, *, effect="none", retry="after-change", details=None
    ):
        return framework_failure(
            code,
            message,
            context=context,
            effect=effect,
            retry=retry,
            details=details or {},
        )

    @staticmethod
    def _binding_context(full_ref, context):
        return OperationContext(
            context.correlation_id,
            "dvc.retention-binding",
            full_ref,
            "dvc.retention-binding",
        )

    def _prepare(self, request, context):
        selection = request.selection
        if selection is None or selection.authorization is None:
            raise self._error(
                "input.invalid",
                "Exact authorized retention selection is required.",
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
        artifacts = load(manifest.artifacts, ArtifactRef)
        results = load(manifest.validation_results, ValidationResult)
        observations = load(manifest.observations, Observation)
        comparisons = load(manifest.comparisons, Comparison)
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
            artifacts=artifacts,
            validation_results=results,
            observations=observations,
            comparisons=comparisons,
            predecessor=predecessor,
        )
        if not {
            artifact.exact_ref()
            for attempt in attempts
            for artifact in attempt.artifacts
        }.issubset(manifest.artifacts):
            raise self._error(
                "integrity.incomplete-inventory",
                "Manifest omits finalized attempt artifacts.",
                context,
            )
        # Multi-Run comparison closure needs separately selected roots. Do not
        # silently claim that a single commit protects peer experiment payloads.
        if comparisons:
            raise self._error(
                "capability.unsupported",
                "Cross-Run comparison closure requires separate authorized roots; select the exact execution manifest.",
                context,
            )
        selected = [
            attempt for attempt in attempts if attempt.exact_ref() == selection.attempt
        ]
        if len(selected) != 1:
            raise self._error(
                "state.not-ready",
                "Selected attempt is absent from the exact manifest.",
                context,
            )
        attempt = selected[0]
        history = self._lifecycle.read(run.id, context=context)
        state = project_run_state(history)
        if state not in {"verified", "promoted"} or any(
            event.run != run.exact_ref() for event in history
        ):
            raise self._error(
                "state.not-ready", "Retention requires an exact VERIFIED Run.", context
            )
        if state == "promoted" and (
            history[-1].selection is None
            or history[-1].selection.id != selection.promotion_id
        ):
            raise self._error(
                "conflict.already-exists",
                "Run lifecycle is promoted by another selection.",
                context,
            )
        executed = next(event for event in history if event.state == "executed")
        verified = history[-1]
        if executed.successful_attempt != selection.attempt or not set(
            verified.validation_results
        ).issubset(manifest.validation_results):
            raise self._error(
                "integrity.incomplete-inventory",
                "Lifecycle evidence is absent from the selected manifest.",
                context,
            )
        if {result.check.member_id for result in results} != {
            check.id for check in run.validation_checks
        }:
            raise self._error(
                "integrity.incomplete-inventory",
                "Every frozen check must have finalized validation evidence.",
                context,
            )
        for reference in (run.project_spec, run.study_spec, run.experiment_spec):
            self._specifications.read(reference, context=context)
        policy = self._records.read(
            selection.authorization, PolicyDecision, context=context
        )
        if (
            policy.project != run.project_spec
            or policy.subject != selection.run
            or policy.action != "artifact-promotion"
            or policy.outcome != "allow"
            or policy.request.id != selection.promotion_id
            or policy.request.digest != retention_request_digest(request)
        ):
            raise self._error(
                "policy.denied",
                "Authorization does not allow this exact retention request.",
                context,
            )
        oid, location = self._selection(run, attempt, context)
        self._location(request.location, context=context)
        full_ref = retention_ref(run.project_spec.project_uid, selection.promotion_id)
        if (
            request.branch_name != full_ref.removeprefix("refs/heads/")
            or request.experiment_oid != oid
            or request.location.working_directory.logical_path
            != location.working_directory.logical_path
        ):
            raise self._error(
                "reference.stale",
                "Retention selectors contradict the exact selection.",
                context,
            )
        root = Path(self.resolver.project_root.physical_root)
        for directory in (".git", ".dvc"):
            self.resolver.authorize(
                directory, "read", expected_kind="directory", context=context
            )
        self._ref_directories(full_ref, context)
        object_format = self._git_line("object-format", root, context=context)
        if (
            object_format not in {"sha1", "sha256"}
            or len(oid) != {"sha1": 40, "sha256": 64}[object_format]
        ):
            raise self._error(
                "reference.stale",
                "Git object format differs from frozen identities.",
                context,
            )
        self._git.run(
            "revision-ancestor",
            cwd=root,
            revision=oid,
            path=run.code_identity.revision,
            context=context,
        )
        self._known_metrics(run, oid, context)  # verifies frozen pipeline octets
        self._outputs(run, attempt, oid, context)
        for artifact in artifacts:
            store = self._stores.get(artifact.owning_backend)
            if (
                store is None
                or store.owner_id != artifact.owning_backend
                or store.durability != "durable"
            ):
                raise self._error(
                    "integrity.ambiguous-owner",
                    "Protected evidence requires its declared durable owner.",
                    context,
                )
            store.verify(artifact, context=context)
        expected = {
            artifact.exact_ref()
            for artifact in artifacts
            if hasattr(self._stores[artifact.owning_backend], "_locator")
        }
        supplied = {artifact.exact_ref() for artifact in request.protected_artifacts}
        if len(supplied) != len(request.protected_artifacts) or not expected.issubset(
            supplied
        ):
            raise self._error(
                "integrity.incomplete-inventory",
                "Protected DVC artifact inventory is duplicate or incomplete.",
                context,
            )
        frozen = {
            identity.id: identity.identity.value
            for identity in run.dependency_identities
        }
        inputs, objects, paths = set(), [], set()
        for artifact in request.protected_artifacts:
            if (
                self._records.read(artifact.exact_ref(), ArtifactRef, context=context)
                != artifact
            ):
                raise ValueError("protected artifact record mismatch")
            store = self._stores.get(artifact.owning_backend)
            if (
                store is None
                or not hasattr(store, "_locator")
                or store.durability != "durable"
            ):
                raise self._error(
                    "integrity.ambiguous-owner",
                    "Protected inventory must contain exact durable DVC-owned artifacts.",
                    context,
                )
            path, metadata, stage, revision = store._locator(artifact, context)
            if path in paths or revision not in {oid, run.code_identity.revision}:
                raise self._error(
                    "integrity.incomplete-inventory",
                    "Protected paths/revisions are ambiguous or incompatible.",
                    context,
                )
            paths.add(path)
            store.verify(artifact, context=context)
            obj = store._object(path, metadata, stage, oid, context)
            own_obj = store._object(path, metadata, stage, revision, context)
            if obj != own_obj:
                raise self._error(
                    "capability.incompatible",
                    "Selected commit does not root this exact artifact object.",
                    context,
                )
            payload = self._git.run(
                "revision-file", cwd=root, revision=oid, path=metadata, context=context
            )
            if artifact.role == "input" and stage is None:
                matches = [
                    index
                    for index, value in enumerate(run.inputs)
                    if frozen.get(f"dvc-input-binding-{index}")
                    == canonical_digest(
                        {"id": value.id, "path": path, "pointer": metadata}
                    )
                    and frozen.get(f"dvc-input-{index}") == artifact.content_digest
                    and frozen.get(f"dvc-input-pointer-{index}")
                    == raw_octets_digest(payload)
                ]
                if len(matches) != 1 or matches[0] in inputs:
                    raise self._error(
                        "integrity.incomplete-inventory",
                        "Input does not match its frozen binding/content/pointer.",
                        context,
                    )
                inputs.add(matches[0])
            elif artifact.exact_ref() not in expected:
                raise self._error(
                    "integrity.incomplete-inventory",
                    "Undeclared protected artifact.",
                    context,
                )
            objects.append(
                DvcRetainedObject(
                    artifact.exact_ref(),
                    oid,
                    metadata,
                    raw_octets_digest(payload),
                    stage,
                    DvcArtifactIdentity(
                        path, obj.object_id, artifact.content_digest, obj.size_bytes
                    ),
                )
            )
        if inputs != set(range(len(run.inputs))):
            raise self._error(
                "integrity.incomplete-inventory",
                "Frozen DVC inputs are missing from protected inventory.",
                context,
            )
        return _Proof(
            run,
            manifest,
            attempt,
            full_ref,
            object_format,
            tuple(
                sorted(objects, key=lambda obj: (obj.identity.path, obj.artifact.id))
            ),
        )

    def _ref_directories(self, full_ref, context):
        # Inspect existing parents without creating them or following links.
        # DVC owns creation; linked worktrees and external Git directories are
        # deliberately outside this local-repository primitive.
        for prefix in (".git", ".git/logs"):
            parts = full_ref.split("/")[:-1]
            for length in range(len(parts) + 1):
                directory = "/".join((prefix, *parts[:length]))
                try:
                    self.resolver.authorize(
                        directory, "read", expected_kind="directory", context=context
                    )
                except FrameworkFailure as error:
                    if error.code != "reference.not-found":
                        raise
                    break
            self._optional_file(f"{prefix}/{full_ref}", context)
        for path in (".git/packed-refs", ".git/config", ".git/HEAD"):
            self._optional_file(path, context)
        for path in (".git/commondir", ".git/objects/info/alternates"):
            if self._optional_file(path, context):
                raise self._error(
                    "capability.unsupported",
                    "External/shared Git directories and object stores are unsupported.",
                    context,
                )

    def _optional_file(self, path, context):
        try:
            self.resolver.authorize(path, "read", expected_kind="file", context=context)
            return True
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
            return False

    def _ref(self, proof, context):
        raw = self._git.run(
            "retention-ref",
            cwd=Path(self.resolver.project_root.physical_root),
            path=proof.full_ref,
            context=context,
        )
        if not raw:
            return None
        fields = raw.decode("utf-8").removesuffix("\n").split("\x00")
        if (
            len(fields) != 4
            or fields[0] != proof.full_ref
            or fields[1] != "commit"
            or fields[3]
            or len(fields[2]) != {"sha1": 40, "sha256": 64}[proof.object_format]
            or re.fullmatch("[0-9a-f]+", fields[2]) is None
        ):
            return "invalid"
        return fields[2]

    def _receipt(self, request, proof, digest, creation, evidence=None):
        frozen = {
            identity.id: identity.identity.value
            for identity in proof.run.dependency_identities
        }
        identities = {
            identity.id: identity.identity.value
            for identity in proof.attempt.identities
        }
        return DvcRetentionReceipt(
            1,
            proof.full_ref,
            proof.run.project_spec.project_uid,
            request.selection.promotion_id,
            frozen["dvc-repository-baseline"],
            identities["dvc-experiment-revision"],
            proof.object_format,
            request.selection,
            proof.objects,
            digest,
            creation,
            max(self._clock(), proof.manifest.created_at),
            evidence,
        )

    @staticmethod
    def _result(request, receipt):
        return DvcRetentionRootResult(
            request.branch_name,
            request.experiment_oid,
            True,
            receipt.command_evidence,
            receipt,
        )

    def _verify(self, request, proof, binding, digest, context):
        saved = None if binding is None else binding.payload_for("retention.receipt")
        actual = self._ref(proof, context)
        if actual != request.experiment_oid:
            raise self._error(
                "integrity.digest-mismatch"
                if saved
                else "reference.not-found"
                if actual is None
                else "conflict.already-exists",
                "Protected ref is absent, changed, symbolic, or not the selected commit.",
                context,
            )
        if saved is None:
            return self._receipt(request, proof, digest, "existing")
        receipt = TypeAdapter(DvcRetentionReceipt).validate_json(saved)
        expected = self._receipt(request, proof, digest, receipt.creation)
        command_payload = binding.payload_for("retention.command")
        command_evidence = (
            None
            if command_payload is None
            else TypeAdapter(DvcOperationEvidence).validate_json(command_payload)
        )
        if (
            receipt.schema_version != 1
            or receipt.full_ref != proof.full_ref
            or receipt.selection != request.selection
            or receipt.request_digest != digest
            or receipt.protected_objects != proof.objects
            or receipt.object_format != proof.object_format
            or receipt.project_uid != proof.run.project_spec.project_uid
            or receipt.promotion_id != expected.promotion_id
            or receipt.baseline_identity != expected.baseline_identity
            or receipt.experiment_identity != expected.experiment_identity
            or receipt.verified_at < proof.manifest.created_at
            or receipt.command_evidence != command_evidence
            or (receipt.creation == "existing")
            != ("retention.intent" not in binding.completed_steps)
            or (
                receipt.creation == "created"
                and (command_evidence is None or command_evidence.exit_status != 0)
            )
        ):
            raise self._error(
                "integrity.digest-mismatch",
                "Saved receipt contradicts the exact current protection proof.",
                context,
            )
        return receipt

    def verify_retention_root(self, request, *, context):
        if request.selection is None or request.selection.authorization is None:
            raise self._error(
                "input.invalid", "Exact authorized selection is required.", context
            )
        try:
            digest = canonical_digest(
                (retention_request_digest(request), request.selection.authorization)
            )
            proof = self._prepare(request, context)
            binding = self._journal.read(
                context=self._binding_context(proof.full_ref, context)
            )
            if binding is not None and binding.request_digest != digest:
                raise self._error(
                    "conflict.already-exists",
                    "Protected ref is bound to another selection.",
                    context,
                )
            return self._result(
                request, self._verify(request, proof, binding, digest, context)
            )
        except (ValueError, TypeError, KeyError) as error:
            raise self._error(
                "integrity.corrupt-record", str(error), context
            ) from error

    def create_retention_root(self, request, *, context):
        if request.selection is None or request.selection.authorization is None:
            raise self._error(
                "input.invalid", "Exact authorized selection is required.", context
            )
        if context.idempotency_key is None or context.reconciliation_operation is None:
            raise self._error(
                "input.invalid",
                "Retention creation requires an idempotency key and reconciliation operation.",
                context,
            )
        binding, binding_context, native = None, None, None
        try:
            digest = canonical_digest(
                (retention_request_digest(request), request.selection.authorization)
            )
            caller = self._journal.reserve(digest, context=context)
            proof = self._prepare(request, context)
            binding_context = self._binding_context(proof.full_ref, context)
            prior = self._journal.read(context=binding_context)
            if prior is not None and prior.request_digest != digest:
                raise self._error(
                    "conflict.already-exists",
                    "Protected ref is bound to another selection.",
                    context,
                )
            actual = self._ref(proof, context)
            if actual is not None and actual != request.experiment_oid:
                raise self._error(
                    "integrity.digest-mismatch"
                    if prior is not None and prior.payload_for("retention.receipt")
                    else "conflict.already-exists",
                    "Protected ref resolves to a different object.",
                    context,
                )
            try:
                binding = self._journal.reserve(digest, context=binding_context)
            except FrameworkFailure as error:
                if error.code != "conflict.idempotency":
                    raise
                raise self._error(
                    "conflict.already-exists",
                    "Another delivery bound this protected ref to a different selection.",
                    context,
                ) from error
            if binding.payload_for("retention.receipt") is not None:
                receipt = self._verify(request, proof, binding, digest, context)
            else:
                if actual is None and "retention.intent" in binding.completed_steps:
                    raise self._error(
                        "execution.lost",
                        "Prior creation has no proven ref; redelivery never resubmits it.",
                        context,
                        effect="unknown",
                        retry="unknown",
                    )
                creation = "existing"
                if actual is None:
                    self._require_creation(context)
                    # Intent is durable before entering the bounded native runner.
                    try:
                        binding = self._journal.record_step(
                            binding,
                            "retention.intent",
                            payload=canonical_bytes(
                                {"submission_id": str(uuid4())}
                            ).decode(),
                            context=binding_context,
                        )
                    except FrameworkFailure as error:
                        if error.code != "conflict.idempotency":
                            raise
                        raise self._error(
                            "execution.lost",
                            "Another delivery owns the creation intent; reconcile without resubmission.",
                            context,
                            effect="unknown",
                            retry="unknown",
                        ) from error
                    command = DvcCommandFactory.retention_branch(
                        request.experiment_oid, request.branch_name
                    )
                    native = self._runner.run(
                        command,
                        executable=self.admission.executable,
                        admission=self.admission,
                        resolver=self.resolver,
                        working_directory=request.location.working_directory,
                        logs=self._logs(command),
                        cancellation=_NeverCancelled(),
                        timeout_seconds=10.0,
                        context=context,
                    )
                    binding = self._journal.record_step(
                        binding,
                        "retention.command",
                        payload=canonical_bytes(
                            asdict(native.operation_evidence())
                        ).decode(),
                        context=binding_context,
                    )
                    actual = self._ref(proof, context)
                    if actual != request.experiment_oid:
                        raise self._error(
                            "conflict.already-exists"
                            if actual is not None
                            else "execution.lost",
                            "Native creation did not establish the selected protected ref.",
                            context,
                            effect="none" if actual is not None else "unknown",
                            retry="after-change" if actual is not None else "unknown",
                            details={
                                "stdout_ref": native.stdout_ref,
                                "stderr_ref": native.stderr_ref,
                            },
                        )
                    creation = (
                        "created" if native.state == "succeeded" else "reconciled"
                    )
                elif "retention.intent" in binding.completed_steps:
                    creation = "reconciled"
                proof = self._prepare(request, context)  # metadata and payload readback
                evidence_payload = binding.payload_for("retention.command")
                evidence = (
                    None
                    if evidence_payload is None
                    else TypeAdapter(DvcOperationEvidence).validate_json(
                        evidence_payload
                    )
                )
                receipt = self._receipt(request, proof, digest, creation, evidence)
                if self._ref(proof, context) != request.experiment_oid:
                    raise self._error(
                        "integrity.digest-mismatch",
                        "Protected ref changed during verification.",
                        context,
                        effect="partial",
                    )
                binding = self._journal.record_step(
                    binding,
                    "retention.receipt",
                    payload=canonical_bytes(asdict(receipt)).decode(),
                    context=binding_context,
                )
            if binding.state != "completed":
                self._journal.complete(
                    binding, request.selection.manifest, context=binding_context
                )
            if caller.state != "completed":
                self._journal.complete(
                    caller, request.selection.manifest, context=context
                )
            return self._result(request, receipt)
        except FrameworkFailure as error:
            if error.code == "conflict.already-exists":
                raise
            saved = binding
            if binding_context is not None:
                try:
                    saved = self._journal.read(context=binding_context) or binding
                except FrameworkFailure:
                    pass
            if (
                saved is not None
                and "retention.intent" in saved.completed_steps
                and saved.state != "completed"
                and error.error.error.effect != "complete"
            ):
                actual = None
                try:
                    actual = self._ref(proof, context)
                except FrameworkFailure:
                    pass
                raise self._error(
                    error.code,
                    str(error),
                    context,
                    effect="partial" if actual == request.experiment_oid else "unknown",
                    retry=error.error.error.retry,
                    details=error.error.error.details,
                ) from error
            raise
        except (ValueError, TypeError, KeyError, OSError) as error:
            effect = "none"
            if binding is not None and "retention.intent" in binding.completed_steps:
                effect = "unknown"
                try:
                    if self._ref(proof, context) == request.experiment_oid:
                        effect = "partial"
                except (FrameworkFailure, ValueError, TypeError, KeyError, OSError):
                    pass
            raise self._error(
                "integrity.corrupt-record"
                if isinstance(error, (ValueError, KeyError))
                else "internal.unexpected",
                str(error),
                context,
                effect=effect,
                retry="unknown" if effect == "unknown" else "after-change",
            ) from error

    def _require_creation(self, context):
        require_dvc_mutation(
            self.admission, required_capabilities=("retention-branch",), context=context
        )

"""Local artifact and optional DVC-root protection for approved promotions."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import replace

from agentic_researcher.adapters.dvc.retention import retention_request_digest
from agentic_researcher.adapters.dvc.retention_names import retention_ref
from agentic_researcher.domain import (
    ArtifactRef,
    IdentityValue,
    NamedIdentity,
    canonical_digest,
)
from agentic_researcher.domain.input_bindings import DvcInputLocator, FileInputLocator
from agentic_researcher.ports.artifacts import (
    ArtifactCaptureRequest,
    BoundArtifactCaptureRequest,
)
from agentic_researcher.ports.dvc import (
    DvcRepositoryLocation,
    DvcRetentionRootRequest,
    DvcRetentionSelection,
)
from agentic_researcher.ports.errors import framework_failure
from agentic_researcher.ports.promotions import (
    PromotionProtectionDestination,
    PromotionProtectionPlan,
    PromotionProtectionResult,
)


class LocalPromotionProtection:
    """Verify durable owners and register exact frozen input payloads."""

    def __init__(self, *, stores, input_stores, resolver, records) -> None:
        self._stores = dict(stores)
        self._input_stores = dict(input_stores)
        self._resolver = resolver
        self._records = records
        self._planned_requests: dict[
            str, tuple[tuple[object, object, ArtifactRef], ...]
        ] = {}

    def plan(self, promotion_id, run, manifest, attempt, artifacts, *, context):
        del manifest
        self._verify_existing(artifacts, context)
        requests = []
        inputs = []
        for index, item in enumerate(run.inputs):
            binding = getattr(item, "binding", None)
            if binding is None:
                raise framework_failure(
                    "capability.unsupported",
                    "Promotion requires exact portable input bindings.",
                    context=context,
                    retry="after-change",
                    effect="none",
                )
            content = binding.content
            store = self._input_stores.get(content.backend_id)
            if store is None or getattr(store, "durability", None) != "durable":
                raise framework_failure(
                    "capability.unavailable",
                    "A durable frozen-input owner is unavailable.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"backend_id": content.backend_id},
                )
            artifact_id = _stable_uuid4(promotion_id, f"input:{index}:{item.id}")
            locator = content.locator
            if isinstance(locator, FileInputLocator):
                source = self._resolver.authorize(
                    locator.path, "hash", expected_kind="file", context=context
                )
                request = ArtifactCaptureRequest(
                    source,
                    artifact_id,
                    "application/octet-stream",
                    "input",
                    content.sha256,
                    content.size_bytes,
                )
                artifact = store.plan_capture(request, context=context)
            elif isinstance(locator, DvcInputLocator):
                store.bind_attempt(attempt)
                request = BoundArtifactCaptureRequest(
                    locator.member_path,
                    artifact_id,
                    "application/octet-stream",
                    "input",
                    content.sha256,
                    content.size_bytes,
                )
                artifact = store.plan_bound(request, context=context)
            else:  # pragma: no cover - closed discriminator
                raise TypeError("unsupported input locator")
            inputs.append(artifact)
            requests.append((store, request, artifact))
        all_artifacts = _unique_artifacts((*artifacts, *inputs))
        digest = canonical_digest(
            {
                "protocol": "local-promotion-protection-v1",
                "promotion_id": promotion_id,
                "run": run.exact_ref(),
                "attempt": attempt.exact_ref(),
                "artifacts": tuple(item.exact_ref() for item in all_artifacts),
            }
        )
        plan = PromotionProtectionPlan(
            promotion_id, all_artifacts, tuple(inputs), (), digest
        )
        self._planned_requests[digest] = tuple(requests)
        return plan

    def protect(self, plan, authorization, *, context):
        self._require_authorization(plan, authorization, context)
        self._materialize_inputs(plan, context)
        return self.verify(plan, authorization, context=context)

    def verify(self, plan, authorization, *, context):
        self._require_authorization(plan, authorization, context)
        for artifact in plan.artifacts:
            stored = self._records.read(
                artifact.exact_ref(), ArtifactRef, context=context
            )
            if stored != artifact:
                raise framework_failure(
                    "integrity.digest-mismatch",
                    "Protected artifact record changed after publication.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            store = self._stores.get(artifact.owning_backend) or self._input_stores.get(
                artifact.owning_backend
            )
            if store is None or getattr(store, "durability", None) != "durable":
                raise framework_failure(
                    "integrity.ambiguous-owner",
                    "Protected artifact has no available durable owner.",
                    context=context,
                    retry="after-change",
                    effect="none",
                )
            store.verify(artifact, context=context)
        return PromotionProtectionResult(plan.artifacts, ())

    def _verify_existing(self, artifacts, context):
        for artifact in artifacts:
            store = self._stores.get(artifact.owning_backend)
            if store is None or getattr(store, "durability", None) != "durable":
                raise framework_failure(
                    "integrity.ambiguous-owner",
                    "Promotion requires every artifact's declared durable owner.",
                    context=context,
                    retry="after-change",
                    effect="none",
                )
            store.verify(artifact, context=context)

    def _materialize_inputs(self, plan, context):
        requests = self._planned_requests.get(plan.authorization_digest)
        if requests is None:
            raise framework_failure(
                "reference.stale",
                "The approved input protection plan is no longer available.",
                context=context,
                retry="after-change",
                effect="none",
            )
        for store, request, planned in requests:
            if isinstance(request, BoundArtifactCaptureRequest):
                actual = store.capture_bound(request, context=context)
            else:
                actual = store.capture(request, context=context)
            if actual != planned:
                raise framework_failure(
                    "state.path-changed",
                    "Frozen input protection differs from the approved plan.",
                    context=context,
                    retry="after-change",
                    effect="partial",
                )
            self._records.create(actual, context=context)

    @staticmethod
    def _require_authorization(plan, authorization, context):
        if (
            authorization.outcome != "allow"
            or authorization.action != "artifact-promotion"
            or authorization.request.id != plan.promotion_id
            or authorization.request.digest != plan.authorization_digest
        ):
            raise framework_failure(
                "policy.denied",
                "Policy decision does not authorize this exact protection plan.",
                context=context,
                retry="never",
                effect="none",
            )


class DvcPromotionProtection(LocalPromotionProtection):
    """Add one create-once DVC retention ref to the framework closure."""

    def __init__(self, *, roots, location: DvcRepositoryLocation, **configuration):
        super().__init__(**configuration)
        self._roots = roots
        self._location = location
        self._dvc_requests = {}

    def plan(self, promotion_id, run, manifest, attempt, artifacts, *, context):
        local = super().plan(
            promotion_id, run, manifest, attempt, artifacts, context=context
        )
        oid = _experiment_oid(attempt, context)
        branch = retention_ref(run.project_spec.project_uid, promotion_id).removeprefix(
            "refs/heads/"
        )
        selection = DvcRetentionSelection(
            promotion_id, run.exact_ref(), manifest.exact_ref(), attempt.exact_ref()
        )
        request = DvcRetentionRootRequest(
            self._location,
            oid,
            branch,
            tuple(
                item
                for item in local.artifacts
                if hasattr(
                    self._stores.get(item.owning_backend)
                    or self._input_stores.get(item.owning_backend),
                    "inspect_locator",
                )
            ),
            selection,
        )
        digest = retention_request_digest(request)
        self._dvc_requests[digest] = request
        self._planned_requests[digest] = self._planned_requests.pop(
            local.authorization_digest
        )
        destination = PromotionProtectionDestination(
            backend_id=next(
                item.owning_backend for item in request.protected_artifacts
            ),
            repository_identity=canonical_digest(
                {
                    "project": run.project_spec,
                    "repository": self._location.repository.logical_path,
                    "baseline": run.code_identity.revision,
                }
            ),
            reference_name=branch,
            expected_revision=oid,
        )
        return PromotionProtectionPlan(
            promotion_id,
            local.artifacts,
            local.input_artifacts,
            (destination,),
            digest,
        )

    def protect(self, plan, authorization, *, context):
        self._require_authorization(plan, authorization, context)
        self._materialize_inputs(plan, context)
        request = self._request(plan, authorization, context)
        result = self._roots.create_retention_root(request, context=context)
        if not result.verified or result.receipt is None:
            raise framework_failure(
                "storage.finalization-failed",
                "DVC retention root was not verified after creation.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        local = LocalPromotionProtection.verify(
            self, plan, authorization, context=context
        )
        return PromotionProtectionResult(
            local.artifacts,
            (_native_identity(result.receipt.full_ref, result.experiment_oid),),
        )

    def verify(self, plan, authorization, *, context):
        local = LocalPromotionProtection.verify(
            self, plan, authorization, context=context
        )
        result = self._roots.verify_retention_root(
            self._request(plan, authorization, context), context=context
        )
        if not result.verified or result.receipt is None:
            raise framework_failure(
                "integrity.digest-mismatch",
                "DVC retention root no longer verifies.",
                context=context,
                retry="never",
                effect="none",
            )
        return PromotionProtectionResult(
            local.artifacts,
            (_native_identity(result.receipt.full_ref, result.experiment_oid),),
        )

    def _request(self, plan, authorization, context):
        request = self._dvc_requests.get(plan.authorization_digest)
        if request is None:
            raise ValueError("DVC promotion plan has not been reconstructed")
        capability = self._resolver.authorize(
            ".",
            "read",
            expected_kind="directory",
            context=context,
        )
        return replace(
            request,
            location=DvcRepositoryLocation(capability, capability),
            selection=replace(
                request.selection, authorization=authorization.exact_ref()
            ),
        )


def _experiment_oid(attempt, context):
    candidates = [
        item.identity.value.rsplit(":", 1)[-1]
        for item in attempt.identities
        if item.id == "dvc-experiment-revision"
    ]
    if len(candidates) != 1:
        raise framework_failure(
            "integrity.incomplete-inventory",
            "Selected DVC attempt has no unique experiment revision.",
            context=context,
            retry="never",
            effect="none",
        )
    return candidates[0]


def _native_identity(reference, revision):
    return NamedIdentity(
        id="dvc-retention-ref",
        identity=IdentityValue(
            kind="local-dvc-retention-ref-v1", value=f"{reference}@{revision}"
        ),
    )


def _unique_artifacts(artifacts):
    values = {item.exact_ref(): item for item in artifacts}
    if len(values) != len(artifacts):
        raise ValueError("duplicate protected artifact references")
    return tuple(sorted(values.values(), key=lambda item: (item.role, item.id)))


def _stable_uuid4(seed, label):
    raw = bytearray(hashlib.sha256(f"{seed}\0{label}".encode()).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


__all__ = ["DvcPromotionProtection", "LocalPromotionProtection"]

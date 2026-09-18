"""Local retention state machine: immutable bindings and create-once recovery."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.dvc.retention import (
    DvcRetentionRoots,
    _Proof,
    retention_request_digest,
)
from agentic_researcher.adapters.dvc.retention_names import (
    retention_ref,
    validate_retention_ref,
)
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileIdempotencyRepository,
)
from agentic_researcher.domain import (
    ArtifactRef,
    NamedIdentity,
    canonical_digest,
    specification_ref,
)
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcOperationEvidence,
    DvcRetainedObject,
    DvcRetentionRootRequest,
    DvcRetentionSelection,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import (
    _local_project,
    _local_run,
    _terminal_attempt,
)
from tests.unit.test_dvc_executor import _FaultJournal
from tests.unit.test_evidence_records import _uuid

OID = "2" * 40
NOW = DOMAIN_TEST_VALUES.utc_timestamp


def _context(key="root-1"):
    return OperationContext(_uuid(1100), "dvc.retain", key, "dvc.retain")


class _RetentionFaultJournal(_FaultJournal):
    def complete(self, reservation, result, *, context):
        if self.step == "operation.complete" and not self.failed:
            self.failed = True
            if self.after:
                self.delegate.complete(reservation, result, context=context)
            raise framework_failure(
                "storage.write-failed",
                "Injected retention completion interruption.",
                context=context,
                retry="unknown",
                effect="partial",
            )
        return self.delegate.complete(reservation, result, context=context)


class _Roots(DvcRetentionRoots):
    """Isolate persistence/ref effects; integration tests exercise full proofs."""

    def __init__(self, root, *, journal=None):
        self._journal = journal or FileIdempotencyRepository(
            root, state_directory="retention"
        )
        self._clock = lambda: NOW
        self.ref = None
        self.calls = 0
        self.prepares = 0
        self.fail_verification = False
        self.native_state = "succeeded"
        self.native_creates = True
        self.native_raises = False
        self.admission = SimpleNamespace(executable=None)
        self.resolver = None
        self._logs = lambda command: None
        self._runner = SimpleNamespace(run=self._native)
        project = _local_project()
        run = _local_run(project)
        artifact = ArtifactRef(
            schema_version=1,
            id=_uuid(1101),
            uri="test:output",
            content_digest="sha256:" + "a" * 64,
            size_bytes=3,
            media_type="application/json",
            role="output",
            owning_backend="local-artifacts",
        )
        attempt = _terminal_attempt(run, _uuid(1102), (artifact,))
        self.request = DvcRetentionRootRequest(
            SimpleNamespace(working_directory=None),
            OID,
            retention_ref(project.project_uid, _uuid(1103)).removeprefix("refs/heads/"),
            (artifact,),
            DvcRetentionSelection(
                _uuid(1103),
                run.exact_ref(),
                run.exact_ref().model_copy(update={"kind": "run-evidence-manifest"}),
                attempt.exact_ref(),
                run.exact_ref().model_copy(update={"kind": "policy-decision"}),
            ),
        )

        def named(id, value):
            return NamedIdentity(id=id, identity={"kind": "test-v1", "value": value})

        self.proof = _Proof(
            SimpleNamespace(
                project_spec=specification_ref(project),
                dependency_identities=(named("dvc-repository-baseline", "baseline"),),
            ),
            SimpleNamespace(created_at=NOW),
            SimpleNamespace(
                identities=(named("dvc-experiment-revision", "experiment"),)
            ),
            "refs/heads/" + self.request.branch_name,
            "sha1",
            (
                DvcRetainedObject(
                    artifact.exact_ref(),
                    OID,
                    "dvc.lock",
                    "sha256:" + "b" * 64,
                    "simulate",
                    DvcArtifactIdentity(
                        "results/metrics.json", "c" * 32, artifact.content_digest, 3
                    ),
                ),
            ),
        )

    def _prepare(self, request, context):
        self.prepares += 1
        if self.fail_verification and self.prepares > 1:
            raise framework_failure(
                "integrity.incomplete-inventory",
                "Injected post-creation object loss.",
                context=context,
                effect="none",
                retry="after-change",
            )
        return self.proof

    def _ref(self, proof, context):
        return self.ref

    def _require_creation(self, context):
        pass

    def _native(self, command, **kwargs):
        assert command.arguments == ("exp", "branch", OID, self.request.branch_name)
        self.calls += 1
        if self.native_creates:
            self.ref = OID
        if self.native_raises:
            raise framework_failure(
                "execution.lost",
                "Injected command completion loss.",
                context=kwargs["context"],
                effect="unknown",
                retry="unknown",
            )
        evidence = DvcOperationEvidence(
            ("dvc", *command.arguments),
            NOW,
            NOW,
            0 if self.native_state == "succeeded" else None,
            "test:stdout",
            "test:stderr",
            "dvc-exit-status-v1",
            "complete" if self.native_state == "succeeded" else "unknown",
            self.native_state != "succeeded",
        )
        return SimpleNamespace(
            state=self.native_state,
            stdout_ref="test:stdout",
            stderr_ref="test:stderr",
            operation_evidence=lambda: evidence,
        )


def test_receipt_redelivery_readonly_verification_and_independent_keys(tmp_path):
    roots = _Roots(tmp_path)
    first = roots.create_retention_root(roots.request, context=_context())
    assert first.verified and first.receipt.creation == "created"
    assert roots.create_retention_root(roots.request, context=_context()) == first
    assert (
        roots.create_retention_root(roots.request, context=_context("another-key"))
        == first
    )
    assert roots.verify_retention_root(roots.request, context=_context()) == first
    assert roots.calls == 1
    roots.ref = None
    for operation in (roots.create_retention_root, roots.verify_retention_root):
        with pytest.raises(FrameworkFailure) as failure:
            operation(roots.request, context=_context())
        assert failure.value.code == "integrity.digest-mismatch"
    assert roots.calls == 1


@pytest.mark.parametrize("ref", [OID, "1" * 40, "invalid"])
def test_existing_ref_is_verified_or_conflicts_without_native_mutation(tmp_path, ref):
    roots = _Roots(tmp_path)
    roots.ref = ref
    if ref == OID:
        assert (
            roots.create_retention_root(
                roots.request, context=_context()
            ).receipt.creation
            == "existing"
        )
    else:
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(roots.request, context=_context())
        assert failure.value.code == "conflict.already-exists"
        assert failure.value.error.error.effect == "none"
    assert roots.calls == 0 and roots.ref == ref


def test_post_creation_verification_failure_is_partial_and_restart_never_rebranches(
    tmp_path,
):
    roots = _Roots(tmp_path)
    roots.fail_verification = True
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.error.error.effect == "partial"
    roots.fail_verification = False
    roots._journal = FileIdempotencyRepository(tmp_path, state_directory="retention")
    assert (
        roots.create_retention_root(roots.request, context=_context()).receipt.creation
        == "reconciled"
    )
    assert roots.calls == 1


@pytest.mark.parametrize("native_creates", [True, False])
def test_uncertain_native_completion_uses_ref_or_remains_unknown(
    tmp_path, native_creates
):
    roots = _Roots(tmp_path)
    roots.native_state = "timed-out"
    roots.native_creates = native_creates
    if native_creates:
        assert (
            roots.create_retention_root(
                roots.request, context=_context()
            ).receipt.creation
            == "reconciled"
        )
    else:
        for _ in range(2):
            with pytest.raises(FrameworkFailure) as failure:
                roots.create_retention_root(roots.request, context=_context())
            assert failure.value.error.error.effect == "unknown"
            assert failure.value.error.error.retry == "unknown"
    assert roots.calls == 1


@pytest.mark.parametrize(
    "step",
    [
        "retention.intent",
        "retention.command",
        "retention.receipt",
        "operation.complete",
    ],
)
@pytest.mark.parametrize("after", [False, True])
def test_restart_before_and_after_every_retention_checkpoint(tmp_path, step, after):
    journal = FileIdempotencyRepository(tmp_path, state_directory="retention")
    roots = _Roots(tmp_path, journal=_RetentionFaultJournal(journal, step, after=after))
    with pytest.raises(FrameworkFailure):
        roots.create_retention_root(roots.request, context=_context())
    roots._journal = FileIdempotencyRepository(tmp_path, state_directory="retention")
    if step == "retention.intent" and after:
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(roots.request, context=_context())
        assert failure.value.error.error.effect == "unknown" and roots.calls == 0
    else:
        first = roots.create_retention_root(roots.request, context=_context())
        assert roots.create_retention_root(roots.request, context=_context()) == first
        assert roots.calls == 1


def test_selection_binding_conflicts_across_keys_even_for_same_commit(tmp_path):
    roots = _Roots(tmp_path)
    roots.create_retention_root(roots.request, context=_context())
    changed = replace(
        roots.request,
        selection=replace(
            roots.request.selection,
            manifest=roots.request.selection.manifest.model_copy(
                update={"id": _uuid(1190)}
            ),
        ),
    )
    with pytest.raises(FrameworkFailure) as same_key:
        roots.create_retention_root(changed, context=_context())
    assert same_key.value.code == "conflict.idempotency"
    with pytest.raises(FrameworkFailure) as other_key:
        roots.create_retention_root(changed, context=_context("new-key"))
    assert other_key.value.code == "conflict.already-exists"
    assert roots.calls == 1


@pytest.mark.parametrize(
    "suffix",
    [
        "project/promotion",
        "A0000000-0000-4000-8000-000000000001/" + _uuid(1192),
        "../promotion",
        _uuid(1191) + "/latest",
        _uuid(1191) + "/" + _uuid(1192) + "/child",
    ],
)
def test_protected_ref_namespace_rejects_unverified_names(suffix):
    with pytest.raises(ValueError):
        validate_retention_ref("refs/heads/agentic-researcher/retained/v1/" + suffix)


def test_inventory_digest_is_order_independent_and_authorization_nonrecursive(tmp_path):
    roots = _Roots(tmp_path)
    first = retention_request_digest(roots.request)
    changed = replace(
        roots.request, selection=replace(roots.request.selection, authorization=None)
    )
    assert retention_request_digest(changed) == first
    other = roots.request.protected_artifacts[0].model_copy(update={"id": _uuid(1193)})
    forward = replace(
        roots.request, protected_artifacts=(*roots.request.protected_artifacts, other)
    )
    assert retention_request_digest(forward) == retention_request_digest(
        replace(
            forward, protected_artifacts=tuple(reversed(forward.protected_artifacts))
        )
    )
    assert first == canonical_digest(
        {
            "protocol": "dvc-retention-v1",
            "promotion_id": roots.request.selection.promotion_id,
            "run": roots.request.selection.run,
            "manifest": roots.request.selection.manifest,
            "attempt": roots.request.selection.attempt,
            "experiment_oid": OID,
            "branch_name": roots.request.branch_name,
            "protected_artifacts": [
                roots.request.protected_artifacts[0].exact_ref().model_dump(mode="json")
            ],
        }
    )


def test_native_exception_after_creation_is_partial_and_reconciled_without_resubmit(
    tmp_path,
):
    roots = _Roots(tmp_path)
    roots.native_raises = True
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.error.error.effect == "partial"
    receipt = roots.create_retention_root(roots.request, context=_context()).receipt
    assert receipt.creation == "reconciled"
    assert roots.calls == 1


@pytest.mark.parametrize("created, effect", [(True, "partial"), (False, "unknown")])
def test_unstructured_native_exception_classifies_only_readback_proven_effects(
    tmp_path, created, effect
):
    roots = _Roots(tmp_path)

    def failed(*args, **kwargs):
        roots.ref = OID if created else None
        raise OSError("Unexpected native failure")

    roots._runner = SimpleNamespace(run=failed)
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.error.error.effect == effect


def test_missing_creation_capability_fails_before_submission_intent(tmp_path):
    roots = _Roots(tmp_path)

    def unavailable(context):
        raise framework_failure(
            "capability.unsupported",
            "Retention unavailable.",
            context=context,
            effect="none",
            retry="after-change",
        )

    roots._require_creation = unavailable
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.error.error.effect == "none"
    binding = roots._journal.read(
        context=roots._binding_context(roots.proof.full_ref, _context())
    )
    assert "retention.intent" not in binding.completed_steps
    assert roots.calls == 0


@pytest.mark.parametrize(
    "operation", ["create_retention_root", "verify_retention_root"]
)
def test_unbound_legacy_request_is_rejected(operation, tmp_path):
    roots = _Roots(tmp_path)
    with pytest.raises(FrameworkFailure) as failure:
        getattr(roots, operation)(
            replace(roots.request, selection=None), context=_context()
        )
    assert failure.value.code == "input.invalid"
    assert roots.calls == 0


@pytest.mark.parametrize(
    "raw, expected",
    [
        (b"", None),
        (b"other\x00commit\x00" + OID.encode() + b"\x00\n", "invalid"),
        (b"{ref}\x00tag\x00" + OID.encode() + b"\x00\n", "invalid"),
        (b"{ref}\x00commit\x00" + OID.encode() + b"\x00refs/heads/main\n", "invalid"),
        (b"{ref}\x00commit\x00" + b"z" * 40 + b"\x00\n", "invalid"),
        (b"{ref}\x00commit\x0022\x00\n", "invalid"),
        (b"{ref}\x00commit\x00" + OID.encode() + b"\x00\n", OID),
    ],
)
def test_full_ref_readback_rejects_aliases_tags_symbolic_and_malformed_objects(
    tmp_path, raw, expected
):
    roots = _Roots(tmp_path)
    roots.resolver = SimpleNamespace(
        project_root=SimpleNamespace(physical_root=str(tmp_path))
    )
    roots._git = SimpleNamespace(
        run=lambda *args, **kwargs: raw.replace(b"{ref}", roots.proof.full_ref.encode())
    )
    assert DvcRetentionRoots._ref(roots, roots.proof, _context()) == expected


def test_overlapping_deliveries_cannot_both_claim_native_submission(
    tmp_path, monkeypatch
):
    roots = _Roots(tmp_path)
    record = roots._journal.record_step

    def interleaved(reservation, step, *, context, payload=None):
        if step == "retention.intent":
            record(
                reservation,
                step,
                payload='{"submission_id":"other-delivery"}',
                context=context,
            )
        return record(reservation, step, payload=payload, context=context)

    monkeypatch.setattr(roots._journal, "record_step", interleaved)
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.code == "execution.lost"
    assert failure.value.error.error.effect == "unknown"
    assert roots.calls == 0


def test_concurrent_different_selection_binding_is_a_no_effect_ref_conflict(
    tmp_path, monkeypatch
):
    roots = _Roots(tmp_path)
    reserve = roots._journal.reserve

    def interleaved(digest, *, context):
        if context.operation == "dvc.retention-binding":
            reserve(canonical_digest("other-selection"), context=context)
        return reserve(digest, context=context)

    monkeypatch.setattr(roots._journal, "reserve", interleaved)
    with pytest.raises(FrameworkFailure) as failure:
        roots.create_retention_root(roots.request, context=_context())
    assert failure.value.code == "conflict.already-exists"
    assert failure.value.error.error.effect == "none"
    assert roots.calls == 0


@pytest.mark.parametrize(
    "field, value",
    [
        ("baseline_identity", "wrong-baseline"),
        ("experiment_identity", "wrong-experiment"),
        ("promotion_id", _uuid(1194)),
        ("creation", "existing"),
        ("command_evidence", None),
    ],
)
def test_receipt_identity_and_native_evidence_cannot_change_silently(
    tmp_path, monkeypatch, field, value
):
    roots = _Roots(tmp_path)
    roots.create_retention_root(roots.request, context=_context())
    read = roots._journal.read

    def corrupted(*, context):
        saved = read(context=context)
        if context.operation != "dvc.retention-binding":
            return saved
        index = saved.completed_steps.index("retention.receipt")
        receipt = json.loads(saved.step_payloads[index])
        receipt[field] = value
        payloads = list(saved.step_payloads)
        payloads[index] = json.dumps(receipt)
        return replace(saved, step_payloads=tuple(payloads))

    monkeypatch.setattr(roots._journal, "read", corrupted)
    with pytest.raises(FrameworkFailure) as failure:
        roots.verify_retention_root(roots.request, context=_context())
    assert failure.value.code == "integrity.digest-mismatch"
    assert roots.calls == 1


@pytest.mark.parametrize("target", [".git/refs", ".git/packed-refs"])
def test_existing_git_ref_paths_cannot_redirect_outside_the_pinned_root(
    tmp_path, target
):
    (tmp_path / ".git").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / target).symlink_to(outside)
    roots = _Roots(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        roots.resolver = resolver
        with pytest.raises(FrameworkFailure) as failure:
            roots._ref_directories(roots.proof.full_ref, _context())
        assert failure.value.code == "policy.path-denied"
    assert roots.calls == 0


@pytest.mark.parametrize("target", [".git/commondir", ".git/objects/info/alternates"])
def test_external_git_metadata_and_object_stores_are_unsupported(tmp_path, target):
    path = tmp_path / target
    path.parent.mkdir(parents=True)
    path.write_text("/external/repository\n")
    roots = _Roots(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        roots.resolver = resolver
        with pytest.raises(FrameworkFailure) as failure:
            roots._ref_directories(roots.proof.full_ref, _context())
        assert failure.value.code == "capability.unsupported"
    assert roots.calls == 0

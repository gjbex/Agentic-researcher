"""M4 WP2 durable provisioning delivery and recovery acceptance."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import (
    FileDeliveryRepository,
    FileIdempotencyRepository,
)
from agentic_researcher.application import onboarding as api
from agentic_researcher.domain import ProjectSpecificationRef, raw_octets_digest
from agentic_researcher.ports import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

PROJECT_UID = "00000000-0000-4000-8000-000000000421"
MANIFEST_ID = "00000000-0000-4000-8000-000000000422"
DIGEST = "sha256:" + "d" * 64


def _target() -> ProjectSpecificationRef:
    return ProjectSpecificationRef(
        kind="project",
        project_uid=PROJECT_UID,
        project_id="planned-project",
        revision=1,
        schema_version=1,
        canonicalization="ar-jcs-v1",
        digest=DIGEST,
    )


def _request(*, title: str = "Planned Project", key: str = "project-init-1"):
    preview = api.ProjectInitPreviewRequest(
        schema_version=1,
        actor="researcher:test",
        destination="/tmp/planned-project",
        template="local-dvc-v1",
        project_id="planned-project",
        title=title,
        owners=("Researcher",),
    )
    effects = tuple(
        _planned_effect(index, target)
        for index, target in enumerate(("project.toml", ".gitignore"), start=1)
    )
    plan = api.ProjectInitializationPlan(
        schema_version=1,
        actor=preview.actor,
        project_uid=PROJECT_UID,
        destination_binding="bootstrap:/tmp/planned-project",
        request=preview,
        effects=effects,
        readiness=(),
        documents=tuple(_document(effect) for effect in effects),
    )
    document = api.ProvisioningPlanDocument.from_plan(plan)
    return api.ProjectInitExecutionRequest(
        schema_version=1,
        plan=document,
        actor=preview.actor,
        idempotency_key=key,
        approved_plan_digest=document.plan_digest,
    )


def _planned_effect(index: int, target: str) -> api.ProvisioningEffect:
    payload = f"content:{target}\n".encode()
    identity = api.ProvisioningInputIdentity(
        kind="document",
        owner="portable-git",
        logical_target=target,
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
        source_token=f"generated:{target}",
    )
    return api.ProvisioningEffect(
        effect_id=f"file.{index}",
        ownership="portable-git",
        kind="create-file",
        logical_target=target,
        required_before="absent",
        proposed_identity=identity,
        reversible=True,
        recovery="verify-and-reuse",
    )


def _document(effect: api.ProvisioningEffect):
    payload = f"content:{effect.logical_target}\n"
    return api.ProvisioningDocumentProjection(
        logical_target=effect.logical_target,
        content=payload,
        sha256=raw_octets_digest(payload.encode()),
        size_bytes=len(payload.encode()),
    )


def _context(key: str = "project-init-1") -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000423",
        operation="project.init",
        idempotency_key=key,
        reconciliation_operation="project.init",
    )


@dataclass
class _ExactFiles:
    root: Path
    apply_count: int = 0
    verify_count: int = 0

    def apply(self, effect, *, context):
        self.apply_count += 1
        path = self.root / effect.logical_target
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = f"content:{effect.logical_target}\n".encode()
        try:
            with path.open("xb") as stream:
                stream.write(payload)
        except FileExistsError as error:
            if path.read_bytes() != payload:
                raise framework_failure(
                    "conflict.already-exists",
                    "A different destination appeared concurrently.",
                    context=context,
                    retry="never",
                    effect="none",
                ) from error
            status = "reused"
        else:
            status = "created"
        return effect.model_copy(
            update={"status": status, "observed_identity": effect.proposed_identity}
        )

    def verify(self, effect, *, context):
        self.verify_count += 1
        path = self.root / effect.logical_target
        payload = path.read_bytes()
        expected = effect.observed_identity
        assert expected is not None
        if (
            raw_octets_digest(payload) != expected.sha256
            or len(payload) != expected.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "A completed onboarding file changed.",
                context=context,
                retry="never",
                effect="none",
            )
        return effect.model_copy(update={"status": "verified"})


class _FailAfterCheckpoint:
    def __init__(self, delegate, step: str) -> None:
        self.delegate = delegate
        self.step = step
        self.failed = False

    def hold(self, **kwargs):
        return self.delegate.hold(**kwargs)

    def reserve(self, *args, **kwargs):
        return self.delegate.reserve(*args, **kwargs)

    def read(self, **kwargs):
        return self.delegate.read(**kwargs)

    def complete(self, *args, **kwargs):
        return self.delegate.complete(*args, **kwargs)

    def record_step(self, reservation, step, **kwargs):
        updated = self.delegate.record_step(reservation, step, **kwargs)
        if not self.failed and step == self.step:
            self.failed = True
            raise framework_failure(
                "storage.write-failed",
                "Injected failure after a durable checkpoint.",
                context=kwargs["context"],
                retry="unknown",
                effect="partial",
            )
        return updated


def _service(root: Path, *, checkpoints=None):
    operations = root / "operations"
    return api.ProvisioningDeliveryService(
        deliveries=FileDeliveryRepository(operations),
        checkpoints=checkpoints
        or FileIdempotencyRepository(
            operations, state_directory="provisioning-checkpoints"
        ),
        uuid_factory=lambda: MANIFEST_ID,
    )


@pytest.mark.parametrize("failed_step", ["effect.file.1", "effect.file.2"])
def test_cold_restart_reconciles_every_durable_effect_checkpoint(
    tmp_path: Path, failed_step: str
) -> None:
    operations = tmp_path / "operations"
    journal = FileIdempotencyRepository(
        operations, state_directory="provisioning-checkpoints"
    )
    executor = _ExactFiles(tmp_path / "destination")
    request = _request()
    completion = api.ProvisioningCompletion(
        created_portable_paths=("project.toml", ".gitignore"),
        generated_records_owner="project:generated-records",
    )
    failing = _service(
        tmp_path,
        checkpoints=_FailAfterCheckpoint(journal, failed_step),
    )

    with pytest.raises(FrameworkFailure, match="Injected failure"):
        failing.deliver(
            request,
            executor=executor,
            resolved_targets=(_target(),),
            completion=completion,
            context=_context(),
        )

    manifest, status = _service(tmp_path).deliver(
        request,
        executor=executor,
        resolved_targets=(_target(),),
        completion=completion,
        context=_context(),
    )
    replay, replay_status = _service(tmp_path).deliver(
        request,
        executor=executor,
        resolved_targets=(_target(),),
        completion=completion,
        context=_context(),
    )

    assert status == "completed"
    assert replay_status == "replayed"
    assert replay == manifest
    assert manifest.id == MANIFEST_ID
    assert all(effect.status in {"created", "reused"} for effect in manifest.effects)
    assert executor.apply_count == 2
    assert executor.verify_count >= 2


def test_same_key_changed_plan_is_a_typed_conflict(tmp_path: Path) -> None:
    executor = _ExactFiles(tmp_path / "destination")
    first = _request()
    _service(tmp_path).deliver(
        first,
        executor=executor,
        resolved_targets=(_target(),),
        context=_context(),
    )

    with pytest.raises(FrameworkFailure) as failure:
        _service(tmp_path).deliver(
            _request(title="Changed Project"),
            executor=executor,
            resolved_targets=(_target(),),
            context=_context(),
        )
    assert failure.value.code == "conflict.idempotency"
    assert executor.apply_count == 2


def test_same_plan_cannot_replay_against_different_resolved_targets(
    tmp_path: Path,
) -> None:
    executor = _ExactFiles(tmp_path / "destination")
    request = _request()
    _service(tmp_path).deliver(
        request,
        executor=executor,
        resolved_targets=(_target(),),
        context=_context(),
    )
    changed_target = _target().model_copy(update={"digest": "sha256:" + "e" * 64})

    with pytest.raises(FrameworkFailure) as failure:
        _service(tmp_path).deliver(
            request,
            executor=executor,
            resolved_targets=(changed_target,),
            context=_context(),
        )
    assert failure.value.code == "conflict.idempotency"


def test_concurrent_different_destination_is_not_reported_as_an_effect(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "destination"
    destination.mkdir()
    (destination / "project.toml").write_text("different\n", encoding="utf-8")
    executor = _ExactFiles(destination)
    request = _request(key="project-init-concurrent")

    with pytest.raises(FrameworkFailure) as failure:
        _service(tmp_path).deliver(
            request,
            executor=executor,
            resolved_targets=(_target(),),
            context=_context("project-init-concurrent"),
        )
    assert failure.value.code == "conflict.already-exists"
    reservation = FileIdempotencyRepository(
        tmp_path / "operations", state_directory="provisioning-checkpoints"
    ).read(context=_context("project-init-concurrent"))
    assert reservation is not None
    assert reservation.completed_steps == ()


def test_changed_bytes_make_completed_replay_fail_integrity(tmp_path: Path) -> None:
    executor = _ExactFiles(tmp_path / "destination")
    request = _request()
    _service(tmp_path).deliver(
        request,
        executor=executor,
        resolved_targets=(_target(),),
        context=_context(),
    )
    (tmp_path / "destination" / "project.toml").write_text(
        "tampered\n", encoding="utf-8"
    )

    with pytest.raises(FrameworkFailure) as failure:
        _service(tmp_path).deliver(
            request,
            executor=executor,
            resolved_targets=(_target(),),
            context=_context(),
        )
    assert failure.value.code == "integrity.digest-mismatch"

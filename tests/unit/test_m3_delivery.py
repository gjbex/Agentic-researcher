"""M3 WP6 durable delivery ownership and integrity acceptance."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FileDeliveryRepository
from agentic_researcher.domain import canonical_bytes, canonical_digest
from agentic_researcher.ports import (
    DeliveryDescriptor,
    FrameworkFailure,
    OperationContext,
)
from tests.unit.test_evidence_records import _run

CORRELATION_ID = "00000000-0000-4000-8000-000000000961"


def _context() -> OperationContext:
    return OperationContext(
        correlation_id=CORRELATION_ID,
        operation="run.submit",
        idempotency_key="wp6-delivery",
        reconciliation_operation="run.submit",
    )


def _descriptor() -> DeliveryDescriptor:
    run = _run(ordinal=1, parameter=0.1)
    intent = {"profile": "request-intent-v1", "actor": "researcher:test"}
    request = {"schema_version": 1, "request": "original"}
    return DeliveryDescriptor(
        schema_version=1,
        project_uid=run.project_spec.project_uid,
        operation="run.submit",
        idempotency_key="wp6-delivery",
        intent_digest=canonical_digest(intent),
        intent_payload=canonical_bytes(intent).decode(),
        resolved_targets=(run.project_spec,),
        request_digest=canonical_digest(request),
        request_payload=canonical_bytes(request).decode(),
        state="in-progress",
        revision=1,
    )


def test_delivery_is_atomic_durable_and_integrity_checked(tmp_path: Path) -> None:
    operations = tmp_path / "results" / "operations"
    first = FileDeliveryRepository(operations)
    second = FileDeliveryRepository(operations)
    context = _context()
    descriptor = _descriptor()

    with first.hold(context=context):
        first.create(descriptor, context=context)
    assert second.read(context=context) == descriptor
    with pytest.raises(FrameworkFailure) as occupied:
        second.create(descriptor, context=context)
    assert occupied.value.code == "conflict.already-exists"

    result = {"schema_version": 1, "outcome": "satisfied"}
    with second.hold(context=context):
        completed = second.complete(
            descriptor,
            result_digest=canonical_digest(result),
            result_payload=canonical_bytes(result).decode(),
            context=context,
        )
    assert completed.state == "completed"
    assert FileDeliveryRepository(operations).read(context=context) == completed

    delivery_file = next((operations / "deliveries").glob("*.json"))
    value = json.loads(delivery_file.read_text(encoding="utf-8"))
    value["request_payload"] = '{"changed":true}'
    delivery_file.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(FrameworkFailure) as corrupt:
        FileDeliveryRepository(operations).read(context=context)
    assert corrupt.value.code == "integrity.corrupt-record"


def test_delivery_lock_coordinates_independent_repository_instances(
    tmp_path: Path,
) -> None:
    operations = tmp_path / "operations"
    first = FileDeliveryRepository(operations)
    second = FileDeliveryRepository(operations)
    context = _context()

    with first.hold(context=context):
        with pytest.raises(FrameworkFailure) as busy:
            with second.hold(context=context):
                raise AssertionError("a second owner acquired the same delivery")
    assert busy.value.code == "state.not-ready"

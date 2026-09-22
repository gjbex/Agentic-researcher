"""Filesystem ownership for durable application delivery descriptors."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from pydantic import ValidationError

from agentic_researcher.adapters.filesystem.repositories import _strict_json
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.domain import canonical_bytes, canonical_digest
from agentic_researcher.domain.identifiers import QualifiedSHA256
from agentic_researcher.ports.deliveries import DeliveryDescriptor
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)


class FileDeliveryRepository:
    """Atomic durable descriptors stored beside authoritative operation state."""

    def __init__(self, operations_root: Path) -> None:
        self._root = operations_root / "deliveries"
        self._locks = operations_root / "locks"
        self._files = RootedFiles(self._root)
        self._lock_files = RootedFiles(self._locks)

    @contextmanager
    def hold(self, *, context: OperationContext) -> Iterator[None]:
        key = _delivery_key(context)
        with ExitStack() as stack:
            try:
                stack.enter_context(
                    self._lock_files.lock(
                        Path(f"delivery-{key}.lock"),
                        context=context,
                        blocking=False,
                    )
                )
            except OSError as error:
                raise framework_failure(
                    "storage.unavailable",
                    "Durable delivery ownership could not be acquired.",
                    context=context,
                    retry="after-change",
                    effect="none",
                    details={"errno": error.errno or 0},
                ) from error
            yield

    def read(self, *, context: OperationContext) -> DeliveryDescriptor | None:
        path = Path(f"{_delivery_key(context)}.json")
        try:
            if not self._files.exists(path, context=context):
                return None
            payload = self._files.read_bytes(path, context=context)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The durable delivery descriptor could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        try:
            descriptor = DeliveryDescriptor.model_validate(_strict_json(payload))
            _verify_descriptor(descriptor, context)
            return descriptor
        except FrameworkFailure:
            raise
        except (ValidationError, ValueError, TypeError) as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The durable delivery descriptor is corrupt.",
                context=context,
                retry="never",
                effect="none",
            ) from error

    def create(
        self, descriptor: DeliveryDescriptor, *, context: OperationContext
    ) -> DeliveryDescriptor:
        _verify_descriptor(descriptor, context)
        path = Path(f"{_delivery_key(context)}.json")
        try:
            self._files.publish(path, canonical_bytes(descriptor), context=context)
        except FileExistsError as error:
            raise framework_failure(
                "conflict.already-exists",
                "A durable delivery already occupies this operation key.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.write-failed",
                "The durable delivery descriptor could not be created.",
                context=context,
                retry="after-change",
                effect="unknown",
                details={"errno": error.errno or 0},
            ) from error
        stored = self.read(context=context)
        if stored != descriptor:
            raise framework_failure(
                "storage.finalization-failed",
                "The durable delivery descriptor failed readback verification.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        return descriptor

    def complete(
        self,
        descriptor: DeliveryDescriptor,
        *,
        result_digest: QualifiedSHA256,
        result_payload: str,
        context: OperationContext,
    ) -> DeliveryDescriptor:
        current = self.read(context=context)
        if current is None:
            raise framework_failure(
                "state.precondition-failed",
                "The durable delivery descriptor does not exist.",
                context=context,
                retry="never",
                effect="none",
            )
        if current != descriptor:
            raise framework_failure(
                "conflict.concurrent-change",
                "The durable delivery changed before completion.",
                context=context,
                retry="after-change",
                effect="none",
            )
        if current.state == "completed":
            if (
                current.result_digest == result_digest
                and current.result_payload == result_payload
            ):
                return current
            raise framework_failure(
                "conflict.idempotency",
                "The completed delivery has a different result.",
                context=context,
                retry="never",
                effect="none",
            )
        try:
            result_value = _strict_json(result_payload.encode("utf-8"))
        except (ValueError, TypeError) as error:
            raise ValueError("delivery result payload must be strict JSON") from error
        if canonical_digest(result_value) != result_digest:
            raise ValueError("delivery result digest does not match its payload")
        completed = DeliveryDescriptor.model_validate(
            {
                **current.model_dump(mode="python"),
                "state": "completed",
                "result_digest": result_digest,
                "result_payload": result_payload,
                "revision": 2,
            }
        )
        path = Path(f"{_delivery_key(context)}.json")
        try:
            self._files.publish(
                path, canonical_bytes(completed), context=context, replace=True
            )
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.write-failed",
                "The durable delivery result could not be completed.",
                context=context,
                retry="after-change",
                effect="unknown",
                details={"errno": error.errno or 0},
            ) from error
        stored = self.read(context=context)
        if stored != completed:
            raise framework_failure(
                "storage.finalization-failed",
                "The completed delivery failed readback verification.",
                context=context,
                retry="unknown",
                effect="unknown",
            )
        return completed


def _delivery_key(context: OperationContext) -> str:
    if context.idempotency_key is None:
        raise ValueError("durable delivery requires an idempotency key")
    return hashlib.sha256(
        f"{context.operation}\0{context.idempotency_key}".encode()
    ).hexdigest()


def _verify_descriptor(
    descriptor: DeliveryDescriptor, context: OperationContext
) -> None:
    if (
        descriptor.operation != context.operation
        or descriptor.idempotency_key != context.idempotency_key
    ):
        raise framework_failure(
            "conflict.idempotency",
            "The descriptor does not belong to this operation key.",
            context=context,
            retry="never",
            effect="none",
        )
    try:
        intent = _strict_json(descriptor.intent_payload.encode("utf-8"))
        request = _strict_json(descriptor.request_payload.encode("utf-8"))
        if canonical_digest(request) != descriptor.request_digest:
            raise ValueError("request digest mismatch")
        if canonical_digest(intent) != descriptor.intent_digest:
            raise ValueError("intent digest mismatch")
        if descriptor.result_payload is not None:
            result = _strict_json(descriptor.result_payload.encode("utf-8"))
            if canonical_digest(result) != descriptor.result_digest:
                raise ValueError("result digest mismatch")
    except (ValueError, TypeError) as error:
        raise framework_failure(
            "integrity.corrupt-record",
            "The durable delivery payload or digest is corrupt.",
            context=context,
            retry="never",
            effect="none",
        ) from error


__all__ = ["FileDeliveryRepository"]

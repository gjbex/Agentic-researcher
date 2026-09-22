"""Durable, backend-independent operation delivery descriptors."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentic_researcher.domain import (
    ExactOwnerRef,
    IdempotencyKey,
    QualifiedSHA256,
    UUIDv4String,
)
from agentic_researcher.domain.identifiers import SchemaVersion1
from agentic_researcher.domain.models import NonEmptyString
from agentic_researcher.ports.errors import OperationContext


class DeliveryDescriptor(BaseModel):
    """Original caller intent, generated request, and durable replay result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: SchemaVersion1
    project_uid: UUIDv4String
    operation: NonEmptyString
    idempotency_key: IdempotencyKey
    intent_digest: QualifiedSHA256
    intent_payload: NonEmptyString
    resolved_targets: tuple[ExactOwnerRef, ...] = Field(min_length=1)
    request_digest: QualifiedSHA256
    request_payload: NonEmptyString
    state: Literal["in-progress", "completed"]
    result_digest: QualifiedSHA256 | None = None
    result_payload: NonEmptyString | None = None
    revision: int = Field(strict=True, ge=1)

    @model_validator(mode="after")
    def require_completion_payload(self) -> Self:
        completed = self.state == "completed"
        if completed != (self.result_digest is not None):
            raise ValueError("completed delivery requires a result digest")
        if completed != (self.result_payload is not None):
            raise ValueError("completed delivery requires a result payload")
        if self.revision != (2 if completed else 1):
            raise ValueError("delivery revision does not match its state")
        target_keys = tuple(item.model_dump_json() for item in self.resolved_targets)
        if len(set(target_keys)) != len(target_keys):
            raise ValueError("delivery resolved targets must be unique")
        return self


class DeliveryRepository(Protocol):
    """Atomically create, compare, and complete durable deliveries."""

    def hold(self, *, context: OperationContext) -> AbstractContextManager[None]: ...

    def read(self, *, context: OperationContext) -> DeliveryDescriptor | None: ...

    def create(
        self, descriptor: DeliveryDescriptor, *, context: OperationContext
    ) -> DeliveryDescriptor: ...

    def complete(
        self,
        descriptor: DeliveryDescriptor,
        *,
        result_digest: QualifiedSHA256,
        result_payload: str,
        context: OperationContext,
    ) -> DeliveryDescriptor: ...


__all__ = ["DeliveryDescriptor", "DeliveryRepository"]

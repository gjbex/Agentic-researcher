"""Shared exception and construction helpers for port and adapter failures."""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import TypeAdapter

from agentic_researcher.domain import (
    EffectState,
    ErrorCode,
    FrameworkError,
    FrameworkErrorBody,
    FrameworkErrorRelated,
    IdempotencyKey,
    RetryAdvice,
    UUIDv4String,
)
from agentic_researcher.domain.errors import OperationName

_CORRELATION_ID_ADAPTER = TypeAdapter(UUIDv4String)
_OPERATION_ADAPTER = TypeAdapter(OperationName)
_IDEMPOTENCY_KEY_ADAPTER = TypeAdapter(IdempotencyKey)


class FrameworkFailure(RuntimeError):
    """Python exception carrying ADR 0007's transport-neutral error value."""

    def __init__(self, error: FrameworkError) -> None:
        super().__init__(error.error.message)
        self.error = error

    @property
    def code(self) -> ErrorCode:
        return self.error.error.code


@dataclass(frozen=True, slots=True)
class OperationContext:
    """Stable error and reconciliation context for one port operation."""

    correlation_id: str
    operation: str
    idempotency_key: str | None = None
    reconciliation_operation: str | None = None
    related: FrameworkErrorRelated = field(default_factory=FrameworkErrorRelated)

    def __post_init__(self) -> None:
        _CORRELATION_ID_ADAPTER.validate_python(self.correlation_id)
        _OPERATION_ADAPTER.validate_python(self.operation)
        if self.idempotency_key is not None:
            _IDEMPOTENCY_KEY_ADAPTER.validate_python(self.idempotency_key)
        if self.reconciliation_operation is not None:
            _OPERATION_ADAPTER.validate_python(self.reconciliation_operation)


def framework_failure(
    code: ErrorCode,
    message: str,
    *,
    context: OperationContext,
    retry: RetryAdvice,
    effect: EffectState,
    details: dict[str, bool | int | float | str] | None = None,
) -> FrameworkFailure:
    """Create one validated, transport-neutral framework failure."""
    failure_details = dict(details or {})
    if effect in {"partial", "unknown"}:
        if context.idempotency_key is None:
            raise ValueError("partial effects require an idempotency key")
        if context.reconciliation_operation is None:
            raise ValueError("partial effects require a reconciliation operation")
        failure_details.update(
            idempotency_key=context.idempotency_key,
            reconciliation_operation=context.reconciliation_operation,
        )
    category = code.partition(".")[0]
    return FrameworkFailure(
        FrameworkError(
            error=FrameworkErrorBody.model_validate(
                {
                    "schema_version": 1,
                    "code": code,
                    "category": category,
                    "message": message,
                    "operation": context.operation,
                    "retry": retry,
                    "effect": effect,
                    "correlation_id": context.correlation_id,
                    "related": context.related,
                    "details": failure_details,
                }
            )
        )
    )


__all__ = ["FrameworkFailure", "OperationContext", "framework_failure"]

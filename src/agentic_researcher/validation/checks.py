"""Strict metric decoding and pure first-release validation predicates."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from fractions import Fraction
from typing import Literal, TypeAlias

from agentic_researcher.domain import EvidenceValue

_SAFE_INTEGER_MIN = -9_007_199_254_740_991
_SAFE_INTEGER_MAX = 9_007_199_254_740_991

JsonValue: TypeAlias = (
    None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
)
Numeric: TypeAlias = int | float
MonotonicDirection: TypeAlias = Literal[
    "increasing", "decreasing", "nondecreasing", "nonincreasing"
]


class MetricJsonError(ValueError):
    """Raised when metric bytes are not one strict UTF-8 I-JSON object."""


class MetricValueError(ValueError):
    """Raised when a selected member has no compatible check value."""


def parse_metric_json(payload: bytes) -> dict[str, JsonValue]:
    """Decode one UTF-8 JSON object without duplicate keys or unsafe numbers."""

    def object_pairs(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
        result: dict[str, JsonValue] = {}
        for name, value in pairs:
            if name in result:
                raise MetricJsonError(f"duplicate object member {name!r}")
            result[name] = value
        return result

    def parse_integer(value: str) -> int:
        parsed = int(value)
        if not _SAFE_INTEGER_MIN <= parsed <= _SAFE_INTEGER_MAX:
            raise MetricJsonError("integer is outside the I-JSON safe range")
        return parsed

    def parse_number(value: str) -> float:
        parsed = float(value)
        if not math.isfinite(parsed):
            raise MetricJsonError("floating-point value must be finite")
        return parsed

    def reject_constant(value: str) -> float:
        raise MetricJsonError(f"non-finite JSON token {value!r} is not permitted")

    try:
        source = payload.decode("utf-8", errors="strict")
        document = json.loads(
            source,
            object_pairs_hook=object_pairs,
            parse_int=parse_integer,
            parse_float=parse_number,
            parse_constant=reject_constant,
        )
    except MetricJsonError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise MetricJsonError(str(error)) from error
    if not isinstance(document, dict):
        raise MetricJsonError("metric JSON must contain one top-level object")
    _require_unicode_scalars(document)
    return document


def select_member(document: dict[str, JsonValue], selector: str) -> JsonValue:
    """Select one top-level member; selector parsing is intentionally absent."""
    try:
        return document[selector]
    except KeyError as error:
        raise MetricValueError(f"metric member {selector!r} is absent") from error


def numeric_scalar(value: JsonValue) -> Numeric:
    """Require one finite non-Boolean JSON number."""
    if type(value) not in {int, float}:
        raise MetricValueError("selected metric member must be a numeric scalar")
    return value


def numeric_sequence(value: JsonValue) -> tuple[Numeric, ...]:
    """Require a non-empty sequence of finite non-Boolean JSON numbers."""
    if not isinstance(value, list) or not value:
        raise MetricValueError(
            "selected metric member must be a non-empty numeric sequence"
        )
    if any(type(item) not in {int, float} for item in value):
        raise MetricValueError(
            "selected metric member must contain only numeric values"
        )
    return tuple(value)  # type: ignore[return-value]


def numeric_values(value: JsonValue) -> tuple[Numeric, ...]:
    """Require either one numeric scalar or one non-empty numeric sequence."""
    if type(value) in {int, float}:
        return (value,)  # type: ignore[return-value]
    return numeric_sequence(value)


def in_inclusive_range(
    value: Numeric,
    *,
    minimum: Numeric | None,
    maximum: Numeric | None,
) -> bool:
    """Evaluate inclusive optional lower and upper bounds."""
    return (minimum is None or value >= minimum) and (
        maximum is None or value <= maximum
    )


def numerically_close(
    actual: Numeric,
    reference: Numeric,
    *,
    absolute_tolerance: float,
    relative_tolerance: float,
) -> bool:
    """Apply the declared absolute-plus-relative comparison rule."""
    error = abs(actual - reference)
    allowed = absolute_tolerance + relative_tolerance * abs(reference)
    if not math.isfinite(error) or not math.isfinite(allowed):
        # Finite binary64 inputs can overflow either intermediate. Compare
        # their exact rational values rather than accidentally accepting
        # ``inf <= inf`` or rejecting an otherwise valid large-scale check.
        return abs(Fraction(actual) - Fraction(reference)) <= Fraction(
            absolute_tolerance
        ) + Fraction(relative_tolerance) * abs(Fraction(reference))
    return error <= allowed


def monotonic(
    values: Sequence[Numeric],
    direction: MonotonicDirection,
) -> bool:
    """Evaluate adjacent pairs using the exact declared strictness."""
    comparisons = {
        "increasing": lambda left, right: left < right,
        "decreasing": lambda left, right: left > right,
        "nondecreasing": lambda left, right: left <= right,
        "nonincreasing": lambda left, right: left >= right,
    }
    compare = comparisons[direction]
    return all(compare(left, right) for left, right in zip(values, values[1:]))


def as_evidence_value(value: Numeric | bool | str) -> EvidenceValue:
    """Narrow a checked JSON scalar to the durable evidence union."""
    return value


def _require_unicode_scalars(value: JsonValue) -> None:
    if isinstance(value, str):
        try:
            value.encode("utf-8", errors="strict")
        except UnicodeEncodeError as error:
            raise MetricJsonError(
                "JSON strings must contain Unicode scalar values"
            ) from error
        return
    if isinstance(value, list):
        for item in value:
            _require_unicode_scalars(item)
        return
    if isinstance(value, dict):
        for name, item in value.items():
            _require_unicode_scalars(name)
            _require_unicode_scalars(item)


__all__ = [
    "JsonValue",
    "MetricJsonError",
    "MetricValueError",
    "MonotonicDirection",
    "Numeric",
    "as_evidence_value",
    "in_inclusive_range",
    "monotonic",
    "numeric_scalar",
    "numeric_sequence",
    "numeric_values",
    "numerically_close",
    "parse_metric_json",
    "select_member",
]

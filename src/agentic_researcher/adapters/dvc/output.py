"""Versioned, bounded decoders for admitted DVC command output."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import TypeAlias

MAX_VERSION_BYTES = 4_096
MAX_TEXT_BYTES = 1_048_576
MAX_TEXT_LINES = 4_096
MAX_TEXT_LINE_BYTES = 4_096
MAX_JSON_BYTES = 8_388_608
MAX_SAFE_JSON_INTEGER = 9_007_199_254_740_991


class DvcOutputError(ValueError):
    """A stable reason for rejecting a bounded DVC output projection."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class DvcJsonObject:
    members: tuple[tuple[str, DvcJsonValue], ...]


@dataclass(frozen=True, slots=True)
class DvcJsonArray:
    values: tuple[DvcJsonValue, ...]


DvcJsonScalar: TypeAlias = None | bool | int | float | str
DvcJsonValue: TypeAlias = DvcJsonScalar | DvcJsonObject | DvcJsonArray


@dataclass(frozen=True, slots=True)
class _ObjectPairs:
    values: tuple[tuple[str, object], ...]


def decode_version_line(payload: bytes) -> str:
    """Decode the exact bounded one-line `dvc --version` grammar envelope."""
    if len(payload) > MAX_VERSION_BYTES:
        raise DvcOutputError("version-output-too-large")
    text = _decode_utf8(payload)
    lines = text.splitlines()
    if len(lines) != 1 or lines[0] != lines[0].strip():
        raise DvcOutputError("version-output-not-one-trimmed-line")
    return lines[0]


def decode_bounded_text(payload: bytes) -> str:
    """Decode ADR 0003's bounded UTF-8 text envelope."""
    if len(payload) > MAX_TEXT_BYTES:
        raise DvcOutputError("text-output-too-large")
    lines = payload.split(b"\n")
    if len(lines) > MAX_TEXT_LINES:
        raise DvcOutputError("text-output-too-many-lines")
    if any(len(line) > MAX_TEXT_LINE_BYTES for line in lines):
        raise DvcOutputError("text-output-line-too-large")
    return _decode_utf8(payload)


def decode_json_object(payload: bytes) -> DvcJsonObject:
    """Decode a strict JSON object into immutable adapter-owned values."""
    frozen = _decode_json(payload)
    if not isinstance(frozen, DvcJsonObject):
        raise DvcOutputError("json-output-root-not-object")
    return frozen


def decode_json_array(payload: bytes) -> DvcJsonArray:
    """Decode the DVC 3.67 experiment inventory's strict array envelope."""
    frozen = _decode_json(payload)
    if not isinstance(frozen, DvcJsonArray):
        raise DvcOutputError("json-output-root-not-array")
    return frozen


def _decode_json(payload: bytes) -> DvcJsonValue:
    if len(payload) > MAX_JSON_BYTES:
        raise DvcOutputError("json-output-too-large")
    text = _decode_utf8(payload)
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_object_pairs,
            parse_int=_safe_integer,
            parse_float=_finite_float,
            parse_constant=_reject_constant,
        )
    except DvcOutputError:
        raise
    except (json.JSONDecodeError, RecursionError, UnicodeError, ValueError):
        raise DvcOutputError("json-output-malformed-or-trailing") from None
    return _freeze_json(parsed)


def _decode_utf8(payload: bytes) -> str:
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        raise DvcOutputError("output-not-utf8") from None


def _object_pairs(values: list[tuple[str, object]]) -> _ObjectPairs:
    seen: set[str] = set()
    for key, _value in values:
        if key in seen:
            raise DvcOutputError("json-output-duplicate-member")
        seen.add(key)
    return _ObjectPairs(tuple(values))


def _safe_integer(raw: str) -> int:
    value = int(raw)
    if abs(value) > MAX_SAFE_JSON_INTEGER:
        raise DvcOutputError("json-output-unsafe-integer")
    return value


def _finite_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise DvcOutputError("json-output-non-finite-number")
    return value


def _reject_constant(_raw: str) -> float:
    raise DvcOutputError("json-output-non-finite-number")


def _freeze_json(value: object) -> DvcJsonValue:
    if isinstance(value, _ObjectPairs):
        return DvcJsonObject(
            tuple(
                (_unicode_string(key), _freeze_json(member))
                for key, member in value.values
            )
        )
    if isinstance(value, list):
        return DvcJsonArray(tuple(_freeze_json(member) for member in value))
    if isinstance(value, str):
        return _unicode_string(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise DvcOutputError("json-output-unsupported-value")


def _unicode_string(value: str) -> str:
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError as error:
        raise DvcOutputError("json-output-non-unicode-scalar") from error
    return value


__all__ = [
    "MAX_JSON_BYTES",
    "MAX_SAFE_JSON_INTEGER",
    "MAX_TEXT_BYTES",
    "MAX_TEXT_LINE_BYTES",
    "MAX_TEXT_LINES",
    "MAX_VERSION_BYTES",
    "DvcJsonArray",
    "DvcJsonObject",
    "DvcJsonScalar",
    "DvcJsonValue",
    "DvcOutputError",
    "decode_bounded_text",
    "decode_json_object",
    "decode_version_line",
]

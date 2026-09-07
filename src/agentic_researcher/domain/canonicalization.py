"""Normative ``ar-jcs-v1`` projection, serialization, and digest operations."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import TypeAlias
from uuid import UUID

import rfc8785
from pydantic import BaseModel

from agentic_researcher.domain.identifiers import (
    CanonicalizationProfile,
    QualifiedSHA256,
)

IJsonScalar: TypeAlias = None | bool | str | int | float
IJsonValue: TypeAlias = IJsonScalar | list["IJsonValue"] | dict[str, "IJsonValue"]

_MAX_SAFE_INTEGER = 9_007_199_254_740_991
_MIN_SAFE_INTEGER = -_MAX_SAFE_INTEGER


class CanonicalizationError(ValueError):
    """Raised when a value has no unambiguous ``ar-jcs-v1`` representation."""


def project_to_ijson(value: object) -> IJsonValue:
    """Project validated schema values into the RFC 8785 I-JSON data model.

    Pydantic model defaults and explicit nulls are retained. Collections remain
    ordered unless their owning schema performs an explicit stable sort before
    calling this function.
    """
    if isinstance(value, BaseModel):
        value = value.model_dump(
            mode="python",
            exclude_none=False,
            exclude_unset=False,
            exclude_defaults=False,
        )

    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        _require_unicode_scalar_string(value)
        return value
    if isinstance(value, int):
        if not _MIN_SAFE_INTEGER <= value <= _MAX_SAFE_INTEGER:
            raise CanonicalizationError(
                f"integer {value} is outside the I-JSON safe range"
            )
        return value
    if isinstance(value, float):
        if not _is_finite(value):
            raise CanonicalizationError("I-JSON numbers must be finite binary64 values")
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise CanonicalizationError("timestamps must be timezone-aware")
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, PurePosixPath):
        return value.as_posix()
    if isinstance(value, Enum):
        scalar = value.value
        if not (scalar is None or isinstance(scalar, (bool, str, int, float))):
            raise CanonicalizationError("enum values must use a JSON scalar")
        return project_to_ijson(scalar)
    if isinstance(value, Mapping):
        projected: dict[str, IJsonValue] = {}
        for key, member in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError("object member names must be strings")
            _require_unicode_scalar_string(key)
            projected[key] = project_to_ijson(member)
        return projected
    if isinstance(value, (list, tuple)):
        return [project_to_ijson(member) for member in value]

    raise CanonicalizationError(
        f"unsupported canonicalization value type: {type(value).__name__}"
    )


def canonical_bytes(
    value: object,
    *,
    profile: CanonicalizationProfile = "ar-jcs-v1",
) -> bytes:
    """Return normative RFC 8785 UTF-8 bytes for a schema-defined projection."""
    if profile != "ar-jcs-v1":
        raise CanonicalizationError(
            f"unsupported canonicalization profile: {profile!r}"
        )
    projected = project_to_ijson(value)
    try:
        return rfc8785.dumps(projected)
    except rfc8785.CanonicalizationError as error:
        raise CanonicalizationError(str(error)) from error


def canonical_digest(
    value: object,
    *,
    profile: CanonicalizationProfile = "ar-jcs-v1",
) -> QualifiedSHA256:
    """Return the qualified SHA-256 digest of canonical structured bytes."""
    payload = canonical_bytes(value, profile=profile)
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def raw_octets_digest(payload: bytes | bytearray | memoryview) -> QualifiedSHA256:
    """Return SHA-256 over exact octets without structured canonicalization."""
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise TypeError("raw-octet digest input must be bytes-like")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def raw_file_digest(path: str | Path) -> QualifiedSHA256:
    """Return SHA-256 over a file's exact stored octets."""
    return raw_octets_digest(Path(path).read_bytes())


def _require_unicode_scalar_string(value: str) -> None:
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as error:
        raise CanonicalizationError("strings cannot contain lone surrogates") from error


def _is_finite(value: float) -> bool:
    return value != float("inf") and value != float("-inf") and value == value


__all__ = [
    "CanonicalizationError",
    "IJsonScalar",
    "IJsonValue",
    "canonical_bytes",
    "canonical_digest",
    "project_to_ijson",
    "raw_file_digest",
    "raw_octets_digest",
]

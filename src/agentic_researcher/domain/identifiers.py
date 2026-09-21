"""Constrained identifier and digest value types for domain records."""

from __future__ import annotations

from typing import Annotated, Literal, TypeAlias

from pydantic import AfterValidator, BeforeValidator, Field, StringConstraints

_RESERVED_SLUGS = frozenset({"current", "latest"})


def _reject_reserved_slug(value: str) -> str:
    if value in _RESERVED_SLUGS:
        raise ValueError(f"{value!r} is reserved for interface alias resolution")
    return value


HumanSlug = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=63,
        pattern=r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$",
        strict=True,
    ),
    Field(json_schema_extra={"not": {"enum": ["current", "latest"]}}),
    AfterValidator(_reject_reserved_slug),
]
"""An explicitly authored, lowercase kebab-case domain identifier."""

UUIDv4String = Annotated[
    str,
    StringConstraints(
        pattern=(
            r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-"
            r"[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
        ),
        strict=True,
    ),
]
"""A canonical lowercase RFC 9562 UUID version 4 string."""

PositiveRevision = Annotated[int, Field(strict=True, ge=1)]
"""A positive specification revision."""

SupportedSchemaVersion: TypeAlias = Literal[1]
"""The unchanged schema version of the original v1 model family."""


def _strict_version(value: object) -> object:
    if type(value) is not int:
        raise ValueError("schema_version must be an integer")
    return value


SchemaVersion1 = Annotated[Literal[1], BeforeValidator(_strict_version)]
SchemaVersion2: TypeAlias = Literal[2]
ExactSchemaVersion = Annotated[Literal[1, 2], BeforeValidator(_strict_version)]

CanonicalizationProfile: TypeAlias = Literal["ar-jcs-v1"]
"""The canonicalization profiles understood by this release."""

QualifiedSHA256 = Annotated[
    str,
    StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$", strict=True),
]
"""A SHA-256 value that retains its algorithm namespace."""


__all__ = [
    "CanonicalizationProfile",
    "HumanSlug",
    "PositiveRevision",
    "QualifiedSHA256",
    "SupportedSchemaVersion",
    "UUIDv4String",
]

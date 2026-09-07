"""Tests for domain identifier, revision, schema, and digest value types."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from agentic_researcher.domain import (
    CanonicalizationProfile,
    HumanSlug,
    PositiveRevision,
    QualifiedSHA256,
    SupportedSchemaVersion,
    UUIDv4String,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES

SLUG = TypeAdapter(HumanSlug)
UUID4 = TypeAdapter(UUIDv4String)
REVISION = TypeAdapter(PositiveRevision)
SCHEMA_VERSION = TypeAdapter(SupportedSchemaVersion)
PROFILE = TypeAdapter(CanonicalizationProfile)
DIGEST = TypeAdapter(QualifiedSHA256)


@pytest.mark.parametrize(
    "value",
    ["a", "finite-difference-convergence", "a1", "a-1", "a" * 63],
)
def test_human_slugs_accept_the_normative_spelling(value: str) -> None:
    assert SLUG.validate_python(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "A",
        "upper-Case",
        "1-starts-with-digit",
        "has_underscore",
        "has--empty-member",
        "has-trailing-",
        " current",
        "current",
        "latest",
        "a" * 64,
        1,
    ],
)
def test_human_slugs_reject_aliases_and_noncanonical_values(value: object) -> None:
    with pytest.raises(ValidationError):
        SLUG.validate_python(value)


def test_uuidv4_accepts_only_canonical_lowercase_version_4() -> None:
    value = DOMAIN_TEST_VALUES.run_ids[0]
    assert UUID4.validate_python(value) == value

    for invalid in (
        "abcdefab-cdef-4abc-8abc-abcdefabcdef".upper(),
        "00000000-0000-3000-8000-000000000020",
        "00000000-0000-4000-7000-000000000020",
        "00000000000040008000000000000020",
        1,
    ):
        with pytest.raises(ValidationError):
            UUID4.validate_python(invalid)


def test_revision_schema_profile_and_digest_are_closed_types() -> None:
    assert REVISION.validate_python(1) == 1
    assert SCHEMA_VERSION.validate_python(1) == 1
    assert PROFILE.validate_python("ar-jcs-v1") == "ar-jcs-v1"
    assert DIGEST.validate_python(DOMAIN_TEST_VALUES.qualified_sha256) == (
        DOMAIN_TEST_VALUES.qualified_sha256
    )

    for invalid_revision in (0, -1, 1.0, "1"):
        with pytest.raises(ValidationError):
            REVISION.validate_python(invalid_revision)
    for adapter, invalid in (
        (SCHEMA_VERSION, 2),
        (SCHEMA_VERSION, "1"),
        (PROFILE, "rfc8785"),
        (DIGEST, "0" * 64),
        (DIGEST, "sha256:" + "A" * 64),
    ):
        with pytest.raises(ValidationError):
            adapter.validate_python(invalid)

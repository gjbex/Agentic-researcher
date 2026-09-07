"""Validate the deterministic values used by domain-contract tests."""

from __future__ import annotations

import re
from datetime import timedelta
from uuid import RFC_4122, UUID

from tests.domain_test_values import DomainTestValues

SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
QUALIFIED_SHA256_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


def test_shared_slug_matches_the_first_release_contract(
    domain_test_values: DomainTestValues,
) -> None:
    slug = domain_test_values.slug

    assert 1 <= len(slug) <= 63
    assert slug not in {"current", "latest"}
    assert SLUG_PATTERN.fullmatch(slug)


def test_shared_generated_identifiers_are_unique_canonical_uuid4_values(
    domain_test_values: DomainTestValues,
) -> None:
    identifiers = (
        domain_test_values.project_uid,
        *domain_test_values.run_plan_ids,
        *domain_test_values.run_ids,
        *domain_test_values.attempt_ids,
        *domain_test_values.artifact_ids.values(),
    )

    assert len(set(identifiers)) == len(identifiers)
    for identifier in identifiers:
        parsed = UUID(identifier)
        assert parsed.version == 4
        assert parsed.variant == RFC_4122
        assert str(parsed) == identifier


def test_shared_timestamp_and_digest_use_canonical_representations(
    domain_test_values: DomainTestValues,
) -> None:
    timestamp = domain_test_values.utc_timestamp

    assert timestamp.utcoffset() == timedelta(0)
    assert timestamp.microsecond != 0
    assert QUALIFIED_SHA256_PATTERN.fullmatch(domain_test_values.qualified_sha256)

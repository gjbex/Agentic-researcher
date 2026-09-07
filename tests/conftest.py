"""Shared pytest fixtures for domain-contract tests."""

from __future__ import annotations

import pytest

from tests.domain_test_values import DOMAIN_TEST_VALUES, DomainTestValues


@pytest.fixture(scope="session")
def domain_test_values() -> DomainTestValues:
    """Return deterministic values valid under the accepted identity ADR."""
    return DOMAIN_TEST_VALUES

"""Deterministic values shared by domain-contract tests.

These values are valid examples, not generators and not production identities.
Keeping them deterministic makes serialized fixtures and schema tests reviewable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType


@dataclass(frozen=True)
class DomainTestValues:
    """Known-valid identity, timestamp, and digest examples for tests."""

    slug: str
    project_uid: str
    run_plan_ids: tuple[str, str]
    run_ids: tuple[str, str]
    attempt_ids: tuple[str, str]
    artifact_ids: Mapping[str, str]
    utc_timestamp: datetime
    qualified_sha256: str


DOMAIN_TEST_VALUES = DomainTestValues(
    slug="finite-difference-convergence",
    project_uid="00000000-0000-4000-8000-000000000001",
    run_plan_ids=(
        "00000000-0000-4000-8000-000000000010",
        "00000000-0000-4000-8000-000000000011",
    ),
    run_ids=(
        "00000000-0000-4000-8000-000000000020",
        "00000000-0000-4000-8000-000000000021",
    ),
    attempt_ids=(
        "00000000-0000-4000-8000-000000000030",
        "00000000-0000-4000-8000-000000000031",
    ),
    artifact_ids=MappingProxyType(
        {
            "stdout": "00000000-0000-4000-8000-000000000040",
            "stderr": "00000000-0000-4000-8000-000000000041",
            "result": "00000000-0000-4000-8000-000000000042",
        }
    ),
    utc_timestamp=datetime(2026, 9, 7, 12, 34, 56, 123456, tzinfo=UTC),
    qualified_sha256="sha256:" + "0" * 64,
)

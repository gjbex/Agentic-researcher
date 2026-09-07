"""Normative tests for ``ar-jcs-v1`` canonical bytes and digests."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path, PurePosixPath
from uuid import UUID

import pytest
from pydantic import BaseModel, ConfigDict

from agentic_researcher.domain import (
    CanonicalizationError,
    canonical_bytes,
    canonical_digest,
    project_to_ijson,
    raw_file_digest,
    raw_octets_digest,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = (
    REPOSITORY_ROOT / "docs" / "adr" / "fixtures" / ("canonical-digest-v1.json")
)


def _vectors() -> list[dict[str, object]]:
    document = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert document["profile"] == "ar-jcs-v1"
    assert document["digest_algorithm"] == "sha256"
    vectors = document["vectors"]
    assert isinstance(vectors, list)
    return vectors


@pytest.mark.parametrize(
    "vector",
    [vector for vector in _vectors() if "projected_value" in vector],
    ids=lambda vector: str(vector["name"]),
)
def test_normative_structured_vectors(vector: dict[str, object]) -> None:
    projected_value = vector["projected_value"]
    expected_bytes = str(vector["canonical_utf8"]).encode("utf-8")

    assert canonical_bytes(projected_value) == expected_bytes
    assert canonical_digest(projected_value) == vector["digest"]


def test_normative_raw_octet_vector_and_file_digest(tmp_path: Path) -> None:
    vector = next(item for item in _vectors() if item["name"] == "raw-file-bytes")
    payload = str(vector["raw_utf8"]).encode("utf-8")
    path = tmp_path / "raw.toml"
    path.write_bytes(payload)

    assert raw_octets_digest(payload) == vector["digest"]
    assert raw_file_digest(path) == vector["digest"]
    assert raw_octets_digest(payload.removesuffix(b"\n")) != vector["digest"]


class _Mode(Enum):
    EXACT = "exact"


class _ProjectionExample(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    timestamp: datetime
    identifier: UUID
    path: PurePosixPath
    observed_on: date
    values: tuple[int, ...]
    mode: _Mode = _Mode.EXACT
    optional: str | None = None


def test_schema_projection_materializes_defaults_and_domain_spellings() -> None:
    value = _ProjectionExample(
        timestamp=datetime(
            2026,
            9,
            7,
            13,
            34,
            56,
            123456,
            tzinfo=timezone(timedelta(hours=1)),
        ),
        identifier=UUID("00000000-0000-4000-8000-000000000020"),
        path=PurePosixPath("results") / "result.json",
        observed_on=date(2026, 9, 7),
        values=(1, 2),
    )
    explicit = value.model_copy(update={"mode": _Mode.EXACT, "optional": None})

    assert project_to_ijson(value) == {
        "timestamp": "2026-09-07T12:34:56.123456Z",
        "identifier": "00000000-0000-4000-8000-000000000020",
        "path": "results/result.json",
        "observed_on": "2026-09-07",
        "values": [1, 2],
        "mode": "exact",
        "optional": None,
    }
    assert canonical_bytes(value) == canonical_bytes(explicit)


@pytest.mark.parametrize(
    "value",
    [
        datetime(2026, 9, 7, 12, 0),
        9_007_199_254_740_992,
        -9_007_199_254_740_992,
        float("nan"),
        float("inf"),
        float("-inf"),
        "\ud800",
        Decimal("1.0"),
        b"opaque",
        {"unordered"},
        {1: "non-string-key"},
    ],
    ids=[
        "naive-timestamp",
        "unsafe-positive-integer",
        "unsafe-negative-integer",
        "nan",
        "positive-infinity",
        "negative-infinity",
        "lone-surrogate",
        "decimal",
        "bytes",
        "unordered-set",
        "non-string-key",
    ],
)
def test_projection_rejects_ambiguous_or_non_ijson_values(value: object) -> None:
    with pytest.raises(CanonicalizationError):
        canonical_bytes(value)


def test_unknown_profile_is_rejected_before_serialization() -> None:
    with pytest.raises(CanonicalizationError, match="unsupported.*profile"):
        canonical_bytes({"timestamp": datetime.now(UTC)}, profile="future")  # type: ignore[arg-type]


def test_raw_digest_requires_octets() -> None:
    with pytest.raises(TypeError, match="bytes-like"):
        raw_octets_digest("text")  # type: ignore[arg-type]

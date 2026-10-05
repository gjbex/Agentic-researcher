"""Control-plane provenance identities remain exact and portable."""

from __future__ import annotations

from pathlib import Path

from agentic_researcher.control_plane import (
    CONTROL_PLANE_LOCK_DIGEST,
    control_plane_identities,
)
from agentic_researcher.domain import raw_file_digest


def test_control_plane_identities_bind_source_lock_profile_and_environment() -> None:
    identities = {item.id: item.identity for item in control_plane_identities()}

    assert set(identities) == {
        "agentic-researcher-source-tree",
        "agentic-researcher-lock",
        "agentic-researcher-dependency-profile",
        "python-distribution-inventory",
    }
    assert identities["agentic-researcher-source-tree"].kind == "source-tree-sha256-v1"
    assert identities["agentic-researcher-lock"].value == CONTROL_PLANE_LOCK_DIGEST
    assert identities["agentic-researcher-dependency-profile"].value == "base"
    assert identities["python-distribution-inventory"].kind == "python-distributions-v1"


def test_embedded_control_plane_lock_digest_matches_the_committed_lock() -> None:
    root = Path(__file__).resolve().parents[2]

    assert CONTROL_PLANE_LOCK_DIGEST == raw_file_digest(root / "uv.lock")

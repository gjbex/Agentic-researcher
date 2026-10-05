"""Durable identities for the installed framework control plane."""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

from agentic_researcher.domain import IdentityValue, NamedIdentity, canonical_digest

# Kept in the installed Python distribution so a wheel records the lock that
# resolved its framework dependency graph even when its source checkout is gone.
CONTROL_PLANE_LOCK_DIGEST = (
    "sha256:4542d551bd86f33d2cf76b45a2ecc7253ee73676f92bc0c391529589fe0ccbda"
)


def control_plane_identities() -> tuple[NamedIdentity, ...]:
    """Return exact source, lock, profile, and installed-environment identities."""
    return (
        NamedIdentity(
            id="agentic-researcher-source-tree",
            identity=IdentityValue(
                kind="source-tree-sha256-v1", value=_source_tree_digest()
            ),
        ),
        NamedIdentity(
            id="agentic-researcher-lock",
            identity=IdentityValue(
                kind="raw-file-sha256", value=CONTROL_PLANE_LOCK_DIGEST
            ),
        ),
        NamedIdentity(
            id="agentic-researcher-dependency-profile",
            identity=IdentityValue(kind="dependency-profile-v1", value="base"),
        ),
        NamedIdentity(
            id="python-distribution-inventory",
            identity=IdentityValue(
                kind="python-distributions-v1", value=_distribution_inventory_digest()
            ),
        ),
    )


def _source_tree_digest() -> str:
    root = Path(__file__).resolve().parent
    return canonical_digest(
        [
            {
                "path": path.relative_to(root).as_posix(),
                "sha256": "sha256:" + _sha256(path.read_bytes()),
            }
            for path in sorted(root.rglob("*.py"))
        ]
    )


def _distribution_inventory_digest() -> str:
    packages = {
        (
            distribution.metadata.get("Name", "").lower().replace("_", "-"),
            distribution.version,
        )
        for distribution in metadata.distributions()
        if distribution.metadata.get("Name")
    }
    return canonical_digest(
        [{"name": name, "version": version} for name, version in sorted(packages)]
    )


def _sha256(payload: bytes) -> str:
    import hashlib

    return hashlib.sha256(payload).hexdigest()


__all__ = ["CONTROL_PLANE_LOCK_DIGEST", "control_plane_identities"]

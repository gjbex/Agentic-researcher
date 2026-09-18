"""The accepted, closed first-local-retention namespace."""

import re

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
_REF = re.compile(rf"refs/heads/agentic-researcher/retained/v1/{_UUID}/{_UUID}")


def validate_retention_ref(value: str) -> None:
    if _REF.fullmatch(value) is None:
        raise ValueError(
            "an exact protected ref with canonical UUIDv4 identifiers is required"
        )


def retention_ref(project_uid: str, promotion_id: str) -> str:
    value = f"refs/heads/agentic-researcher/retained/v1/{project_uid}/{promotion_id}"
    validate_retention_ref(value)
    return value

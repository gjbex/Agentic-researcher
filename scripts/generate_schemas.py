"""Generate or check reviewable JSON Schemas for the public M1 contracts."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from agentic_researcher.schema_registry import PUBLIC_M1_SCHEMAS

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIRECTORY = REPOSITORY_ROOT / "schemas"


def write_schemas(schema_directory: Path = SCHEMA_DIRECTORY) -> None:
    """Write every registered schema using deterministic presentation."""
    schema_directory.mkdir(parents=True, exist_ok=True)
    for registration in PUBLIC_M1_SCHEMAS:
        (schema_directory / registration.filename).write_text(
            registration.rendered(),
            encoding="utf-8",
        )


def check_schemas(schema_directory: Path = SCHEMA_DIRECTORY) -> tuple[str, ...]:
    """Return deterministic diagnostics without modifying committed schemas."""
    expected = {
        registration.filename: registration.rendered()
        for registration in PUBLIC_M1_SCHEMAS
    }
    present = {
        path.name: path
        for path in schema_directory.glob("*.schema.json")
        if path.is_file()
    }
    diagnostics: list[str] = []

    for filename, rendered in expected.items():
        path = present.get(filename)
        if path is None:
            diagnostics.append(f"missing generated schema: {filename}")
        elif path.read_text(encoding="utf-8") != rendered:
            diagnostics.append(f"stale generated schema: {filename}")

    for filename in sorted(present.keys() - expected.keys()):
        diagnostics.append(f"unregistered generated schema: {filename}")

    return tuple(diagnostics)


def main(
    argv: Sequence[str] | None = None,
    *,
    schema_directory: Path = SCHEMA_DIRECTORY,
) -> int:
    """Run the schema generator or its non-mutating freshness check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report missing, stale, or unregistered schemas without writing",
    )
    arguments = parser.parse_args(argv)

    if arguments.check:
        diagnostics = check_schemas(schema_directory)
        for diagnostic in diagnostics:
            print(diagnostic, file=sys.stderr)
        return int(bool(diagnostics))

    write_schemas(schema_directory)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

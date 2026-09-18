"""Fail CI if its locked reference no longer covers the newest admitted patch."""

import json
import re
import tomllib
from pathlib import Path
from urllib.request import urlopen


def newest_admitted(releases, reference):
    """Ignore prereleases and releases with no usable distribution files."""
    major, minor, minimum = map(int, reference.split("."))
    candidates = []
    for version, files in releases.items():
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            continue
        parts = tuple(map(int, version.split(".")))
        if parts[:2] == (major, minor) and parts[2] >= minimum:
            if any(not item.get("yanked", False) for item in files):
                candidates.append(parts)
    if not candidates:
        raise ValueError("No usable admitted stable DVC release found")
    return ".".join(map(str, max(candidates)))


def main():
    root = Path(__file__).resolve().parents[1]
    metadata = tomllib.loads((root / "pyproject.toml").read_text())
    reference = metadata["tool"]["agentic-researcher"]["compatibility"]["dvc-reference"]
    with urlopen("https://pypi.org/pypi/dvc/json", timeout=30) as response:
        latest = newest_admitted(json.load(response)["releases"], reference)
    print(f"Locked DVC reference: {reference}; newest admitted patch: {latest}")
    if latest != reference:
        raise SystemExit(
            "Review and lock the new admitted patch before claiming compatibility"
        )


if __name__ == "__main__":
    main()

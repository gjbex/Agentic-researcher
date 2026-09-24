"""Check repository-local Markdown links without network access."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

LINK = re.compile(r"!?\[[^\]]*\]\((?P<target><[^>]+>|[^)\s]+)(?:\s+[^)]*)?\)")


def main() -> int:
    repository = Path(__file__).resolve().parents[1]
    failures = []
    checked = 0
    for document in sorted(repository.rglob("*.md")):
        if any(
            part.startswith(".") and part not in {".", ".."} for part in document.parts
        ):
            continue
        text = document.read_text(encoding="utf-8")
        for match in LINK.finditer(text):
            target = match.group("target").strip("<>")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            checked += 1
            destination = (document.parent / unquote(parsed.path)).resolve()
            if not destination.exists():
                line = text.count("\n", 0, match.start()) + 1
                failures.append(
                    f"{document.relative_to(repository)}:{line}: missing {target}"
                )
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    print(f"Checked {checked} repository-local Markdown links.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

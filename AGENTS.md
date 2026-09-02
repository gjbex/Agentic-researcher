# Repository guidance

## Scope and boundaries

This repository implements an MCP tool and skill set for reproducible
computational studies. Follow [INTENT.md](INTENT.md) for architectural intent
and [PLAN.md](PLAN.md) for milestone order and acceptance criteria.

- Keep domain and application code independent of MCP, DVC, and schedulers.
- Keep CLI and MCP handlers thin wrappers over application services.
- Put backend integrations behind interfaces in `ports/`.
- Treat `.research/`, caches, and root-level `results/` as generated state.
- Use TOML 1.0 for human-authored framework configuration, Markdown for
  narrative, and JSON/JSONL for generated records.
- Do not add empty directories or speculative dependencies.

Use the relevant `scientific-computing-skills:*` skills for package management,
data management, reproducibility, testing, CLI design, and scientific review.

## Validation

Run the smallest relevant check first, followed by the full local checks when
the environment is available:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

State clearly when DVC, MCP, scheduler, network, or scientific integration tests
were not run.

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->


# Repository guidance

## Scope and boundaries

This repository implements an MCP tool and skill set for reproducible
computational studies. The accepted decisions in [docs/adr/](docs/adr/) are
authoritative. Follow [INTENT.md](INTENT.md) for their architectural summary and
[PLAN.md](PLAN.md) for milestone order and acceptance criteria.

- Keep domain and application code independent of MCP, DVC, and schedulers.
- Keep CLI and MCP handlers thin wrappers over application services.
- Put backend integrations behind interfaces in `ports/`.
- Invoke DVC through its documented CLI; do not import its private Python API.
- Treat `.research/`, caches, and root-level `results/` as generated state.
- Keep root-level `project.toml` as the Project marker and Project-policy
  source. Use TOML 1.0 for human-authored framework configuration, Markdown for
  rationale and synthesis narrative, and JSON/JSONL for generated records.
- Treat Runs as immutable contracts, DVC experiment revisions as external
  identities of ExecutionAttempts, and durable evidence as exact typed records
  collected by immutable `RunEvidenceManifest` snapshots.
- Use the normative `ar-jcs-v1` profile for structured-record digests and
  SHA-256 over exact octets for files and artifact payloads.
- Do not add empty directories or speculative dependencies.

Use the relevant `scientific-computing-skills:*` skills for package management,
data management, reproducibility, testing, CLI design, and scientific review.

## Validation

Run the smallest relevant check first, followed by the full local checks when
the environment is available:

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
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

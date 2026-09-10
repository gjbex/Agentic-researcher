# Agentic Researcher

Agentic Researcher is an MCP tool and skill-set project for designing,
executing, validating, comparing, and reproducing computational studies. It is
intended to support direct researcher workflows and bounded autonomous use.

The domain-model milestone is complete. Versioned `ProjectSpec`,
`StudySpec`, `ExperimentSpec`, `RunPlan`, immutable `Run`, and
`ExecutionAttempt` models and schemas, including append-only attempt event
history, are implemented. Immutable Study and Run lifecycle events, evidence
gates, and pure state projectors are also available. Atomic `ArtifactRef`,
`Observation`, `ValidationResult`, and `Comparison` evidence records carry
exact provenance and have generated schemas. Immutable `RunEvidenceManifest`,
researcher-approved `StudySynthesis`, and auditable `PolicyDecision` records are
also implemented. A complete, deterministic schema registry covers every public
Milestone 1 root, including lifecycle event entries and exact-reference
envelopes.

Milestone 2 now includes its public contract foundation:
structured attempt runtime and enforcement provenance, Project-required
executor capabilities, explicit durable generated-record ownership, a stable
`FrameworkError`, typed `RunRequest`, and a deliberately small non-secret
`SiteProfile`. Read-only Project discovery and strict conventional TOML loading
now feed a transport-independent service that resolves typed requests into
validated RunPlans, records exact value origins and precedence traces, and
rechecks source and identity snapshots before freezing. There is still no
usable CLI, MCP server, executor, record repository, general path resolver, or
DVC integration.

## Design documents

- [The ADR index](docs/adr/README.md) lists the accepted architectural
  decisions.
- [INTENT.md](INTENT.md) summarizes the architecture and feature set.
- [PLAN.md](PLAN.md) defines the implementation milestones and their exit
  criteria.

## Development setup

The architecture targets CPython 3.11 through 3.14 and uses `uv` as its sole
repository Python environment and dependency manager. The machine-readable
compatibility declaration is in `pyproject.toml`; the repository requires uv
0.12.10, and Python 3.11 is the reference local environment.

```bash
uv sync --locked
uv run --locked python scripts/generate_schemas.py --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

The committed `uv.lock` records the initial development environment. DVC and
the MCP SDK intentionally do not appear as dependencies until their
implementation milestones begin.

## Source boundaries

- `src/agentic_researcher/domain/` contains backend-independent scientific
  records and lifecycle rules.
- `src/agentic_researcher/application/` coordinates use cases.
- `src/agentic_researcher/ports/` defines capability interfaces.
- `src/agentic_researcher/adapters/` integrates filesystems, DVC, and execution
  backends.
- `src/agentic_researcher/interfaces/` contains thin CLI and MCP surfaces.
- `src/agentic_researcher/validation/` evaluates declared evidence checks.
- `src/agentic_researcher/policy/` enforces approval and resource policy.
- `tests/` contains tests against the installed package.
- `examples/` contains small versioned research fixtures that become runnable
  as their execution milestones are implemented.
- `schemas/` contains the generated, reviewable implemented public schema set.
- `skills/` will contain researcher-facing workflow skills.

Generated runtime state belongs under `.research/` and generated root-level
results under `results/`; both are ignored. Large inputs and durable results
will be managed through DVC once that adapter is implemented.

Human-authored Project configuration starts at root-level `project.toml`, with
Study and Experiment declarations below `research/studies/<study-id>/`.
Editable rationale and synthesis drafts remain in Git. Accepted syntheses,
finalized attempts, and `RunEvidenceManifest` snapshots are immutable generated
evidence owned by the configured durable backend.

JSON round trips preserve the validated meaning of these records. They do not
preserve comments, ordering, whitespace, quoting, or other presentation from
human-authored TOML; lossless TOML editing is deferred to the configuration
layer.

## License

No project license has been selected yet. A `LICENSE` file should be added
before the project is distributed.

# Agentic Researcher

Agentic Researcher is a proposed MCP tool and skill set for designing,
executing, validating, comparing, and reproducing computational studies. It is
intended to support direct researcher workflows and bounded autonomous use.

The project is in its domain-model milestone. Versioned `ProjectSpec`,
`StudySpec`, `ExperimentSpec`, `RunPlan`, immutable `Run`, and append-only
`ExecutionAttempt` models and schemas are implemented; there is no usable CLI,
MCP server, executor, or DVC integration yet.

## Design documents

- [INTENT.md](INTENT.md) defines the proposed architecture and feature set.
- [PLAN.md](PLAN.md) defines the implementation milestones and their exit
  criteria.

## Development setup

The project uses Python 3.11 or newer and `uv` as its primary environment and
dependency manager.

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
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
- `examples/` contains small, runnable research fixtures.
- `schemas/` will contain generated, reviewable schemas.
- `skills/` will contain researcher-facing workflow skills.

Generated runtime state belongs under `.research/` and generated root-level
results under `results/`; both are ignored. Large inputs and durable results
will be managed through DVC once that adapter is implemented.

## License

No project license has been selected yet. A `LICENSE` file should be added
before the project is distributed.

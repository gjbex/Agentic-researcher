# Contributing

This repository has completed its domain-model, local walking-skeleton, DVC
adapter, application/CLI, onboarding, and guided-skill implementation
milestones locally. M5 closure still needs a native-DVC rerun and supplementary
independent forward evaluation. Changes should follow the
accepted decisions under `docs/adr/` and the milestones and boundaries in
[PLAN.md](PLAN.md).

## Development workflow

Use uv 0.12.23, as declared in `pyproject.toml`. Create or synchronize the
project environment and run the local checks with:

```bash
uv sync --locked
uv run --locked python scripts/generate_schemas.py --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

The DVC adapter contract uses an opt-in reference profile so the base package
does not install DVC. Synchronize and test the exact reference executable with:

```bash
uv sync --locked --group dvc-test
uv run --locked --group dvc-test pytest \
  tests/unit/test_dvc_admission.py tests/contract/test_dvc_commands.py
```

Use the installed package rather than adding `src/` to `PYTHONPATH` in normal
development. Keep CLI and MCP handlers thin; domain behavior belongs in the
application and domain packages.

## Change scope

- Keep changes aligned with one implementation milestone or architecture
  decision.
- Add tests with behavior changes.
- Keep scientific validation distinct from successful process execution.
- Do not commit `.research/`, generated results, DVC cache contents, secrets, or
  machine-specific configuration.
- Do not add an adapter dependency until the adapter has a concrete use and
  contract tests.
- Invoke DVC through documented CLI argument arrays rather than importing its
  private Python API.
- Record significant architectural choices under `docs/adr/`.

## Configuration and generated records

- Use TOML 1.0 for human-authored framework configuration. Keep Project policy
  inside the root `project.toml`; do not introduce a separate `policy.toml`.
- Use Markdown for scientific rationale and narrative synthesis.
- Use JSON and JSONL for immutable generated records and events.
- Retain YAML only where an integrated tool requires it, initially `dvc.yaml`.
- Reject unknown configuration keys rather than silently ignoring them.
- Use `ar-jcs-v1` for structured-record digests and raw-octet SHA-256 for files
  and artifact payloads.

## Pull requests

Keep pull requests single-purpose. State the relevant milestone, the validation
performed, and any scientific, environmental, or integration behavior that was
not tested.

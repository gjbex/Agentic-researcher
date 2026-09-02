# Schemas

This directory contains versioned JSON Schemas generated from the canonical
domain models. Human-authored project, study, experiment, and policy files use
TOML; JSON Schema describes the parsed logical model.

Generated schemas should not be edited manually. Regenerate the implemented
schemas with:

```bash
uv run python scripts/generate_schemas.py
```

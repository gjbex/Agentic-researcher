# Schemas

This directory contains versioned JSON Schemas generated from the domain
models. Human-authored Project files (including policy), Study and Experiment
specifications, and synthesis drafts use TOML; JSON Schema describes the
parsed logical model.

Generated schemas should not be edited manually. Regenerate the implemented
schemas with:

```bash
uv run --locked python scripts/generate_schemas.py
```

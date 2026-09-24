# Schemas

This directory contains the complete set of implemented public, versioned JSON
Schema roots. The registry is defined in
`agentic_researcher.schema_registry` and covers:

- Project, Study, and Experiment specifications plus RunPlan;
- immutable Runs, attempts, atomic evidence, manifests, syntheses, and policy
  decisions;
- individual Study and Run lifecycle event entries; and
- `SpecificationRef`, `RecordRef`, and `SpecificationMemberRef` exact-reference
  envelopes;
- the transport-neutral `FrameworkError` envelope;
- the typed `RunRequest` application input; and
- the trusted, non-secret `SiteProfile` bootstrap contract.

The M3 application boundary adds strict request/result schemas, portable input
bindings, v2 specification/Run contracts, exact evidence selections,
reproduction and promotion results, and the draft-only `StudyReviewDraft`. The
registry currently contains 56 public roots. A review draft schema is not an
accepted `StudySynthesis` and does not establish runtime capability by itself.

The Project, RunPlan, Run, and ExecutionAttempt roots also contain the M2
contract foundation for durable generated-record ownership, required executor
capabilities, selected site provenance, exact per-value source/request
provenance, and structured attempt runtime facts. These schemas define data
contracts; the configuration tests separately prove TOML loading and RunPlan
resolution. Schema presence alone is not runtime capability evidence. Separate
contract and clean-clone end-to-end tests now prove the filesystem repositories,
anchored resolver, Project policy, and local/DVC execution paths. WP9-WP12 reuse
the typed M3 boundary roots: DVC identities use existing evidence contracts and
retention receipts remain backend records, not a new domain persistence model.

Nested value objects are emitted under each root schema's `$defs`; they are not
separate public persistence boundaries. Lifecycle files use JSONL, with each
line conforming to the appropriate event schema. Sequence, transition, and
cross-record invariants require the domain projectors and validators because a
single-entry JSON Schema cannot validate an append-only history or resolve
referenced records.

Human-authored Project files (including policy), Study and Experiment
specifications, and synthesis drafts use TOML. Their JSON Schemas describe the
parsed logical values. A TOML-to-model-to-JSON round trip therefore preserves
domain meaning, not comments, key order, whitespace, quoting choices, or other
authorial presentation. Lossless TOML editing belongs to a later configuration
layer.

Generated schemas should not be edited manually. Regenerate the implemented
schemas with:

```bash
uv run --locked python scripts/generate_schemas.py
```

Check that the registered set is complete and byte-for-byte fresh without
rewriting any file:

```bash
uv run --locked python scripts/generate_schemas.py --check
```

Generation uses stable `<record-kind>-v<version>.schema.json` filenames, sorted
registry order, sorted JSON object keys, two-space indentation, UTF-8, and one
trailing newline. Check mode reports missing, stale, and unregistered schema
files.

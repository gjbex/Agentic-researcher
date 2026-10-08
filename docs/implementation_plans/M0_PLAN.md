# Milestone 1 Plan: Domain Model

- Status: complete (2026-09-09)
- Prepared: 2026-09-07
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md), and the
  accepted decisions in [docs/adr/](../adr/)

## Outcome

Milestone 1 will leave the repository with a complete, backend-independent
domain contract for specifications, immutable generated records, exact
references, canonical digests, and lifecycle rules. All public models will have
committed JSON Schemas, and the tiny-study specifications and generated-record
fixtures will round-trip deterministically.

The milestone is complete only when the exit criteria in `PLAN.md` are
demonstrated by tests. Having classes with the expected names is not sufficient.

## Starting point

The repository already has:

- `ProjectSpec`, `StudySpec`, `ExperimentSpec`, `RunPlan`, `Run`, `ArtifactRef`,
  and `ExecutionAttempt` models;
- validation of many within-specification and cross-specification relationships;
- RunPlan and ExecutionAttempt lifecycle behavior;
- six generated schemas for the existing top-level records; and
- 87 passing unit tests, with Ruff lint and formatting checks passing on
  2026-09-07.

The existing implementation predates some accepted decisions and is therefore
not yet the Milestone 1 contract. In particular:

- human identifiers are mostly generic non-empty strings instead of bounded
  lowercase kebab-case slugs;
- generated identifiers are not consistently validated as UUIDv4 values;
- `ProjectSpec` and exact references do not yet carry the complete
  `project_uid` namespace;
- `SpecificationReference` and `RunReference` are preliminary shapes rather
  than the closed `SpecificationRef` and `RecordRef` families from ADR 0004;
- the current digest helper uses sorted ordinary JSON, not the normative
  `ar-jcs-v1` RFC 8785 procedure;
- evidence manifests, observations, validation results, comparisons, study
  syntheses, policy decisions, and Study/Run lifecycle projections are absent;
  and
- the committed schemas cover only the currently implemented top-level models.

The local checks above ran with uv 0.12.10. ADR 0010 now selects that same
version as the reference bootstrap, minimizing local version-switching.

## Milestone boundaries

### In scope

- Strict, immutable Pydantic domain models and reusable constrained value types.
- Schema-version dispatch and explicit rejection of unsupported versions.
- Pure relationship validators and lifecycle projectors.
- Deterministic `ar-jcs-v1` canonical bytes and SHA-256 digests.
- Exact typed references and specification-member references.
- Generated, committed, reviewable JSON Schemas.
- TOML-to-model and JSON-to-model semantic round trips using versioned fixtures.
- Tests that need no network, DVC, MCP, scheduler, or child process.

### Deferred

- Project discovery, configuration precedence resolution, site binding, and
  lossless TOML editing.
- Repositories, persistence, atomic identifier reservation, and local indexes.
- Local execution, filesystem materialization, validation execution, and
  artifact hashing.
- DVC, MCP, scheduler, workflow-engine, and remote-storage adapters.
- CLI/application error-envelope translation and stable process exit codes.
- Promotion, archive, deletion, publication, and retention operations beyond
  the exact reference types needed by this milestone's records.

Those concerns belong to later milestones. Milestone 1 may define the records
they will consume, but must not create placeholder adapters or empty packages.

## Design rules for the implementation

1. Keep domain code independent of MCP, DVC, executors, repositories, and
   physical storage.
2. Keep source-document validation, immutable domain records, and cross-record
   graph validation distinct. A model validates its own structure; a pure
   validator checks relationships that require resolved peer records.
3. Use one canonicalization implementation for specifications, generated
   records, and named ADR projections. Do not use `json.dumps(sort_keys=True)`
   as a substitute for RFC 8785.
4. Keep exact-reference envelopes outside the model they identify so digest
   computation is never self-referential.
5. Preserve the distinction between a successful process, completed
   validation, passing checks, promoted evidence, and a completed Study.
6. Preserve existing public imports while splitting `domain/models.py` only as
   real functionality is added. Re-export public types from `domain/__init__.py`.
7. Do not add a dependency unless it implements an immediate M1 requirement,
   is declared in `pyproject.toml`, resolved in `uv.lock`, and covered by a
   locked test command.

## Work plan

The work is intentionally dependency-ordered. Each work package should finish
with its focused tests passing and any affected schemas regenerated.

### 1. Freeze the contract map and test fixtures

- Status: complete (2026-09-07)

- Close the already accepted framework-tooling metadata gaps before the first
  M1 lock change: set `requires-python = ">=3.11,<3.15"`, add the CPython
  classifiers from ADR 0008, require the exact reference uv version in
  `[tool.uv]`, and make the matching `uv_build` requirement exact. Regenerate
  `uv.lock` with that uv version.
- Create a traceability table in the tests or developer documentation mapping
  every M1 model and invariant in `PLAN.md` to its governing ADR paragraph and
  test module.
- Add reusable valid UUIDv4, slug, UTC timestamp, and qualified-digest fixtures.
- Convert informal generated identifiers in test data to UUIDv4 without yet
  changing scientific fixture meaning.
- Preserve current passing cases as regression tests before changing model
  shapes.
- Record explicit schema-version-1 entry points so unsupported versions fail
  before their content is interpreted.

Exit evidence: every planned model and invariant has a named test destination,
and the fixture migration is reviewable separately from behavior changes.
The completed slice is recorded in `tests/README.md`; 92 tests, lock freshness,
Ruff lint, and Ruff formatting pass under uv 0.12.9 with CPython 3.11.16.

### 2. Implement identity and canonicalization foundations

- Status: complete (2026-09-07)

Add focused domain modules as their contents are implemented, expected to
include `identifiers.py`, `canonicalization.py`, and `references.py`.

- Define constrained types for:
  - human-authored slugs of 1--63 ASCII characters, excluding `current` and
    `latest`;
  - canonical lowercase UUIDv4 identifiers;
  - positive specification revisions and supported schema versions;
  - `CanonicalizationProfile`, initially only `ar-jcs-v1`; and
  - algorithm-qualified SHA-256 values in `sha256:<64 lowercase hex>` form.
- Apply the slug type to Project, Study, Experiment, and named-member IDs and
  the UUIDv4 type to `project_uid` and generated-record IDs.
- Implement schema-defined projection to the I-JSON data model, including UTC
  microsecond timestamps, safe integers, finite binary64 values, canonical UUID
  and path spelling, explicit nulls, and materialized defaults.
- Use a well-scoped RFC 8785 implementation rather than writing number and
  Unicode serialization rules ad hoc. If this requires a runtime dependency,
  assess it under ADR 0010, add its compatible range, and update `uv.lock` with
  the required uv version.
- Expose separate pure operations for canonical bytes, qualified digest, and
  exact raw-octet file digest.
- Test every vector in
  `docs/adr/fixtures/canonical-digest-v1.json`, including negative zero,
  Unicode member ordering, dependency and current site projections, the
  retained historical site-shape compatibility vector, and raw bytes.
- Add rejection tests for naive timestamps, non-finite numbers, unsafe
  integers, lone surrogates, unsupported values, and projection ambiguity.

Exit evidence: all normative fixture bytes and digests match exactly; no model
still uses the preliminary sorted-JSON digest helper.

The completed slice defines and exports the constrained values in
`domain/identifiers.py`, uses the bounded `rfc8785` dependency for
`ar-jcs-v1`, and centralizes structured and raw-octet hashing in
`domain/canonicalization.py`. All existing generated-record IDs now require
canonical UUIDv4 strings, specification and member IDs use the normative slug
type, and the six affected schemas were regenerated. All 138 tests, lock
freshness, Ruff lint, and Ruff formatting pass under uv 0.12.9 with CPython
3.11.16.

### 3. Implement exact reference families and migrate existing models

- Status: complete (2026-09-07)

- Replace preliminary reference types with closed, immutable families:
  - `SpecificationRef` variants for Project, Study, and Experiment, carrying
    kind, full ancestry, revision, schema version, profile, and digest;
  - `RecordRef` carrying a closed record kind, UUIDv4 ID, schema version,
    profile, and digest; and
  - typed specification-member references containing an exact owner reference,
    a closed member kind, and a slug member ID.
- Make helper constructors accept validated models and produce references using
  the single canonicalization implementation.
- Permit exact references to a finalized `ExecutionAttempt` only after its
  terminal event history is present and valid.
- Add `project_uid` to `ProjectSpec` and propagate full ancestry into durable
  Study and Experiment references.
- Update `RunPlan`, `Run`, `ExecutionAttempt`, and `ArtifactRef` to use the new
  identifier and reference types. A frozen Run must bind the exact Project,
  Study, and Experiment specifications and applicable immutable planning/policy
  provenance required by the accepted ADRs.
- Keep payload identity on `ArtifactRef` separate from the canonical digest of
  the `ArtifactRef` record itself. Enforce exactly one owning backend.
- Migrate the tiny-study and generated-record test fixtures deliberately; do
  not silently normalize invalid IDs.

Exit evidence: changing any projected field changes the exact reference digest;
aliases, bare local member IDs, incomplete ancestry, unqualified digests, and
non-UUID generated IDs are rejected in durable records.

The completed slice defines the closed reference families in
`domain/references.py`, adds `ProjectSpec.project_uid`, binds full specification
ancestry into RunPlan and Run, and moves ExecutionAttempt to an exact Run
`RecordRef`. ArtifactRef now separates its qualified payload content digest
from the canonical digest of its metadata record, and active attempts cannot be
cited through a RecordRef. The tiny-study Project fixture and all affected
generated-record fixtures and schemas were migrated explicitly. All 152 tests,
lock freshness, Ruff lint, and Ruff formatting pass under uv 0.12.9 with
CPython 3.11.16.

### 4. Complete lifecycle rules

- Status: complete (2026-09-07)

- Retain and adapt the existing RunPlan lifecycle:
  `DRAFT -> VALIDATED -> FROZEN`, with freezing single-use and scientific values
  immutable after validation except for the explicitly permitted identity
  resolution step.
- Retain the append-only ExecutionAttempt lifecycle:
  `STAGED -> SUBMITTED -> RUNNING -> SUCCEEDED | FAILED | CANCELLED | LOST`.
- Add append-only event models and pure projectors for the Study lifecycle:
  `DRAFT -> ACTIVE -> SYNTHESIS -> COMPLETED -> ARCHIVED`.
- Add append-only event models and pure projectors for Run evidence state:
  `FROZEN -> STAGED -> EXECUTING -> EXECUTED -> VERIFIED -> PROMOTED -> ARCHIVED`,
  with the allowed failure path kept distinct.
- Require an exact `StudySynthesis` reference to enter `COMPLETED`; require
  finalized validation evidence to enter `VERIFIED`; require a deliberate
  selection record to enter `PROMOTED`.
- Enforce sequential event numbers, UTC monotonic timestamps, unique
  idempotency keys, idempotent redelivery, legal transitions, and immutable
  event history.
- Keep lifecycle state out of `StudySpec` and `Run`; state is a projection over
  events and exact evidence.

Exit evidence: all legal edges and every illegal shortcut have table-driven
tests, including proof that attempt success alone cannot verify a Run or
complete a Study.

The completed slice defines immutable, versioned Study and Run lifecycle
events in `domain/lifecycles.py`, with pure projectors and idempotent append
operations. Histories enforce consecutive sequences, nondecreasing UTC times,
unique idempotency keys, stable aggregate identity, and the exact ADR 0001
transition graphs. Study completion, Run execution or exhausted failure,
verification, and promotion each require their distinct exact evidence refs;
attempt outcomes remain separate from Run verification and Study completion. A
validated RunPlan now permits freeze-time identity materialization only through
the explicit `resolve_identities` operation, which cannot change validated
input declarations or replace an already resolved identity. Both lifecycle
event schemas are committed and exported. All 258 tests, lock freshness, Ruff
lint, and Ruff formatting pass under uv 0.12.9 with CPython 3.11.16.

### 5. Add atomic evidence records

- Status: complete (2026-09-07)

Implement immutable, schema-versioned records in dependency order:

1. `ArtifactRef` contract completion.
2. `Observation`, including the observed quantity, units and optional
   uncertainty/context, and exact provenance references.
3. `ValidationResult`, containing typed findings with at least `passed`,
   `failed`, and `unavailable`, the exact check-member reference, evaluated
   condition, evidence, method/tolerance where applicable, and limitations.
4. `Comparison`, naming exact Runs and evidence manifests, compatibility
   findings, changed variables, observed differences, interpretation criteria,
   and limitations.

Before coding each record, add a compact schema sketch to its test module that
states required parents, allowed supersession, and which collections are
ordered. Use exact typed references for all durable relationships.

Add pure aggregate validators that resolve supplied references and reject:

- evidence attributed to the wrong Run or specification member;
- observations whose declared source artifact is absent or incompatible;
- validation results that cite a check outside the frozen Run;
- comparisons with duplicate or insufficient inputs; and
- correction/supersession links with the wrong record kind.

Exit evidence: each atomic record is immutable, deterministically serializable,
schema-backed, and independently citable through a `RecordRef`.

The completed slice finalizes ArtifactRef transfer/correction provenance and
adds immutable Observation, ValidationResult, and Comparison records in
`domain/evidence.py`. Observations bind exact Runs, output members, finalized
attempts, and source artifacts; validation results bind exact frozen checks and
typed `passed`, `failed`, or `unavailable` findings; comparisons bind ordered
Run/manifest inputs, compatibility findings, changed frozen values, exact
observations, interpretation criteria, and limitations. Pure validators resolve
the available atomic graph and reject wrong Run or member attribution, missing
or incompatible sources, undeclared checks, incomplete comparisons, and
invalid correction scope. The four standalone schemas are generated in the
repository, and the ExecutionAttempt schema reflects the completed ArtifactRef.
All 277 tests, lock freshness, Ruff lint, and Ruff formatting pass under uv
0.12.9 with CPython 3.11.16.

### 6. Add `RunEvidenceManifest`

- Status: complete (2026-09-09)

- Model the manifest as a point-in-time immutable snapshot with its UUIDv4,
  schema version, exact Run reference, optional exact predecessor, exact
  finalized-attempt references, and exact Observation, ValidationResult,
  Comparison, and ArtifactRef references.
- Require all collections to have deterministic order and no duplicate exact
  references.
- Validate the manifest graph against resolved records:
  - every item belongs to the named Run where applicable;
  - every attempt is terminal and its exact digest matches;
  - every referenced record is finalized and its digest verifies;
  - a predecessor is another manifest for the same Run; and
  - a successor does not mutate or contradict the predecessor snapshot.
- Keep the manifest digest out of the manifest body; only its `RecordRef`
  carries that digest.

Exit evidence: adding evidence creates a new predecessor-linked manifest while
the Run and earlier manifest remain byte-for-byte unchanged.

The completed slice defines the immutable, schema-versioned
`RunEvidenceManifest` in `domain/manifests.py`, with exact references to its
Run, optional predecessor, finalized attempts, observations, validation
results, comparisons, and artifacts. Reference collections reject duplicate
logical identities and require a stable canonical order. Its pure aggregate
validator resolves every included record by exact digest, requires terminal
consecutive attempts, closes observation and validation evidence dependencies,
checks Run attribution where applicable, and enforces predecessor snapshots as
monotonic supersets. The manifest digest remains external in its `RecordRef`.
The standalone schema is committed and the exit test proves that adding a
comparison creates a new predecessor-linked manifest without changing the Run
or earlier snapshot. All 290 tests, lock freshness, Ruff lint, and Ruff
formatting pass under uv 0.12.10 with CPython 3.11.16.

### 7. Add study synthesis and policy-decision records

- Status: complete (2026-09-09)

- Implement `StudySynthesis` with:
  - an exact StudySpec reference and claim-member references;
  - exact included and excluded Run, manifest, and selected-attempt references;
  - claim dispositions, conflicts, limitations, unresolved questions, and
    rationale;
  - researcher approval identity and UTC acceptance time; and
  - an optional exact `supersedes` reference for corrections.
- Validate that all cited claim members belong to the exact StudySpec, all
  evidence resolves through the correct study/experiments, exclusions retain
  rationale, and supersession cannot cross logical studies.
- Implement `PolicyDecision` as an immutable record of the exact ProjectSpec,
  action, subject/request identity, outcome (`allow`, `require-approval`, or
  `deny`), reasons, applicable constraints/capabilities, actor, and UTC time.
- Keep policy evaluation in the later policy/application layer. M1 defines and
  validates the durable decision record; it does not grant authority or execute
  an action.

Exit evidence: a completed Study can be projected only from a valid accepted
synthesis, and a policy decision is auditable without being mistaken for
runtime enforcement.

The completed slice defines immutable `StudySynthesis` records with explicit
included and excluded selections, complete per-claim evidence inventories,
conflicts, limitations, unresolved questions, researcher approval, and exact
correction provenance. Pure validators resolve the exact Project, Study,
Experiment, Run, manifest, finalized attempt, and atomic-evidence graph, while
`validate_study_completion` binds a completed lifecycle event to the validated
accepted synthesis. Immutable `PolicyDecision` records bind an exact
ProjectSpec and subject to a canonical request identity, closed outcome,
reasons, evaluated constraints and capabilities, actor, time, and correction
scope without evaluating policy or granting runtime authority. Both standalone
schemas are committed. All 306 tests, lock freshness, Ruff lint, and Ruff
formatting pass under uv 0.12.10 with CPython 3.11.16.

### 8. Generate and lock the public schemas

- Status: complete (2026-09-09)

- Extend `scripts/generate_schemas.py` to cover every public M1 specification,
  generated record, lifecycle event stream, and exact-reference envelope.
- Add a non-mutating `--check` mode so CI and local validation can detect stale
  generated schemas without rewriting the worktree.
- Keep stable filenames of the form `<record-kind>-v1.schema.json` and sorted,
  deterministic presentation.
- Test that every committed schema equals the current Pydantic schema and that
  no public model is omitted from the schema registry.
- Update `schemas/README.md`, `README.md`, and `PLAN.md` only after the tests
  demonstrate the completed contract. Documentation must distinguish semantic
  JSON round trips from preservation of human-authored TOML presentation.

Exit evidence: one check proves the complete schema set is present and fresh.

The completed slice centralizes all 18 public schema roots in a stable registry,
including three standalone exact-reference envelopes, and makes the generator's
`--check` mode detect missing, stale, and unregistered files without writes.
Registry tests independently enumerate the M1 roots and compare every committed
file with current Pydantic output. Documentation now distinguishes semantic
TOML-to-model-to-JSON round trips from lossless TOML presentation. The final
acceptance run passed all 383 tests, schema freshness, lock freshness, Ruff lint,
and Ruff formatting under uv 0.12.10 with CPython 3.11.16. The final public-root
matrix proves deterministic JSON round trips plus unknown-field and unsupported-
version rejection at all 18 boundaries. An AST import guard proves domain code
depends only on the standard library, Pydantic, RFC 8785, and other domain
modules. DVC, MCP, scheduler, network, subprocess, and scientific integration
tests were not run because they remain outside Milestone 1.

## Delivery slices

Keep reviews small and dependency-aligned:

1. Accepted bootstrap metadata, test fixture migration, and contract
   traceability.
2. Identifier, digest, and canonicalization primitives plus normative vectors.
3. Exact references and migration of existing specifications, Runs, attempts,
   and artifacts.
4. Study, Run, RunPlan, and attempt lifecycle completion.
5. Observation, ValidationResult, and Comparison records.
6. RunEvidenceManifest and cross-record graph validation.
7. StudySynthesis and PolicyDecision.
8. Complete schema registry, documentation reconciliation, and M1 acceptance
   run.

Each slice should include implementation, focused tests, regenerated affected
schemas, and documentation changes needed to describe only the behavior then
implemented. Avoid a separate broad refactor commit.

## Verification strategy

Run the smallest affected test module during each slice. Before merging a
slice, run:

```bash
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Use a task-specific `UV_CACHE_DIR` when the default uv cache is not writable.
For the final acceptance run, use the exact uv 0.12.23 bootstrap required by ADR
0010 and record the Python version used. No M1 test may require DVC, MCP,
network access, a scheduler, or a subprocess.

The final test inventory must cover:

- deterministic TOML semantic loading, JSON serialization, and model round trip;
- unsupported schema versions and unknown fields at every public boundary;
- slug, UUIDv4, qualified-digest, UTC timestamp, numeric, and path constraints;
- every normative `ar-jcs-v1` vector and canonicalization rejection case;
- exact-reference construction, verification, kind safety, and full ancestry;
- invalid parent, member, revision, owner, predecessor, and supersession links;
- immutability and all legal and illegal lifecycle transitions;
- the separation of execution, verification, promotion, and study completion;
- committed-schema completeness and freshness; and
- import-boundary tests proving domain code has no MCP, DVC, scheduler,
  subprocess, or network dependency.

## Milestone exit checklist

- [x] Every model listed under Milestone 1 in `PLAN.md` is implemented and
  exported.
- [x] Valid example specifications and generated records serialize
  deterministically and round-trip without loss.
- [x] Invalid parent/member relationships and illegal lifecycle transitions are
  rejected.
- [x] Supported schema version 1 is explicit and unsupported versions are
  rejected before interpretation.
- [x] Every `ar-jcs-v1` implementation path matches all committed canonical
  bytes and digest vectors.
- [x] Every durable relationship uses a complete exact typed reference.
- [x] Runs and generated evidence records are immutable; accumulating evidence
  creates a new manifest.
- [x] Attempt success, Run verification, evidence promotion, and Study
  completion remain separate claims.
- [x] All public schemas are committed, complete, and fresh.
- [x] Full pytest, Ruff lint, and Ruff format checks pass under the locked
  reference environment.
- [x] The test report states that DVC, MCP, scheduler, network, subprocess, and
  scientific integration tests were not run because they are outside M1.

## Main risks and controls

| Risk | Control |
|---|---|
| Ordinary JSON is mistaken for RFC 8785 | Normative byte-for-byte fixtures gate all digest work |
| New evidence models create circular digests | Records contain exact references to other records; their own digest exists only in an external reference envelope |
| Structural validation is mistaken for repository truth | Cross-record invariants use explicit pure validators over resolved records |
| A large `models.py` refactor hides behavioral changes | Move code only alongside a functional slice and preserve public re-exports |
| Fixture churn obscures contract changes | Migrate identifiers first and review generated schema diffs in every slice |
| Process success is treated as scientific success | Separate event types, record types, and transition preconditions are tested explicitly |
| Policy records are treated as enforcement | M1 records decisions; later application and executor layers enforce them |
| Accepted dependency policy drifts from local tooling | Use uv 0.12.23 for lock changes and final acceptance, and record the actual tool version |

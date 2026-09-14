# Test layout

Tests are added with the implementation milestone they validate:

- `unit/` covers domain models, lifecycle rules, configuration, and validation;
- `contract/` covers adapter implementations against shared behavior;
- `integration/` covers real local tools such as Git and DVC;
- `e2e/` covers equivalent CLI and MCP workflows through the tiny study.

Only `unit/` exists because the implemented Milestone 2 work currently reaches
through exact repositories, anchored path authorization, artifact finalization,
shell-free local process execution, all eight structured validation checks, and
recoverable application orchestration over those ports. The Git-owned tiny-study
executable and its complete end-to-end outcome matrix remain planned.

## Milestone 2 contract map

This map traces the local walking skeleton to its accepted decisions and test
destinations. `existing` means the named contract is implemented. `planned`
means the destination is reserved for the M2 delivery that introduces the
runtime behavior; accepted ADR text alone is not implementation evidence.

| M2 contract or exit evidence | Authoritative decisions | Test destination | Status |
|---|---|---|---|
| Structured attempt bindings, resource enforcement, process identity, and explicit child sandbox status | ADR 0003, ADR 0006, ADR 0008 | `unit/test_execution_attempts.py` | existing |
| Project-required executor capabilities and explicit durable generated-record owner | ADR 0002, ADR 0006 | `unit/test_project_spec.py` | existing |
| Transport-neutral stable errors, retry advice, and side-effect state | ADR 0007 | `unit/test_framework_errors.py` | existing |
| Typed Run request restricted to parameter, seed, and resource selection | ADR 0001, ADR 0003, ADR 0009 | `unit/test_run_request.py` | existing |
| Trusted executable bindings and stricter non-secret site constraints | ADR 0006, ADR 0009 | `unit/test_site_profile.py` | existing |
| Explicit selected or absent site-profile provenance on frozen Runs | ADR 0006, ADR 0009 | `unit/test_runs.py` | existing |
| Project discovery, strict TOML loading, layout agreement, and source-staleness detection | ADR 0004, ADR 0006, ADR 0009 | `unit/test_configuration_loading.py` | existing |
| Deterministic value resolution, exact origins, identity completion, and Run freezing | ADR 0001, ADR 0003, ADR 0008, ADR 0009 | `unit/test_configuration_resolution.py` | existing |
| Exact immutable repositories, attempt ordinals, journals, and operation idempotency | ADR 0002, ADR 0004, ADR 0007 | `unit/test_filesystem_repositories.py`, `unit/test_run_orchestration.py` | existing |
| Lexical and physical Project-path confinement with no symlink traversal | ADR 0006 | `unit/test_path_resolution.py` | existing |
| Shell-free argv execution, separate logs, timeout, cancellation, and failed-attempt preservation | ADR 0001, ADR 0003, ADR 0006, ADR 0007 | `unit/test_local_executor.py`, `unit/test_artifact_finalization.py` | existing |
| Atomic artifact registration, exact-byte hashing, read-back verification, and recoverable finalization | ADR 0002, ADR 0004, ADR 0006, ADR 0007 | `unit/test_artifact_finalization.py` | existing |
| All eight structured check kinds with pass, fail, and permitted unavailable findings | ADR 0001, ADR 0007 | `unit/test_validation_engine.py` | existing |
| Immutable finalized attempt, observations, ValidationResults, and graph-valid RunEvidenceManifest | ADR 0001, ADR 0002, ADR 0004 | `unit/test_run_orchestration.py` | existing |
| Passing, scientific-failing, and process-failing outcomes remain distinct | ADR 0001, ADR 0007 | `e2e/test_tiny_study_local.py` | planned |
| Same-key redelivery cannot duplicate a Run, attempt, artifact, result, or manifest | ADR 0004, ADR 0007 | `unit/test_run_orchestration.py` | existing |

The current M2 implementation also provides exact local repositories, anchored
no-follow path capabilities, deterministic artifact finalization, and a direct
argv process adapter. The executor rechecks a trusted program digest before
launch, uses fixed shell-free process options, filters the child environment,
closes separate binary logs on every path, and returns structured status,
timeout, cancellation, launch, process, resource-enforcement, and sandbox facts.
The validation engine reads exact authoritative artifact bytes, parses strict
UTF-8 I-JSON through top-level member selectors, and emits graph-valid
Observations and ValidationResults in frozen check order. It does not claim
the later Git-owned tiny-study executable or public interface. The application
orchestrator persists policy admission before execution, advances append-only
Run lifecycles, seals every attempt, creates predecessor-linked evidence
manifests, and resumes checkpointed work without repeating a reconciled child.

## Milestone 1 contract map

This map is the implementation checklist for the domain-model milestone. An
`existing` destination already contains relevant tests; a `planned` destination
is the file in which the contract will be established when that model is added.
ADR paragraph references are authoritative; the test destination makes their
implementation evidence discoverable.

| Contract | Authoritative decisions | Test destination | Status |
|---|---|---|---|
| `ProjectSpec` boundaries, storage ownership, resources, and approval declarations | ADR 0002, ADR 0005, ADR 0006 | `unit/test_project_spec.py` | existing |
| `StudySpec` claims, evidence plan, revisions, and experiment graph | ADR 0001, ADR 0004 | `unit/test_study_spec.py` | existing |
| `ExperimentSpec` design, execution form, outputs, and checks | ADR 0001, ADR 0003 | `unit/test_experiment_spec.py` | existing |
| `RunPlan` resolution and single-use freezing | ADR 0001, ADR 0003, ADR 0009 | `unit/test_runs.py` | existing |
| Immutable `Run` contract | ADR 0001, ADR 0003, ADR 0004 | `unit/test_runs.py` | existing |
| Append-only `ExecutionAttempt` history | ADR 0001, ADR 0004, ADR 0007 | `unit/test_execution_attempts.py` | existing |
| `ArtifactRef` metadata and one owning backend | ADR 0002, ADR 0004, ADR 0006 | `unit/test_evidence_records.py` | existing |
| Slug, UUIDv4, schema-version, and qualified-digest value types | ADR 0004 | `unit/test_identifiers.py` | existing |
| `ar-jcs-v1` canonical bytes and structured/raw digest separation | ADR 0004 fixtures | `unit/test_canonicalization.py` | existing |
| `SpecificationRef`, `RecordRef`, and specification-member references | ADR 0004 | `unit/test_references.py` | existing |
| `Observation` | ADR 0001, ADR 0004, ADR 0007 | `unit/test_evidence_records.py` | existing |
| `ValidationResult` and typed scientific findings | ADR 0001, ADR 0004, ADR 0007 | `unit/test_evidence_records.py` | existing |
| `Comparison` and comparability findings | ADR 0001, ADR 0004 | `unit/test_evidence_records.py` | existing |
| Immutable predecessor-linked `RunEvidenceManifest` | ADR 0002, ADR 0004, ADR 0005 | `unit/test_evidence_manifest.py` | existing |
| `StudySynthesis` claim dispositions and exact evidence | ADR 0001, ADR 0004, ADR 0005 | `unit/test_study_synthesis.py` | existing |
| Durable `PolicyDecision` | ADR 0004, ADR 0005, ADR 0007, ADR 0009 | `unit/test_policy_decision.py` | existing |
| Study and Run lifecycle projections | ADR 0001 | `unit/test_lifecycles.py` | existing |
| Complete generated-schema registry and freshness | `PLAN.md` Milestone 1 | `unit/test_schema_registry.py` | existing |
| Backend-independent domain import boundary | `PLAN.md` Milestone 1 | `unit/test_package_layout.py` | existing |
| Python, DVC, uv, and build compatibility declarations | ADR 0008, ADR 0010 | `unit/test_project_metadata.py` | existing |

### Invariant coverage

| Milestone 1 invariant | Test destination |
|---|---|
| Every Experiment belongs to exactly one Study | `unit/test_experiment_spec.py` |
| Every Run binds exact immutable specification revisions | `unit/test_references.py`, `unit/test_runs.py` |
| Every artifact has exactly one owning backend | `unit/test_project_spec.py`, `unit/test_evidence_records.py` |
| Every durable record reference carries kind, UUIDv4, schema version, `ar-jcs-v1`, and qualified digest | `unit/test_references.py` |
| Structured records match the canonical vectors and files hash exact octets | `unit/test_canonicalization.py` |
| A Run is immutable and does not accumulate evidence | `unit/test_runs.py`, `unit/test_evidence_manifest.py` |
| A Run evidence snapshot names one Run and finalized evidence only | `unit/test_evidence_manifest.py` |
| Study completion requires an accepted synthesis | `unit/test_lifecycles.py`, `unit/test_study_synthesis.py` |
| Attempt success does not imply Run verification | `unit/test_lifecycles.py` |
| Run verification does not imply Study completion | `unit/test_lifecycles.py` |
| Retry attempts retain the same frozen scientific inputs | `unit/test_execution_attempts.py`, `unit/test_references.py` |
| Study acceptance criteria cannot change without a new revision | `unit/test_study_spec.py`, future repository contract tests |
| Supported schema version 1 is explicit and unsupported versions fail at the versioned model boundary | current model test modules; `unit/test_schema_registry.py` for completeness |

## Shared deterministic values

`domain_test_values.py` is the source of valid, deterministic UUIDv4, slug, UTC
timestamp, and qualified SHA-256 examples. Existing RunPlan, Run,
ExecutionAttempt, and ArtifactRef fixtures use those UUIDs so later identifier
validation can be enabled without obscuring its behavior change with unrelated
test-data churn.

`conftest.py` exposes the values as the session-scoped `domain_test_values`
fixture. `unit/test_domain_test_values.py` verifies the examples themselves
using Python standard-library parsers, while `unit/test_identifiers.py` verifies
the production constraints independently.

## Identity and canonicalization foundations

`domain/identifiers.py` defines the production slug, UUIDv4, positive-revision,
schema-version, canonicalization-profile, and qualified SHA-256 types. Existing
Project, Study, Experiment, and named-member fields use the slug type; existing
generated RunPlan, Run, ExecutionAttempt, and ArtifactRef fields use the UUIDv4
type. `ProjectSpec.project_uid` and exact specification ancestry use that same
UUIDv4 namespace type.

`domain/canonicalization.py` is the single `ar-jcs-v1` implementation. It
materializes Pydantic defaults and nulls, projects supported domain values into
I-JSON, delegates number and Unicode serialization to `rfc8785`, and exposes
separate structured, raw-octet, and raw-file digest operations. The tests cover
every committed ADR fixture plus rejected naive timestamps, non-finite and
unsafe numbers, lone surrogates, unordered or unsupported values, and ambiguous
object keys. Exact-reference hashes use these canonical bytes rather than sorted
ordinary JSON.

## Exact-reference families

`domain/references.py` defines closed Project, Study, and Experiment
`SpecificationRef` variants, `RecordRef`, and typed named-member references.
RunPlan and Run bind the exact Project, Study, and Experiment revisions with
full ancestry; ExecutionAttempt binds an exact Run; and an attempt cannot
produce its own exact reference before reaching a terminal state. Legacy
`SpecificationReference` and `RunReference` imports remain aliases to the new
families rather than retaining their preliminary shapes.

`ArtifactRef.content_digest` identifies exact payload octets, while an
ArtifactRef `RecordRef` identifies the canonical metadata record. The required
single `owning_backend` remains structurally distinct from both identities.
`unit/test_references.py` covers digest sensitivity, incomplete ancestry,
aliases, bare member IDs, invalid owner/member combinations, unqualified
digests, non-UUID generated IDs, and terminal-only attempt citation.

## Atomic evidence records

`domain/evidence.py` defines immutable Observation, ValidationResult, and
Comparison records plus typed uncertainty, context, tolerance, compatibility,
changed-variable, and observed-difference values. ArtifactRef supports exact
supersession for transfers or corrected metadata. Pure validators resolve
exact references against supplied Runs, finalized attempts, artifacts, and
atomic evidence; they reject wrong-Run or wrong-member attribution, absent or
incompatible observation sources, undeclared checks, incomplete comparisons,
and cross-scope corrections. Collections retain their declared order, while
duplicate logical identities are rejected.

## Study and Run lifecycle projections

`domain/lifecycles.py` defines immutable, versioned Study and Run lifecycle
events plus pure projection and idempotent append operations. Histories start at
`DRAFT` or `FROZEN`, use consecutive event numbers, nondecreasing UTC times, and
unique idempotency keys, and reject every transition outside the ADR 0001 state
graphs. Study completion requires an exact StudySynthesis reference; Run
execution, exhausted failure, verification, and promotion transitions carry
their distinct exact evidence. This keeps process success separate from
validation, promotion, and Study completion.

## Schema-version entry points

The currently implemented versioned models are `ProjectSpec`, `StudySpec`,
`ExperimentSpec`, `RunPlan`, `RunRequest`, `Run`, `ExecutionAttempt`,
`StudyLifecycleEvent`, `RunLifecycleEvent`, `ArtifactRef`, `Observation`,
`ValidationResult`, `Comparison`, `RunEvidenceManifest`, `StudySynthesis`,
`PolicyDecision`, `FrameworkError`, and `SiteProfile`; each accepts only
`schema_version = 1`. New top-level generated records must establish the same
explicit v1 boundary and be registered in `agentic_researcher.schema_registry`.
`unit/test_configuration_loading.py` additionally proves root-version dispatch
before a parsed source is interpreted as a specific domain model.

## Complete public schema registry

`unit/test_schema_registry.py` independently enumerates every implemented public
schema root, verifies that the registry contains each root exactly once in
stable filename order, and compares every committed file with current Pydantic
output. One valid deterministic value per root must round-trip through JSON and
reject unknown fields and unsupported schema versions. The module also exercises
the generator's non-mutating `--check` behavior for a complete directory and for
simultaneous missing, stale, and unregistered files. The exact-reference roots
are committed independently even though their variants also appear under other
schemas' `$defs`.

`unit/test_package_layout.py` parses every domain module and permits only Python
standard-library, Pydantic, RFC 8785, and intra-domain imports. This keeps MCP,
DVC, schedulers, subprocess execution, networking, and sibling implementation
layers outside the domain dependency boundary without importing those systems
in the test itself.

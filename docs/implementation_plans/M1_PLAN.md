# Milestone 2 Plan: Local Walking Skeleton

- Status: complete (2026-09-15)
- Prepared: 2026-09-09
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  and the [accepted decisions](../adr/)
- Depends on: completed Milestone 1 domain contract

## Outcome

Milestone 2 will leave the repository with one backend-independent application
path that loads a local Project, Study, and direct-`argv` Experiment; resolves
and freezes a `RunPlan`; executes the immutable `Run` through a local process;
captures logs and runtime provenance; identifies declared outputs; evaluates
all eight first-release validation-check kinds; and finalizes an immutable,
inspectable `ExecutionAttempt`, evidence records, and
`RunEvidenceManifest`.

The walking skeleton is a library/application-service workflow. It proves the
ports and local adapters that later CLI and MCP handlers will call; it does not
introduce a temporary public CLI. Passing execution, scientific validation
failure, process failure, timeout, and cancellation remain distinct outcomes.

Milestone 2 is complete only when the tiny local experiment runs from a frozen
plan in a temporary checkout and the resulting exact records can be reloaded
and verified without relying on process memory or transient work files.

## Starting point

The completed Milestone 1 implementation already provides:

- strict, immutable `ProjectSpec`, `StudySpec`, `ExperimentSpec`, `Run`,
  `ExecutionAttempt`, evidence, exact-reference, and lifecycle models;
- the `DRAFT -> VALIDATED -> FROZEN` RunPlan lifecycle and immutable Run
  creation;
- all eight structured validation-check declarations required by `PLAN.md`;
- `ar-jcs-v1` canonicalization, exact record references, and raw-octet SHA-256;
- pure cross-record and manifest graph validators;
- append-only attempt, Run, and Study lifecycle projections; and
- 18 committed public schemas with a non-mutating freshness check.

The verified baseline on 2026-09-09 is 383 passing tests under CPython 3.11.16
and the locked uv 0.12.10 environment.

No configuration loader, repository port, filesystem adapter, path resolver,
application service, policy evaluator, validation engine, subprocess executor,
CLI, MCP server, or DVC adapter is currently implemented. The packages that
will contain those components exist only as importable boundaries.

Several runtime contracts also need a small domain completion before execution
can honestly satisfy the accepted decisions:

- `ExecutionAttempt` has no structured record of filesystem bindings, child
  sandbox status, enforced versus monitored resource limits, or local process
  identity;
- `ProjectSpec` can name executors and resource ceilings but cannot yet state
  which enforcement capabilities are required for admission;
- storage rules assign artifact roles but do not unambiguously select the
  durable owner of generated JSON/JSONL records;
- the transport-neutral `FrameworkError` envelope from ADR 0007 is not modeled;
- TOML source presence, typed Run requests, site bindings, and complete value-
  origin resolution are not implemented; and
- the current tiny-study experiments and output backends are DVC-specific, so
  they cannot be used as a fake local-executor success case.

These are Milestone 2 integration gaps, not evidence that Milestone 1's
backend-independent model work is incomplete. They should be closed narrowly
before building the adapters that consume them.

## Milestone boundaries

### In scope

- Read-only Project discovery and strict TOML loading from the conventional
  ADR 0009 layout.
- Typed programmatic Run requests and deterministic resolution of the fields
  currently declared inheritable.
- Local filesystem repositories for specifications, active journals,
  idempotency records, immutable generated records, and artifacts.
- An anchored, no-follow path resolver for Project-local paths.
- A local process executor for direct `argv` Runs only.
- Project execution admission for enabled executors, approval policy, resource
  ceilings, and required enforcement capabilities.
- Separate stdout and stderr capture, timeout, cancellation, terminal-attempt
  preservation, output hashing, and finalization recovery.
- Deterministic JSON evidence extraction and evaluation of the eight declared
  validation-check kinds.
- Immutable `ArtifactRef`, `Observation`, `ValidationResult`, finalized
  `ExecutionAttempt`, Run lifecycle, and `RunEvidenceManifest` persistence.
- Operation-level idempotency and reconciliation after partial finalization.
- Unit, port-contract, local integration, and library-level end-to-end tests.
- A small Git-owned scientific program and analytically justified tiny inputs
  and expectations.

### Deferred

- DVC repository metadata, input materialization, stages, experiments,
  comparisons, remotes, and retention roots; these belong to Milestone 3.
- Public CLI commands, JSON/human presentation, and exit-code mapping; these
  belong to Milestone 4 even though M2 implements their application errors.
- MCP tools, resources, and SDK dependencies; these belong to roadmap Milestone 7.
- Study synthesis orchestration, evidence-map updates, promotion, publication,
  archive, retention, and destructive cleanup.
- Scheduler, workflow-engine, container, namespace, and remote executors.
- Process-level filesystem sandboxing on the ordinary local executor. M2 must
  report it as unavailable and reject a Run when policy requires it.
- External data-root and site scratch execution unless the first delivery's
  contract review proves they are necessary for the tiny local slice. M2 uses
  Project-local generated state and attempt work directories only; it must not
  add empty adapters or speculative schemas for unused remote capabilities.
- In-place TOML editing, includes, interpolation, glob loading, and implicit
  environment-derived scientific values.
- Executable allowlists and cross-platform guarantees beyond the platforms
  actually covered by the contract suite.

## Design rules for implementation

1. Keep domain models independent of subprocesses, filesystem adapters,
   repositories, and application orchestration. Runtime facts enter the domain
   only through typed values.
2. Keep CLI and MCP absent. The walking skeleton must be callable through an
   application service whose request and result do not depend on either
   transport.
3. Treat the filesystem as an adapter, not as the repository abstraction.
   Ports express exact reads, exclusive creates, append-only events,
   idempotency, and verification semantics.
4. Do not treat a sequence of file writes as transactionally atomic. Journal
   intent and completed steps, make each write atomic and idempotent, and
   reconcile a partial finalization on redelivery.
5. Preserve one authoritative owner per record or artifact. `.research/` is
   recoverable active state; a finalized record is not citable until its
   configured durable write has been read back and its digest verified.
6. Use logical POSIX paths in specifications and records. Pass adapters an
   anchored, authorized path capability rather than an unchecked joined
   string.
7. Reject symlinks below a pinned root. Revalidate path components immediately
   before each read, create, replace, hash, or move that can have side effects.
8. Invoke direct targets with an argument array and shell evaluation disabled.
   Never log or reconstruct the vector as a shell command.
9. Keep framework-mediated path confinement distinct from child-process
   sandboxing. An ordinary local process is explicitly recorded as
   `not-enforced`, not described as sandboxed because its declared paths were
   checked.
10. Separate process completion, declared-output discovery, scientific check
    evaluation, Run verification, evidence promotion, and Study completion.
11. Evaluate structured check models through closed dispatch. Selectors may
    address declared JSON data only; no Python, shell, template, query, or
    arbitrary expression evaluation is permitted.
12. Inject clocks, UUID generation, executable resolution, and process launch
    behind narrow boundaries so tests remain deterministic without weakening
    production identity rules.
13. Add no dependency unless the standard library cannot meet an immediate M2
    contract. Any addition must follow ADR 0010, update `uv.lock` with uv
    0.12.10, and have a locked contract test.

## Target application flow

The first complete operation is intentionally explicit:

```text
discover and pin Project root
  -> load exact Project/Study/Experiment TOML sources
  -> validate layout, ancestry, policy, and references
  -> resolve typed Run request and record every value origin
  -> inspect local-executor and filesystem capabilities
  -> validate, resolve identities, and freeze RunPlan
  -> persist the immutable Run and initial Run lifecycle event
  -> reserve one attempt ordinal under an idempotency key
  -> allocate an attempt workspace and append the staged event
  -> revalidate authorized paths and launch argv with shell disabled
  -> append submitted, running, and terminal attempt events
  -> capture logs, declared outputs, process facts, and enforcement facts
  -> atomically register and verify ArtifactRefs and the finalized attempt
  -> extract observations and evaluate every declared check
  -> persist ValidationResults and a RunEvidenceManifest
  -> append EXECUTED or FAILED and, for an executed Run with all checks
     evaluated, VERIFIED
  -> return exact references plus typed operational and scientific outcomes
```

An unfavorable scientific result completes this flow normally. An operational
failure still finalizes and returns the attempt when possible. A service error
is returned only when the requested orchestration contract itself cannot be
completed; its `effect` field and recovery reference describe any state already
created.

## Work plan

The packages below are dependency-ordered. Each package finishes with focused
tests passing and any changed public schema regenerated and reviewed.

### 1. Close the runtime contract and create the M2 traceability map

- Status: complete (2026-09-10)

- Add a table to `tests/README.md` mapping each M2 exit criterion and accepted
  ADR rule to a unit, contract, integration, or end-to-end test destination.
- Add the minimum typed runtime values needed to state the accepted contract:
  executor capabilities; `enforced`, `monitored`, and `unavailable`
  enforcement levels; child sandbox status; safe logical and diagnostic root
  bindings; process identity; and the actual runtime resource report.
- Extend `ExecutionAttempt` with one immutable execution-context/provenance
  value instead of encoding these facts in free-form event details or generic
  `NamedIdentity` entries.
- Extend Project execution policy with explicit required executor capabilities.
  Resource requests remain bounded by Project ceilings; planning fails before
  launch only when a required enforcement capability is unavailable.
- Make generated-record ownership explicit in `StoragePolicy` so a Project
  with both local and DVC durable stores never selects an owner by adapter order.
- Model ADR 0007's versioned transport-neutral `FrameworkError`, including
  stable category/code, retry, effect, correlation ID, exact related
  references, and bounded typed details. Do not implement CLI or MCP rendering.
- Decide the smallest M2 `SiteProfile` and typed Run-request shapes after
  comparing ADR 0009 with the local fixture. Implement only fields consumed by
  the local walking skeleton, but represent an absent site profile explicitly
  and retain a clean extension point for external-root and scratch bindings.
- Register only genuine public versioned model roots in the schema registry;
  keep adapter-private authorization handles and journal entries internal.
- Update existing fixtures explicitly for any new required fields and preserve
  supported-version and unknown-field rejection.

Exit evidence: the attempt schema can answer which child sandbox and resource
limits were enforced, which were only monitored, and which logical/physical
roots were used. Project policy and repository registration unambiguously
identify the durable record owner. The error model can distinguish every M2
failure without parsing messages.

The completed slice adds structured attempt bindings, process identity,
resource usage, and exhaustive enforcement reports; Project-required executor
capabilities; explicit durable generated-record ownership; selected-or-absent
site provenance on RunPlan and Run; the closed ADR 0007 `FrameworkError`; and
small public `RunRequest` and non-secret `SiteProfile` contracts. The public
schema registry now contains 21 roots, and `tests/README.md` maps every M2
contract to its implementation-test destination. All 413 tests, schema
freshness, Ruff lint, and Ruff formatting pass under uv 0.12.10 with CPython
3.11.16. No configuration resolver, repository, path adapter, policy engine,
executor, DVC, CLI, MCP, scheduler, network, or scientific integration test is
claimed by this slice.

### 2. Implement discovery, strict TOML loading, and Run resolution

- Status: complete (2026-09-10)

Expected modules include `application/configuration.py` and a local
configuration adapter under `adapters/filesystem/`.

- Discover the nearest regular root-level `project.toml`, or accept one exact
  Project root/marker selected by the application bootstrap. Pin that anchor;
  do not allow configuration or a later current-directory change to replace it.
- Load exactly:
  `project.toml`,
  `research/studies/<study-id>/study.toml`, and
  `research/studies/<study-id>/experiments/<experiment-id>.toml`.
  Validate that path segments agree with contained identifiers.
- Use UTF-8 and `tomllib`; dispatch on root `schema_version` before interpreting
  a document; preserve Pydantic's strict unknown-field/type behavior; reject
  duplicate TOML keys, includes, alternate markers, and implicit glob imports.
- Hash the source bytes and canonical models separately. Record the exact
  specification references used for planning, and fail with
  `reference.stale` or `conflict.concurrent-change` if source content changes
  before freezing.
- Introduce a typed application Run request with an idempotency key and only
  the overrides accepted by current schemas: declared parameter selection,
  declared seeds, and resource reductions or requests within policy. It cannot
  alter execution kind/target, expected outputs, validation criteria, roots,
  adapters, or owners.
- Resolve only schema-declared inheritable fields. Do not implement a generic
  deep merge or invent Study/Project scientific defaults that the current
  domain does not declare. Record absent layers and one exact `ValueOrigin` for
  every value entering the frozen Run.
- Resolve inputs, clean/dirty code identity, control-plane identity,
  executable/program identity, dependency identities, and environment
  identities before `RunPlan.freeze`. Recheck all mutable identities at the
  freeze boundary.
- Keep source files byte-identical during discovery, validation, planning, and
  execution.

Exit evidence: an exact local fixture request deterministically produces the
same validated Run fields and origins; malformed, moved, unknown-version,
unknown-field, stale, and policy-invalid inputs fail before a Run is created.

The completed slice adds a read-only filesystem loader for exact or nearest
Project discovery and the conventional three-file portable layout. It rejects
unsafe layout aliases, symlinks below the pinned root, malformed/duplicate/
unknown TOML, unsupported versions, unknown fields, and identifier/path
mismatches while preserving source bytes and retaining separate raw-source and
canonical-model digests plus source-presence metadata. The application service
resolves typed parameter, seed, and field-wise resource selections; records
exact request/specification `ValueOrigin` values and inspectable absent or
inapplicable precedence layers; applies Project and site ceilings; records
selected site provenance; and rechecks sources and injected input, code,
control-plane, program, dependency, environment, and capability identities at
freeze. The full suite contains 436 passing tests. Concrete record repositories,
general path capabilities, local process execution, and transport wrappers
remain unimplemented.

### 3. Define ports and implement exact file repositories

- Status: implemented (2026-09-10)

Expected port modules include `ports/repositories.py`, `ports/artifacts.py`,
`ports/executors.py`, and `ports/policies.py`. Concrete local implementations
belong under `adapters/filesystem/` and `adapters/local/`.

- Define narrow ports for specification lookup, immutable record storage,
  append-only lifecycle journals, attempt-ordinal reservation, idempotency
  reservation/reconciliation, artifact registration, execution, and policy
  admission.
- Make exactness part of each repository operation:
  create-if-absent, read by typed identity, verify expected digest, and reject a
  conflicting payload under the same logical key.
- Use canonical request digests with idempotency keys. Identical redelivery
  returns the prior result; a different payload produces
  `conflict.idempotency`; an interrupted request resumes or reports a
  reconciliation handle rather than allocating a second Run or attempt.
- Store active attempt journals, locks, finalization journals, and idempotency
  state under `.research/`. Use JSONL only for append-only histories and JSON
  for immutable records or bounded recovery descriptors.
- Write immutable records to the configured durable local record owner through
  same-directory temporary files, required flushes, atomic replacement, and
  read-back digest verification. Never overwrite a different record.
- Reserve `(run_id, ordinal)` atomically and verify contiguous attempt order.
  Creation under the same request remains idempotent across process restarts.
- Translate filesystem conditions at the adapter boundary to ADR 0007 errors,
  preserving `none`, `partial`, `complete`, or `unknown` effect accurately.

Exit evidence: shared repository contract tests pass for exclusive creation,
exact reread, conflicting identity, concurrent ordinal reservation,
idempotent redelivery, append-only recovery, interrupted finalization, and
read-back digest mismatch.

Implementation evidence: transport-neutral repository, artifact, executor,
policy, operation-context, and error contracts now live in `ports/`. The local
filesystem adapter provides exact specification lookup; canonical immutable
record creation and reread; locked, recoverable lifecycle JSONL; contiguous
attempt-ordinal reservation; and bounded idempotency/finalization JSON state.
All active coordination files are rooted below the supplied `.research/`
owner, while immutable records use a separately supplied durable owner. The
focused repository suite contains 11 passing tests, and the full suite contains
447 passing tests. The anchored no-follow resolver, artifact materialization,
and process execution remain assigned to later work packages.

### 4. Implement the anchored local path resolver

- Status: implemented (2026-09-10)

- Represent authorized operations as anchored path capabilities containing the
  pinned root, canonical logical path, operation kind, expected entry/parent
  identity, and permitted replacement behavior.
- Validate canonical portable POSIX paths component by component. Reject
  absolute paths, `..`, backslashes, empty/repeated/trailing components, NUL,
  expansion syntax where the typed field forbids it, and string-prefix root
  checks.
- Physically walk existing components from pinned roots without following
  symlinks or platform-equivalent reparse points. Reject symlinks in both
  intermediate and final components for reads, writes, hashing, and recursive
  operations.
- Distinguish readable, writable, generated-state, results, log, and temporary
  operations. Read access never implies write access, and unexpected files do
  not become outputs.
- Create missing directories one level at a time with restrictive initial
  permissions. Revalidate the nearest existing parent and expected identity at
  the immediate side-effect boundary.
- Keep physical paths in bounded attempt diagnostics/provenance, not in Run
  identity or portable artifact locators. Redact paths outside an authorized
  root from public errors.
- Expose missing safe no-follow primitives as `capability.unavailable`; do not
  weaken the resolver silently on an unsupported platform.

Exit evidence: lexical traversal, symlink traversal, changed-parent races,
wrong-root writes, unsafe replacement, and unexpected entry types are rejected
without touching the target; valid nested reads and atomic creates remain
usable through the anchored capability.

Implementation evidence: `ProjectPathAuthorizer` performs canonical POSIX and
component-wise Project-policy checks before filesystem access. The
`AnchoredPathResolver` pins trusted physical roots with directory descriptors,
walks with directory-relative no-follow operations, captures entry and parent
identities, and revalidates them immediately before reads, recursive
inspection, directory creation, or same-directory atomic file publication.
Capabilities distinguish readable, writable, generated-state, results, log,
and temporary operations; exact replacement is allowed only for the unchanged
authorized entry. Public failures contain logical paths rather than escaped
physical targets, and platforms missing required primitives report
`capability.unavailable`. Domain validation now applies the same portable-path
rules to Project roots, execution working directories, path inputs, and output
paths. The focused resolver suite contains 29 passing tests, schema freshness
passes, and the full suite contains 486 passing tests.

### 5. Implement the local artifact store and finalization protocol

- Status: implemented (2026-09-10)

- Allocate a private per-attempt work area under the Project's
  `generated_state_root`, using generated Project/Run/attempt identifiers and
  restrictive permissions. It is recoverable runtime state, not evidence.
- Open stdout and stderr destinations through the path resolver before launch
  and keep them separate. Finalize them as distinct `ArtifactRef` records with
  exact byte digest, size, media type, role, and configured owner.
- Discover only outputs declared by the frozen Run. Require the expected file
  type, reject symlinks and unsafe recursive content, hash exact stored octets,
  and never adopt an unexpected file by directory scan.
- Register declared outputs with their selected durable local backend through
  a temporary sibling and atomic rename. Verify size and digest by reading from
  the authoritative destination before emitting the final `ArtifactRef`.
- Preserve materialized result paths for inspection while keeping the durable
  content identity authoritative. Do not overwrite a prior different result;
  content-addressed storage or an attempt-qualified immutable layout is
  preferred over mutable shared filenames.
- Journal finalization steps so a crash after process termination can resume
  log/output registration and record sealing. Transient state becomes cleanup-
  eligible only after durable records and artifacts verify successfully.
- Preserve failed, timed-out, and cancelled attempts and all available logs.
  Cleanup execution itself remains deferred; M2 only marks exact state as
  eligible and never removes user or evidence data.

Exit evidence: a produced artifact's bytes, `ArtifactRef.content_digest`,
immutable ArtifactRef record digest, and owner agree after reload. Injected
write, flush, rename, and verification failures leave recoverable state and an
accurate partial-effect error.

Implementation evidence: `AttemptWorkspaceManager` allocates identifier-derived
private work areas below `generated_state_root`, verifies their ownership
descriptor and restrictive permissions on reuse, and opens separate stdout and
stderr file descriptors through the anchored resolver. `LocalArtifactStore`
streams stable declared files into immutable SHA-256 content-addressed paths
under configured `file:` owners, using sibling temporary publication and
authoritative streaming readback verification; materialized result paths remain
untouched. `ArtifactFinalizationService` snapshots only the frozen Run's
declared file outputs plus logs, persists stable artifact IDs and byte
identities before registration, rereads every `ArtifactRef`, and uses the
finalization journal to replay interrupted artifact registration before sealing
the exact terminal `ExecutionAttempt`. Cleanup is only reported as eligible for
a successful attempt whose records and every artifact have durable owners; no
cleanup is performed, and failed attempts and logs remain present. The 17-test
artifact-finalization suite covers exact owner/record agreement, unexpected
file exclusion, symlink rejection, failed-attempt preservation, transient-owner
cleanup blocking, changed-source rejection, resumable partial registration, and
injected write, flush, rename, and post-publication verification failures; every
injected publication failure retains an in-progress recovery descriptor. The
combined path/artifact suite contains 46 passing tests, and the full suite
contains 503 passing tests.

### 6. Implement the shell-free local executor

- Status: complete (2026-09-10)

- Admit only a frozen Run whose execution kind is `argv` and whose selected
  enabled executor implements local execution. A `dvc-stage` Run returns a
  capability error; it never falls back to direct execution.
- Resolve the program during planning through the trusted executor/site
  boundary, record its identity and version where available, and verify the
  same binding immediately before launch.
- Call the process API with the exact argument array and shell evaluation
  disabled. Do not support `sh -c`, `bash -c`, command strings, interpolation,
  or caller-supplied process options.
- Build a deterministic filtered environment from the executor's required
  operational baseline plus explicitly declared Run settings. Record names,
  impact classes, and non-secret identity; do not record secret values.
- Record the immediate `STAGED`, `SUBMITTED`, and `RUNNING` transitions before
  their corresponding effects can become ambiguous. Record PID/process
  identity as diagnostic attempt provenance, never as durable Run identity.
- Enforce wall timeout; implement cooperative cancellation with a bounded
  termination grace period followed by forced termination; always reap the
  child and close/flush log streams. Map timeout, cancellation, signals, launch
  failure, and loss to distinct terminal facts and framework errors where the
  orchestration contract cannot finish.
- Record each requested resource and whether it was enforced, monitored, or
  unavailable. M2 may admit a normal unsandboxed process only when Project
  policy does not require unavailable CPU, memory, GPU, or filesystem sandbox
  enforcement.
- Record `child_filesystem_sandbox = not-sandboxed` for the ordinary local
  executor even though all framework-mediated working, output, log, and temp
  paths passed confinement checks.

Exit evidence: integration helpers demonstrate argument preservation,
separate byte-exact stdout/stderr capture, zero and nonzero exit status,
timeout escalation, cancellation, launch failure, environment filtering, and
honest enforcement reporting. No test passes by invoking a shell.

The completed slice replaces the placeholder executor port with explicit
prepare/execute contracts, authorized path capabilities, fixed log ownership,
cooperative cancellation, and submitted/started callbacks for the later
lifecycle orchestrator. The local adapter admits only an enabled local executor
and a direct `argv` Run, requires the trusted executable's exact file digest to
already be present in the frozen Run, and rechecks it immediately before
submission. It uses the exact argument tuple with `shell=False`, a deterministic
filtered environment, separate framework-opened binary logs, a monotonic wall
deadline, bounded terminate-then-kill escalation, and unconditional child reap
and log close. Ordinary exit, signal, timeout, cancellation, launch failure, and
lost-process outcomes remain structured and distinct. CPU, memory, GPU, and
child-filesystem enforcement are reported unavailable rather than overstated;
Project policy can therefore reject them before launch. A launch failure may
now finalize directly from `SUBMITTED` without fabricating a `RUNNING` event or
PID. The focused executor and attempt suite contains 28 passing tests, and the
full suite contains 517 passing tests with schema freshness and Ruff checks
passing. Terminal attempt/artifact orchestration remains assigned to package 8.

### 7. Implement observation extraction and the validation engine

- Status: complete (2026-09-14)

Expected modules include `validation/checks.py` and `validation/engine.py`.

- Dispatch exhaustively over the eight frozen check variants:
  artifact existence, checksum match, scalar minimum/maximum, absolute and
  relative numerical comparison, finite values, expected exit status,
  monotonic sequence, and convergence-order range.
- Define and test the M2 selector contract before implementation. For the tiny
  fixture, selectors address named members of a UTF-8 JSON object. Nested or
  collection query syntax is deferred unless represented by a closed typed
  grammar; arbitrary expressions are never accepted.
- Parse metric JSON strictly: reject duplicate object keys, non-finite tokens,
  unsafe integers, incompatible types, and trailing data. Preserve the source
  artifact as exact evidence rather than treating parsed values as a second
  authoritative file.
- Emit one `Observation` for each scalar value needed to interpret a check.
  Sequence checks use deterministically ordered observations with explicit
  context; `ScientificFinding.observed_value` records the decisive scalar or
  summary and cites the complete exact evidence set.
- Specify the numerical rules in tests:
  `abs(actual - reference) <= atol + rtol * abs(reference)`;
  inclusive scalar and convergence bounds;
  exact SHA-256 matching over stored octets; and distinct strict versus
  non-strict monotonic directions.
- Produce one immutable `ValidationResult` per declared check in specification
  order, with stable finding IDs, exact check-member references, method,
  tolerance, evidence, and limitations.
- Treat a completed check with a false condition as `failed`, not a framework
  error. Use `unavailable` only where the check contract permits a missing
  observation to be reported scientifically; corrupt evidence or an aborted
  validator remains an integrity/storage/application error rather than being
  silently downgraded.
- Evaluate expected exit status even for an unsuccessful process. Output-based
  checks that cannot be evaluated after process failure retain explicit
  unavailable findings so Run verification means every check received a
  recorded outcome, not that every check passed.

Exit evidence: table-driven unit tests cover each pass, fail, unavailable,
boundary, wrong-type, and malformed-input case. The analytic finite-difference
fixture demonstrates decreasing error and observed order near two using the
declared 1.8--2.2 scientific range rather than an unexplained golden file.

The completed slice constrains metric selectors to one bounded ASCII JSON
member name and adds an exact-byte read operation to the artifact-store port.
The local store revalidates the content-addressed locator, reads through the
anchored resolver, and verifies digest and size over the returned octets. The
validation engine dispatches exhaustively over all eight frozen check variants,
parses strict UTF-8 I-JSON with duplicate-key, non-finite, unsafe-integer, and
trailing-data rejection, and reuses deterministically ordered Observations for
shared selected values. It applies inclusive range bounds, the declared
absolute-plus-relative tolerance equation, distinct strict and non-strict
monotonic relations, exact SHA-256 comparison, and inclusive convergence-order
bounds. False conditions produce findings rather than framework errors;
process-blocked metric checks are explicitly unavailable, while corrupt or
incompatible evidence remains an integrity error. The 36-test validation suite
includes an analytic centered-difference case with decreasing error and order
near two. The full suite contains 553 passing tests with schema freshness and
Ruff checks passing. End-to-end persistence and orchestration remain assigned
to package 8.

### 8. Orchestrate execution, lifecycle, evidence, and recovery

- Status: complete (2026-09-14)

Expected application modules include `application/runs.py` and a small policy
service under `policy/`.

- Implement one transport-neutral `execute_local_run` use case over ports. It
  accepts exact specification selection plus a typed Run request and returns
  exact record references, attempt/lifecycle outcome, validation summary, and
  warnings.
- Evaluate Project approval, enabled-adapter/executor, storage ownership,
  resource ceilings, and required capability policy before avoidable side
  effects. Persist the corresponding `PolicyDecision`; M2 does not implement
  autonomous approval acquisition or budgets.
- Persist the Run before reserving an attempt. Append Run lifecycle events as
  the orchestration reaches `FROZEN`, `STAGED`, `EXECUTING`, then `EXECUTED` or
  exhausted `FAILED`. Only an `EXECUTED` Run advances to `VERIFIED`, and only
  after every declared check has a finalized ValidationResult; an exhausted
  process failure remains `FAILED` even if its unavailable checks are recorded.
- Build terminal `ExecutionAttempt` events with exact log, diagnostic, and
  output artifacts plus the structured runtime context. Validate and persist
  the finalized attempt before any evidence refers to it.
- Create observations and validation results, validate their complete exact
  provenance, then create and graph-validate a deterministic
  `RunEvidenceManifest`. A later recovered or retried attempt creates a new
  predecessor-linked manifest rather than changing the first.
- Return scientific pass/fail as typed result data. Use `FrameworkError` only
  when the service contract cannot complete, and include idempotency and
  reconciliation details for partial or unknown effects.
- On redelivery after interruption, reload the active journal, verify every
  completed exact write, finish missing steps, and return the original logical
  result. Never rerun a child whose completed terminal attempt can be
  reconciled.

Exit evidence: fault-injection tests at every orchestration boundary prove that
state is either absent or recoverable and that retrying one canonical request
cannot create a duplicate Run, attempt ordinal, artifact, validation result, or
manifest.

The completed slice adds a transport-neutral `LocalRunApplication` over the
existing configuration, policy, repository, path, executor, artifact, and
validation ports. Admission records Project/site approval, the selected local
executor and executable binding, exact storage ownership, resource ceilings,
and required enforcement capabilities before a Run or attempt is persisted.
The service then stores the immutable Run, advances its append-only lifecycle,
reserves contiguous attempt ordinals, captures terminal execution snapshots,
seals exact artifacts and attempts, persists graph-validated observations and
ValidationResults, and creates a predecessor-linked manifest after every
attempt. Project-bounded automatic retries preserve earlier failed attempts;
scientific failure remains typed validation data on a VERIFIED Run, while an
exhausted process failure remains FAILED. Bounded checkpoint payloads retain
the exact state needed to resume after interruption; reconciled submitted or
running attempts are finalized as lost rather than rerun ambiguously. The
14-case orchestration suite injects failures after every immutable record kind,
after process start, and during artifact finalization, and proves same-request
redelivery and same-key/different-payload conflict behavior. The full suite
contains 570 passing tests with schema freshness and Ruff checks passing. The
Git-owned executable fixture and complete end-to-end outcome matrix remain
assigned to package 9.

### 9. Make the tiny study locally executable and prove the exit criteria

- Status: complete (2026-09-15)

- Add a small, readable, Git-owned finite-difference program that writes UTF-8
  JSON metrics from analytically defined inputs. It must not require NumPy,
  network data, DVC, or hidden machine state.
- Add direct-`argv` passing, deliberately scientific-failing, and deliberately
  process-failing Experiment fixtures without rewriting the existing DVC-stage
  declarations into local commands. Preserve those declarations for Milestone
  3.
- Add explicitly named durable local filesystem ownership for M2 generated
  records, outputs, finalized stdout/stderr, and diagnostics. Active capture
  remains transient until finalization. Do not route local results through a
  backend whose adapter is `dvc`, and do not infer ownership from backend
  order.
- Revise affected Project/Study declarations according to ADR 0004 and update
  planned-experiment/evidence relationships deliberately. Keep fixture changes
  separate from generated runtime results.
- Document what the analytic reference, decreasing-error check, convergence
  range, controlled scientific failure, and process failure each prove and do
  not prove.
- Add a library-level end-to-end test in a copied temporary Project. Assert the
  persisted exact records and lifecycle facts after process memory is gone;
  do not merely assert that the subprocess returned zero or a file exists.
- Add separate end-to-end cases for:
  - process success with all required scientific checks passing;
  - process success with a required scientific check failing;
  - nonzero process exit with preserved logs and unavailable output checks;
  - timeout and cancellation with distinct terminal reasons;
  - same-key redelivery returning the original exact records; and
  - same-key/different-payload conflict without a second effect.

Exit evidence: the passing tiny experiment completes from a frozen Run and
reloads as one immutable, graph-valid evidence snapshot. The scientifically
failing case is a verified Run with failed findings; the process-failing case
is a finalized unsuccessful attempt, not a scientific success or a lost
record.

The completed slice adds one Git-owned, standard-library finite-difference
program and four direct-`argv` Experiment specifications while preserving the
two DVC-stage declarations. The Project now names `local-results` as the durable
owner of generated records, local outputs, finalized logs, and diagnostics;
active capture remains under `.research/`. The copied-Project end-to-end suite
reloads and graph-validates exact records after reconstructing
the application boundary. It proves scientific pass/fail separation, retried
process-failure diagnostics, distinct timeout and cancellation reasons, exact
same-key redelivery, and changed-payload conflict without another launch.

### 10. Reconcile documentation and run M2 acceptance

- Status: complete (2026-09-15)

- Update `README.md`, `tests/README.md`, the tiny-study README, and `PLAN.md`
  only after the end-to-end evidence passes. Describe the local walking
  skeleton as an application/library capability, not as a CLI or MCP feature.
- Document authoritative and transient paths, local backend ownership,
  recovery behavior, selector/numerical semantics, child sandbox status, and
  the exact command used to run the example through tests.
- Regenerate and check any changed public schemas. Inspect the diff for
  accidental weakening, open-object schemas, host-specific paths, or secrets.
- Run the complete locked test, schema, lint, and format checks under the
  reference bootstrap. Record the Python and uv versions used.
- State explicitly that DVC, MCP, scheduler, network, remote-storage,
  process-sandbox, promotion, cleanup, and broad scientific-integration tests
  were not run because they remain outside M2.

Exit evidence: repository documentation matches the proven local capability,
all generated contracts are fresh, and a clean acceptance run satisfies every
checklist item below.

The completed slice reconciles the project, test, roadmap, tiny-study, and
implementation-plan documentation with the proven library capability. It
documents ownership, recovery, selector and numerical semantics, honest child
sandbox status, and the exact copied-fixture test command. Acceptance used uv
0.12.10 with CPython 3.11.16; schema freshness, all 642 tests, Ruff
lint and formatting, lock freshness, and whitespace checks passed. DVC, MCP,
scheduler, network, remote-storage, process-sandbox, promotion, cleanup, and
broad scientific-integration tests were not run.

## Delivery slices

Keep reviews small and aligned with recoverable capability increments:

1. Runtime contract completion, public errors, schema updates, and M2 test map.
2. Project discovery, TOML loading, typed Run request, and deterministic
   resolution.
3. Ports, exact file repositories, journals, and idempotency.
4. Anchored path authorization and atomic local artifact storage.
5. Local executor with provenance, timeout, cancellation, and fault handling.
6. Observation extraction and the eight-check validation engine.
7. Application orchestration, policy admission, lifecycle, manifest creation,
   and recovery.
8. Local tiny-study fixtures, end-to-end outcome matrix, documentation, and
   acceptance run.

Each slice should include focused tests and the documentation/schema changes
needed to describe only behavior implemented in that slice. Avoid a broad
package refactor or a separate “add tests later” change.

## Verification strategy

Run the smallest affected unit or contract module first. The M2 test layers are:

| Layer | Purpose | External requirements |
|---|---|---|
| Unit | Resolution, errors, policy, validation semantics, lifecycle assembly | None |
| Contract | Repository, artifact-store, journal, idempotency, and executor port behavior | Temporary filesystem/processes |
| Integration | Real local path primitives, subprocess outcomes, timeout, cancellation, and crash recovery | Local OS only |
| End to end | Complete tiny-study application workflow and persisted graph reload | Local OS only; no DVC/network |

Before merging each delivery slice, run:

```bash
uv run --locked python scripts/generate_schemas.py --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Use a task-specific writable `UV_CACHE_DIR` when needed. The final acceptance
run must use uv 0.12.10 and record the CPython minor version. Subprocess tests
must use bounded timeouts, deterministic helpers, no network, no shell, and
temporary copied Projects so the source fixture and worktree remain unchanged.

Numerical tests use the analytic derivative of `sin(x)` and properties of the
centered-difference method. They should assert declared absolute/relative
tolerances, monotonic error where analytically justified, and the expected
second-order range. Exact equality is reserved for discrete state, canonical
bytes, checksums, and deliberately deterministic JSON serialization.

The final test inventory must cover:

- supported and unsupported TOML versions, strict types, unknown fields,
  layout identity, and byte-identical no-op loading;
- exact specification resolution, value origins, stale-source detection, and
  freeze-time identity revalidation;
- repository conflicts, concurrent ordinal allocation, partial writes,
  read-back verification, recovery, and idempotent redelivery;
- lexical and physical path rejection, symlinks, changed entries, root
  boundaries, atomic create/replace, and safe diagnostic redaction;
- exact argv preservation, environment filtering, logs, exit status, signals,
  timeout, cancellation, child reaping, and honest enforcement capabilities;
- every validation kind at pass/fail/unavailable boundaries, including
  justified numerical tolerance behavior and malformed scientific data;
- immutable exact evidence references and full manifest graph validation after
  persistence and reload;
- Run and attempt lifecycle distinctions for pass, scientific fail, process
  fail, timeout, and cancellation; and
- absence of imports from DVC, MCP, schedulers, network clients, or private
  platform-specific execution code in the domain layer.

## Milestone exit checklist

- [x] The conventional tiny Project, Study, and direct-`argv` Experiment load
  without modifying their TOML sources.
- [x] All exact references, value origins, identities, policy, capabilities,
  paths, and owners are resolved before a Run is frozen.
- [x] One tiny passing experiment completes from a frozen plan through the
  application service and local executor.
- [x] Direct execution uses an unchanged argument array with shell evaluation
  disabled and a filtered, recorded environment.
- [x] Framework-managed working, output, stdout, stderr, and temporary paths
  pass both lexical and physical confinement checks.
- [x] The attempt explicitly records that the ordinary child process was not
  filesystem-sandboxed and distinguishes enforced from monitored limits.
- [x] Timeout, cancellation, nonzero exit, launch failure, and scientific
  validation failure remain distinct and preserve available diagnostics.
- [x] Every declared output and log has one exact ArtifactRef and one
  authoritative owner; durable registrations verify after reload.
- [x] All eight structured validation kinds have stable, closed semantics and
  pass/fail/unavailable test coverage.
- [x] Every declared check receives an immutable ValidationResult; failed
  findings do not prevent the Run from becoming VERIFIED.
- [x] The finalized attempt and complete evidence graph produce an immutable,
  predecessor-ready, graph-valid RunEvidenceManifest.
- [x] Repeating the same operation and canonical payload with one idempotency
  key returns the same exact records and performs no duplicate execution.
- [x] Reusing the key for another payload fails as `conflict.idempotency`.
- [x] Partial finalization remains recoverable and never masquerades as
  durable evidence or an effect-free error.
- [x] Passing, scientifically failing, and process-failing tiny cases are
  asserted through persisted records, not inferred from one process code.
- [x] Schema freshness, full pytest, Ruff lint, and Ruff format checks pass in
  the locked reference environment.
- [x] Acceptance documentation states which DVC, MCP, scheduler, network,
  remote-storage, sandbox, cleanup, and scientific tests remain deferred.

## Main risks and controls

| Risk | Control |
|---|---|
| The current DVC fixture is treated as locally runnable | Add separate direct-argv fixtures and a real local durable owner; preserve DVC stages for M3 |
| A successful process is reported as scientific success | Persist terminal attempt facts and evaluate every check into separate ValidationResults |
| File-by-file finalization is mistaken for a transaction | Journal steps, use atomic idempotent writes, report effect, and reconcile on redelivery |
| Path checks become `resolve()` plus string prefix | Use anchored component walks, no-follow operations, typed capabilities, and race tests |
| Framework path confinement is described as process sandboxing | Record child sandbox status explicitly and fail admission when policy requires unavailable enforcement |
| A transient log or work file becomes citable evidence | Finalize only after configured-owner registration and read-back identity verification |
| Multiple durable backends make record ownership ambiguous | Add explicit generated-record ownership to Project policy and test mixed local/DVC configuration |
| Validation selectors become an expression language | Use a closed typed JSON selection contract with exhaustive dispatch and hostile-input tests |
| Numerical tests encode accidental platform output | Use an analytic reference, property checks, and justified absolute/relative tolerances |
| Retrying an API request launches another scientific attempt | Bind idempotency key to canonical request before Run/attempt allocation and reconcile terminal state |
| Runtime facts are hidden in free-form strings | Add structured attempt provenance and enforcement values before implementing the executor |
| M2 grows into DVC, CLI, MCP, or autonomy work | Gate acceptance on the local application path and keep later integrations explicitly deferred |

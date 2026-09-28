# Milestone 3 Implementation Plan: Application API and CLI

- Status: complete locally (2026-09-24); hosted compatibility remains
  observed-CI evidence only
- Prepared: 2026-09-18
- Updated: 2026-09-24 (WP13 installed-CLI acceptance and milestone closure)
- Post-closure alignment: 2026-09-24 (ADR 0009 Site discovery and documentation)
- Roadmap correspondence: [PLAN.md](../../PLAN.md) Milestone 4,
  "application services and CLI"
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  and the [accepted decisions](../adr/)
- Depends on: the locally completed [M2 DVC adapter plan](M2_PLAN.md), building
  on the completed [M1 local walking skeleton](M1_PLAN.md)

## Outcome

Milestone 3 turns the existing library execution path into a researcher-usable,
installed command-line interface backed by public application services. A
researcher can inspect a Project, validate and plan its Study and
Experiments, execute the tiny study without invoking DVC directly, inspect exact
Run evidence, compare Runs, request a linked reproduction, retain eligible
evidence through local promotion, and assemble a Study review draft.

Application services own discovery, typed requests, planning, admission,
idempotency, execution, exact evidence queries, and policy enforcement. CLI
handlers parse arguments, call those services, and render their typed results.
They do not contain a second implementation of scientific resolution,
backend selection, lifecycle transitions, or retention policy.

The first release is synchronous and local. Promotion is an explicit retention
decision, not a synonym for a passing check or publication. Study synthesis in
this milestone assembles a review draft; accepting a `StudySynthesis`, declaring
a Study complete, and the full claim-evidence workflow belong to the later
study-synthesis milestone. Work package 1 reconciled these supported slices
with the roadmap in [ADR 0011](../adr/0011-application-cli-and-local-workspaces.md)
and the [command/service matrix](../application-command-contracts.md); a narrower
slice is not implicit completion evidence for a broader capability.

## Numbering note

Implementation plans are zero-based. This `M3_PLAN.md` supplies roadmap milestone
4, application services and CLI. Researcher onboarding and provisioning is the
subsequent implementation milestone M4 / roadmap milestone 5. Guided skills are
implementation M5 / roadmap milestone 6, and the MCP interface moves to
implementation M6 / roadmap milestone 7; none is part of this plan.

## Starting point

The checkout already provides:

- strict Project, Study, Experiment, and Site TOML loading; typed Run requests;
  deterministic resolution, source traces, and identity rechecks before freezing;
- immutable Runs and evidence records, exact references and canonical digests,
  lifecycle projection, filesystem repositories, operation checkpoints, and
  recoverable local execution;
- direct-`argv` and synchronous DVC-stage executors sharing artifact finalization,
  declared validation, and immutable `RunEvidenceManifest` snapshots;
- concrete DVC admission, repository/stage inspection, file-input
  materialization, exact-revision artifact verification, comparison, and a
  caller-authorized local protected-ref primitive;
- clean-clone library acceptance for the tiny study, including controlled
  failures, redelivery, comparison, retention primitives, and recovery; and
- committed public schemas and an exact optional `dvc-test` dependency profile.

The recorded M2 local acceptance on 2026-09-18 is 926 passing tests with 57
expected native-DVC skips in the base profile, and 983 passing tests without
skips in the DVC profile. These are prior milestone results, not verification
of an implemented CLI. Hosted compatibility results remain pending; the local
baseline does not establish release-wide Python/DVC compatibility.

Important gaps visible in the current implementation are:

1. `interfaces/cli/` has no command implementation or installed entry point.
2. Production runtime assembly still needs to replace the composition performed
   by acceptance-test helpers. Ordinary users cannot supply fake planning
   identities, test-only input mappings, or private adapter attributes.
3. Public listing, exact evidence selection, and status/query services are
   missing. Reading current TOML alone cannot recover an older exact Spec after
   its source file changes.
4. Dataset declarations and input expectations do not yet provide a complete
   production binding from portable input identity to path and backend locator.
   A descriptive identity string must not be presented as a verified checksum.
5. CLI redelivery needs to preserve the original request's generated UUID and
   timestamp: they are part of the existing canonical `RunRequest` payload.
6. Sequential DVC Runs need a supported clean-baseline workflow. Existing
   comparison tests restore fixture-owned parameter and lock files between
   Runs; a public command must not silently reset a researcher's checkout.
7. Reproduction linkage, framework promotion records and orchestration, and
   Study review assembly are not supplied by the existing executor or native
   retention receipt.

These are application/composition gaps, not reasons to replace the completed
execution, comparison, path, or evidence subsystems.

## Milestone boundaries

### In scope

- Public, backend-independent application requests and result contracts for the
  roadmap command set, including exact selections and actionable readiness.
- Trusted Project/Site bootstrap, real local planning identities, executable
  admission, declared input bindings, and production runtime composition.
- A bounded execution-workspace workflow supporting successive parameterized
  DVC Runs without restoring or overwriting user source files behind their back.
- Read-only validation, planning previews, source traces, and evidence queries.
- Synchronous submit, persisted redelivery, status, and recovery through the
  existing local and DVC execution paths.
- Human output and schema-valid JSON output with the ADR-defined exit statuses.
- Exact-evidence comparison and explicit, newly linked reproduction Runs.
- Local promotion of an eligible execution evidence snapshot with its complete
  protected closure, including negative scientific outcomes when eligible.
- Read-only Study review/draft assembly from explicitly selected exact evidence.
- Installed-distribution acceptance, researcher documentation, and CI checks
  that distinguish base CLI use from optional native-DVC integration.

### Deferred

- MCP handlers, resources, SDK dependencies, and CLI/MCP parity acceptance.
- Background workers, framework job queues, DVC queue flags, schedulers, remote
  execution, sweeps, or automatic retries beyond the existing bounded contracts.
- Autonomous experiment design, approval-token infrastructure for autonomous
  controllers, or interpreting an actor name as authentication.
- Automatic environment installation, dependency synchronization, source
  checkout/reset, or fallback to a different executor when admission fails.
- Network publication, remote durability claims, archival transfer, GC, payload
  deletion, promotion supersession, and generic retention management.
- Promotion of comparison-bearing manifests until the complete peer-evidence
  closure is implemented and accepted; unsupported selections must fail before
  retention side effects, not silently lose their Comparisons.
- Accepted Study synthesis, full claim disposition and evidence-graph workflows,
  Study completion, and synthesis-related skills.
- New process sandboxing or resource enforcement. Admission must still reject
  requirements the selected executor cannot enforce.

## Governing contracts and design rules

1. Follow the accepted ADRs, especially [vocabulary](../adr/0001-domain-vocabulary.md),
   [ownership](../adr/0002-storage-and-state-ownership.md),
   [execution](../adr/0003-dvc-stage-and-direct-execution.md),
   [identity](../adr/0004-identifiers-and-revisions.md),
   [promotion](../adr/0005-promotion-retention-and-deletion.md),
   [paths](../adr/0006-path-confinement-and-symlinks.md),
   [interface errors](../adr/0007-error-taxonomy-and-interface-semantics.md),
   [configuration](../adr/0009-toml-configuration-and-editing.md),
   [dependencies](../adr/0010-dependency-management-and-locking.md), and
   [application/CLI/workspace contracts](../adr/0011-application-cli-and-local-workspaces.md).
2. Resolve architectural gaps explicitly. Work package 1 records decisions and
   makes any required ADR/roadmap amendments before code depends on them. This
   plan itself does not introduce a new normative contract.
3. Keep domain/application imports independent of CLI, MCP, DVC, and schedulers.
   Put composition outside those layers; put backend integrations behind ports.
4. Human-authored configuration remains strict TOML 1.0. CLI scalar overrides
   use the same semantic types and validators; no interpolation, arbitrary
   scientific environment overrides, or untyped catch-all dictionaries.
5. An omitted value is not equivalent to a supplied default. Preserve omission,
   provenance, integer/float/boolean/string distinctions, and finite-number
   checks throughout parsing and resolution.
6. Bootstrap selects and pins trusted Project/Site roots, executable bindings,
   owners, and capabilities. Scientific requests cannot redirect those roots
   or grant permissions. Site selection follows ADR 0009 and has no fallback
   after an explicitly selected invalid file.
7. Use exact typed references at durable boundaries. Discovery by a human ID
   must detect ambiguity, and queries must distinguish projected current status
   from a deliberately selected immutable attempt/manifest snapshot.
8. Preview shares resolution and admission with execution but creates no Run,
   attempt, operation reservation, retention root, or scientific file changes.
   Inspect safely and disclose proposed effects; recheck before execution.
9. Redelivery reuses the original canonical request, not newly generated delivery
   facts. The same operation/key with changed semantic intent is a conflict.
   A completed operation reloads exact evidence before considering current files.
10. Generated authoritative records and request-delivery descriptors belong to
    the declared durable owner. `.research/` may hold recoverable scratch/cache,
    but losing it must not erase authoritative evidence or idempotency history.
11. Freeze real code, input, tool, and environment identities. Missing identity
    or unavailable enforcement is an explicit finding/error, never a fabricated
    digest, undocumented fallback, or stronger reproducibility claim.
12. Invoke DVC through the existing documented CLI grammar and admitted
    executable. Never import its private Python API or parse human display
    output as durable evidence.
13. Framework path confinement is not child-process sandboxing. Preserve
    anchored no-follow checks and owner validation at every side-effect boundary.
14. Promotion and review use verified exact records and payloads, not a mutable
    workspace, a native experiment label, or a reconstructed "latest" history.
15. JSON mode emits exactly one public result or `FrameworkError` document on
    stdout. Native logs, diagnostics, and progress must not contaminate it.
16. Installed help and backend-independent validation must work without DVC.
    Keep the optional native dependency profile separate and avoid a new CLI
    dependency unless the implemented requirements justify one.

## Target researcher flow

The accepted command name is `agentic-researcher`. The installed command now
exposes the complete bounded M3 capability sequence below through the same
public application facade. The
[WP1 matrix](../application-command-contracts.md) defines its spellings and
selectors:

```text
project inspect
  → study validate / experiment validate
  → study plan / experiment plan / run submit preview
  → run submit (synchronous, real frozen Run and evidence)
  → run status / study get (exact evidence selection)
  → second parameterized Run from a supported clean baseline
  → run compare (exact attempts and manifests)
  → run reproduce preview / execute (new Run, explicit source link)
  → run promote preview / approve / execute (local protected closure)
  → study synthesize (review draft; no accepted synthesis or Study completion)
```

All calls pass through the same public application facade. Query and planning
calls do not require execution admission merely to report available evidence or
missing capabilities. A request to execute does require admission and may fail
even when inspection succeeds.

## Dependency-ordered work plan

All thirteen work packages are complete locally. Hosted endpoint results remain
observed CI evidence rather than an inference from this local completion.

### Work package 1: reconcile the public command and scope contracts

- Status: complete (2026-09-18)
- Depends on: completed local M2 acceptance

Create a command/service matrix for every roadmap operation, covering typed
inputs/results, selectors, read/write effects, preview behavior, policy, replay,
and exit semantics. Decide the shared application facade and CLI naming without
moving policy into handlers.

Resolve these prerequisites explicitly:

- synchronous submission and cancellation semantics, with no unsupported
  background success or fabricated durable job handle;
- intent comparison and durable delivery descriptors for CLI redelivery;
- TOML/CLI equivalence over frozen scientific values while preserving different
  `value_origins`; reconcile the roadmap's "same frozen plan" wording rather
  than falsely requiring identical provenance-bearing record digests;
- portable input bindings, verified content identity, and exact historical Spec
  availability without a second editable configuration owner;
- reproduction linkage and its distinction from another attempt of one Run;
- local promotion eligibility, operator approval, closure, and partial recovery;
- draft-only `study synthesize`, versus the later accepted-synthesis workflow;
- execution workspace isolation and the relationship between execution roots,
  Project identity, durable owners, native revisions, and artifact locations.

Run a disposable native-DVC capability spike before choosing a managed worktree
or isolated-checkout strategy. Prove that two executions can retain exact native
revisions and cache objects readable by the declared durable owner. Worktrees
are not presumed compatible. Reject strategies requiring hidden reset/restore
of user files or losing evidence when an execution workspace disappears.

Exit evidence:

- every roadmap command has an explicit supported contract and service owner;
- any normative changes are recorded in accepted ADRs and synchronized roadmap
  text before the affected implementation starts;
- the workspace spike records exact commands, observed capability limits, and
  the selected safe strategy, including refusal behavior when unavailable;
- local promotion and draft synthesis are explicitly named supported slices,
  not represented as publication or completed scientific synthesis.

Completion evidence:

- [ADR 0011](../adr/0011-application-cli-and-local-workspaces.md) is accepted;
  ADRs 0002 through 0007 and 0009, `INTENT.md`, and roadmap milestone 4 are
  synchronized. It settles facade/naming, synchronous cancellation semantics,
  durable semantic-intent delivery, scientific TOML/CLI parity, portable content
  bindings/history, versioned reproduction linkage, operator-approved local
  promotion/recovery, draft review, and separate execution/durable root bindings.
- The [command/service matrix](../application-command-contracts.md) specifies all
  twelve roadmap commands, typed boundary contracts/selectors, service owners,
  effects/preview, policy/replay, streams, and exit semantics. These contracts
  are inputs to WP2, not implemented schema roots or installed commands.
- The [workspace spike](../dvc-workspace-spike.md), backed by
  `tests/integration/test_dvc_workspace_spike.py`, proves two parameterized native
  executions at one clean baseline, exact revision/ref transfer, owner queries/
  comparison/native branch protection, byte-exact input/metric/plot restoration
  after execution workspace loss and then cache loss, with all original tracked
  bytes and an unrelated researcher edit preserved. The successful focused
  native command recorded `2 passed in 79.85s` before additional independent-Git
  and Project-identity assertions were included in the full checks below.
- Select independent fresh checkouts with copy materialization, explicit local
  object-storage transfer/binding, and exact native Git owner import. Linked
  worktrees only passed a root probe and are not admitted. Unbound post-cache-loss
  `dvc get` failed; explicit `--config`/`--remote` recovery passed. Exact commands,
  observed limits and pre-effect refusal/recovery requirements are in the spike.
- WP1 adds no runtime workspace service, production facade, installed CLI,
  public schema changes, accepted synthesis, or framework promotion service.
  Their implementation and acceptance remain WP2 through WP13.

### Work package 2: close typed boundary, input, and exact-source gaps

- Status: complete (2026-09-19)
- Depends on: work package 1

Define minimal public request/result models for discovery, validation, planning,
status, evidence selection, comparison, reproduction, promotion, and review.
Do not serialize live `PreparedRunPlan` objects, repository instances, handles,
or adapter-private state. Expose typed plan projections with source traces,
identities, readiness findings, capability limits, and proposed effects.

Add the approved portable input-binding contract: scoped input/dataset member,
logical path, owning backend, exact content expectation, and adapter locator
where required. Keep backend details behind an explicit extension/binding
boundary; do not infer pointers by appending `.dvc` to a descriptive reference.
Preserve compatibility explicitly through revisions and migration fixtures.

Provide an exact historical Spec retrieval/snapshot contract under the existing
ownership rules. Git still owns editable TOML; verified immutable snapshots or
exact Git reads supply the pinned Specs required by historical queries,
reproduction, and retention. Missing history remains a typed failure.

Exit evidence:

- strict round trips, unsupported-version and unknown-field tests cover the new
  public contracts and their exact references;
- registered public schema roots and committed schemas match; internal DTOs
  are not indiscriminately promoted to durable domain records;
- inputs cannot pass verification using descriptive catalog text as a checksum;
- editing current TOML cannot silently change an older Run's selected Specs;
- typed ports and import-boundary tests keep backend and interface concerns out
  of domain/application code.

### Work package 3: build trusted production bootstrap and composition

- Status: complete (2026-09-21)
- Depends on: work packages 1 and 2

Build a production composition root outside domain/application code. Assemble
configuration, exact repositories, operations, lifecycle, paths, policy,
executors, artifact stores, validation, and comparison through public bindings.
No production import may depend on a test helper or private adapter attribute.

Implement real local planning identity inspection and wire the existing DVC
resolver using declared input bindings. Resolve Project discovery and trusted
Site selection once at bootstrap; admit executable paths and identities, select
owners by Project UID, and expose effective capabilities without leaking secrets.
Use bounded, framework-owned diagnostic handling rather than test log factories.

Exit evidence:

- a disposable Project can construct the runtime without importing `tests/`;
- missing/invalid explicit Site configuration fails without fallback;
- absent DVC does not break help, local use, or read-only configuration checks;
- DVC requests fail explicitly on missing/incompatible admission, with no local
  fallback or use of an unrelated executable from `PATH`;
- mismatched Project UID, unsafe roots, stale executable identity, and missing
  input binding fail before mutation or launch.

### Work package 4: implement the safe execution-baseline workflow

- Status: complete (2026-09-21)
- Depends on: work packages 1 through 3

Implement the strategy proved by work package 1 behind typed workspace/backend
ports. Separate execution workspace state from the declared durable record and
artifact owners. Pin the admitted baseline and authorized roots; keep each
attempt's parameter/lock changes within its supported execution workspace.

Ensure native experiment identities, necessary Git metadata, and local DVC file
objects remain accessible through the durable owner after workspace finalization.
Use documented CLI operations and exact verification, not private APIs or an
unverified copy treated as durable. Any transfers and workspace allocations are
declared plan effects with explicit recovery boundaries.

Exit evidence:

- two parameterized DVC Runs execute sequentially through production composition
  without fixture-only source restoration or user-issued DVC commands;
- the user checkout's tracked source, parameter, and lock bytes remain unchanged
  by the isolation workflow; unrelated user edits are preserved;
- exact evidence reload, comparison, and supported retention still work after
  the execution workspace is no longer available;
- baseline drift, unsafe/symlinked allocations, ambiguous ownership, interrupted
  allocation/transfer, and unsupported isolation fail or reconcile honestly;
- cleanup, if supported, touches only the exact framework-owned allocation and
  never invokes general Git reset, native experiment deletion, or DVC GC.

### Work package 5: expose discovery, validation, planning, and evidence queries

- Status: complete (2026-09-21)
- Depends on: work packages 2 through 4

Add public application services for `project inspect`, `study validate`,
`study plan`, `study get`, `experiment validate`, `experiment plan`, and
`run status`. Extract/reuse exact graph loading instead of accessing private
helpers from CLI code. Add narrowly scoped repository query ports as needed.

Inspection reports Project membership, declared backends/owners, and readiness.
Planning resolves configured Experiments and dependencies without launching them
or becoming a sweep scheduler. Study retrieval distinguishes declarations,
executed evidence, and missing evidence. Run status projects lifecycle while
returning exact selectable attempt and manifest references.

Exit evidence:

- unique IDs resolve within their Project/Study scope; ambiguous or cross-Project
  selectors cannot select another record accidentally;
- retrieval of a failed/cancelled Run succeeds without turning status into an
  execution assertion;
- missing/stale exact references, corrupt records, incompatible manifests, and
  unavailable payloads have distinct typed findings/errors;
- each plan reports resolved values and optional source traces consistently;
- all inspection, validation, planning, and query operations are read-only.

### Work package 6: share preview, admission, and durable delivery semantics

- Status: complete (2026-09-22)
- Depends on: work packages 2 through 5

Expose preview and submit preparation over the existing resolution/freeze path.
Define a canonical semantic-intent projection using `ar-jcs-v1`; keep it distinct
from the canonical full request containing generated UUID/time. Persist the
original delivery descriptor in the durable owner before execution effects,
with atomic create/reconcile semantics and explicit conflict handling.

On redelivery, compare caller intent and reuse the original full request. Do not
re-resolve a completed request against changed current Specs or workspace state.
For new execution, recheck the frozen identities, root bindings, capabilities,
and relevant policy immediately before effects. A preview is not an approval or
reservation; any material change invalidates a plan-bound approval.

Exit evidence:

- same-key identical intent in independent processes reuses request identity and
  evidence, with no extra Run, attempt, or native invocation;
- same-key changed actor, target, parameter, seed, resource, or other semantic
  input conflicts rather than replaying the wrong operation;
- loss of `.research/` does not lose completed delivery history;
- drift between preview and execution fails before the affected effect;
- preview creates no execution/promotion records, native refs, or pipeline file
  changes; denials and missing approvals remain visible;
- equivalent TOML/CLI values produce equal frozen scientific fields under the
  work-package-1 contract with controlled IDs, timestamps, and identity inputs;
  value origins/source traces truthfully distinguish configuration and CLI
  origins, so differing provenance is not mistaken for failed value parity.

### Work package 7: add the installed CLI boundary and renderers

- Status: complete (2026-09-22)
- Depends on: work packages 1 through 6

Add the approved console script in package metadata and implement a thin parser
and dispatcher in `interfaces/cli/`. Prefer the standard library unless an
immediate requirement justifies a dependency. Implement structured selectors,
explicit JSON mode, human summaries, help, source-trace display, and a consistent
outer exception boundary.

Parse override values as closed TOML scalar literals and validate through the
same models used by configuration. Preserve types and omission; reject duplicate
overrides, non-finite numbers, extra expressions, arrays/tables outside supported
fields, and incompatible option combinations before execution. A literal string
must remain a string rather than being inferred as a number or boolean.

Exit evidence:

- help and command discovery work from an installed wheel and source archive,
  outside the checkout, with no DVC installed;
- human success uses stdout and human errors use stderr;
- JSON successes and errors each emit one schema-valid stdout document, including
  parser/unknown-option failures, without progress or native log contamination;
- independent subprocess tests assert argument parsing and stream/exit behavior;
- handler tests prove dispatch through public application services, not adapters;
- package metadata and lock checks pass without making DVC a base dependency.

### Work package 8: wire synchronous submission, status, and recovery

- Status: complete (2026-09-22)
- Depends on: work packages 3 through 7

Wire `run submit` and `run status` to production services using the prepared
workspace/runtime. Default submission waits for terminal execution, finalization,
and verification; return exact Run, attempt, manifest, validation, and operation
references rather than claiming asynchronous work survives process exit.

Expose the agreed preview path and bounded interruption handling. An observed
execution cancellation records/finalizes its evidence; abrupt process loss uses
the existing reconciliation path on redelivery. Status remains observational.
Do not launch a daemon, expose a non-working `--no-wait`, or equate an operation
checkpoint with a running worker.

Exit evidence:

- local and DVC submissions exercise the same application policy/evidence path;
- success, scientific failure, invocation failure, timeout, cancellation, and
  interrupted finalization produce the correct exact records and CLI semantics;
- completed cold-process redelivery does not invoke the executor again;
- incomplete delivery reconciles known effects without fabricated `RUNNING`,
  duplicate attempts, or blind native resubmission;
- native exit values remain attempt details, never framework exit statuses;
- unavailable process/resource enforcement blocks requests that require it.

### Work package 9: expose exact comparison and verification readiness

- Status: complete (2026-09-22)
- Depends on: work packages 5 through 8

Wire `run compare` to the existing comparison application using explicit exact
Run/manifest/finalized-attempt selections. Provide public bindings for native
queries and artifact verification; do not reach into private query/store fields.
Return typed eligibility, comparability findings, scalar/sequence results, and
the immutable framework Comparison when requested and admitted.

Exit evidence:

- comparison is independent of mutable workspace HEAD or display labels;
- compatible and incompatible scientific identities remain distinguishable;
- unavailable native metrics are not silently substituted for verified artifact
  measurements or treated as zero;
- comparison preview identifies the selected evidence and generated-record
  effects without persisting a Comparison;
- generated comparison requests support same-key replay/conflict and exact
  payload-integrity failures through the public service.

### Work package 10: implement explicit linked reproduction

- Status: complete locally (2026-09-23)
- Depends on: work packages 2 through 9

Implement `run reproduce` readiness, preview, and execution. Select an exact source
Run and evidence snapshot, resolve its recorded Specs and input identities, and
report which code, inputs, executable, environment, and capabilities can actually
be restored or matched. Require the supported prepared baseline; do not silently
checkout code, rebuild environments, or alter validation criteria.

Create a new Run with the approved immutable source-link record/field. Keep the
source Run untouched. Preserve scientific values; record observed changes in
the new contract and comparability findings rather than claiming bitwise
reproduction when the environment differs. Changed scientific parameters belong
to an ordinary new submission, not a reproduction override loophole.

Exit evidence:

- reproduction creates a distinct linked Run even when scientific values match;
- redelivery of that reproduction does not create another linked Run;
- missing old Specs, unavailable exact inputs, source mismatch, and unmet
  capabilities fail before launch or require the explicit documented change;
- reports distinguish requested reproduction, verified identity matches,
  execution outcome, scientific checks, and comparison with source evidence;
- reproduction neither edits the source records nor becomes an implicit retry.

### Work package 11: implement policy-controlled local promotion

- Status: complete (2026-09-23)
- Depends on: work packages 2 through 10

Implement `run promote` as a real application use case, not a CLI alias for the
native protected-ref primitive. Require the exact eligible verified Run,
successful finalized attempt, execution manifest, recorded checks, effective
Project policy, complete protected closure, and explicit operator decision.
Record actor, UTC time, rationale/intended use, validation summary, exact policy
selection, protected records/payloads, and backend durability references in the
approved immutable promotion model.

Preview enumerates the entire closure, owners, verification state, native/file
effects, and approval requirement. Approval binds the exact plan; an actor string
alone grants nothing, denial cannot be overridden, and materially changed plans
require renewed approval. The local operator approval mechanism must follow the
contract settled in work package 1, without pretending to implement autonomous
approval-token infrastructure.

Allocate the promotion ID before the native retention call. Journal and reconcile
record writes, payload verification/materialization, protected refs, and receipts
across crash boundaries. Backend-specific roots are parts of the authorized
closure, not the complete framework promotion. Retain historical Specs and all
required inputs, outputs, logs, diagnostics, predecessor records, and checks.

Exit evidence:

- eligible passing and scientifically failing evidence can both be promoted,
  with negative outcomes retained rather than concealed;
- active/process-failed attempts, missing checks, corrupt payloads, missing
  historical Specs, denied policy, and missing approval block promotion;
- comparison-bearing selected manifests fail as explicitly unsupported before
  side effects until their complete peer closure is supported; selecting a
  distinct execution-only snapshot never claims to protect a later Comparison;
- same-key replay verifies and returns the same promotion; changed payload,
  conflicting effective promotion, and native ref drift are not force-updated;
- injected failures before/after native root creation and durable record writes
  reconcile exact known effects without reporting false success;
- fresh-process reload proves the complete declared local closure remains
  readable/verified independently of execution scratch;
- no network publication, supersession, native removal, or GC is invoked.

### Work package 12: assemble a read-only Study review draft

- Status: complete (2026-09-23)
- Depends on: work packages 5 and 9 through 11

Implement the agreed draft-only `study synthesize` service and CLI. Select the
exact StudySpec, declared claim/evidence requirements, and explicit Run,
manifest, finalized-attempt, validation, and comparison references. Assemble a
typed review inventory with available evidence, declared associations, failures,
missing/unavailable members, exclusions with reasons, and limitations.

Do not infer scientific support from arbitrary narrative predicates, a passing
process, or an unreviewed metric. A draft can surface candidate support/conflict
and gaps for researcher review but must distinguish those from accepted claim
dispositions. Keep Markdown narrative separate from generated structured output.

Exit evidence:

- mixed positive, negative, missing, and excluded evidence retains exact origins
  and outcome visibility in both human and JSON results;
- evidence from another Study or a stale/digest-mismatched selection is rejected;
- the operation is read-only and does not edit Git-owned synthesis drafts,
  create an accepted `StudySynthesis`, add a retention root, or complete a Study;
- help and documentation explicitly direct accepted synthesis and the full
  claim-evidence graph to the later milestone.

### Work package 13: installed-CLI acceptance, documentation, and closure

- Status: complete (2026-09-24)
- Depends on: work packages 1 through 12

Add a clean-checkout, installed-distribution acceptance family using independent
CLI processes, not in-process handler calls or test-only runtime injection. Reuse
the analytic tiny-study program and disposable local DVC fixture; fixture setup
may seed Git/DVC metadata and a local remote, migrate the copied fixture to its
implemented exact-input Spec revision, and materialize that declared input
through the existing framework port. Researcher workflow steps after that setup
boundary must not invoke DVC directly or restore baseline files in a helper.

Exercise inspection, strict validation, plans/source traces, preview, two
parameterized Runs, status, exact comparison, linked reproduction, eligible local
promotion, and review draft assembly. Preserve controlled scientific/process
failures and recovery cases rather than replacing them with exit-code-only smoke
tests. Verify both human and JSON workflows, installed wheel/source distribution,
base-profile independence, and the locked native-DVC reference environment.

Update README, acceptance guides, schema documentation, CI, and this plan with
checkout-verified commands, package evidence, scope limits, and observed tool
versions. Keep compatibility claims tied to actual hosted matrix results.

Exit evidence:

- the tiny-study researcher workflow completes without direct DVC invocation;
- every meaningful mutating command has tested preview/resolved-plan behavior;
- TOML/CLI equivalence, pre-effect invalid-input rejection, request replay, exact
  evidence queries, isolation, and full supported promotion closure are covered;
- CLI outcome streams/statuses match the matrix below, independently for human
  and JSON modes;
- base/full-DVC tests, schema and lock freshness, lint, formatting, distribution
  build/install, import boundaries, and documentation links pass;
- all packages have literal evidence and the final checklist is satisfied before
  this plan/index status changes from active to complete;
- unrun integration/compatibility environments and deferred capabilities remain
  explicitly documented rather than counted as passing evidence.

## Delivery slices

1. Contracts and usable composition: work packages 1 through 4. Resolve the
   workspace and ownership gates before exposing an execution command.
2. Read-only API, safe preparation, installed CLI: work packages 5 through 7.
   Researchers can inspect/validate/plan without running science.
3. Execution and exact evidence: work packages 8 through 10. Submit, observe,
   compare, and reproduce through one application path.
4. Researcher decisions and milestone acceptance: work packages 11 through 13.
   Local retention, review assembly, and installed researcher acceptance.

Package numbers are implementation order, not permission to omit cross-cutting
tests. Write focused tests with each package; final acceptance adds external
process/distribution coverage rather than delaying all verification to the end.

## Verification strategy

### Focused checks

Focused tests live beside each service/adapter and in CLI subprocess families.
The implemented M3 destinations include `tests/unit/test_m3_discovery.py`,
`tests/unit/test_m3_delivery.py`, `tests/unit/test_m3_comparison_delivery.py`,
`tests/unit/test_m3_bootstrap.py`, `tests/integration/test_m3_cli_subprocess.py`,
`tests/integration/test_promotion.py`, and `tests/e2e/test_tiny_study_cli.py`.
The package verification records below retain the exact successful commands.

Use controllable fakes for service orchestration and real disposable files,
processes, Git repositories, and the locked DVC executable for boundary claims.
Inject races and failures at request reservation, baseline allocation, identity
recheck, materialization, execution, finalization, record persistence, protected
ref creation, and promotion reconciliation. Assert both the returned semantics
and absence/presence of the authorized effects.

### CLI outcome and stream matrix

The governing mapping is ADR 0007; no child exit code is passed through.

| Exit | Required example/behavior |
|---:|---|
| 0 | Successful retrieval/preview, including status of a failed Run |
| 2 | Invalid TOML, unknown key/option, or invalid typed override |
| 3 | Missing, ambiguous, or stale exact reference |
| 4 | Idempotency conflict, concurrent change, or failed precondition |
| 5 | Policy denial, missing approval, or exceeded admission limit |
| 6 | Missing/incompatible DVC, unsupported closure, or unmet capability |
| 7 | Blocking record/payload integrity mismatch |
| 8 | Storage, materialization, or finalization failure |
| 9 | Execution invocation failure, timeout, observed cancellation, or loss |
| 10 | Completed scientific/verification assertion with unsatisfied checks |
| 70 | Safely translated unexpected boundary exception |

Scientific failure at exit 10 is a complete typed outcome, not an invented error
category. Normal human results go to stdout; human errors go to stderr. JSON
results/errors each occupy one stdout document; safe diagnostics go to stderr.
Test CLI-process signal termination separately from observed execution
cancellation, as required by ADR 0007.

### Full local checks

Use a writable task-specific uv cache when needed. The standard base checks are:

```bash
uv run --locked --no-group dvc-test pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python scripts/generate_schemas.py --check
uv lock --check
git diff --check
```

Native acceptance uses the exact repository profile, not global DVC:

```bash
uv run --isolated --locked --group dvc-test python scripts/check_dvc_profile.py
uv run --isolated --locked --group dvc-test pytest
```

Tests must isolate DVC/XDG state and provide writable DVC site-cache locations.
The CLI build/install acceptance additionally uses clean temporary environments
outside the checkout, with no implicit editable import. Each implemented work
package records its observed wheel/source-archive installation evidence below;
the final WP13 acceptance repeats it for the completed researcher workflow.

### Compatibility and evidence recording

Run base CLI checks over the declared Python range where available, and native
CLI acceptance against the documented supported DVC profile. Record reference
tool versions, commands, counts/skips, duration, and distribution installation
evidence. Local reference results and configured CI are not substitutes for
observed hosted endpoint results.

MCP, scheduler, network-remote, sandbox, and broad scientific workload integration
are out of scope. State explicitly that they were not run; optional DVC tests
skipped in the base profile are not native compatibility evidence.

## Milestone acceptance checklist

- [x] Roadmap/ADR command contracts and the supported slices are reconciled.
- [x] Production composition uses real identities and public ports, not fixtures.
- [x] Portable input bindings and historical exact Specs are available/verified.
- [x] Successive parameterized DVC Runs use the proved safe baseline workflow.
- [x] Installed help and base/local commands work without DVC.
- [x] All roadmap commands dispatch through public application services.
- [x] Strict TOML and equivalent CLI overrides satisfy the reconciled frozen-plan
  parity contract without falsifying value origins.
- [x] Unknown keys and invalid combinations fail before execution effects.
- [x] Meaningful mutating commands expose tested preview/resolved-plan behavior.
- [x] Same-key cold-process replay preserves the canonical original request.
- [x] Status/query results distinguish current projections from exact snapshots.
- [x] Comparison uses verified exact attempts/manifests and payload identities.
- [x] Reproduction creates a new linked Run, never mutates the source Run.
- [x] Local promotion enforces policy/approval and protects its complete closure.
- [x] Negative scientific evidence remains visible and can be eligible for retention.
- [x] Unsupported comparison-bearing promotion fails before retention effects.
- [x] Study review assembly is clearly draft-only and cannot complete a Study.
- [x] Human/JSON streams and every applicable ADR exit status are independently tested.
- [x] The installed tiny-study workflow needs no researcher-issued DVC commands.
- [x] Focused/full tests, schema/lock freshness, Ruff, and build/install checks pass.
- [x] Documentation and CI describe observed capability and compatibility honestly.
- [x] Deferred integrations and unrun environments are explicitly recorded.

## Risks and controls

| Risk | Control |
|---|---|
| Thin CLI hides test-only composition | Public production bootstrap and installed subprocess acceptance |
| Second DVC Run silently resets user work | Capability spike, isolated baseline, unchanged-source regression tests |
| Disposable workspace loses native evidence | Durable-owner revision/cache verification after workspace loss |
| Same key generates a different UUID/time | Atomic durable delivery descriptor plus semantic-intent conflict checks |
| Current TOML substitutes for historical Specs | Exact retrieval/snapshots with digest verification and stale failures |
| Display identity mistaken for input integrity | Explicit content binding and verified exact bytes |
| Preview/approval drifts before use | Shared planning path and side-effect-boundary identity/policy rechecks |
| Native retention receipt mistaken for promotion | Typed promotion record, complete closure, fault/reload acceptance |
| Comparison peers silently omitted from retention | Explicit unsupported pre-effect gate until peer closure is accepted |
| Synthesis draft presented as scientific conclusion | Read-only inventory, explicit review status, no accepted synthesis |
| Native logs corrupt machine output | One-document JSON contract and independent subprocess stream tests |
| Optional DVC becomes required for help/local use | Lazy backend composition and base installed-distribution tests |
| Local success overstates safety/compatibility | Explicit capability limits and observed hosted evidence requirements |

## Plan preparation record

This plan was prepared from the current roadmap, accepted ADRs, M1/M2 plans,
application/port contracts, package metadata, and tiny-study acceptance code.
It adds no runtime capability. No work package is complete merely because its
design, command name, module placement, or acceptance target appears here.

Documentation-only preparation checks on 2026-09-18 passed:

- base-profile tests: 926 passed, 57 expected native-DVC skips in 39.02s;
- schema freshness, lock freshness, Ruff lint, Ruff formatting, and diff checks;
- local Markdown link resolution, ordered package numbering, and planned-status
  consistency.

The uv checks used the writable cache at
`/tmp/agentic-researcher-m2wp4-uv-cache` and isolated locked base environments.
Native-DVC, MCP, scheduler, network-remote, and additional scientific-workload
integration were not run for this planning change. No installed-CLI acceptance
is possible yet; it is exit evidence for the implementation packages above.

## WP1 verification record (2026-09-18)

Use the writable `UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache` for the
commands below; all uv execution consumes the locked isolated environment.
The DVC profile check passed: reference/latest admitted patch 3.67.1.
Focused native spike: `uv run --isolated --locked --group dvc-test pytest
tests/integration/test_dvc_workspace_spike.py -q` passed as recorded above.
Full base check:

```bash
uv run --isolated --locked --no-group dvc-test pytest -q
```

Result: **949 passed, 59 expected native-DVC skips in 75.18s**. Native full-suite
results are recorded after validation. Static checks passed:

```bash
uv run --isolated --locked --no-group dvc-test ruff check .
uv run --isolated --locked --no-group dvc-test ruff format --check .
uv run --isolated --locked --no-group dvc-test python scripts/generate_schemas.py --check
uv lock --check --offline
git diff --check
```

Local document checks verified 108 relative links across the 17 changed/new
Markdown files, all twelve roadmap commands mapped in order to stable operation
names, and WP1 complete with WP2 through WP13 still planned. A direct check of
the existing canonicalizer confirmed that bare integer/float numbers hash alike,
while the approved intent projection's scalar-type tags and supplied-field
presence distinguish them. No v1 digest semantics were changed.
CLI naming was checked with `command -v ar` and `ar --version`: `/usr/bin/ar`
is GNU Binutils 2.38. The finalized entry point uses `agentic-researcher` to
preserve this existing build tool name; the original `ar` spelling was a proposal.

Native integration here is disposable and offline. MCP, scheduler,
network-remote storage, additional scientific workloads, hosted compatibility,
and installed-CLI/distribution acceptance were not run for WP1. The profile
freshness check's PyPI request is not network-remote scientific acceptance.

## WP2 verification record (2026-09-19)

WP2 adds 34 strict public schema roots: all request/result models in the command
matrix, exact `EvidenceSelection`, regular-file content/binding contracts,
historical Spec snapshots, and explicit v2 Study/Experiment/RunPlan/Run models.
The version dispatchers retain v1 models and fixtures without rewriting them.
The implementation and current limits are documented in
[application-boundary-models.md](../application-boundary-models.md).

Focused acceptance:

```bash
uv run --isolated --locked --no-group dvc-test pytest \
  tests/unit/test_m3_contracts.py \
  tests/unit/test_m3_exact_sources.py \
  tests/unit/test_configuration_resolution.py \
  tests/unit/test_schema_registry.py \
  tests/unit/test_package_layout.py -q
```

Result: **306 passed in 4.87s**. This includes strict round trips, unknown and
unsupported versions, scalar-kind and supplied-field intent, explicit v1/v2
migration fixtures, actual file hashing/size checks, descriptive-identity
refusal, exact selection/reproduction graph validation, immutable historical
reads after checkout deletion, occupied-revision conflicts, concurrent snapshot
creation, source drift during snapshot publication, v2 record reload and import
boundaries.

The full locked base profile and a focused locked native-DVC compatibility case
passed:

```bash
uv run --isolated --locked --no-group dvc-test pytest -q
uv run --isolated --locked --group dvc-test pytest \
  'tests/e2e/test_tiny_study_dvc.py::test_execution_cold_reload_redelivery_and_conflict[mesh-convergence-succeeded-True-False]' -q
```

Results: **1154 passed, 59 expected native-DVC skips in 60.29s** and **1 native
DVC case passed in 60.27s**. The final static checks used the same locked base
profile for Ruff lint/format and schema freshness, plus offline lock and diff
checks. MCP, scheduler, network-remote, additional scientific-workload,
installed-CLI and full native-DVC-suite acceptance were not run. At the WP2
checkpoint, later work packages still owned production composition, workspace
execution, facade/query services, durable delivery, CLI handlers and operation
orchestration; the WP3 record below supersedes the production-composition part
of that statement.

## WP3 verification record (2026-09-21)

WP3 adds the production composition root in `agentic_researcher.bootstrap`, a
real direct-argv planning identity resolver, declared DVC-input verification,
Project-UID-scoped durable record/operation owners, and bounded framework-owned
inspection diagnostics. Project and explicit Site selection are pinned once;
executable admission is exact and DVC never falls back to ambient `PATH`.
The implementation and its public library shape are documented in
[production-bootstrap.md](../production-bootstrap.md).

The production local acceptance constructs a disposable Git Project without
any `tests/` import, executes the controlled process-failure Experiment through
the composed application service, and verifies durable Run and historical Spec
records. It also covers invalid explicit Site selection, Project drift, stale
executable identity, missing v2 input binding, unsafe/symlinked owners, and
absence of DVC fallback before effects. Focused result: **6 passed**.

The locked native-DVC case migrates the disposable fixture to an explicit v2
dataset binding and proves that production composition derives the DVC payload
and pointer paths, admits the exact executable, resolves the concrete stage,
and verifies the exact input bytes without creating framework result or scratch
roots. Result: **1 passed** with DVC 3.67.1. At the WP3 checkpoint production
DVC execution remained fail-closed before application writes; the WP4 record
below supersedes that temporary boundary.

The full locked base profile passed with **1160 passed and 60 expected native-
DVC skips**. Ruff lint/format, schema freshness, offline lock freshness, and
diff checks passed. The optional native-DVC integration above was run; the full
native-DVC suite, MCP, schedulers, network remotes, hosted compatibility,
additional scientific workloads, and installed-CLI acceptance were not run.

## WP4 verification record (2026-09-21)

WP4 implements the accepted independent-checkout workflow behind the typed
`ExecutionWorkspaceAllocatorPort`. A trusted Site binding pins distinct
allocation and local object-remote roots. Each attempt uses a private
`git clone --no-hardlinks` detached at the frozen baseline, copy-mode DVC
materialization, explicit input pull, and the existing exact DVC executor. The
workflow journals allocation, submission, native transfer, outcome, and narrow
release boundaries.

Successful execution pushes the explicit stage and input objects to the bound
remote, verifies every declared output by durable read-back, and transfers the
exact version-scoped native experiment ref/commit into the Project's Git owner.
Artifact finalization can therefore register exact revision-bound bytes after
the disposable checkout is removed. Missing cache bytes fall back only to the
explicit bound local remote; corrupt cache bytes remain integrity failures.

The production native-DVC acceptance executes two parameterized Runs at 0.1
and 0.05 through `ProductionBootstrap`, verifies unchanged source parameter,
lock, and program bytes, injects and preserves an unrelated tracked researcher
edit after baseline admission, confirms both allocations are removed, compares
the exact attempts, then opens a fresh composition and reloads the same durable
comparison after workspace loss. Result: **1 passed in 77.27s** with DVC
3.67.1.

Focused unit and contract coverage for closed DVC commands, admission,
planning, execution, artifact finalization, bootstrap, Site bindings, package
boundaries, independent allocation, symlink refusal, conflicting ownership,
and exact cleanup passed with **134 passed and 1 expected native skip in
11.07s**. Existing native execution, workspace-spike, and retention regressions
passed with **18 passed in 443.21s**.

The full locked base profile passed with **1164 passed and 60 expected
native-DVC skips in 51.64s**. Ruff lint/format, generated-schema freshness,
offline lock freshness, and diff checks passed. The focused native suites above
were run; the full native-DVC suite, MCP, schedulers, network remotes, hosted
compatibility, additional scientific workloads, and installed-CLI acceptance
were not run.

## WP6 verification record (2026-09-22)

WP6 adds a backend-independent durable delivery port, an atomic filesystem
owner below `results/operations/<project-uid>/deliveries`, and the public
`RunSubmissionService` exposed by production composition. The service persists
the canonical `request-intent-v1` projection, exact resolved targets, and the
original UUID/time-bearing `RunRequest` before handing off to the existing
checkpointed executor. A replay compares semantic intent, uses that original
request, exact-verifies completed evidence, and then verifies the stored public
result; it does not re-resolve a completed current selector.

Planning preview remains outside the delivery lock and reports approval state,
capability limits, source traces, and delivery/snapshot/record/execution effects.
Production composition rejects pre-submit Experiment drift before creating the
descriptor. Typed explicit overrides that equal TOML configuration retain equal
resolved scientific values while their `ValueOrigin` records remain distinct.

Focused acceptance:

```bash
uv run --locked pytest \
  tests/unit/test_m3_contracts.py \
  tests/unit/test_m3_delivery.py \
  tests/unit/test_m3_discovery.py \
  tests/unit/test_m3_bootstrap.py -q
```

Result: **165 passed in 4.94s**. This includes atomic create/complete/readback,
corrupt-payload detection, lock contention, changed actor/target/parameter/seed/
resource conflicts, independent-process replay with stable Run/attempt/manifest
inventory, `.research/` loss, changed current source after completion, visible
approval requirements, read-only preview, and pre-effect source-drift refusal.

The final full locked profile passed with **1236 passed in 847.43s**. Its active
DVC executable was 3.67.1; the isolated locked profile check confirmed both the
reference and newest admitted patch as 3.67.1. Ruff lint and format,
generated-schema freshness after generation, offline lock freshness, and diff
checks passed. MCP, schedulers, network remotes, hosted compatibility,
additional scientific workloads, and installed-CLI/distribution acceptance were
not run; the installed command remains WP7.

## WP7 verification record (2026-09-22)

WP7 installs `agentic-researcher` through package metadata and adds the
standard-library parser, thin facade dispatcher, human/JSON renderers, and one
outer exception boundary. The grammar covers all twelve accepted operations.
Production dispatch is deliberately limited to the read-only WP7 slice through
Experiment planning; WP8-WP12 operations return a typed
`capability.unavailable` error rather than reaching an adapter or implying a
later capability.

The parser preserves omitted fields and Boolean/integer/float/string TOML scalar
kinds, requires quoted string literals, and rejects duplicates, arrays, tables,
non-finite values, and invalid option combinations before dispatch. Strict JSON
reference inputs are confined to the invocation directory. Human results and
errors use stdout and stderr respectively; JSON success and error paths emit one
public stdout document. Source-trace rendering preserves the selected origins
reported by the shared planner.

Focused acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp7-uv-cache \
  uv run --locked pytest \
  tests/unit/test_m3_cli.py \
  tests/integration/test_m3_cli_subprocess.py \
  tests/unit/test_m3_bootstrap.py \
  tests/unit/test_package_layout.py \
  tests/unit/test_project_metadata.py -q
```

Result: **34 passed in 7.34s**. This covers every command grammar, current and
exact selectors, scalar typing/presence, public-facade dispatch, adapter-import
boundaries, production planning/source traces, parser and capability errors,
stream placement, exit classification, and one-document JSON output.

`uv 0.12.10` built both `agentic_researcher-0.1.0-py3-none-any.whl` and
`agentic_researcher-0.1.0.tar.gz` into a temporary artifact directory. Each was
installed into a separate fresh virtual environment. From `/tmp`, both installed
commands returned `agentic-researcher --help` successfully and exposed all four
command nouns. The wheel environment completed JSON `project inspect`, and the
source-archive environment completed JSON `experiment validate`, against the
tiny-study fixture from `/tmp`. Both environments independently reported
`importlib.util.find_spec("dvc") is None`. The wheel install populated the
task-specific package cache; the source-archive install then succeeded offline
from that cache. Neither installation used an editable checkout.

The full locked profile passed with **1253 passed in 788.35s** under CPython
3.11.16 and DVC 3.67.1. Ruff lint and format, generated-schema freshness, lock
freshness, and diff checks passed. MCP, schedulers, network remotes, hosted
Python/DVC compatibility, and additional scientific workloads were not run.
WP8-WP12 production operations and the complete installed tiny-study workflow
remain explicitly deferred; WP13 will repeat distribution acceptance across the
fully wired command set.

## WP8 verification record (2026-09-22)

WP8 wires installed `run submit` and `run status` commands through the public
application facade. Submission composes the selected local or DVC runtime,
waits for finalization and verification, and returns exact Run, attempt, and
manifest references. Status stays observational. A first foreground SIGINT is
translated into the executor's cancellation port so the attempt is finalized;
a second SIGINT retains immediate host-interruption behavior. Same-key
cold-process redelivery reuses the durable request and result without creating a
second attempt.

The installed-process acceptance covers preview with no effects, success,
scientifically unsatisfied validation, process failure, timeout, cancellation,
current and exact status selection, cold replay, and required-but-unavailable
sandbox admission. Existing orchestration tests retain the injected interrupted
finalization and running-attempt recovery evidence, including no second child.
The DVC integration test submits and queries status through the installed
command and the isolated production workspace. During wiring, v2 Experiment
selection exposed and fixed two application-boundary defects: `RunRequest`
keeps its own v1 schema contract, and a scientifically unsatisfied but fully
verified Run preserves its `verified` lifecycle state while returning exit 10.

Focused local acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp8-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp8-dvc-site \
  uv run --locked pytest \
  tests/unit/test_m3_cli.py \
  tests/unit/test_m3_bootstrap.py \
  tests/unit/test_m3_delivery.py \
  tests/unit/test_m3_discovery.py \
  tests/unit/test_run_orchestration.py \
  tests/unit/test_local_executor.py \
  tests/integration/test_m3_cli_subprocess.py -q
```

Result: **71 passed in 47.34s**. After the final production-operation naming and
typing cleanup, the directly affected CLI/bootstrap/package-boundary subset
passed with **36 passed in 19.36s**.

Native-DVC installed-command acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp8-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp8-dvc-site \
  uv run --isolated --locked --group dvc-test \
  pytest tests/integration/test_m3_bootstrap_dvc.py -q
```

Result: **1 passed in 171.39s**. The final full locked DVC profile passed with
**1259 passed in 1343.78s (0:22:23)**. Ruff lint and format, generated-schema
freshness, lock freshness, and diff checks passed. MCP, schedulers, network
remotes, hosted Python/DVC compatibility, and additional scientific workloads
were not run. Comparison, reproduction, promotion, and synthesis remain WP9-WP12.

## WP9 verification record (2026-09-22)

WP9 wires installed `run compare` preview and execution through the public
application facade for exact local and DVC evidence selections. The delivery
service verifies both immutable evidence graphs, finalized successful attempts,
artifact payloads, and re-evaluated scientific checks before admitting a new
descriptor. It persists the semantic request, one immutable Comparison, two
successor manifests, and the exact public result. Same-key replay re-verifies
the selected evidence and returns the stored result; changed intent conflicts
before another native query or publication.

The DVC adapter now exposes a typed exact artifact-locator projection instead of
requiring cross-adapter access to private state. DVC comparison retains its
exact-revision native parameter/metric projections. Direct-argv comparison uses
the same verified artifact and validation path while reporting native projection
as unavailable, never as zero or an invented pass. Preview reports exact and
native readiness plus proposed delivery/record effects without creating either.

Focused local/application/CLI acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp9-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp9-dvc-site \
  uv run --locked pytest \
  tests/unit/test_m3_comparison_delivery.py \
  tests/unit/test_run_comparison.py \
  tests/unit/test_m3_contracts.py \
  tests/unit/test_m3_cli.py \
  tests/unit/test_m3_bootstrap.py \
  tests/unit/test_package_layout.py \
  tests/integration/test_m3_cli_subprocess.py -q
```

Result: **214 passed in 33.10s**. This includes read-only preview, both
successor manifests, cold service replay, changed-intent conflict before another
query, exact-payload failure before delivery creation, installed local
comparison, and typed native-query unavailability.

Native-DVC comparison acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp9-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp9-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/integration/test_m3_bootstrap_dvc.py \
  tests/integration/test_dvc_comparison.py -q
```

Result: **4 passed in 278.53s (0:04:38)** with DVC 3.67.1. The installed
command compares exact attempts after the mutable source parameter file changes,
reports native readiness, publishes once, replays exactly, and rejects a changed
actor on the occupied delivery key.

The final full locked DVC profile passed with **1265 passed in 1452.21s
(0:24:12)**. Ruff lint and format, generated-schema freshness, offline lock
freshness, and diff checks passed. MCP, schedulers, network remotes, hosted
Python/DVC compatibility, and additional scientific workloads were not run.
At this WP9 checkpoint, reproduction, promotion, and synthesis remained
WP10-WP12.

## WP10 verification record (2026-09-23)

WP10 wires installed `run reproduce` preview and execution through the public
application facade for an exact successful source Run, manifest, and finalized
attempt. The application service verifies the complete immutable source graph,
artifact payloads, and all three historical Spec snapshots before deriving a
new internal request. It requires the prepared Project, Study, Experiment,
inputs, code, executable, dependencies, scientific values, resources, outputs,
and validation checks to match; it performs no checkout, environment rebuild,
or scientific override.

Execution freezes a distinct `RunV2` with the exact `reproduction_source`, uses
the ordinary local or isolated-DVC runtime, and compares successful reproduced
evidence with the source. Semantic delivery and derived child keys make Run,
attempt, manifest, artifact, and Comparison publication replay-safe. Preview is
read-only. Missing historical Specs or input bytes, prepared-code drift, and
Site-profile drift fail before launch. Runtime-environment drift is blocked by
default; the explicit opt-in records the observed change in the result and
Comparison. A reproduced scientific failure remains exit 10 rather than being
presented as success.

Focused local reproduction acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp10-uv-cache \
  uv run --locked pytest tests/unit/test_m3_bootstrap.py -k reproduc -q
```

Result: **7 passed, 15 deselected in 31.30s**. These cases cover successful
reproduction, exact replay and changed-intent conflict, scientific failure,
missing historical Spec, missing exact input, code/Site-profile mismatch,
environment-change rejection/approval, immutable source bytes, and no duplicate
Run.

Native-DVC installed reproduction acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp10-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp10-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/integration/test_m3_bootstrap_dvc.py -q
```

Result: **1 passed in 206.46s (0:03:26)**. The installed command previews and
executes from exact DVC evidence, creates a distinct linked Run and source
Comparison, replays without duplicates, leaves the source Run unchanged, and
releases its isolated allocation.

The locked profile check admitted DVC **3.67.1**, and the final isolated full
profile passed with **1272 passed in 2228.49s (0:37:08)**. Ruff lint and format,
generated-schema freshness, offline lock freshness, and diff checks passed.
MCP, schedulers, network remotes, hosted Python/DVC compatibility, and additional
scientific workloads were not run. At this WP10 checkpoint, promotion and
synthesis remained WP11-WP12.

## WP11 verification record (2026-09-23)

WP11 wires installed `run promote` preview and execution through the public
application facade. Promotion accepts an exact verified Run, manifest, and
successful finalized attempt; re-verifies the immutable evidence graph,
artifact payloads, scientific checks, and all three historical Spec snapshots;
and evaluates the current Project and Site policy before creating effects.
Preview is read-only and returns the exact proposed protection plan plus its
approval digest. Execution requires that digest, records the actor, time,
rationale, intended use, validation summary, governing Project, effective
policy decision, and pre-promotion Run lifecycle, protects the complete closure,
then appends `promoted` to the Run lifecycle.

The local protection adapter verifies durable output artifacts and persists
frozen input artifacts only after approval. The DVC composition additionally
creates a deterministic protected Git ref for the exact attempt revision and
verifies the ref and protected artifact roots from a fresh process. Same-intent
cold replay re-verifies the closure and returns the exact stored Promotion;
changed selections conflict before a second protection action. Denials,
scientifically unsatisfied Runs, stale approval digests, missing historical
Specs, and payload drift fail before promotion effects.

Focused installed-command acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp11-uv-cache \
  uv run --isolated --locked --group dvc-test pytest \
  tests/unit/test_m3_bootstrap.py -k promot -q
```

Result: **11 passed, 22 deselected in 28.30s**. These cases include missing
historical Specs, inputs, artifacts, and validation records; process-failed
evidence is rejected before promotion effects. The shared exact-selection guard
also proves that an active attempt cannot become a citable exact reference
(**1 passed in 0.47s**).

Native-DVC promotion and retention acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp11-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp11-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/integration/test_promotion.py \
  tests/integration/test_dvc_retention.py -q
```

Result: **4 passed in 136.14s (0:02:16)**. This covers protected-ref creation,
an injected interruption after native-root creation, fresh-process recovery and
replay, exact input and output artifact protection, and the existing
retention-root behavior after the Run lifecycle advances. The final full locked
DVC profile passed with **1289 passed in 1960.04s (0:32:40)**. An earlier run
exposed a test-only `/proc` disappearance race in executor cleanup; the
assertion now treats an already-exited child as success, and both timeout and
cancellation variants pass in the final profile.

Ruff lint and format, generated-schema freshness, offline lock freshness, and
diff checks passed. MCP, schedulers, network remotes, hosted Python/DVC
compatibility, and additional scientific workloads were not run. Promotion
supersession, removal, garbage collection, and external publication are outside
WP11; synthesis remains WP12.

## WP12 verification record (2026-09-23)

WP12 wires installed `study synthesize` through the public application facade
to a read-only review service. The command accepts one exact Study reference,
explicit exact Run/manifest/finalized-attempt selections, and reasoned
exclusions. It reloads validation, comparison, artifact, and predecessor
records; verifies payloads through the available exact owner; and returns a
typed inventory of requirement associations, candidate positive or negative
outcomes, missing/unavailable members, exclusions, and limitations.

Candidate associations remain deliberately conservative. Recorded failed
scientific findings remain visible even when other checks passed, while a
passing process or unreviewed metric never becomes accepted scientific support.
Narrative support/rejection predicates are surfaced for researcher review, not
evaluated. The service creates no accepted `StudySynthesis`, lifecycle event,
retention root, Git edit, or other durable effect. Installed human output and
JSON both state the draft boundary, and command help directs accepted synthesis
and the full claim-evidence workflow to roadmap milestone 8.

Focused exact-boundary and installed-command acceptance:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp11-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp12-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/unit/test_study_review.py \
  tests/unit/test_m3_bootstrap.py::test_installed_cli_assembles_read_only_mixed_study_review_draft \
  -q
```

Result: **3 passed in 10.32s**. The installed process preserves exact positive,
negative, missing, and reasoned-excluded evidence in human and JSON output,
leaves generated bytes and Git status unchanged, and creates no synthesis
record. Service tests reject cross-Study and digest-stale selections.

The locked DVC reference check admitted DVC **3.67.1**, and the full isolated
profile passed with **1292 passed in 2449.27s (0:40:49)**. Repository-wide Ruff
lint and format, generated-schema freshness, lock freshness, and diff checks
passed. MCP, schedulers, network remotes, hosted Python/DVC compatibility, and
additional scientific workloads were not run. Accepted synthesis, full claim
disposition, retention from synthesis, and Study completion remain roadmap
milestone 8; WP13 remains for installed-distribution end-to-end closure.

## WP13 verification record (2026-09-24)

WP13 adds one provisioned clean-clone researcher workflow in
`tests/e2e/test_tiny_study_cli.py`. Fixture setup creates the disposable
Git/DVC repository and local remote, upgrades the copied Specs to the v2 exact
input-binding revision, and materializes that input through the framework port;
every researcher step after this declared setup boundary is a separate installed
`agentic-researcher` process. The workflow covers human and JSON inspection,
strict validation, source-traced planning, parser-level pre-effect rejection,
preview and execution of two parameterized Runs, cold replay, current and exact
status, exact comparison, linked reproduction, plan-bound native promotion,
Study evidence query, and draft-only review assembly. It issues no researcher
DVC command, does not restore or reset source files, releases every allocation,
leaves Git clean, and creates no accepted `StudySynthesis`.

This acceptance proves the bounded command sequence for a provisioned Project.
It does not claim that the historical multi-milestone source fixture is a
checkout-to-run CLI tutorial or that M3 added a public data-materialization
command.

Focused installed-command and stream/status acceptance passed:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp13-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest \
  tests/unit/test_m3_cli.py \
  tests/unit/test_project_metadata.py \
  tests/unit/test_package_layout.py \
  tests/unit/test_schema_registry.py \
  tests/integration/test_m3_cli_subprocess.py -q
```

Result: **174 passed in 4.63s**. `test_m3_cli.py` independently covers every
ADR 0007 framework-error category and both completed nonzero outcome statuses
in human and JSON modes. The clean installed DVC workflow passed with **1 passed
in 193.93s (0:03:13)**. The existing controlled process/scientific failures,
timeouts, cancellation, exact recovery, and no-rerun cases remain covered by
the full suite rather than being replaced by the successful researcher path.

The base profile passed with **1255 passed and 62 expected native-DVC skips in
131.18s (0:02:11)**. The final full locked DVC profile passed with **1317
passed in 1880.68s (0:31:20)** under CPython **3.11.16**. The live profile
freshness check confirmed locked/reference DVC **3.67.1** and newest admitted
patch **3.67.1**.

`scripts/check_distribution.py` verifies the wheel and source archive in two
fresh temporary environments outside the checkout. Each artifact installs from
its published metadata, imports without an editable source path, leaves DVC
absent, exposes installed help, performs read-only JSON Project inspection, and
renders the same **56** public schemas as the committed registry. The check
prints each artifact's exact SHA-256 for retained build evidence. The local
Markdown checker resolves repository-local links offline. CI now repeats the
distribution/link checks, uploads both artifacts, keeps the base Python
3.11-3.14 matrix, and runs native DVC at its configured 3.11 and 3.14 endpoints.

Repository-wide Ruff lint and format, generated-schema freshness, lock
freshness, Markdown links, YAML parsing, and diff checks passed. Hosted CI was
not run from this checkout; its configured matrix is not recorded as an
observed hosted pass. MCP, schedulers, network remotes, resource sandboxing,
additional scientific workloads, accepted synthesis/claim disposition,
external publication, and later retention/garbage-collection capabilities were
not run or implemented and remain explicitly deferred.

## Post-closure Site-discovery alignment record (2026-09-24)

The production bootstrap now implements ADR 0009's exact precedence: an explicit
bootstrap selection, `AGENTIC_RESEARCHER_SITE_CONFIG`, the conventional per-user
Site file, then an absent profile. Explicit and environment selections never
fall back after an error, and a relative `XDG_CONFIG_HOME` is rejected rather
than made current-directory dependent. The accepted ADR, command contract,
production guide, CLI help, roadmap summaries, schema/test guides, and
provisioned tiny-study acceptance wording were synchronized with implemented
capability. The Site provenance fixture now binds the normative
`site-provenance-v1` vector to the implemented strict v1 model; the unchanged
bytes and digest for the earlier proposed external-root/credential shape remain
as an explicitly historical canonicalization-compatibility vector. The domain
projection emits JSON arrays rather than Python tuples, as required by its
I-JSON contract.

Focused configuration/bootstrap/CLI verification passed with **89 tests** before
the final relative-XDG guard; the complete configuration/bootstrap modules then
passed with **51 tests**. The Site projection and canonicalization checks passed
with **26 tests**. The final base profile passed with **1261 tests and 62
expected native-DVC skips in 143.62s (0:02:23)**. Repository-wide Ruff lint and
format, generated-schema freshness, lock freshness, all **161** repository-local
Markdown links, and `git diff --check` passed. Both documented full SiteProfile
TOML examples validated against the public v1 model. Native-DVC tests were not
rerun for this bootstrap-selection/documentation correction; WP13's recorded
locked DVC evidence remains the latest native result.

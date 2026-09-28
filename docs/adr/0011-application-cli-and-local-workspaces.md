# ADR 0011: Application commands, delivery identity, and local workspaces

- Status: accepted
- Date: 2026-09-18
- Amended: 2026-09-24 (roadmap renumbering after insertion of researcher
  onboarding and provisioning; command semantics unchanged)
- Scope: implementation M3 / roadmap milestone 4, application API and CLI

## Context

The library walking skeleton and narrow DVC adapter are locally accepted.
They do not supply production composition, researcher commands, historical
Spec availability, reproduction linkage, or framework promotion orchestration.
Exposing test composition through a CLI would leave ownership and policy gaps.
In particular, repeated DVC executions currently need test-owned restoration
of parameter and lock bytes. A public workflow must preserve researcher files.

The [M3 plan](../implementation_plans/M3_PLAN.md) requires these decisions
before implementation. This ADR supplements ADRs 0002 through 0007 and 0009;
their exact references, single-owner rule, digests, confinement, scientific
failure distinctions, and error mappings continue to govern. Acceptance of this
ADR establishes contracts; it does not establish implementation of commands
or new schema versions.

## Decision

### One application facade and bounded command set

The installed command will be `agentic-researcher`, matching the package name.
Checkout verification found `/usr/bin/ar` supplied by GNU Binutils 2.38; the
proposed short name would shadow that scientific-build tool in an activated
environment. Its twelve milestone operations and typed
boundary requirements are specified in the normative
[command/service matrix](../application-command-contracts.md). The public
`ResearchApplication` facade belongs in `application/` and delegates to
configuration/planning, queries, delivery, execution, comparison, reproduction,
promotion, and review services. Reuse `RunConfigurationService`,
`RunApplication`, `RunComparisonApplication`, and existing ports; do not reimplement
their resolution, lifecycle, execution, validation, or recovery algorithms.
Production bootstrap belongs outside domain/application and interfaces.
CLI handlers only parse strict input, dispatch, and render typed results/errors.
They neither select owners nor enforce policy independently of services.

The matrix names future request/result contracts; WP2 implements and registers
appropriate public schema roots. Internal handles, prepared plans, path
capabilities, repositories, and live adapters are never serialized. CLI and
later MCP must call the same facade; MCP dependencies and handlers remain
deferred. Other operations in `INTENT.md` are later capabilities, not additional
commands implied by this milestone.

### Synchronous submission and cancellation

`run submit` and `run reproduce` wait for bounded local terminal execution and
finalization. There is no background mode, queue, durable job handle, or success
reported merely because a PID was obtained. Results carry exact Run, finalized
attempt, manifest, validation summary, and execution outcome. Submission failure,
timeout, observed cancellation/loss, and process failure use exit 9; completed
execution with unsatisfied declared checks uses exit 10. These terminal facts
may be typed results rather than `FrameworkError`s (ADR 0007).

The foreground cancellation hook requests termination through the admitted
executor's existing bounded terminate/kill and reconciliation path. An observed
cancellation is recorded and finalized where possible. CLI-process termination
can instead produce the host's signal status and leave an interrupted delivery;
it is not proof of recorded cancellation or successful finalization. Same-key
redelivery reconciles it before launch. Cross-process `run cancel`, background
monitoring, and retries as public commands are deferred; `run status` is read-only
and reports available current lifecycle facts and exact finalized snapshots.

### Semantic intent and durable delivery identity

For each mutating operation, a delivery descriptor is scoped by Project UID,
stable operation name, and caller idempotency key. It lives in the configured
durable generated-record owner, together with authoritative recovery checkpoints
and exact result references. `.research/` may cache or lock that state but cannot
be its sole owner. Descriptors are versioned generated operational records, not
scientific evidence or retention roots by themselves.

The versioned `request-intent-v1` projection includes the operation, actor,
caller target selector, all explicitly supplied typed scientific selections
(parameters, seeds, resources), reproduction/evidence selections when applicable,
and promotion rationale, intended use, and approved plan digest when applicable.
It preserves omission and scalar types. Named selections are normalized by
unique member ID; ordered scientific arrays retain their order. Intent includes
every semantic option, including dirty-state opt-in. It excludes generated
request UUID/time, correlation IDs, idempotency key, host roots, rendering flags,
preview mode, and source-trace display options. Hash it with `ar-jcs-v1`.
The projection includes a sorted `supplied_fields` list of canonical caller
field paths (including nested resource members) to distinguish omission from
an explicit equal default. Scientific scalar selections are tagged as
`{"type": "integer", "value": 1}` or `{"type": "float", "value": 1.0}`,
and correspondingly `boolean`/`string`; RFC 8785 alone serializes `1` and `1.0`
identically. These tags/presence belong to this named intent projection, not
to a change in existing v1 record digests or the generic canonicalizer.

Store both caller selectors and their resolved exact targets. A scoped human
selector is not re-resolved during completed replay: changes to current files
do not alter that delivery's frozen target. Changing a supplied exact selector
is different intent. New operations resolve human selectors uniquely before
reservation; unresolved/ambiguous input cannot launch or reserve a Run.

Atomic create/read/compare under the existing operation ownership mechanism
persists the original full canonical request, UUID, UTC timestamp, intent
projection/digest, resolved targets, and owner binding before execution effects.
Persist the full typed request in schema-valid JSON that round-trips its scalar
kinds (for example, `1.0` remains a float), together with its canonical digest;
decoding JCS digest bytes alone is not a type-preserving request-storage format.
Same-key matching intent reuses that exact full request. Different intent is
`conflict.idempotency`; live competing ownership is a retryable conflict.
Cold-process completed replay reloads and verifies exact evidence before reading
current Specs or admitting a new execution. Missing/corrupt stored results fail
with reference/storage/integrity semantics; they do not authorize another Run.
Interrupted operations reconcile recorded effects without speculative relaunch.

### TOML and CLI equivalence

Equivalent TOML selections and CLI overrides resolve to equal scientific values:
parameters (including scalar type), exact inputs, determinism/seeds, execution,
scientifically relevant resources, code/dependency/environment identities,
expected outputs, and checks. Omission remains distinct from explicitly supplied
defaults. Both surfaces use the same strict semantic validators and precedence.

`value_origins`, request UUID/time, plan/Run IDs, freeze time, delivery facts,
and exact Spec references when file contents differ may differ. Preserve and
test those differences; do not claim equal full Run or provenance-bearing plan
digests. The roadmap's former "same frozen plan" criterion means scientific
resolution parity under these conditions, not equality of complete records.

### Portable bindings and historical exact sources

WP2 introduces a versioned, closed input-binding contract on dataset/input
declarations: exact scoped member, portable logical path, configured owning
backend, expected raw-octet SHA-256 and byte size, and a discriminated adapter
locator where needed. A DVC locator explicitly names its Git-owned pointer or
lock path and selected member; a file locator identifies the logical file.
Backend locators remain an explicit adapter binding extension behind ports,
never a guessed `.dvc` suffix or an untyped dictionary. Freeze and verify actual
bytes and binding identities. Descriptive `identity`/`expected_identity` strings
remain descriptive unless an explicit supported content contract verifies them.
The initial supported slice is regular files; directory/generated/remote-URI
bindings require a separately implemented identity contract or fail explicitly.

Changed declaration shapes require explicit schema-version/revision changes
and migration fixtures in WP2. Preserve reading existing v1 records; do not
silently reinterpret their descriptive strings or rewrite TOML. Legacy requests
without an executable binding can be inspected and report a readiness gap;
execution fails before effects. WP2 must extend the existing version-dispatch
and registry deliberately rather than change a v1 digest's meaning.

Git continues to own editable Specs. Before freeze, persist verified immutable
semantic snapshots of the selected Project/Study/Experiment under their exact
references in the durable owner, with source provenance. Exact historical reads
may also read a pinned Git commit/path and verify the same canonical digest.
These are immutable replicas of Git-owned revisions, never a second editable
configuration source. Different bytes/digests under an occupied Spec identity
are integrity conflicts. Snapshots survive source edits and scratch loss and
are included in reproduction/promotion closure. Missing history is an explicit
reference/storage failure; current TOML cannot substitute for an older revision.

### A new reproduction Run with an immutable source link

WP2 versions Run/RunPlan contracts to carry an optional `reproduction_source`
containing exact source Run, manifest, and finalized succeeded attempt references.
Freeze carries this link unchanged into the new Run and validates common
Project/Study/Experiment ancestry and manifest membership. Existing v1 Runs
remain readable and are not modified; linked reproduction writes the new version.

Reproduction derives scientific values, checks, and exact Specs/inputs from
verified source evidence. It always creates a distinct Run; retry creates an
attempt of the same Run and is a different operation. Same-key reproduction
replays that new Run. No scientific overrides or validation relaxation are
allowed. It reports requested and observed identity matches and comparison with
the source. An explicit typed opt-in may permit an observed environment change,
which is frozen and disclosed; unavailable inputs, code mismatch, or unenforceable
policy requirements cannot be waived. No automatic change to the researcher's
source checkout, environment build, or claim of bitwise reproduction is implied.

### Operator-approved local promotion

The supported promotion slice is local retention of an exact execution-only
manifest under ADR 0005, including negative scientific checks. Require a
`VERIFIED` Run, finalized `SUCCEEDED` source attempt, recorded required checks
(with reasons for unavailable outcomes), exact historical Specs, verified full
protected closure, current effective Project/Site policy, and explicit operator
decision. Active/process-failed attempts are ineligible. Comparison-bearing
selected manifests fail `capability.unsupported` before any retention effect
until peer closure is implemented; an older execution-only selection protects
only its declared closure and never implicitly includes a later Comparison.

Preview returns a canonical promotion-plan digest over exact selections,
complete records/payload identities and owners, validation summary, proposed
effects/destinations, effective policy, actor, rationale, and intended use.
The operator reviews that plan, then explicitly supplies its digest through
`--approve-plan sha256:...` on execution. No implicit prompt/affirmative default
or actor string is approval. The service records the supplied decision and
recomputes/rechecks the plan before effects; changed plan requires fresh approval.
Denial wins over approval. This is an explicit local operator assertion, not
authentication or an autonomous-controller approval token. Untrusted automation
must not gain authority by passing this flag; autonomous approval infrastructure
remains roadmap milestone 9.

Allocate the promotion ID and journal the exact authorized plan before native
root creation. Reconcile protected payload materialization, native refs/receipts,
immutable promotion record, and lifecycle event across partial failures. Return
success only after the entire declared local closure verifies through its owners.
Same-key replay verifies the existing selection; conflicting refs/records are
never forced. A different effective selection requires explicit supersession,
which this slice does not implement. Publication, remote durability, deletion,
GC, and supersession remain deferred.

### Read-only Study review draft

`study synthesize` assembles a typed review draft from an exact StudySpec and
explicit evidence selections. Include positive, negative, missing/unavailable,
and excluded evidence with exact origins, declared associations, reasons, and
limitations. Candidate support/conflict is for researcher review; a passing
process/check does not accept a claim. Optional Markdown rendering is output,
not a Git-owned draft-file edit. The operation creates no `StudySynthesis`,
retention root, accepted claim disposition, lifecycle transition, or completed
Study. Those remain roadmap milestone 8.

### Isolated execution checkouts and declared durable owners

Select fresh independent Git checkouts per attempt, proved by the
[native capability spike](../dvc-workspace-spike.md). Linked worktrees are not
admitted by this decision: a successful `dvc root` probe is insufficient.
Each fresh checkout is detached at the admitted exact clean baseline with the
same Project UID and exact Spec digests. Dirty execution isolation is unsupported
initially; unrelated user edits are preserved, but do not become execution input.
If requested sources differ from the pinned baseline, fail before launch and
require an explicit new committed baseline. Never silently discard user edits.

The trusted bootstrap pins the user Project root, framework-owned allocation
root, execution root, durable native Git owner, local DVC object storage/remote,
and generated-record/artifact owners. Execution paths resolve under the fresh
execution root; durable records and artifact locators resolve through their
declared owners. These are replicas of one Project, not new Projects. Record
physical root/transfer facts on the attempt; they do not replace portable
scientific identities. Explicit workspace capability/binding ports in WP2/WP4
extend ADR 0006's root model for these framework-managed replica allocations.
Only trusted bootstrap can bind them; a scientific request cannot choose a host
path or grant write permission to the user's source tree.

Use `git clone --no-hardlinks` without shared object alternates, then detach the
new allocation at the pinned baseline. Configure only allocation-local DVC
bindings to an admitted owner cache and `cache.type=copy`. Push required native
file objects to the bound local durable object storage and verify them. Transfer
only the selected exact experiment ref/commit to the durable native Git owner
without replacement of a differing occupied ref (including fast-forward);
verify Project namespace, baseline parent, commit,
pointer/lock identities, and payload SHA-256. Native ref layout is adapter-owned,
version-probed locator grammar, not a scientific identity.

Owner cache is a rebuildable materialization, not by itself a durability promise.
Native Git objects/refs, backend objects, Specs, evidence, and delivery/recovery
records must remain available after execution allocation and `.research/` loss.
Ordinary evidence transfer creates an availability ref, not framework promotion;
promotion creates the separate approved retention root and complete closure.
Finalize only after transfer and exact owner read-back. Interrupted transfer
reconciles known effects and retains the allocation until durable verification;
missing objects never count as successful finalization. No production cleanup
is introduced by WP1.

Preview discloses allocations, cache/backend writes, parameter/lock effects
within execution roots, exact native transfers, and record/payload writes.
Production admission rejects unsupported isolation, dirty/source drift, unsafe
or overlapping roots, symlinks, unavailable exact transfer, wrong Project UID,
or missing durable storage before affected effects. Independent checkout
allocation is not child-process sandboxing; requested mandatory enforcement
still fails closed when the executor cannot provide it.

## Consequences

- Later work packages have explicit contracts and schema/migration gates.
- User source files need no hidden restoration between DVC Runs. Independent
  clones and copy materialization cost additional disk/time.
- CLI replay can preserve original canonical request identity across processes
  and scratch loss without treating new intent as redelivery.
- Local retention and review drafts have bounded, honestly named outcomes.
- The spike is local DVC 3.67.1 evidence; hosted compatibility, production path
  confinement, transfer crash recovery, and installed CLI acceptance remain
  required in their implementation packages.

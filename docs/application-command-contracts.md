# Application API and CLI command contracts

- Contract status: accepted by [ADR 0011](adr/0011-application-cli-and-local-workspaces.md)
- Implementation status: M3 is complete locally through WP13; accepted synthesis
  remains roadmap milestone 7 and hosted compatibility is observed evidence only
- Date: 2026-09-24

This matrix covers every operation in [roadmap milestone 4](../PLAN.md).
Request/result names below are implemented in M3 WP2's
[boundary models](application-boundary-models.md). The facade is `ResearchApplication` in
`application/`; methods use the operation names below with dots replaced by
underscores. Composition supplies services/ports; CLI handlers supply no backend
policy or scientific resolution. Existing `RunConfigurationService`,
`RunApplication`, and `RunComparisonApplication` remain the underlying paths.

## Invocation and selection

The entry point is `agentic-researcher`, matching the package name and preserving
the existing Binutils `ar` build tool. Global options precede the noun/verb:

```text
agentic-researcher [--project <directory>] [--site-config <bootstrap-path>] [--json] <noun> <verb> ...
```

`--project` selects a directory containing root-level `project.toml`, relative
to the authorized invocation directory; omission uses the existing discovery
rules. It cannot grant access outside authorized roots. Trusted Site selection
follows ADR 0009: `--site-config` takes precedence over
`AGENTIC_RESEARCHER_SITE_CONFIG`, which takes precedence over the conventional
per-user `site.toml`. An explicit CLI or environment selection fails without
fallback. `--site-config` is a bootstrap binding selection, not a scientific
override. It does not alter Project UID.
Capabilities are composed lazily: inspection/help do not require DVC or execution
admission. `--source-traces` on plan/preview requests controls display only.

For current Study/Experiment discovery, choose either scoped `--study <slug>`
and `--experiment <slug>` or `--study-ref <file>` / `--experiment-ref <file>`
containing a strict exact Spec reference. Never accept an unscoped Experiment
slug. Exact Experiment selection carries its Study ancestry; any additional
Study selector must agree. Detect ambiguous IDs, occupied identity conflicts,
and cross-Project references. Do not treat a source-file path as durable identity.

`run status` accepts either `--run <UUID>` for Project-scoped discovery or
`--run-ref <file>` containing an exact Run `RecordRef`. Optional `--manifest-ref`
and `--attempt-ref` deliberately select exact snapshots. Omission reports the
current projected lifecycle and available exact references; it does not create
an implicit exact "latest" reference. A finalized attempt snapshot and active
attempt status are different result fields.

An `EvidenceSelection` JSON file contains three required exact typed references:
`run`, `manifest`, and `attempt`. Require a finalized attempt belonging to the
selected Run and manifest, verified digests, and common Project ancestry.
`run compare --left <file> --right <file>`, `run reproduce --source <file>`, and
`run promote --selection <file>` use this contract. `study synthesize` accepts
repeatable `--evidence <file>` and typed `--exclude <file>` requests (exact
selection plus nonempty reason); it requires an exact `--study-ref <file>`.
An explicitly empty evidence set produces a draft with gaps, never inferred
evidence. Exact selections never fall back to mutable labels or another attempt.

Reference/request files use relative confined paths, strict versioned JSON and
unknown-field rejection. They are invocation inputs, not an editable replacement
for human-authored TOML configuration. Handlers must validate contradictory
selector/options before any operation reservation. No pass-through DVC flags,
shell command strings, raw scientific environment variables, or catch-all
override dictionary are accepted.

Submit/plan overrides use repeated `--parameter <id>=<TOML-scalar>` and
`--seed <id>=<integer>`, plus the typed resource options `--cpu-cores`,
`--gpu-count`, `--memory-mb`, and `--wall-time-seconds`. Parameter strings require
TOML quoting after shell argument processing. Preserve Boolean/integer/float/
string distinctions and omitted fields; reject duplicate IDs, arrays, non-finite
numbers, unknown members, and invalid combinations. These feed existing typed
request validators, not raw Hydra expressions. `--record-dirty` is explicit
intent, but the initial isolated DVC strategy reports it unsupported.

Mutations require `--actor` and `--idempotency-key`; there is no automatically
generated disposable replay key. Reproduction has no scientific overrides;
`--allow-environment-change` is the sole bounded identity-change opt-in and cannot
waive required executor enforcement, code, or input identity. `run promote`
additionally requires `--rationale`, `--intended-use`, and execution approval
`--approve-plan <sha256:digest>` of the exact preview. Actor text is provenance,
not authentication or permission.

## Command/service matrix

All requests/results are strict, typed, versioned public boundary models. `E`
below means applicable ADR 0007 errors/exits in the exit table, with exact related
references, safe diagnostics, and accurate effect/retry fields. A readiness
finding in a plan is an ordinary result; requesting the blocked effect is `E`.

| CLI / stable operation | Service owner and typed input → result | Selection | Effects, preview, policy, replay | Completion exit semantics |
|---|---|---|---|---|
| `project inspect` / `project.inspect` | Query service: `ProjectInspectRequest` → `ProjectInspection` (membership, exact ProjectSpec, owners, declared/admitted capabilities, readiness, limits) | Bound Project; no cross-Project alias | Read-only; `inspect` policy; no reservation, identity generation, or DVC mutation; repeated reads observe current configuration | 0 on retrieval, including unavailable execution readiness; E for invalid required configuration/access |
| `study validate` / `study.validate` | Configuration validation service: `StudyValidateRequest` → `SpecificationValidationReport` (ordered structural, relationship, evidence-plan findings) | Scoped current or exact StudySpec | Read-only; `inspect`; never reserve/freeze; invalid selected TOML can be reported item by item without an exact validated Spec digest | 0 valid, 2 invalid target specification as a typed report; E if invocation/reference/storage prevents validation |
| `study plan` / `study.plan` | Planning service: `StudyPlanRequest` → `StudyPlanPreview` (exact design, Experiment dependency order, claim requirements, per-Experiment readiness/gaps) | Scoped current or exact StudySpec | Read-only; `plan`; uses declared values/shared resolution; no sweep expansion, execution, or durable reservation | 0 completed preview even with design/readiness gaps; 2 invalid source required for resolution; E otherwise |
| `study get` / `study.get` | Query service: `StudyGetRequest` → `StudyEvidenceView` (declarations, available exact evidence, projected states, missing members) | Current/exact StudySpec; optional explicit evidence selections | Read-only; `inspect`; distinguish current discovery from exact snapshots; no implicit accepted claim conclusions | 0 retrieved, including failed/missing evidence inventory; E for required selected reference/integrity failures |
| `experiment validate` / `experiment.validate` | Configuration validation service: `ExperimentValidateRequest` → `SpecificationValidationReport` (typed/ancestry/parameter/input/check findings) | Study-scoped current or exact ExperimentSpec | Read-only; `inspect`; structural validation does not require executable admission; missing runtime capability is disclosed separately | 0 valid, 2 invalid target as typed report; E if validation cannot complete |
| `experiment plan` / `experiment.plan` | Planning service: `ExperimentPlanRequest` → `RunPlanPreview` (resolved scientific fields, value origins/traces, real identities or explicit unavailable findings, limits/effects) | Scoped current or exact ExperimentSpec and typed overrides | Read-only; `plan`; shared resolution/admission inspection; never serialize a live prepared plan or invent an identity | 0 completed preview including approval/capability gaps; E for malformed overrides, invalid resolution, or unavailable required exact sources |
| `run submit` / `run.submit` | Delivery + execution services: `RunSubmitIntent` → persisted `RunRequest` → `RunSubmissionResult`; `--preview` → `RunPlanPreview` | Experiment selectors/typed overrides; persist resolved exact targets | Preview reads only under `plan`, no descriptor/reservation/freeze. Execution requires `execute`, identities, root/workspace and capability admission; writes descriptor/checkpoints, Spec snapshots, new Run/attempt/events/logs/payloads/checks/manifest and native transfer. Replay uses original request/evidence and reconciles partial effects | 0 succeeded with satisfied checks; 9 unsuccessful process/invocation/timeout/observed cancellation/loss; 10 completed scientific checks unsatisfied; E for blocked/incomplete operation |
| `run status` / `run.status` | Query service: `RunStatusRequest` → `RunStatusView` (current projection, active attempt facts, exact available finalized attempts/manifests, selection provenance) | Project-scoped UUID/current discovery or exact Run and optional exact snapshots | Read-only; `inspect`; no execution admission just to report state; no PID interpreted as a durable job; repeated reads do not resubmit | 0 retrieved even FAILED/CANCELLED/LOST; E for required missing/stale/corrupt selection |
| `run compare` / `run.compare` | Comparison service: `RunCompareRequest` → `RunComparisonResult`; `--preview` → `ComparisonPreview` | Two exact `EvidenceSelection`s; same Study, compatible declared comparison scope | Preview verifies selections/reports comparability and proposed writes without reservations. Execution under allowed `inspect` policy and writable-owner admission writes descriptor, immutable Comparison and two successor manifests through the existing comparison path. No scientific execution; same-key exact replay | 0 completed comparison including noncomparability findings; E for invalid exact selection, admission, or persistence; no implicit assertion exit for "different" values |
| `run reproduce` / `run.reproduce` | Reproduction + delivery/execution services: `RunReproduceRequest` → `RunReproductionResult`; `--preview` → `ReproductionPreview` | Exact source triple; succeeded source attempt; optional environment-change opt-in | Preview read-only under `plan`: exact source requirements, identity match/change findings and effects. Execution requires `execute`; writes a distinct linked Run and normal evidence, then comparison with source; no source mutation, scientific overrides, or implicit retry; same-key returns same linked Run | 0 completed with satisfied reproduction/scientific checks, 10 evaluated checks unsatisfied, 9 unsuccessful invocation; E for missing sources or unapproved/unavailable identity requirements |
| `run promote` / `run.promote` | Promotion service: `RunPromoteRequest` → `RunPromotionResult`; `--preview` → `PromotionPreview` (canonical plan/digest, complete closure, owners, checks, policy and effects) | Exact eligible execution-only triple; actor/rationale/intended use; explicit plan approval on execution | Preview read-only under `plan`. Execution enforces `artifact-promotion`, explicit local operator decision, entire closure and current policy; writes durable descriptor/recovery, promotion/receipt/native protection and event. Same-key reverify/reconcile; differing occupied roots/effective selection conflict. No publication/GC | 0 complete local protected closure, including eligible negative science; E for ineligibility, approval, unsupported comparison-bearing closure or incomplete effects; never 10 merely because retained science is negative |
| `study synthesize` / `study.synthesize` | Review service: `StudySynthesizeRequest` → `StudyReviewDraft` (requirements, exact included/excluded evidence, candidate associations, failures, gaps and limitations) | Exact StudySpec plus explicitly included/excluded exact triples | Read-only; `inspect`; no reservation, accepted synthesis, retention root, source edit, claim acceptance or completion event; Markdown is rendering only; repeated reads reverify selected evidence | 0 assembled draft including conflicts/gaps/negative science; E for cross-Study/stale/corrupt required selections; no claim-support assertion |

## Shared result, preview, and replay rules

Preview uses the same resolution and effect planning as execution but creates no
durable records, descriptor, UUID-bearing scientific contract, operation lock/
reservation, native ref, or scientific file changes. It reports readiness rather
than fabricating a complete frozen plan when identities cannot be inspected.
Native inspection may use tool-owned disposable caches; it must not alter
authoritative files or establish idempotency/retention state. Preview is never
approval or a reservation. Recheck identities, root bindings and policy at the
affected execution boundary.

Planning/query models distinguish exact required members, current projected
facts, and optional missing/unavailable findings. A missing optional inventory
member is a finding; inability to read or verify an explicitly required exact
member is an error. Evidence queries always verify record digests. Payload checks
may report availability findings, but blocking payload verification during
execution/promotion cannot be downgraded to a warning.

Submit, compare, reproduce, and promote follow ADR 0011's semantic-intent and
durable-delivery rules, including canonical supplied-field presence and scalar
type tags in the intent projection: bare JCS numbers cannot distinguish an
integer from an equal-valued float. Completed replay is an exact-evidence operation before
any current-file resolution or execution admission. JSON results contain exact
result refs and typed outcome/finding summaries; runtime objects/private adapter
attributes never cross the boundary. Source traces retain actual origins, even
when the scientific values match another request's resolution.

## Exit and stream semantics

The CLI maps ADR 0007 categories and assertion outcomes; it never passes through
a native child exit code. Every matrix row can return its applicable errors:

| Exit | Meaning |
|---:|---|
| 0 | Successful retrieval/preview/nonasserting comparison/draft, or satisfied synchronous execution |
| 2 | Malformed invocation/TOML/override or completed structural validation of an invalid target |
| 3 | Missing, ambiguous, stale required reference |
| 4 | Conflict, idempotency mismatch, concurrent change, invalid transition/precondition |
| 5 | Policy denial, missing approval, admission limit exceeded |
| 6 | Missing/incompatible/unsupported capability, workspace or closure |
| 7 | Blocking record/payload integrity failure |
| 8 | Storage/materialization/persistence/finalization failure |
| 9 | Synchronous invocation/process failure, timeout, observed cancellation or loss |
| 10 | Completed scientific/verification assertion with failed or unavailable required checks |
| 70 | Safely translated unexpected exception at the outer boundary |

Human results go to stdout; errors go to stderr. `--json` emits exactly one
schema-valid public result or `FrameworkError` envelope on stdout, including
nonzero outcome reports. Safe diagnostics/progress go to stderr; native byte logs
are captured as artifacts and cannot contaminate stdout. Cancellation observed
and finalized by the framework is distinct from shell signal termination of the
CLI process. Tests must cover both independently.

## Later operations and implementation gates

Public cross-process cancellation/retry, data registration/materialization
commands, lists/exports, MCP jobs/tasks, publication and autonomous approvals are
not silently supplied by these twelve commands. `study synthesize` is only a
review draft; accepted synthesis/claim dispositions and Study completion belong
to roadmap milestone 7. Project/Site/environment onboarding and local data
registration/materialization commands belong to roadmap milestone 5. Promotion
is only the local execution-only closure slice. Their accepted future surface is
specified separately in the
[onboarding command contracts](onboarding-command-contracts.md).

WP2 implements typed boundaries/bindings/history/linkage with explicit schema
migrations; WP3 assembles trusted production bindings; WP4 implements and tests
the isolated baseline and exact transfer/recovery proved in the spike. WP5/WP6
implement queries and delivery/preview. WP7 installs the full grammar and
dispatch facade and wires the read-only production slice. WP8 wires execution
and status, WP9 wires comparison, WP10 wires reproduction, and WP11 wires local
promotion. WP12 retains draft review.
WP13 proves installed process/distribution acceptance. This document alone is
not evidence that any of those later packages is complete.

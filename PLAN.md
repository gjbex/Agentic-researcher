# Implementation Plan

- Status: active
- Last updated: 2026-09-28
- Related intent: [INTENT.md](INTENT.md)

## Implementation strategy

Implementation should proceed as a walking skeleton: prove one complete,
reproducible study through the CLI, DVC, validation, guided skills, and MCP
before adding Slurm, Nextflow, MLflow, or autonomous experiment design.

The implementation should be delivered as independently reviewable milestones.
Each milestone must meet its exit criteria before work begins on integrations
that depend on it.

## Accepted domain foundations

ADRs 0001 through 0012 are accepted and authoritative. In particular, ADRs
0001 and 0003 establish the domain hierarchy and DVC mapping summarized here.

### Separate `Run` from `ExecutionAttempt`

Use the following hierarchy:

```text
Project → Study → Experiment → Run → ExecutionAttempt
```

- `Project` is the operational and administrative boundary.
- `Study` is a coherent scientific investigation.
- `Experiment` is a designed test or parameter study.
- `Run` is a frozen scientific configuration with resolved inputs, parameters,
  code, and environment.
- `ExecutionAttempt` is one invocation of that run.

Retrying an infrastructure failure creates another attempt. Changing a frozen
parameter, input, code revision, or environment creates a new run. Run
identifiers and attempt identifiers are assigned automatically; researcher
labels are metadata rather than durable identity.

### Map framework concepts to DVC

The framework and DVC use the word "experiment" at different levels. The
mapping must be explicit:

| Framework concept | DVC representation |
|---|---|
| Project | Git/DVC repository |
| Study | Versioned framework `StudySpec`; no native DVC equivalent |
| Experiment | Framework specification referencing a DVC pipeline or stage |
| Run | Immutable framework execution contract; related attempts are collected by exact evidence manifests, with no single DVC experiment revision |
| Execution attempt | Individual `dvc exp run` process or scheduler job, linked to its resulting DVC experiment revision |
| Observations | DVC metrics and plots |
| Large evidence | DVC-tracked artifacts |

A DVC experiment revision is an external identity of the ExecutionAttempt that
produced or resolved it. Retrying one unchanged Run may create another attempt
and another DVC revision without changing the immutable Run.

For DVC-backed experiments, the `ExperimentSpec` should reference a named DVC
stage rather than duplicate its command, dependencies, and outputs:

```toml
[execution]
kind = "dvc-stage"
target = "simulate"

[[execution.parameter_overrides]]
parameter_id = "resolution"
values = [64, 128, 256]
```

A direct `argv` execution target should remain available for projects that do
not use a DVC pipeline.

## Technical baseline

The first release uses CPython 3.11 through 3.14. Python provides the framework
control plane; an Experiment may use a separately declared environment in any
supported language or toolchain.

The exact bootstrap and build references are uv 0.12.10 and `uv_build`
0.12.10. The first DVC adapter supports `>=3.67.1,<3.68`, with 3.67.1 as its
reference version. Compatibility declarations and the universal lock are
reviewed together with their test matrix.

Use:

- `pyproject.toml` and a `src/` package layout;
- Pydantic domain models as the implementation source for generated,
  reviewable JSON Schemas;
- uv as the sole repository Python dependency manager, with a committed
  `uv.lock` and locked or frozen routine commands;
- the official MCP Python SDK in the published `mcp` extra when that interface
  is implemented;
- DVC through its documented CLI behind an adapter, never through its private
  Python API or as a base package dependency;
- a small CLI over the same application services as MCP;
- `pytest` for unit, contract, integration, and end-to-end tests;
- TOML 1.0 for human-authored Project, Study, Experiment, synthesis-draft, and
  DVC parameter configuration;
- Markdown for scientific rationale and synthesis narrative;
- JSON for immutable machine-generated records;
- JSONL for append-only lifecycle events;
- YAML only where an integrated tool requires it, initially `dvc.yaml`;
- SQLite only as a rebuildable local query index, not as the source of truth;
- RFC 8785 JCS and the `ar-jcs-v1` profile for structured-record digests; and
- raw-octet SHA-256 for files and artifact payloads.

The initial MCP server should use `stdio`. Streamable HTTP should be added only
when deploying a shared service.

## Configuration format and precedence

Human-facing framework configuration uses TOML because Project and
experiment settings benefit from explicit strings, numbers, booleans, arrays,
and named tables. Framework documents conform to TOML 1.0; DVC parameter files
remain within the forms accepted by the selected DVC version.

Use the following format boundary:

| Artifact | Format |
|---|---|
| Project specification, defaults, and policy (`project.toml`) | TOML |
| Study specification | TOML |
| Experiment specification | TOML |
| Site bindings and constraints, selected at bootstrap | TOML |
| DVC parameters | TOML where practical |
| Scientific rationale and interpretation | Markdown |
| Study synthesis draft | TOML plus optional Markdown narrative |
| Frozen Run, finalized attempt, accepted synthesis, and evidence manifest | JSON |
| Lifecycle and audit events | JSONL |
| DVC pipeline definition | YAML, as required by DVC |
| Metrics and scientific data | Appropriate DVC-compatible or domain format |

Configuration precedence must be deterministic and independent of whether a
value came from the CLI or a file:

```text
built-in defaults
  < project defaults
  < study defaults
  < experiment values
  < explicit run overrides
```

Before freezing, the resolved configuration view records every selected value
and its origin. The immutable Run binds that view and exact specification
references. Unknown keys, malformed values, and invalid combinations are
errors. Scientific parameters must not be silently sourced from environment
variables. Environment variables are limited to explicitly declared
site/runtime settings and secret references.

TOML has no null value, so omission means "not specified." Where an inherited
value must be cleared, the domain model should provide an explicit value such
as `enabled = false` or a named mode rather than relying on a generic null.

Framework code should not rewrite human-authored TOML unless it can preserve
comments and stable formatting. Initial commands may generate new files from
templates and validate existing files without normalizing them in place.

## Target repository layout

Create directories incrementally as their milestones begin rather than adding
empty structure in advance.

```text
INTENT.md
PLAN.md
README.md
CONTRIBUTING.md
AGENTS.md
pyproject.toml

src/agentic_researcher/
  domain/
    models.py
    identifiers.py
    events.py
    lifecycles.py
    errors.py
  application/
    studies.py
    experiments.py
    runs.py
    comparisons.py
    synthesis.py
  ports/
    repositories.py
    artifacts.py
    pipelines.py
    executors.py
    policies.py
  adapters/
    filesystem/
    dvc/
    local/
  validation/
    checks.py
    engine.py
  policy/
    engine.py
  interfaces/
    cli/
    mcp/

schemas/                    # generated public schemas
skills/                     # researcher-facing MCP workflows
examples/tiny-study/        # small versioned fixture
tests/
  unit/
  contract/
  integration/
  e2e/
docs/adr/
  fixtures/                 # normative contract vectors
```

A project using the framework could contain:

```text
project.toml
research/
  studies/
    channel-flow-validation/
      study.toml
      rationale.md
      experiments/
        mesh-convergence.toml
      synthesis.toml
      synthesis.md

.research/                 # ignored local state and work areas
results/                   # DVC-managed outputs and evidence manifests
data/                      # DVC-managed inputs where appropriate
dvc.yaml
dvc.lock
params.toml
```

Recommended ownership is:

- Git: root Project specification and policy, Study and Experiment
  specifications, validation declarations, DVC pipeline, lock, pointer, and
  parameter files, synthesis-draft TOML, and Markdown rationale and synthesis
  narrative;
- `.research/`: disposable work directories, local indexes, locks, and
  transient state;
- configured durable artifact backend, DVC by default: datasets, generated
  results, metrics, plots, finalized attempt records, accepted syntheses, and
  `RunEvidenceManifest` snapshots;
- Git and DVC refs: locators and garbage-collection roots selected by promotion,
  not the authority for the scientific curation decision.

## Milestones

| Milestone | Deliverable | Exit criterion |
|---|---|---|
| 0. Decisions and scaffold | ADRs, package skeleton, tooling, and tiny example | Domain vocabulary and storage ownership are unambiguous |
| 1. Domain model | Typed models, lifecycle rules, and schemas | Specifications round-trip deterministically and invalid relationships are rejected |
| 2. Local walking skeleton | File repositories, local executor, manifests, and validations | One experiment runs locally and produces an immutable, inspectable record |
| 3. DVC integration | DVC capability detection, materialization, execution, and comparison | The tiny experiment can be run, restored, and compared through DVC |
| 4. Application API and CLI | Stable commands, linked reproduction, local promotion, and read-only Study review drafts | The CLI completes the bounded tiny-study workflow without direct DVC commands; accepted synthesis/publication remain later work |
| 5. Researcher onboarding and provisioning | Safe Project/spec scaffolding, local Site/tool setup, locked environment preparation, data registration/materialization, and readiness diagnosis | A researcher can go from a fresh checkout or empty directory plus a declared local input to a first verified Run without test helpers or hand-authored framework plumbing |
| 6. Guided skills | Transport-neutral research workflows with installed-CLI JSON bindings | Initial skills guide the proven local workflow without bypassing application policy or claiming unavailable capabilities |
| 7. MCP interface | Typed tools and resources wrapping the operations exercised by the initial skills | The same skill scenarios produce equivalent records and errors through MCP and CLI |
| 8. Study synthesis and advanced skills | Evidence map, accepted synthesis workflow, and capability-dependent skills | Multiple experiments can support a reviewable, researcher-approved study conclusion |
| 9. Bounded autonomy | Policy decisions, budgets, approvals, and job handles | An agent can direct only policy-authorized framework operations; required process and resource enforcement fails closed when unavailable |

Milestones 0 through 8 constitute the first complete release. Milestone 6 is
the first skill-bearing release. Milestone 9 should begin only after the
deterministic application interfaces are stable.

Milestones 0 through 5 are complete locally. The backend-independent domain,
local walking skeleton, DVC adapter, application/CLI, and researcher-onboarding
path now provide strict configuration loading, immutable exact records,
isolated synchronous local and DVC execution, comparison, linked reproduction,
policy-controlled local promotion, draft-only Study review, and bounded
empty-directory/fresh-checkout provisioning to a first verified Run. Hosted
compatibility remains observed-CI evidence only. This completion does not claim
an MCP server, accepted Study synthesis, publication, schedulers, network
remotes, or bounded autonomy.

## Milestone 0: decisions and scaffold

Create short architecture decision records for:

1. Project, Study, Experiment, Run, and ExecutionAttempt semantics.
2. Git, DVC, and runtime-state ownership.
3. DVC stage references versus direct command execution.
4. Identifier and revision rules.
5. Promotion, retention, and deletion semantics.
6. Path confinement and symlink handling.
7. Error categories exposed through the CLI and MCP.
8. Supported Python and DVC compatibility policy.
9. TOML configuration, precedence, omission, and round-trip editing policy.
10. Dependency management and lockfile choice.

Also create the declarative tiny-study fixture that will drive every subsequent
milestone. At Milestone 0 it contains specifications and expected behavior, not
an executable or generated evidence. It declares:

- one input intended for DVC ownership and tracking when Milestone 3 begins;
- two related experiments;
- parameter selections that will produce several Runs;
- an analytically or independently known expectation;
- expected scalar metrics and one plot; and
- one validation case expected to pass and one expected to fail.

Milestone 2 adds the minimal scientific executable and locally generated
evidence. Milestone 3 adds the DVC repository metadata, tracked input, parameter
file, and executable DVC stages. Neither implementation is a Milestone 0 exit
condition.

### Exit criteria

- The vocabulary ADR distinguishes a run from an execution attempt.
- Storage ownership is defined for specifications, transient state, run
  contracts, evidence manifests, metrics, and large artifacts.
- Configuration precedence, unknown-key rejection, and the meaning of an
  omitted TOML value are specified.
- The tiny study states what each expected result proves and does not prove.
- Local quality and test entry points are documented even if they initially run
  only scaffold checks.

## Milestone 1: domain model

Implement models without importing MCP or DVC:

- `ProjectSpec`;
- `StudySpec`;
- `ExperimentSpec`;
- `RunPlan`;
- `Run`;
- `ExecutionAttempt`;
- `RunEvidenceManifest`;
- `ArtifactRef`;
- canonical digest and canonicalization-profile value types;
- typed `SpecificationRef`, `RecordRef`, and specification-member references;
- `Observation`;
- `ValidationResult`;
- `Comparison`;
- `StudySynthesis`;
- `PolicyDecision`.

Important invariants include:

- every experiment belongs to exactly one study in the first release;
- every run points to an immutable experiment-spec revision;
- every artifact has exactly one owning backend;
- every durable generated-record reference includes its record kind, UUIDv4,
  schema version, `ar-jcs-v1` canonicalization profile, and algorithm-qualified
  canonical digest;
- every structured digest is produced from an explicit schema projection using
  the normative RFC 8785 fixtures, while opaque-file digests cover exact stored
  octets;
- a Run is not revisioned and does not accumulate mutable evidence;
- each citable Run-evidence snapshot names one exact Run and only finalized
  evidence records;
- a completed study requires a synthesis;
- a successful attempt does not imply a verified run;
- a verified run does not imply a completed study;
- retry attempts cannot change frozen scientific inputs;
- study acceptance criteria cannot be retroactively changed without revision.

Generate JSON Schemas from these models and commit them as reviewable interface
artifacts. TOML is parsed into the domain model before schema validation; JSON
Schema remains the machine-readable contract rather than implying that users
must author JSON.

### Exit criteria

- Valid example specifications serialize deterministically and round-trip
  without loss.
- Invalid parent relationships and illegal lifecycle transitions are rejected.
- Schema-version handling has explicit behavior for supported and unsupported
  versions.
- Every implementation of `ar-jcs-v1` matches the committed canonical bytes and
  digest vectors.
- Domain tests require no DVC, network, subprocess, or MCP runtime.

## Milestone 2: local walking skeleton

Implement the first end-to-end path without DVC:

```text
load study
→ load experiment
→ validate references
→ freeze RunPlan
→ create Run
→ execute argv
→ capture environment and logs
→ hash outputs
→ evaluate validation checks
→ finalize the attempt record and an immutable RunEvidenceManifest
```

Initially support a deliberately small validation vocabulary:

- artifact exists;
- checksum matches;
- scalar minimum or maximum;
- absolute and relative numerical comparison;
- finite values;
- expected exit status;
- monotonic sequence;
- expected convergence-order range.

Use structured conditions rather than evaluating arbitrary expressions from
TOML.

The executor must:

- use argument arrays without shell interpolation;
- restrict framework-managed working, input, output, log, and temporary paths
  to their authorized roots;
- handle timeout and cancellation;
- capture stdout and stderr separately;
- write output atomically;
- record UTC timestamps and tool versions;
- report its process-confinement capabilities and distinguish resource limits
  it enforces from limits it only monitors; and
- preserve failed attempts.

These path checks confine framework-mediated operations, not every access made
by an opaque child process. If Project policy requires process-level filesystem
or resource confinement, planning must reject an executor that cannot enforce
the required capability before launching the process.

### Exit criteria

- The tiny experiment completes from a frozen plan.
- Passing, scientifically failing, and process-failing cases remain
  distinguishable.
- Framework-managed output and log destinations are confined to authorized
  Project roots, and the attempt records whether the child process itself was
  sandboxed.
- Repeating the same operation with an idempotency key cannot create duplicate
  state.

Completion evidence (2026-09-15): the copied tiny-study end-to-end suite
executes passing, scientific-failure, process-failure, timeout, cancellation,
redelivery, and conflicting-payload paths through the application service. It
reloads and graph-validates persisted evidence without relying on process
memory. DVC, MCP, scheduler, network, remote-storage, process-sandbox,
promotion, cleanup, and broad scientific-integration tests remain deferred.

## Milestone 3: DVC adapter

Build a narrow `DvcAdapter` around documented DVC interfaces.

Add the tiny study's DVC repository metadata, tracked input, parameter file,
and named executable stages as the concrete adapter fixture for this milestone.

The adapter must preserve DVC's native format boundary: `dvc.yaml` remains
YAML, while parameters may live in `params.toml`. The framework should not
generate or rewrite `dvc.yaml` in the first implementation.

For mutating operations, invoke the supported DVC CLI through explicit argument
arrays rather than importing DVC internals. Capture:

- DVC version;
- complete argument vector;
- working directory;
- exit status;
- stdout and stderr;
- resulting DVC experiment revision linked to the `ExecutionAttempt`;
- data and output identities.

Initial operations are:

- inspect repository and DVC capabilities;
- materialize inputs;
- report status;
- run one experiment synchronously;
- retrieve experiment parameters and metrics;
- compare experiment revisions;
- create and verify the durable DVC retention root selected by a framework
  promotion;
- verify that required artifacts are available.

Queueing is deferred from this milestone. The first DVC adapter invokes one
synchronous `dvc exp run` operation and does not expose `--queue`, `--run-all`,
or DVC queue-management commands. Queueing enters scope only through a later
accepted scheduler or asynchronous-execution contract.

DVC output parsing should use documented machine-readable output where
available. Human-formatted terminal output must not become a permanent adapter
contract.

Contract tests should create temporary Git/DVC repositories and must not
require network storage.

### Exit criteria

- The tiny study runs through a named DVC stage.
- The resulting DVC revision is linked to the framework `ExecutionAttempt`,
  which belongs to one immutable `Run`.
- Input materialization and artifact verification work from a clean temporary
  checkout.
- Two parameterized runs can be compared through the framework.
- Missing DVC, incompatible DVC, corrupt artifacts, and dirty repository state
  produce distinct structured errors.

Local implementation evidence: the zero-based
[M2 implementation plan](docs/implementation_plans/M2_PLAN.md) supplies this
roadmap milestone. Its clean-Git-clone library acceptance restores input through
the port, executes and reloads exact evidence, compares two Runs, and verifies
local protected retention, with separate controlled failure/admission cases.
See [the acceptance guide](docs/dvc-acceptance.md) for commands and limits.
Endpoint compatibility CI is configured, but its hosted results are still
required before claiming release-wide Python/DVC compatibility. CLI/MCP,
queueing, schedulers, network remotes, full promotion/publication, GC/deletion,
sandboxing, and broad scientific workloads remain outside this evidence.

## Milestone 4: application services and CLI

The zero-based [M3 implementation plan](docs/implementation_plans/M3_PLAN.md)
turns this milestone into dependency-ordered work packages and acceptance
evidence. It is complete locally: all thirteen packages now cover the accepted
contracts, trusted composition, durable delivery, the installed CLI, execution,
exact queries, comparison, linked reproduction, local/native protection, and
draft-only Study review. A clean-clone end-to-end test uses only the installed
command during researcher steps. Hosted compatibility remains limited to
actually observed CI results; MCP and accepted synthesis are later milestones.
The accepted [command/service matrix](docs/application-command-contracts.md)
and [ADR 0011](docs/adr/0011-application-cli-and-local-workspaces.md) govern its
typed selectors, effects, preview, replay, policy and exit semantics.

Implement application use cases before MCP tools:

```text
project inspect
study validate
study plan
study get
experiment validate
experiment plan
run submit
run status
run compare
run reproduce
run promote
study synthesize
```

Submission/reproduction are synchronous and local; no background success or
durable job handle is implied. Successive DVC Runs use fresh isolated checkouts
at a pinned clean baseline, with exact evidence transferred to durable owners,
without restoring/resetting researcher source files. Promotion protects a
complete local execution-only closure with explicit plan-bound operator approval;
comparison-bearing promotion is unsupported until peer closure is implemented.
`study synthesize` assembles a read-only review draft, creates no accepted
`StudySynthesis`, and cannot complete a Study. Accepted synthesis and claim
dispositions belong to milestone 8; publication/autonomous approval are deferred.

The CLI should emit concise human-readable output by default and structured
JSON through an explicit option. This gives researchers a direct interface and
makes integration tests straightforward.

CLI run overrides must use the same typed fields and validators as TOML. The
CLI should display the resolved value sources on request so that users can see
which project, study, experiment, or command-line setting took precedence.

Application services, rather than CLI commands or MCP functions, must enforce:

- lifecycle transitions;
- idempotency;
- policy checks;
- project-root confinement;
- immutable records;
- artifact ownership;
- study, experiment, run, and attempt relationships.

### Exit criteria

- A researcher can complete the tiny-study workflow without invoking DVC
  directly.
- Every state-changing command supports a preview or returns the resolved plan
  before execution where meaningful.
- Human and JSON outputs are tested independently.
- TOML values and equivalent CLI overrides resolve to equal frozen scientific
  values/types and identities under ADR 0011. Preserve different `value_origins`,
  delivery/Run IDs and timestamps, and exact Spec references when source contents
  differ; full provenance-bearing record digests need not match.
- Unknown TOML keys and invalid override combinations fail before execution.
- CLI exit codes distinguish invalid input, policy denial, unavailable
  capability, execution failure, and scientific validation failure.

## Milestone 5: researcher onboarding and provisioning

Turn the completed, provisioned CLI workflow into a safe checkout-to-first-run
experience for a technically competent researcher. The corresponding
[zero-based M4 implementation plan](docs/implementation_plans/M4_PLAN.md)
defines the dependency-ordered work packages and evidence. Its accepted
[ADR 0012](docs/adr/0012-researcher-onboarding-and-provisioning.md) and
[command/service matrix](docs/onboarding-command-contracts.md) govern source,
tool, input, preview, approval, replay, and provisioning-record ownership.

Provide application services and thin CLI commands for:

- initializing a new Project from deterministic, versioned templates without
  overwriting existing files;
- diagnosing an existing checkout and reporting the smallest concrete steps
  needed for execution readiness;
- creating a new local Site profile, exact executable bindings, and confined
  workspace/object-owner directories without weakening policy;
- preparing and verifying a locked Python/uv environment through a closed,
  reviewable command contract;
- registering a declared local regular-file dataset, recording exact SHA-256
  and size, and materializing it through the existing DVC port when selected;
- generating strict Study and Experiment starter specifications whose
  scientific claims, assumptions, parameters, and validation criteria remain
  researcher-authored; and
- previewing every proposed file, environment, DVC, or directory effect before
  mutation, with durable replay for multi-step provisioning.

The first slice is deliberately local and bounded. It does not infer scientific
intent, download arbitrary URLs, execute installer scripts supplied by a
Project, configure credentials, edit an existing TOML document losslessly,
install operating-system/GPU/MPI dependencies, or promise portable environment
reconstruction beyond the admitted locked Python profile. Existing Git/DVC
metadata and human-authored files are never silently replaced or normalized.

### Exit criteria

- From an empty directory, a researcher can initialize a valid Project, create
  reviewed Study/Experiment specifications, bind one local input, prepare the
  locked reference environment and Site profile, and complete a verified Run
  using only installed `agentic-researcher` commands plus ordinary Git and
  scientific source editing.
- From a clean checkout of the resulting Project, a second fresh environment
  can follow committed instructions, restore the registered input from a
  disposable local DVC remote, and reproduce/compare the Run without test-only
  setup code or hand-issued DVC commands.
- An adoption/readiness command reports missing tools, bindings, inputs,
  environment identity, writable owners, and unsupported requirements without
  mutation.
- All mutating onboarding commands provide an exact preview, refuse occupied or
  ambiguous destinations, and are idempotent or fail with a typed conflict.
- Generated files are deterministic, schema-valid, path-confined, secret-free,
  and clearly separate portable Git-owned declarations from local Site state and
  generated records.
- Documentation contains one copyable checkout-to-first-run workflow and names
  every remaining external prerequisite and unsupported platform capability.

## Milestone 6: guided skills

Implement the first researcher-facing skills over the proven application and
CLI contracts before introducing another transport. Skills describe scientific
workflow, decision points, limitations, and interpretation. Deterministic
application services continue to enforce schemas, lifecycle, policy, path
confinement, execution, and provenance.

The corresponding [zero-based M5 implementation plan](docs/implementation_plans/M5_PLAN.md)
defines the dependency-ordered work packages. Its accepted
[ADR 0013](docs/adr/0013-guided-skills-bindings-and-distribution.md) and
[skill package and binding contracts](docs/skill-contracts.md) govern workflow,
binding, metadata, compatibility, approval, and distribution ownership. Those
WP1 contracts do not by themselves implement or distribute a skill.

Skill workflows must be transport-neutral. Each executable step names a stable
application operation, its required capability, expected public result or error
schema, side-effect class, and any approval requirement. The initial binding
uses the installed `agentic-researcher` command with explicit JSON output. It
must not parse human-readable output, import internal application or adapter
objects, invoke DVC directly, or reproduce validation and policy logic in skill
text. When the MCP interface becomes available, an MCP binding can replace the
invocation section without rewriting the scientific workflow.

The first skills should be:

1. `design-computational-study`;
2. `design-computational-experiment`;
3. `prepare-versioned-inputs`;
4. `plan-experiment-run`;
5. `execute-and-monitor-experiment`;
6. `compare-experiment-runs`;
7. `reproduce-result`;
8. `audit-experiment-provenance`.

The initial `execute-and-monitor-experiment` skill is limited to the existing
synchronous local submission and reproduction contract plus read-only status
inspection. It must state that background monitoring, cross-process
cancellation, public retry commands, durable framework job handles, and
scheduler execution are unavailable. Design skills may guide researcher edits
to human-authored specifications, but only documented application operations
may validate, plan, or mutate framework-owned state.

Tests and evaluations should verify:

- skill package structure and required metadata;
- operation, input, output, error, effect, and approval declarations;
- installed-CLI JSON invocations against the tiny-study workflow;
- explicit handling of unavailable capabilities and scientific uncertainty;
- refusal to infer success from process exit alone;
- absence of direct DVC, generated-state, internal-library, or policy bypasses;
- workflow/binding separation sufficient to substitute an MCP invocation; and
- copyable examples that match the installed command and current schemas.

### Exit criteria

- A researcher or agent can use the initial skills to design, prepare, plan,
  execute, inspect, compare, reproduce, and audit the bounded tiny-study
  workflow through documented installed CLI operations.
- Every executable skill step maps to a stable public application operation and
  schema; scientific guidance remains separate from its CLI binding.
- Skill scenarios exercise success, structured failure, scientific
  non-acceptance, and unavailable-capability paths without bypassing application
  policy.
- Skills state the synchronous/local boundary and do not claim accepted Study
  synthesis, background jobs, schedulers, network remotes, publication, or
  autonomous approval.

## Milestone 7: MCP interface

Wrap the proven application services with typed MCP tools and resources. Use
the Milestone 6 skill scenarios to prioritize the first tools and as parity
fixtures; do not move workflow or enforcement logic into MCP handlers.

Start with the smallest useful set:

- `project_inspect`;
- `project_doctor`;
- `data_register`;
- `data_materialize`;
- `study_add`;
- `study_validate`;
- `study_plan`;
- `study_get`;
- `experiment_add`;
- `experiment_validate`;
- `experiment_plan`;
- `run_submit`;
- `run_status`;
- `run_get`;
- `run_compare`;
- `run_reproduce`;
- `artifact_verify`.

Add the resource templates described in `INTENT.md` for studies, experiments,
runs, logs, artifacts, schemas, and policy.

Tests should verify:

- generated tool schemas;
- structured success results;
- stable error results;
- read-only, idempotent, and destructive annotations;
- CLI and MCP behavioral parity;
- rejection of path traversal and malformed identifiers;
- safe handling of missing DVC and missing artifacts.

Initial MCP execution preserves the synchronous semantics of the existing
application services. An MCP handler must not manufacture a background job or
return a job handle that the application layer does not own. Durable framework
jobs and native asynchronous MCP task support remain later capabilities.

### Exit criteria

- The tiny-study workflow can be inspected and executed through an in-memory
  MCP client.
- MCP and CLI operations produce equivalent finalized records.
- No MCP handler directly contains domain, adapter, or policy logic.
- Tool results conform to their declared output schemas.
- Every Milestone 6 skill has an MCP binding for its executable operations, uses
  it when available, and retains the documented installed-CLI JSON fallback.
- The same skill scenarios pass through CLI and MCP bindings without changing
  their scientific workflow or interpretation guidance.

## Milestone 8: study synthesis and advanced skills

Implement an evidence graph:

```text
Study claim
└── accepted StudySynthesis
    ├── included or excluded evidence selection
    │   ├── exact Run
    │   ├── exact RunEvidenceManifest
    │   ├── selected finalized ExecutionAttempt
    │   └── ValidationResult and ArtifactRef records
    └── independent evidence or reference
```

Add the skills that depend on accepted synthesis or capabilities not available
to the initial guided workflow:

1. `validate-scientific-result`;
2. `synthesize-study-evidence`;
3. `package-research-evidence`.

Extend `execute-and-monitor-experiment` only after the application layer owns
any asynchronous job, cancellation, or retry capability it presents.

Initially, synthesis should be researcher-approved. The framework can assemble
evidence and flag gaps or conflicts, but it should not autonomously declare a
study complete.

### Exit criteria

- Every study claim reports supporting, conflicting, missing, and excluded
  evidence.
- A synthesis names the exact StudySpec and claim members, immutable Runs,
  RunEvidenceManifests, and selected finalized attempts it includes or excludes.
- A completed study cannot omit its required synthesis record.
- Advanced skills use documented public operations, prefer MCP when available,
  retain an explicit installed-CLI fallback where an equivalent command exists,
  and do not bypass application policy.

## Milestone 9: bounded autonomy

Only after the deterministic application interfaces are stable, add an
autonomous controller:

```text
observe → propose plan → validate → policy decision
        → approval if required → execute → verify → record
```

Implement:

- policy admission for requested CPU, GPU, wall-time, storage, and concurrency
  limits;
- executor capability requirements for enforced process, filesystem, and
  resource confinement;
- attempt records that distinguish enforced limits from monitored limits;
- allowed execution backends;
- allowed project roots;
- network policy;
- retry limits;
- approval tokens tied to a frozen plan;
- immutable audit events;
- cancellation and recovery;
- prevention of criteria changes after results are known.

Start with autonomous execution of already-approved experiment designs.
Autonomous creation of new experiments or adaptive sweeps should come later.

### Exit criteria

- Approved bounded work can proceed without repeated manual intervention.
- Material changes to a frozen plan invalidate its approval.
- Policy-denied actions cannot be performed through the CLI, MCP, or internal
  application API.
- Work requiring process or resource enforcement is rejected before launch
  when the selected executor lacks the required capability.
- Every autonomous decision and action has an auditable reason and result.

## Test strategy

The project needs several distinct test layers:

- unit tests for model invariants, lifecycle transitions, and validation rules;
- property tests for serialization round-trips, identifier behavior, and path
  confinement;
- exact-reference tests for kind safety, immutable generated records, member
  references, predecessor and supersession links, and rejection of active or
  digest-mismatched attempt references as durable evidence;
- canonical-digest contract tests that consume the committed `ar-jcs-v1`
  vectors, exercise all schema-to-I-JSON conversions, and verify the exact site
  and dependency projections plus raw-file line-ending sensitivity;
- configuration tests for TOML parsing, unknown keys, precedence, omission,
  and equivalent CLI overrides;
- adapter contract tests for filesystem, DVC, executor, and future backend
  consistency;
- integration tests using real temporary Git/DVC repositories and local
  processes;
- MCP tests using in-memory client/server calls and schema inspection;
- scientific tests using analytically known results and justified tolerances;
- failure tests covering corrupt artifacts, dirty Git state, missing tools,
  timeouts, cancellation, and interrupted writes;
- security tests covering traversal, symlink escape, command injection, and
  policy bypass;
- executor contract tests that distinguish enforced limits from monitored
  limits and reject a required process-confinement capability when unavailable;
- an end-to-end parity test in which the same tiny study is run through the CLI
  and MCP and produces equivalent finalized records.

CI should run the tiny study, not a production scientific workload. Fast unit
and schema checks should form the default validation path; real DVC integration
and end-to-end tests may be separate jobs but should remain small and offline.

## First vertical slice

The first demonstrable workflow is:

```text
define study and experiment
  → validate the evidence plan
  → freeze one immutable Run
  → materialize a DVC input
  → execute a named DVC stage as an ExecutionAttempt
  → record metrics and outputs
  → evaluate acceptance criteria
  → reproduce and compare
  → finalize a RunEvidenceManifest
  → update the study evidence map and accept a synthesis
```

This slice should include one intentionally invalid experiment and one
scientifically failing run so that structural validation, process execution,
and scientific acceptance cannot accidentally collapse into one status.

## Explicitly deferred

Do not include the following in the first implementation:

- Slurm and other schedulers;
- Nextflow;
- MLflow;
- remote MCP deployment and authentication;
- multi-repository studies;
- adaptive parameter selection;
- automated publication or DOI deposition;
- arbitrary validation plugins loaded from untrusted projects;
- a graphical dashboard.

## Current implementation focus

Roadmap Milestone 5 is complete locally through the dependency-ordered
[M4 onboarding and provisioning plan](docs/implementation_plans/M4_PLAN.md).
Its eight work packages establish the accepted ownership contracts, typed and
recoverable plans, safe Project/environment/Site/data/specification provisioning,
converged readiness, and installed empty-directory first-Run plus fresh-clone
reproduction/comparison acceptance for both distribution formats. Continue with
guided skills through the dependency-ordered
[M5 implementation plan](docs/implementation_plans/M5_PLAN.md), using the
installed CLI's structured JSON as their initial operation binding. Then
implement MCP parity at roadmap milestone 7. Do not pull accepted synthesis,
background-job semantics, schedulers, network remotes, publication, or autonomy
into either milestone.

## References

- [Intent and architecture](INTENT.md)
- [TOML 1.0 specification](https://toml.io/en/v1.0.0)
- [DVC parameter-file formats](https://dvc.org/doc/user-guide/project-structure/dvcyaml-files#parameters-files)
- [MCP Python SDK: tools](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/servers/tools.md)
- [MCP Python SDK: client and testing](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/index.md)
- [MCP Python SDK: running a server](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/index.md)
- [DVC command reference](https://dvc.org/doc/command-reference/)

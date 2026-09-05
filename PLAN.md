# Implementation Plan

- Status: proposal
- Last updated: 2026-09-02
- Related intent: [INTENT.md](INTENT.md)

## Implementation strategy

Implementation should proceed as a walking skeleton: prove one complete,
reproducible study through the CLI, DVC, validation, and MCP before adding
Slurm, Nextflow, MLflow, or autonomous experiment design.

The implementation should be delivered as independently reviewable milestones.
Each milestone must meet its exit criteria before work begins on integrations
that depend on it.

## Resolve the domain model first

Two details should be resolved and recorded as architecture decisions before
implementation begins.

### Add `ExecutionAttempt`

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

Retrying an infrastructure failure creates another attempt. Changing a
parameter, input, code revision, or environment creates a new run.

### Map framework concepts to DVC

The framework and DVC use the word "experiment" at different levels. The
mapping must be explicit:

| Framework concept | DVC representation |
|---|---|
| Project | Git/DVC repository |
| Study | Versioned framework `StudySpec`; no native DVC equivalent |
| Experiment | Framework specification referencing a DVC pipeline or stage |
| Run | Framework run manifest referencing its execution attempts; no single DVC experiment revision |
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

[execution.parameter_overrides]
resolution = [64, 128, 256]
```

A direct `argv` execution target should remain available for projects that do
not use a DVC pipeline.

## Technical baseline

Python is the proposed initial implementation language because DVC, DVCLive,
Pydantic, and the official MCP SDK are directly accessible from it.

Use:

- `pyproject.toml` and a `src/` package layout;
- Pydantic models as the canonical schemas;
- the official MCP Python SDK;
- a small CLI over the same application services as MCP;
- `pytest` for unit, contract, integration, and end-to-end tests;
- the TOML 1.0 subset for human-authored project, study, experiment, policy,
  and DVC parameter configuration;
- Markdown for scientific rationale and synthesis narrative;
- JSON for immutable machine-generated records;
- JSONL for append-only lifecycle events;
- YAML only where an integrated tool requires it, initially `dvc.yaml`;
- SQLite only as a rebuildable local query index, not as the source of truth;
- a committed dependency lockfile selected through an architecture decision.

The initial MCP server should use `stdio`. Streamable HTTP should be added only
when deploying a shared service.

## Configuration format and precedence

Human-facing framework configuration should use TOML because project and
experiment settings benefit from explicit strings, numbers, booleans, arrays,
and named tables. TOML files should stay within the TOML 1.0 subset initially
because that is the version supported for DVC parameter files.

Use the following format boundary:

| Artifact | Format |
|---|---|
| Project configuration | TOML |
| Study specification | TOML |
| Experiment specification | TOML |
| Execution and approval policy | TOML |
| DVC parameters | TOML where practical |
| Scientific rationale and interpretation | Markdown |
| Structured study synthesis | TOML |
| Finalized run manifest | JSON |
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

The frozen run plan and final run manifest must record every resolved value and
its origin. Unknown keys, malformed values, and invalid combinations are
errors. Scientific parameters must not be silently sourced from environment
variables. Environment variables should be limited to explicitly declared
site/runtime settings and secret references.

TOML has no null value, so omission means "not specified." Where an inherited
value must be cleared, the domain model should provide an explicit value such
as `enabled = false` or a named mode rather than relying on a generic null.

Framework code should not rewrite human-authored TOML unless it can preserve
comments and stable formatting. Initial commands may generate new files from
templates and validate existing files without normalizing them in place.

## Proposed repository layout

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

schemas/
skills/
examples/tiny-study/
tests/
  unit/
  contract/
  integration/
  e2e/
docs/adr/
```

A project using the framework could contain:

```text
research/
  project.toml
  policy.toml
  studies/
    channel-flow-validation/
      study.toml
      rationale.md
      experiments/
        mesh-convergence.toml
      synthesis.toml
      synthesis.md

.research/                 # ignored local state and work areas
results/                   # DVC-managed outputs and run bundles
data/                      # DVC-managed inputs where appropriate
dvc.yaml
dvc.lock
params.toml
```

Recommended ownership is:

- Git: TOML project, study, experiment, policy, validation, and structured
  synthesis configuration, plus Markdown rationale and synthesis narrative;
- `.research/`: disposable work directories, local indexes, locks, and
  transient state;
- DVC: datasets, generated results, metrics, plots, and finalized run bundles;
- Git and DVC experiment refs: promoted experiments and pointers to durable
  evidence.

## Milestones

| Milestone | Deliverable | Exit criterion |
|---|---|---|
| 0. Decisions and scaffold | ADRs, package skeleton, tooling, and tiny example | Domain vocabulary and storage ownership are unambiguous |
| 1. Domain model | Typed models, lifecycle rules, and schemas | Specifications round-trip deterministically and invalid relationships are rejected |
| 2. Local walking skeleton | File repositories, local executor, manifests, and validations | One experiment runs locally and produces an immutable, inspectable record |
| 3. DVC integration | DVC capability detection, materialization, execution, and comparison | The tiny experiment can be run, restored, and compared through DVC |
| 4. Application API and CLI | Stable commands for study, experiment, and run operations | The CLI completes the entire tiny-study workflow without direct DVC commands |
| 5. MCP interface | Typed tools and resources wrapping application services | MCP and CLI produce equivalent records and errors |
| 6. Study synthesis and skills | Evidence map, synthesis workflow, and initial skills | Multiple experiments can support a reviewable study conclusion |
| 7. Bounded autonomy | Policy decisions, budgets, approvals, and job handles | An agent can plan and execute permitted work but cannot escape declared limits |

Milestones 0 through 6 constitute the first useful release. Milestone 7 should
begin only after the deterministic application interfaces are stable.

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

Also create the tiny study that will drive every subsequent milestone.

A suitable fixture is a small deterministic convergence or curve-fitting study
with:

- one DVC-tracked input;
- two related experiments;
- several parameterized runs;
- an analytically or independently known expectation;
- scalar metrics and one plot;
- one passing and one intentionally failing validation case.

### Exit criteria

- The vocabulary ADR distinguishes a run from an execution attempt.
- Storage ownership is defined for specifications, transient state, run
  manifests, metrics, and large artifacts.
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
- `ArtifactRef`;
- `Observation`;
- `ValidationResult`;
- `Comparison`;
- `StudySynthesis`;
- `PolicyDecision`.

Important invariants include:

- every experiment belongs to exactly one study in the first release;
- every run points to an immutable experiment-spec revision;
- every artifact has exactly one owning backend;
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
→ finalize immutable manifest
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
- restrict working paths to configured roots;
- handle timeout and cancellation;
- capture stdout and stderr separately;
- write output atomically;
- record UTC timestamps and tool versions;
- preserve failed attempts.

### Exit criteria

- The tiny experiment completes from a frozen plan.
- Passing, scientifically failing, and process-failing cases remain
  distinguishable.
- Outputs and logs cannot escape the configured project roots.
- Repeating the same operation with an idempotency key cannot create duplicate
  state.

## Milestone 3: DVC adapter

Build a narrow `DvcAdapter` around documented DVC interfaces.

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
- run or queue an experiment;
- retrieve experiment parameters and metrics;
- compare experiment revisions;
- persist or promote an experiment;
- verify that required artifacts are available.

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

## Milestone 4: application services and CLI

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
study synthesize
```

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
- TOML values and equivalent CLI overrides resolve to the same frozen plan.
- Unknown TOML keys and invalid override combinations fail before execution.
- CLI exit codes distinguish invalid input, policy denial, unavailable
  capability, execution failure, and scientific validation failure.

## Milestone 5: MCP interface

Wrap the proven application services with typed MCP tools and resources.

Start with the smallest useful set:

- `project_inspect`;
- `study_validate`;
- `study_get`;
- `experiment_validate`;
- `experiment_plan`;
- `run_submit`;
- `run_status`;
- `run_get`;
- `run_compare`;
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

Long-running operations should return a framework job ID. Native asynchronous
MCP task support can be added later.

### Exit criteria

- The tiny-study workflow can be inspected and executed through an in-memory
  MCP client.
- MCP and CLI operations produce equivalent finalized records.
- No MCP handler directly contains domain, adapter, or policy logic.
- Tool results conform to their declared output schemas.

## Milestone 6: study synthesis and skills

Implement an evidence graph:

```text
Study claim
   ├── Experiment
   │    ├── Run
   │    └── ValidationResult
   └── Independent evidence or reference
```

The first skills should be:

1. `design-computational-study`;
2. `design-computational-experiment`;
3. `plan-experiment-run`;
4. `execute-and-monitor-experiment`;
5. `compare-experiment-runs`;
6. `validate-scientific-result`;
7. `synthesize-study-evidence`;
8. `reproduce-result`.

Initially, synthesis should be researcher-approved. The framework can assemble
evidence and flag gaps or conflicts, but it should not autonomously declare a
study complete.

### Exit criteria

- Every study claim reports supporting, conflicting, missing, and excluded
  evidence.
- A synthesis names the exact experiment and run revisions it includes.
- A completed study cannot omit its required synthesis record.
- Skills use only documented MCP tools and do not bypass application policy.

## Milestone 7: bounded autonomy

Only after the deterministic application interfaces are stable, add an
autonomous controller:

```text
observe → propose plan → validate → policy decision
        → approval if required → execute → verify → record
```

Implement:

- CPU, GPU, wall-time, storage, and concurrency limits;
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
- Every autonomous decision and action has an auditable reason and result.

## Test strategy

The project needs several distinct test layers:

- unit tests for model invariants, lifecycle transitions, and validation rules;
- property tests for serialization round-trips, identifier behavior, and path
  confinement;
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
  → freeze one run
  → materialize a DVC input
  → execute a named local DVC stage
  → record metrics and outputs
  → evaluate acceptance criteria
  → reproduce and compare
  → update the study evidence map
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

## Initial implementation issue

The first implementation issue should be:

> Create the domain vocabulary ADR, implement the
> `StudySpec`/`ExperimentSpec`/`Run`/`ExecutionAttempt` models, and add a tiny
> versioned study whose expected evidence is known independently.

This establishes the contract on which every adapter, MCP tool, and skill will
depend.

## References

- [Intent and proposed architecture](INTENT.md)
- [TOML 1.0 specification](https://toml.io/en/v1.0.0)
- [DVC parameter-file formats](https://dvc.org/doc/user-guide/project-structure/dvcyaml-files#parameters-files)
- [MCP Python SDK: tools](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/servers/tools.md)
- [MCP Python SDK: client and testing](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/index.md)
- [MCP Python SDK: running a server](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/index.md)
- [DVC command reference](https://dvc.org/doc/command-reference/)

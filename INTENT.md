# Intent: Agentic Computational Experiment Framework

- Status: active architectural summary
- Last updated: 2026-09-28

## Purpose

This project intends to provide an MCP tool and skill set for researchers who
design, execute, compare, validate, and reproduce computational experiments.
It should support both interactive use by a researcher and bounded autonomous
operation by an agent.

The framework builds on established tools instead of replacing them. Git and
DVC are the default foundation for versioned code, data,
parameters, metrics, artifacts, and reproducible pipeline stages. Other systems,
including MLflow, workflow engines, schedulers, object stores, and research
archives, should be available through optional adapters when their capabilities
are needed.

The framework's distinguishing responsibility is to connect a study's
scientific intent to experiments, execution, and evidence. It should record not
only which command ran, but also what question it was intended to answer, which
variables were controlled, what constituted acceptable evidence, and whether
the resulting body of evidence supports the study's conclusions.

## Intended users and modes

The primary users are researchers performing simulations, numerical analyses,
data processing, benchmarks, parameter studies, and machine-learning
experiments.

The framework should support three equivalent interaction surfaces:

- an MCP server for assistants and autonomous agents;
- a command-line interface for direct researcher use and scripting;
- a library API for notebooks, applications, and domain-specific integrations.

All three surfaces should call the same application services and produce
equivalent study, experiment, and run records. The MCP layer must not contain
the only implementation of any experiment-management behavior.

For implementation M3 / roadmap milestone 4, the accepted
[command contracts](docs/application-command-contracts.md) and
[ADR 0011](docs/adr/0011-application-cli-and-local-workspaces.md) bound the first
CLI to synchronous local execution, durable original-request redelivery, exact
historical Specs and input bindings, distinct linked reproduction Runs, local
operator-approved execution-only promotion, and read-only Study review drafts.
Fresh independent DVC execution checkouts preserve researcher source files and
transfer exact native revisions/payloads to declared durable owners. These are
implemented by the locally completed M3 application/CLI milestone. They do not
constitute accepted Study synthesis, publication, or MCP capability.

Implementation M4 / roadmap milestone 5 is governed by
[ADR 0012](docs/adr/0012-researcher-onboarding-and-provisioning.md) and the
[onboarding command contracts](docs/onboarding-command-contracts.md). It adds a
bounded local path from Project initialization or checkout diagnosis through
locked environment, Site and exact-input provisioning to the first verified
Run. WP2 implements its typed public plans and shared recoverable-delivery
semantics. WP3 implements exact Project initialization plus read-only readiness
diagnosis. WP4 implements one exact locked Python/uv preparation and verification
profile. WP5 implements exact local SiteProfile/tool bindings, private DVC roots,
and read-only binding verification. WP6 implements exact regular-file
registration, Site-local DVC object ownership, explicit binding fragments, and
fresh-checkout restoration of an already-reviewed v2 declaration. WP7 installs
complete reviewed v2 Study and Experiment declarations at absent conventional
paths and delegates doctor's final selected-experiment gate to the same
production planning admission used by `experiment plan`. WP8 proves the whole
local sequence through independent wheel and source-archive installations,
including a satisfied first Run and fresh-clone linked reproduction/comparison.

Implementation M5 / roadmap milestone 6 is governed by
[ADR 0013](docs/adr/0013-guided-skills-bindings-and-distribution.md) and the
[skill package and binding contracts](docs/skill-contracts.md). WP1 assigns the
root `skills/` tree as the canonical bundle, keeps workflow text separate from
the initial `agentic-researcher --json` binding, reconciles the first eight
skills to 15 implemented public operations and version-one schemas, and defines
fail-closed compatibility plus later equivalent MCP substitution. WP2 adds the
repository skill validator and the first `plan-experiment-run` vertical slice,
proving read-only installed-CLI planning for valid, invalid, unavailable, and
missing-information cases in disposable roots. The remaining seven skills and
cross-skill/distribution acceptance remain dependency-ordered M5 work. MCP and
new application capabilities remain roadmap milestone 7 or later.

## Goals

- Make experimental inputs, parameters, code, environment, outputs, and
  validation evidence traceable.
- Let a researcher safely initialize or diagnose a local Project, provision its
  locked environment, Site bindings, and declared inputs, and reach a first Run
  without test-only setup or hidden framework plumbing.
- Preserve the scientific intent of a study and the acceptance criteria of its
  experiments.
- Provide a DVC-first workflow without requiring a second experiment tracker.
- Support small local runs and later extension to HPC schedulers and workflow
  engines.
- Expose narrow, typed, auditable MCP operations instead of arbitrary shell
  access.
- Make interactive and autonomous runs follow the same explicit lifecycle.
- Permit safe automation through policy admission, explicit enforcement
  capabilities, approval policies, and immutable evidence records.
- Avoid duplicate artifact storage and competing sources of truth.
- Remain useful outside machine learning.

## Non-goals

- Reimplement Git, DVC, MLflow, Nextflow, Slurm, or object storage.
- Act as a general-purpose shell-execution server.
- Determine whether a scientific model is valid without researcher-supplied
  assumptions and evidence criteria.
- Promise bitwise reproducibility where hardware, parallelism, randomness, or
  numerical libraries make only bounded reproducibility realistic.
- Hide destructive, costly, or externally visible actions behind agent
  autonomy.
- Require heavyweight infrastructure for small local projects.

## Design principles

### A study is the scientific unit of work

A `StudySpec` groups the experiments needed to address a research question. It
records shared context, assumptions, evidence requirements, and synthesis
criteria. No individual successful experiment should automatically be treated
as answering the whole study.

### One experiment specification

A versioned `ExperimentSpec` describes one designed test or comparison within a
study. It contains its hypothesis, inputs, variables, execution request,
expected outputs, and validation criteria.

### One immutable Run contract

A `Run` records the exact execution intent after defaults and references have
been resolved. What happened belongs to finalized `ExecutionAttempt` and
evidence records. Neither the Run nor an earlier evidence record is silently
rewritten; corrections and later evidence create linked immutable records.

### Existing systems keep clear ownership

DVC should normally manage versioned datasets, large generated artifacts,
metrics, plots, and data-aware pipeline execution. Git owns the tracked DVC
pipeline, lock, pointer, and parameter files that declare those operations. A
DVC experiment revision is an external identity of the `ExecutionAttempt` that
produced it. The framework references those DVC identities rather than
duplicating DVC state.

### Capabilities, not product-shaped layers

Adapters implement capabilities such as experiment storage, artifact storage,
metric storage, pipeline execution, and job execution. One adapter may
implement several capabilities. In particular, the DVC adapter is expected to
implement most of them.

### Skills guide; tools enforce

Skills contain research workflows and domain-aware guidance. Deterministic
application services enforce schemas, lifecycle transitions,
framework-mediated path boundaries, resource-policy admission, and provenance
capture. Executor capabilities determine which process and resource limits are
enforced at runtime. A safety or provenance requirement must never exist only
as natural-language skill instructions.

### Evidence is part of the result

A successful process exit is not sufficient evidence of a successful
experiment. Declared scientific checks, their outcomes, and their limitations
belong in durable validation and evidence records.

Structured specifications and generated evidence records use the normative
`ar-jcs-v1` profile: a schema-defined projection serialized with RFC 8785 JCS
and digested with SHA-256. Exact references record both the profile and the
algorithm-qualified digest. Opaque files and artifact payloads are instead
digested over their exact stored octets; neither convention implies scientific
correctness or authenticity.

## Architecture

```text
 Researcher / Notebook / IDE / Autonomous Agent
                       │
        ┌──────────────┴──────────────┐
        │ CLI / Library API / MCP     │
        │ Skills and guided workflows │
        └──────────────┬──────────────┘
                       │
              Application services
     ┌─────────────────┼──────────────────┐
     │ Study and       │ Run coordinator  │ Policy engine
     │ experiment      │ and state machine│ and approvals
     │ planning        │                  │
     ├─────────────────┼──────────────────┤
     │ Provenance      │ Result comparison│ Evidence and
     │ recorder        │ and reproduction │ validation
     └─────────────────┬──────────────────┘
                       │
              Capability interfaces
     ┌──────────┬──────────┬──────────┬───────────┐
     │Study and │ Artifact │ Metrics  │ Pipeline  │ Execution
     │experiment│ store    │ store    │ runner    │ backend
     │ store    │          │          │           │
     └──────────┴──────────┴──────────┴───────────┘
                       │
                    Adapters
     ┌────────────────┬───────────────┬───────────────┐
     │ DVC            │ local/Slurm   │ optional      │
     │ Git/files/S3   │ Nextflow      │ MLflow        │
     └────────────────┴───────────────┴───────────────┘
```

The core domain and application layers should not depend directly on MCP, DVC,
MLflow, or a particular scheduler. The CLI and MCP server should be thin
adapters over the same use cases.

## Responsibility boundaries

| Concern | Default system of record |
|---|---|
| Source code, Project/Study/Experiment specifications, policy, and synthesis drafts | Git |
| DVC pipeline, lock, pointer, and parameter files | Git |
| Large or changing inputs and outputs | Configured durable artifact backend, DVC by default |
| Pipeline dependencies and cached stages | DVC |
| Generated scalar metrics, histories, and plots | Configured durable artifact backend, DVC by default |
| External execution revisions and DVC-native comparisons | DVC experiments |
| Research question, study design, and shared assumptions | Framework `StudySpec` |
| Hypothesis, variable roles, and acceptance criteria | Framework `ExperimentSpec` |
| Validation criteria and scientific evidence | Immutable framework evidence records and `RunEvidenceManifest` snapshots |
| Runtime lifecycle and scheduler job state | Framework execution service |
| Environment and hardware provenance | Framework provenance service |
| Autonomy limits and approvals | Framework policy service |
| Centralized ML tracking or model registry | Optional MLflow adapter |

The same large artifact should not normally be uploaded to both DVC and
MLflow. When an optional tracker is enabled, it should store a stable DVC or
content identifier rather than a duplicate copy unless the project explicitly
selects the tracker as that artifact's owner.

## Why DVC is the default backend

DVC can cover most experiment-management needs in a repository-centred
research workflow:

- input and output data versioning;
- remote artifact storage;
- pipeline stages, dependencies, and run caching;
- parameters stored in structured files;
- scalar metrics and metric histories;
- plots and plot comparisons;
- experiment execution, queuing, naming, comparison, and sharing;
- restoration of code, parameters, data, and results for an experiment.

This makes a Git-and-DVC workflow a coherent initial system rather than merely
the data-management portion of a larger mandatory stack.

MLflow remains useful as an optional alternative when a project needs a
centralized tracking server, database-oriented search over a large run
collection, an established organizational MLflow service, or ML-specific model
registry and serving workflows. A dashboard alone is not sufficient reason to
introduce a second experiment store; DVC Studio or other views may already meet
that need.

## Core domain model

The principal hierarchy is:

```text
Project
└── Study
    ├── Experiment
    │   ├── Run
    │   │   ├── ExecutionAttempt
    │   │   └── ExecutionAttempt
    │   └── Run
    │       └── ExecutionAttempt
    └── Experiment
        └── Run
            └── ExecutionAttempt
```

A project is an operational boundary, a study is a scientific boundary, an
experiment is a designed test, a Run is one immutable resolved execution
contract, and an ExecutionAttempt is one invocation of that contract. This
keeps repository configuration separate from the scientific question and
prevents a single invocation from being mistaken for a complete body of
evidence.

### ProjectSpec

Defines an immutable revision of the operational and administrative boundary:
repository-relative read and write roots, enabled adapter capabilities, storage
ownership, allowed executors, resource defaults and policy ceilings, required
executor enforcement capabilities, and approval rules. A project may contain
several related or independent studies.

### StudySpec

Defines a coherent scientific investigation:

- identifier, title, and owners;
- research question and intended claims;
- scope and out-of-scope questions;
- shared datasets, terminology, assumptions, and constraints;
- planned experiments and their relationships;
- evidence required to support or reject each claim;
- study-level comparison and synthesis methods;
- stopping, completion, and publication criteria;
- links to prior studies, protocols, registrations, or publications.

A study may evolve by adding new versioned experiments, but its original
questions and criteria must remain traceable. Changing a claim or completion
criterion creates a new `StudySpec` revision rather than silently altering the
interpretation of completed work.

### ExperimentSpec

Defines one proposed test, comparison, sweep, or validation activity within a
study:

- identifier, parent study, and description;
- experiment-specific hypothesis;
- inputs and their expected identities;
- controlled, independent, and observed variables;
- parameters and allowed ranges;
- random seeds and determinism expectations;
- command or workflow entry point;
- requested execution resources;
- expected outputs;
- validation and acceptance criteria.

### ArtifactRef

Refers to an input or output without assuming a storage implementation. Its
metadata record has an automatically assigned UUIDv4 and exact record digest;
it separately records the payload URI, content digest, size, media type, role,
and exactly one owning storage backend.

### Run

An immutable resolved scientific execution contract containing:

- the source `ExperimentSpec` identity;
- resolved parameters and inputs;
- code revision and dirty-worktree state;
- command and working directory;
- environment and dependency identities;
- requested resources;
- expected outputs and validation checks; and
- the time at which the contract was frozen.

Runtime state and scientific evidence do not mutate this contract.

### ExecutionAttempt

One concrete invocation of an exact `Run` contract containing:

- attempt identity, ordinal, and purpose;
- executor, requested and policy-admitted resources, and which limits were
  enforced or only monitored;
- submission, start, end, and status transitions;
- logs and output artifact references;
- process, DVC, workflow, or scheduler identities; and
- exit status or a structured termination reason.

Its lifecycle history is append-only and idempotently identifiable. Successful
execution records a process outcome only; observations and validation results
remain separate evidence records.

### RunEvidenceManifest

An immutable snapshot of the durable evidence associated with one exact Run.
It names the Run, an optional predecessor manifest, finalized execution
attempts, observations, validation results, comparisons, and artifacts by exact
typed references. Each finalized attempt transitively binds its immutable event
history and provenance. Adding evidence creates a new manifest; it does not
mutate the Run or an earlier manifest.

### Observation

An immutable generated record representing a measured or calculated quantity.
In addition to a value, it may record units, uncertainty, step, aggregation,
dataset or case, and the exact artifact reference from which it was derived.

### ValidationResult

An immutable generated record containing the assertion, validation method,
tolerance, result, exact evidence references, and limitations. It distinguishes
scientific acceptance from process completion.

### Comparison

An immutable generated record naming the exact Runs and evidence manifests that
were compared, whether their inputs and environments were compatible, which
variables changed, observed differences, and the criteria used to interpret
those differences.

### StudySynthesis

An immutable generated record connecting one exact StudySpec revision and its
claim members to evidence from one or more experiments. For every included or
excluded result it names the exact Run, `RunEvidenceManifest`, and selected
finalized ExecutionAttempt where applicable. It records conflicts, limitations,
unresolved questions, and the rationale for the study-level conclusion.
Synthesis is a deliberate, researcher-approved operation and is not inferred
merely because all planned runs completed. `synthesis.toml` and `synthesis.md`
are editable Git-owned drafts; accepting a draft creates the durable record with
an automatically assigned identifier.

## Example experiment specification

The complete tiny-study
[`ExperimentSpec`](examples/tiny-study/research/studies/finite-difference-convergence/experiments/mesh-convergence.toml)
uses TOML 1.0. Its DVC execution and validation declarations include:

```toml
[execution]
kind = "dvc-stage"
target = "simulate"
working_directory = "."
environment = []

[[execution.parameter_overrides]]
parameter_id = "step-size"
values = [0.1, 0.05, 0.025, 0.0125, 0.00625]

[resources]
cpu_cores = 1
gpu_count = 0
memory_mb = 256
wall_time_seconds = 60
scientifically_relevant = []

[[validation_checks]]
id = "second-order-range"
description = "The final observed orders must be consistent with second order"
kind = "convergence-order-range"
required_for_acceptance = true
output_id = "error-metrics"
selector = "observed_orders"
minimum = 1.8
maximum = 2.2
```

Specifications should use argument arrays rather than interpolated shell
strings. Secrets must be represented only by references to an external
credential provider and must not appear in specifications, manifests, or
logs.

## Study, Run, and attempt lifecycles

A study has a lightweight scientific lifecycle:

```text
DRAFT → ACTIVE → SYNTHESIS → COMPLETED → ARCHIVED
```

- `ACTIVE` means experiments may be added and executed under the versioned
  study design.
- `SYNTHESIS` means the collected evidence is being assessed against
  study-level claims and completion criteria.
- `COMPLETED` requires a recorded `StudySynthesis`; it is not implied by every
  experiment or run completing successfully.
- A completed study is not rewritten when follow-up questions arise. Those
  questions create a revision or a linked follow-up study.

Run preparation is separate from both scientific evidence state and process
state:

```text
RunPlan: DRAFT → VALIDATED → FROZEN

Run:     FROZEN → STAGED → EXECUTING → EXECUTED → VERIFIED → PROMOTED → ARCHIVED
                                  ↘ FAILED

Attempt: STAGED → SUBMITTED → RUNNING → SUCCEEDED | FAILED | CANCELLED | LOST
```

- `RunPlan.VALIDATED` means the proposed resolution is structurally valid and
  required capabilities appear available. Freezing closes the plan and creates
  one immutable Run with an automatically assigned identifier.
- `Run.STAGED` means its inputs and execution environment are available;
  `Run.EXECUTED` means at least one attempt succeeded. `Run.FAILED` means retry
  policy was exhausted without a successful attempt.
- `ExecutionAttempt.SUCCEEDED` records process completion only; it does not
  imply that scientific criteria passed.
- `Run.VERIFIED` means the declared checks were evaluated and recorded; it does
  not mean they all passed.
- `PROMOTED` means one exact evidence manifest and source attempt were
  deliberately selected and protected as durable evidence; sharing remains a
  separate operation.

Interactive and autonomous operation use the same transitions. Lifecycle state
is projected from append-only, idempotently identifiable events; it does not
mutate a specification revision or the frozen Run contract.

## MCP tool set

MCP tools should expose research operations rather than arbitrary DVC or shell
commands. Every tool should have strict input and output schemas, stable error
categories, and structured results. Mutating operations should accept an
idempotency key and support a dry run where meaningful.

### Inspection and planning

- `project_inspect`: report project configuration, adapters, policy, and
  capability availability.
- `project_doctor`: report bounded readiness findings and remedies without
  mutating the Project or local environment.
- `study_add`: preview and install one complete researcher-reviewed Study
  specification at its absent conventional path.
- `study_validate`: validate a study specification and its evidence plan.
- `study_plan`: report planned experiments, dependencies, coverage of claims,
  and unresolved design questions.
- `experiment_add`: preview and install one complete researcher-reviewed
  Experiment specification under its exact Study ancestry.
- `experiment_validate`: validate an experiment specification without running
  it.
- `experiment_plan`: resolve defaults, inputs, resources, expected changes, and
  required approvals.
- `executor_capabilities`: report available local, scheduler, and workflow
  execution features.

### Data and artifacts

- `data_register`: register an admitted local regular file with the selected
  artifact backend.
- `data_materialize`: retrieve and verify a declared input version.
- `artifact_list`: list artifacts associated with a study, experiment, or run.
- `artifact_verify`: verify identity, availability, and expected metadata.

### Execution

- `run_submit`: freeze and submit a validated experiment.
- `run_status`: retrieve lifecycle, scheduler, progress, and diagnostic state.
- `run_cancel`: request cancellation and record the outcome.
- `run_retry`: create another attempt of the same unchanged Run under declared
  retry policy.

### Results and reproducibility

- `study_get`: retrieve a study, its experiment graph, and evidence status.
- `study_list`: query studies by status, owner, question, or related artifact.
- `study_synthesize`: propose a reviewable synthesis draft that maps study
  claims to included evidence, conflicts, limitations, and unresolved questions
  without editing source files or completing the Study.
- `study_synthesis_accept`: resolve a researcher-approved draft to exact
  references and create an immutable `StudySynthesis` retention root.
- `run_get`: retrieve a structured run record.
- `run_list`: query runs using supported filters.
- `run_compare`: check comparability and compare parameters, observations,
  artifacts, environments, and validation results.
- `run_reproduction_check`: determine whether the recorded inputs and
  environment are sufficient to attempt reproduction.
- `run_reproduce`: create a linked reproduction run from immutable references.
- `run_promote`: create a promotion record selecting one exact Run evidence
  manifest and finalized source attempt for durable protection.
- `provenance_export`: create a portable run, experiment, or study evidence
  bundle.

When asynchronous MCP execution is implemented, long operations should return a
framework job handle immediately. Native MCP task support may be added when
client and server negotiate it, with explicit status/cancellation as a portable
fallback. The earlier M3 CLI is synchronous, has no background job handle or
public cross-process cancellation command, and records cancellation only when
observed/reconciled by the executor. CLI-process signal termination alone is not
such evidence.

## MCP resources

Resources provide inspectable context without requiring a state-changing tool
call. Canonical and contextual URI forms include:

```text
project://current
project://<project-uid>/spec/<revision>
study://<project-uid>/<study-id>/spec/<revision>
experiment://<project-uid>/<study-id>/<experiment-id>/spec/<revision>
run://<run-id>/manifest
attempt://<attempt-id>/record
run-evidence://<manifest-id>/manifest
record://<record-kind>/<record-id>
artifact-ref://<artifact-ref-id>/record
content://sha256/<content-digest>
schema://study/v1
schema://experiment/v1
policy://current
```

Artifact resources should expose metadata and safe previews by default rather
than automatically loading large or sensitive content into model context.

## Skill set

Skills compose stable public application operations into research workflows and
help a researcher or agent make explicit decisions. Their scientific guidance
and decision structure are transport-neutral. Before the MCP interface exists,
an initial binding may invoke the installed CLI with structured JSON output.
When MCP is available, skills should prefer the equivalent typed MCP tools while
retaining an explicit CLI fallback where the public operations are equivalent.
Bindings must not parse human-readable output, import internal application or
adapter objects, call DVC directly, or reimplement application policy.

### `design-computational-study`

Formulate the research question, candidate claims, scope, shared assumptions,
required evidence, experiment relationships, stopping rules, and completion
criteria. Identify where independent experiments or evidence sources are needed.

### `design-computational-experiment`

Design one test within a study by defining its hypothesis, variables,
assumptions, outputs, validation criteria, and smallest useful execution plan.

### `prepare-versioned-inputs`

Classify raw, reference, processed, and generated data; register appropriate
artifacts; verify checksums; and record origin, version, license, and
preprocessing provenance.

### `plan-experiment-run`

Resolve parameters and inputs, check available capabilities, estimate resource
use, identify missing information, and present the resolved preview, readiness,
and required approvals without freezing or executing a Run.

### `execute-and-monitor-experiment`

Submit the run, monitor its lifecycle, collect diagnostics, and apply only
declared cancellation and retry policies.

### `diagnose-failed-run`

Distinguish infrastructure, resource, environment, configuration, numerical,
and scientific failures. Preserve diagnostic evidence before proposing changes.

### `compare-experiment-runs`

Check whether runs are meaningfully comparable, identify every changed
dimension, compare observations and uncertainty, and state interpretation
limits.

### `validate-scientific-result`

Evaluate declared invariants, tolerances, reference cases, conservation laws,
convergence behavior, or expected stochastic variability. Do not infer model
validity solely from software checks.

### `synthesize-study-evidence`

Map results from multiple experiments to the study's intended claims, assess
agreement and conflicting evidence, record exclusions and limitations, and
determine whether declared completion criteria have been met. Require researcher
approval before marking a study complete or promoting a scientific conclusion.

### `reproduce-result`

Materialize the recorded code, data, parameters, and environment; create a
linked rerun; compare it under declared criteria; and report exact, bounded, or
failed reproduction.

### `package-research-evidence`

Export manifests, validation records, metrics, selected plots, checksums,
environment descriptions, and citation or archival metadata.

### `audit-experiment-provenance`

Identify mutable or missing input references, undocumented defaults, absent
seeds, unrecorded environment variables, unavailable artifacts, and unsupported
claims.

## Compatibility and dependency boundary

The first release targets CPython `>=3.11,<3.15`. Its first DVC adapter supports
the CLI version window `>=3.67.1,<3.68`, with 3.67.1 as the initial reference;
version admission and required capability probes occur before a mutating DVC
operation. DVC remains optional and is exercised through a project-pinned test
group or a separately configured compatible executable.

The repository uses uv as its single Python dependency manager, with uv 0.12.10
and `uv_build` 0.12.10 as the exact bootstrap and build references.
Routine local commands consume the committed `uv.lock` in locked mode, while CI
checks freshness and uses frozen synchronization and execution. The framework
lock describes only the control plane. Every scientific program has its own
explicit environment contract unless its Experiment deliberately selects the
framework environment.

## DVC mapping

The DVC adapter can initially implement framework operations as follows. Exact
commands are implementation details and should not leak into the stable MCP
contract.

| Framework operation | Candidate DVC operation |
|---|---|
| Register data | `dvc add` |
| Materialize inputs | `dvc pull` or `dvc checkout` |
| Reproduce pipeline | `dvc repro` |
| Run experiment | `dvc exp run` |
| Queue experiment | `dvc exp run --queue` |
| List and compare experiments | `dvc exp show` and `dvc exp diff` through documented CLI output |
| Compare metrics and plots | Documented DVC metrics and plots CLI operations |
| Protect selected evidence | Framework promotion plus a durable Git/DVC garbage-collection root |
| Share experiment and data | DVC experiment and data push operations |
| Inspect data state | `dvc status` |

The adapter must detect DVC version and capabilities rather than assuming every
installation supports an identical command set.

## Interactive workflow

A typical researcher-driven workflow is:

1. Inspect or initialize project capabilities.
2. Draft a study specification and evidence plan.
3. Define one or more experiments within the study.
4. Validate the study and its experiments, including unresolved assumptions.
5. Generate and inspect frozen execution plans.
6. Approve any costly or externally visible actions.
7. Submit and monitor runs.
8. Evaluate experiment-level scientific validation criteria.
9. Compare results with baselines, prior runs, and related experiments.
10. Synthesize the study-level evidence and unresolved questions.
11. Complete, extend, share, or archive the study deliberately.

The researcher may stop, revise, or resume at every explicit lifecycle
boundary.

## Autonomous workflow and policy

An autonomous controller may advance a run only when the transition's
machine-checkable conditions are satisfied. Its authority should be expressed
as project policy rather than inferred from a prompt.

Suggested policy classes are:
- automatically allowed: inspection, schema validation, hashing, comparison,
  planning, and bounded local smoke checks;
- allowed within declared limits: execution whose requested CPU, GPU, wall
  time, storage, concurrency, and monetary budgets pass policy admission;
- explicit approval required: large jobs, network-enabled execution, remote
  publication, artifact promotion, mutable data replacement, destructive
  cleanup, or increased budgets;
- prohibited: framework-mediated access outside allowed project roots,
  execution without a policy-required process or resource-enforcement
  capability, hidden credential capture, retroactive changes to acceptance
  criteria, deletion of evidence needed by a promoted run, or silent
  replacement of immutable records.

Policy admission constrains what the framework may request and coordinate; it
does not by itself confine an opaque child process. Run planning and attempt
records must distinguish requested and policy-admitted limits from limits that
the selected executor actually enforces, such as through a scheduler, quota,
container, control group, or operating-system sandbox. Other limits are
reported as monitored. If Project policy requires process-level filesystem or
resource confinement, planning must fail before launch unless the executor
provides the required enforcement capability.

Every autonomous action should record the initiating identity, reason,
arguments, policy decision, result, and related run or artifact.

An agent may draft a study synthesis and identify evidence gaps, but it must not
silently mark a study complete or convert an experiment-level result into a
study-level scientific claim. Completion and publication policies should be
explicit and may require researcher approval.

## Failure and retry behavior

- Preserve stdout, stderr, scheduler diagnostics, exit status, and relevant
  resource measurements before retrying after a failed attempt.
- Distinguish retryable infrastructure failures from deterministic scientific
  or configuration failures.
- A retry creates another `ExecutionAttempt` of the same unchanged Run; it does
  not overwrite the failed attempt.
- Changes to frozen parameters, environment, code, inputs, or scientifically
  relevant resource settings create a new Run. Permitted operational assignment
  changes remain attempt facts and are recorded explicitly.
- Automatic retry counts and resource escalation must be bounded by policy.

## Feature roadmap

### Minimum viable product

- Versioned `StudySpec` and `ExperimentSpec` schemas.
- Project, Study, and Experiment relationships with scoped researcher names;
  automatically identified Runs, attempts, and evidence records.
- Local execution in per-attempt work directories, with process confinement
  claimed only when the executor enforces it.
- Exact typed references, immutable `RunEvidenceManifest` snapshots, and
  append-only lifecycle events.
- Git revision, dirty state, command, parameters, seeds, environment, and
  artifact hash capture.
- Plain-file and DVC adapters.
- DVC experiment, parameter, metric, and artifact integration.
- Structured validation results.
- Run inspection, comparison, and reproduction planning.
- Explicit promotion, retention roots, and conservative deletion planning.
- MCP tools and resources backed by the same application API as the CLI.
- Dry-run support, project-root restrictions, approval policies, and audit
  records.
- A tiny end-to-end experiment fixture that can be reproduced in CI.

The first vertical slice should be:

```text
define study and experiment
  → validate the evidence plan and freeze an immutable Run
  → materialize DVC inputs
  → execute a named DVC stage as an ExecutionAttempt
  → record DVC metrics and outputs
  → evaluate acceptance criteria
  → reproduce and compare
  → finalize a RunEvidenceManifest
  → update the study evidence map and accept a synthesis
```

### Subsequent release

- Slurm execution adapter.
- Nextflow or another multi-stage workflow adapter.
- Parameter sweeps with concurrency and resource budgets.
- Asynchronous monitoring, cancellation, and bounded retry.
- Numerical tolerance, invariant, convergence, and stochastic validation
  plugins.
- Container, Conda, Spack, compiler, MPI, module, and hardware snapshots.
- Portable provenance and evidence bundles.
- Notebook integration without making notebook state the execution authority.

### Later possibilities

- Shared multi-user service with authentication and project roles.
- Object-store lifecycle and retention management.
- Signed manifests and software-supply-chain attestations.
- Institutional repository, data archive, or DOI deposition.
- Cross-project result discovery.
- Domain-specific adapter and validator SDK.
- Optional MLflow tracking and model-registry integration.
- Adaptive design-of-experiments workflows bounded by scientific and resource
  policies.

## Initial success criteria

The initial implementation is successful when it can demonstrate that:

- a researcher can describe a small experiment without writing DVC commands;
- multiple experiments can be grouped under a study without duplicating shared
  questions, assumptions, or evidence criteria;
- the MCP and CLI paths create equivalent records;
- every input and output has an inspectable identity and owner;
- a prior experiment can be reconstructed from its durable records;
- process success and scientific validation are reported separately;
- two runs can be compared with all changed dimensions made explicit;
- a study-level conclusion can be traced to its included experiments, runs, and
  validation evidence;
- an autonomous agent cannot direct framework-mediated operations outside
  configured path and resource policy boundaries;
- a run that requires process-level filesystem or resource confinement is
  rejected unless the selected executor enforces it, and attempt records
  distinguish enforced limits from monitored limits;
- the same core can later accept a scheduler or alternative tracking adapter
  without changing the experiment schema.

## Deferred design topics

- Whether a later release should support Studies spanning several Projects or
  repositories; the first release keeps each Study in one Project.
- Concrete environment-contract schemas and materializers for compiled, MPI,
  GPU, Conda, container, module, and other scientific runtimes.
- Which portable provenance or research-object format should be used for
  exported evidence bundles.
- Which scheduler or workflow adapter should follow the local and DVC
  executors.
- Authentication, authorization, and transport policy for a future shared MCP
  service.
- Signatures, attestations, and trust roots for evidence exchanged outside its
  owning Project.
- Whether a concrete centralized tracking or model-registry need justifies an
  optional MLflow adapter after DVC capabilities have been assessed.

## References

- [Model Context Protocol: tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
- [Model Context Protocol: tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)
- [DVC experiment management](https://dvc.org/doc/start/experiments)
- [DVC experiment comparison](https://dvc.org/doc/user-guide/experiment-management/comparing-experiments)
- [DVC command reference](https://dvc.org/doc/command-reference/)
- [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking)
- [Nextflow caching and resuming](https://docs.seqera.io/nextflow/cache-and-resume)
- [Nextflow reports](https://docs.seqera.io/nextflow/reports)

# Intent: Agentic Computational Experiment Framework

- Status: proposal
- Last updated: 2026-09-02

## Purpose

This project intends to provide an MCP tool and skill set for researchers who
design, execute, compare, validate, and reproduce computational experiments.
It should support both interactive use by a researcher and bounded autonomous
operation by an agent.

The framework should build on established tools instead of replacing them.
Git and DVC are the proposed default foundation for versioned code, data,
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

## Goals

- Make experimental inputs, parameters, code, environment, outputs, and
  validation evidence traceable.
- Preserve the scientific intent of a study and the acceptance criteria of its
  experiments.
- Provide a DVC-first workflow without requiring a second experiment tracker.
- Support small local runs and later extension to HPC schedulers and workflow
  engines.
- Expose narrow, typed, auditable MCP operations instead of arbitrary shell
  access.
- Make interactive and autonomous runs follow the same explicit lifecycle.
- Permit safe automation through resource limits, approval policies, and
  immutable evidence records.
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

### One immutable run record

A `Run` records what actually happened after defaults and references have been
resolved. It must not be silently rewritten after execution. Corrections or
additional analyses should create linked records.

### Existing systems keep clear ownership

DVC should normally own versioned datasets, large artifacts, parameters,
metrics, plots, experiment revisions, and data-aware pipeline stages. The
framework should reference DVC identities rather than duplicating DVC state.

### Capabilities, not product-shaped layers

Adapters implement capabilities such as experiment storage, artifact storage,
metric storage, pipeline execution, and job execution. One adapter may
implement several capabilities. In particular, the DVC adapter is expected to
implement most of them.

### Skills guide; tools enforce

Skills contain research workflows and domain-aware guidance. Deterministic
application services enforce schemas, lifecycle transitions, path boundaries,
resource policies, and provenance capture. A safety or provenance requirement
must never exist only as natural-language skill instructions.

### Evidence is part of the result

A successful process exit is not sufficient evidence of a successful
experiment. Declared scientific checks, their outcomes, and their limitations
belong in the durable run record.

## Proposed architecture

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
| Source code, study specifications, and experiment specifications | Git |
| Large or changing inputs and outputs | DVC remote and cache |
| Pipeline dependencies and cached stages | DVC |
| Parameters, scalar metrics, histories, and plots | DVC and DVCLive |
| Experiment revisions and comparisons | DVC experiments |
| Research question, study design, and shared assumptions | Framework `StudySpec` |
| Hypothesis, variable roles, and acceptance criteria | Framework `ExperimentSpec` |
| Validation criteria and scientific evidence | Framework run record |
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
    │   └── Run
    └── Experiment
        └── Run
```

A project is an operational boundary, a study is a scientific boundary, an
experiment is a designed test, and a run is one resolved execution. This keeps
repository configuration separate from the scientific question and prevents a
single run from being mistaken for a complete body of evidence.

### ProjectSpec

Defines an immutable revision of the operational and administrative boundary:
repository-relative read and write roots, enabled adapter capabilities, storage
ownership, allowed executors, resource defaults and hard limits, and approval
rules. A project may contain several related or independent studies.

### StudySpec

Defines a coherent scientific investigation:

- identifier, title, owners, and status;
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

Refers to an input or output without assuming a storage implementation. It
includes a URI, digest, size, media type, role, and exactly one owning storage
backend.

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
- executor and assigned runtime resources;
- submission, start, end, and status transitions;
- logs and output artifact references;
- process, DVC, workflow, or scheduler identities; and
- exit status or a structured termination reason.

Its lifecycle history is append-only and idempotently identifiable. Successful
execution records a process outcome only; observations and validation results
remain separate evidence records.

### Observation

Represents a measured or calculated quantity. In addition to a value, it may
record units, uncertainty, step, aggregation, dataset or case, and the artifact
from which it was derived.

### ValidationResult

Records the assertion, validation method, tolerance, result, evidence
references, and limitations. It distinguishes scientific acceptance from
process completion.

### Comparison

Records which runs were compared, whether their inputs and environments were
compatible, which variables changed, observed differences, and the criteria
used to interpret those differences.

### StudySynthesis

Connects the study's claims to evidence from one or more experiments. It records
included and excluded results, conflicts, limitations, unresolved questions,
and the rationale for the study-level conclusion. Synthesis is a deliberate
operation and is not inferred merely because all planned runs completed.

## Example experiment specification

```yaml
schema_version: 1

experiment:
  id: mesh-convergence
  title: Second-order mesh convergence
  study: channel-flow-validation
  hypothesis: Error decreases at approximately second order.

inputs:
  - name: initial_conditions
    uri: dvc://data/initial.nc
    digest: sha256:example
    role: fixed

variables:
  independent:
    - resolution
  controlled:
    - timestep
    - initial_conditions
  observed:
    - l2_error
    - observed_order

parameters:
  resolution: [64, 128, 256]
  timestep: 0.001
  seed: 1729

command:
  argv: ["python", "-m", "simulation.run"]
  working_directory: "."

environment:
  lockfile: environment.lock
  container: ghcr.io/example/solver@sha256:example

execution:
  backend: slurm
  profile: cpu-small
  resources:
    cpus: 8
    memory: 16GiB
    time: 30m

outputs:
  - name: solution
    path: results/solution.nc
  - name: convergence
    path: results/convergence.json

validation:
  - id: expected-order
    metric: observed_order
    condition:
      minimum: 1.8
    assumptions:
      - refinement ratio is two
      - timestep error is negligible at all resolutions
```

Specifications should use argument arrays rather than interpolated shell
strings. Secrets must be represented only by references to an external
credential provider and must not appear in specifications, manifests, or
logs.

## Study and run lifecycles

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

Interactive and autonomous operation should share an explicit state machine:

```text
DRAFT → VALIDATED → FROZEN → STAGED → SUBMITTED → RUNNING
      → SUCCEEDED or FAILED → VERIFIED → PROMOTED → ARCHIVED
```

- `VALIDATED` means the specification is structurally valid and required
  capabilities appear available.
- `FROZEN` means mutable references and defaults have been resolved into an
  execution plan.
- `STAGED` means inputs and the execution environment are available.
- `SUCCEEDED` means the process completed successfully; it does not imply that
  the scientific criteria passed.
- `VERIFIED` means declared checks were evaluated and recorded.
- `PROMOTED` means the result was deliberately retained or shared as durable
  evidence.

Transitions should be idempotent where practical and recorded in an append-only
event log.

## MCP tool set

MCP tools should expose research operations rather than arbitrary DVC or shell
commands. Every tool should have strict input and output schemas, stable error
categories, and structured results. Mutating operations should accept an
idempotency key and support a dry run where meaningful.

### Inspection and planning

- `project_inspect`: report project configuration, adapters, policy, and
  capability availability.
- `study_validate`: validate a study specification and its evidence plan.
- `study_plan`: report planned experiments, dependencies, coverage of claims,
  and unresolved design questions.
- `experiment_validate`: validate an experiment specification without running
  it.
- `experiment_plan`: resolve defaults, inputs, resources, expected changes, and
  required approvals.
- `executor_capabilities`: report available local, scheduler, and workflow
  execution features.

### Data and artifacts

- `data_register`: register a file or directory with the selected artifact
  backend.
- `data_materialize`: retrieve and verify a declared input version.
- `artifact_list`: list artifacts associated with a study, experiment, or run.
- `artifact_verify`: verify identity, availability, and expected metadata.

### Execution

- `run_submit`: freeze and submit a validated experiment.
- `run_status`: retrieve lifecycle, scheduler, progress, and diagnostic state.
- `run_cancel`: request cancellation and record the outcome.
- `run_retry`: create a linked attempt under declared retry policy.

### Results and reproducibility

- `study_get`: retrieve a study, its experiment graph, and evidence status.
- `study_list`: query studies by status, owner, question, or related artifact.
- `study_synthesize`: create a reviewable synthesis that maps study claims to
  included evidence, conflicts, limitations, and unresolved questions.
- `run_get`: retrieve a structured run record.
- `run_list`: query runs using supported filters.
- `run_compare`: check comparability and compare parameters, observations,
  artifacts, environments, and validation results.
- `run_reproduction_check`: determine whether the recorded inputs and
  environment are sufficient to attempt reproduction.
- `run_reproduce`: create a linked reproduction run from immutable references.
- `run_promote`: preserve or share an accepted experiment and its artifacts.
- `provenance_export`: create a portable run, experiment, or study evidence
  bundle.

Long operations should return a framework job handle immediately. Native MCP
task support may be added when client and server negotiate it, but explicit
status and cancellation tools should remain available as a portable fallback.

## MCP resources

Resources provide inspectable context without requiring a state-changing tool
call. Proposed URI forms include:

```text
project://current
study://channel-flow-validation/spec
study://channel-flow-validation/evidence
study://channel-flow-validation/synthesis
experiment://mesh-convergence/spec
run://01J.../manifest
run://01J.../events
run://01J.../logs/stderr
artifact://sha256/example
schema://study/v1
schema://experiment/v1
policy://current
```

Artifact resources should expose metadata and safe previews by default rather
than automatically loading large or sensitive content into model context.

## Skill set

Skills compose MCP tools into research workflows and help a researcher or agent
make explicit decisions.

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
use, identify missing information, and present the frozen plan and approvals
before execution.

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
| List and compare experiments | DVC Python API, `dvc exp show`, and `dvc exp diff` |
| Compare metrics and plots | DVC metrics and plots APIs |
| Preserve selected experiment | `dvc exp save` or a deliberate Git branch/commit |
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
- allowed within declared limits: execution below configured CPU, GPU, wall
  time, storage, concurrency, and monetary budgets;
- explicit approval required: large jobs, network-enabled execution, remote
  publication, artifact promotion, mutable data replacement, destructive
  cleanup, or increased budgets;
- prohibited: access outside allowed project roots, hidden credential capture,
  retroactive changes to acceptance criteria, deletion of evidence needed by a
  promoted run, or silent replacement of immutable records.

Every autonomous action should record the initiating identity, reason,
arguments, policy decision, result, and related run or artifact.

An agent may draft a study synthesis and identify evidence gaps, but it must not
silently mark a study complete or convert an experiment-level result into a
study-level scientific claim. Completion and publication policies should be
explicit and may require researcher approval.

## Failure and retry behavior

- Preserve stdout, stderr, scheduler diagnostics, exit status, and relevant
  resource measurements before modifying a failed run.
- Distinguish retryable infrastructure failures from deterministic scientific
  or configuration failures.
- A retry creates a linked attempt; it does not overwrite the failed attempt.
- Changes to parameters, environment, resources, code, or inputs create a new
  frozen plan.
- Automatic retry counts and resource escalation must be bounded by policy.

## Feature roadmap

### Minimum viable product

- Versioned `StudySpec` and `ExperimentSpec` schemas.
- Project, study, experiment, and run relationships with stable identifiers.
- Local execution in isolated run directories.
- Immutable manifests and append-only lifecycle events.
- Git revision, dirty state, command, parameters, seeds, environment, and
  artifact hash capture.
- Plain-file and DVC adapters.
- DVC experiment, parameter, metric, and artifact integration.
- Structured validation results.
- Run inspection, comparison, and reproduction planning.
- MCP tools and resources backed by the same application API as the CLI.
- Dry-run support, project-root restrictions, approval policies, and audit
  records.
- A tiny end-to-end experiment fixture that can be reproduced in CI.

The first vertical slice should be:

```text
define study and experiment
  → validate the evidence plan and freeze the run
  → materialize DVC inputs
  → execute locally
  → record DVC metrics and outputs
  → evaluate acceptance criteria
  → reproduce and compare
  → update the study evidence map
```

### Subsequent release

- Slurm execution adapter.
- Nextflow or another multi-stage workflow adapter.
- Parameter sweeps with concurrency and resource budgets.
- Asynchronous monitoring, cancellation, and bounded retry.
- Numerical tolerance, invariant, convergence, and stochastic validation
  plugins.
- Container, Conda, Spack, compiler, MPI, module, and hardware snapshots.
- Output promotion and retention policies.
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
- an autonomous agent cannot exceed configured path and resource boundaries;
- the same core can later accept a scheduler or alternative tracking adapter
  without changing the experiment schema.

## Open design decisions

- Whether a study must remain within one project or may reference experiments
  from several projects and repositories.
- How study specification revisions affect active experiments and previously
  recorded syntheses.
- Whether framework manifests are stored only as files or indexed in a local
  database for efficient queries.
- Which parts of a run manifest belong in Git and which remain generated
  evidence referenced by Git or DVC.
- The minimum environment snapshot required for local, compiled, MPI, and GPU
  experiments.
- Whether one initial workflow engine should be supported or execution should
  begin with local processes and Slurm only.
- Which portable provenance or research-object format should be used for
  exported evidence bundles.
- How project policy is represented and inherited without hiding site-specific
  scheduler or credential configuration in repositories.
- Whether DVC Studio is sufficient for the intended collaboration model before
  implementing any MLflow integration.

## References

- [Model Context Protocol: tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
- [Model Context Protocol: tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)
- [DVC experiment management](https://dvc.org/doc/start/experiments)
- [DVC experiment comparison](https://dvc.org/doc/user-guide/experiment-management/comparing-experiments)
- [DVC command reference](https://dvc.org/doc/command-reference/)
- [DVCLive](https://dvc.org/doc/dvclive)
- [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking)
- [Nextflow caching and resuming](https://docs.seqera.io/nextflow/cache-and-resume)
- [Nextflow reports](https://docs.seqera.io/nextflow/reports)

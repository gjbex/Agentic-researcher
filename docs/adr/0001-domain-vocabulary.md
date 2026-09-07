# ADR 0001: Domain hierarchy and execution identity

- Status: accepted
- Date: 2026-09-03

## Context

The framework needs stable terms for work that ranges from a research question
to an individual process invocation. Those terms will appear in configuration,
Python models, stored records, CLI commands, MCP tools, and DVC integrations.
Ambiguity at this boundary would make provenance and retry behavior unreliable.

In particular:

- a scientific investigation usually needs evidence from several related
  experiments rather than one execution;
- the framework and DVC use *experiment* at different levels;
- retrying an infrastructure failure must not silently change the scientific
  configuration;
- a successful process does not imply that scientific validation passed; and
- completing every planned execution does not by itself justify a study-level
  conclusion.

This decision defines the domain hierarchy and the distinction between a
resolved run and an invocation of that run. Exact identifier syntax, storage
ownership, retention rules, and configuration precedence remain separate
decisions.

## Decision

### Hierarchy

Use the following hierarchy:

```text
Project
└── Study
    └── Experiment
        └── Run
            └── ExecutionAttempt
```

In the first release:

- a project may contain many studies;
- a study belongs to one project and may contain many experiments;
- an experiment belongs to exactly one study and may produce many runs;
- a run belongs to exactly one immutable experiment-specification revision;
  and
- an execution attempt belongs to exactly one run.

Objects cannot be reparented. Moving work to another parent creates a new
object with explicit provenance linking it to the earlier object.

### Project

A `Project` is the operational and administrative boundary. It defines the
repository root, enabled adapters, allowed executors, storage policy, resource
defaults, and approval policy. It is not itself a scientific claim.

The initial implementation assumes one project maps to one Git repository and,
when enabled, one DVC repository.

### Study and StudySpec

A `Study` is a coherent scientific investigation organized around one or more
research questions or intended claims. It owns the shared assumptions,
terminology, evidence plan, stopping criteria, and synthesis criteria that
connect its experiments.

`StudySpec` is a versioned declaration of that design. The study identity is
stable across revisions, while each specification revision is immutable.
Changing a research question, intended claim, or acceptance or completion
criterion creates a new revision. Completed evidence continues to reference
the exact revision under which it was produced.

A study follows the scientific lifecycle:

```text
DRAFT → ACTIVE → SYNTHESIS → COMPLETED → ARCHIVED
```

These states belong to the study aggregate and are projected from lifecycle
events; they do not mutate an existing `StudySpec` revision.

`COMPLETED` requires an explicit `StudySynthesis`. It is not inferred from the
status of the study's experiments or runs.

### Experiment and ExperimentSpec

An `Experiment` is one designed test, comparison, parameter sweep, or
validation activity within a study. It has a stable identity within that study.

`ExperimentSpec` is an immutable, versioned declaration of the experiment. It
defines the hypothesis, variable roles, input requirements, parameter space,
execution target, expected outputs, and validation criteria. A run always
references one exact `ExperimentSpec` revision rather than a mutable latest
version.

Changing the experiment design creates a new `ExperimentSpec` revision. A
materially different scientific purpose creates a new experiment rather than a
revision of an unrelated experiment.

### RunPlan

A `RunPlan` is the mutable preparation object used to resolve an experiment
specification into an executable configuration. Its preparation states are:

```text
DRAFT → VALIDATED → FROZEN
```

Validation establishes that the plan is structurally valid and that required
capabilities appear available. Freezing resolves defaults and mutable
references and creates a `Run`. A `RunPlan` is not evidence and cannot be
submitted for execution before it is frozen.

### Run

A `Run` is an immutable scientific execution contract. It contains the exact:

- `ExperimentSpec` revision;
- input identities;
- parameter values and random seeds;
- code revision and recorded dirty-worktree state;
- command or workflow target;
- dependency and execution-environment identities; and
- requested executor resources that can affect results.

The frozen contract never changes. Runtime state, observations, validation
results, and artifact references are attached through immutable records and
append-only events rather than by rewriting the contract. An immutable
`RunEvidenceManifest` names an exact snapshot of those records without becoming
another revision of the Run.

Changing any frozen field creates a new run. This includes changing an input,
parameter, seed, code revision, dependency environment, execution target, or
scientifically relevant resource setting.

A run can have several execution attempts, but only one attempt may be selected
as the source of its promoted evidence. Additional successful invocations are
retained as diagnostic or reproducibility evidence; they are not silently
treated as independent scientific replicates. Planned replicates, including
runs with different random seeds, are distinct runs.

Run-level evidence states include:

```text
FROZEN → STAGED → EXECUTING → EXECUTED → VERIFIED → PROMOTED → ARCHIVED
                            ↘ FAILED
```

- `EXECUTED` means at least one attempt completed successfully.
- `FAILED` means retry policy is exhausted and no attempt completed
  successfully; one failed attempt does not necessarily make the run failed.
- `VERIFIED` means all declared checks were evaluated and recorded; it does not
  mean that every check passed.
- `PROMOTED` means a result was deliberately selected for durable retention or
  sharing.

A run may also reach a terminal state with no successful attempt. Failure
details belong to its attempts and are summarized by the run projection.

### ExecutionAttempt

An `ExecutionAttempt` is one concrete invocation of a run: a local process, a
scheduler job, or one DVC experiment execution. It records operational facts
such as:

- attempt identity and ordinal within the run;
- executor and assigned runtime resources;
- submission, start, and end times;
- process or scheduler identity;
- exit status and termination reason;
- stdout, stderr, and diagnostic references; and
- produced artifacts before they are verified or promoted.

An attempt has an operational lifecycle:

```text
STAGED → SUBMITTED → RUNNING → SUCCEEDED | FAILED | CANCELLED | LOST
```

For a purely local executor, `SUBMITTED` may be an immediate recorded
transition. Lifecycle transitions are append-only and idempotent where
practical.

Retrying an infrastructure or executor failure creates another attempt for the
same run only when the frozen run contract is unchanged. If a retry changes a
frozen field, the framework creates a new run. Re-executing a scientifically
failed configuration with modified parameters or tolerances is therefore not a
retry.

### Evidence semantics

The following statements are deliberately independent:

```text
attempt succeeded
≠ run verification checks passed
≠ run was promoted as evidence
≠ study claims were supported
≠ study was completed
```

An attempt can succeed while producing results that fail validation. A run can
be verified with failing validation results because verification means that the
checks were performed. Study claims are assessed only through an explicit
`StudySynthesis`. For every included or excluded result, the synthesis names the
exact Run, `RunEvidenceManifest`, and selected finalized ExecutionAttempt where
applicable, together with conflicts, limitations, and rationale.

### Mapping to DVC

The framework owns the scientific hierarchy; DVC owns data and pipeline
versioning where its adapter is enabled.

| Framework concept | DVC representation |
|---|---|
| Project | Git/DVC repository |
| Study | Versioned `StudySpec`; no native DVC equivalent |
| Experiment | `ExperimentSpec` referencing a DVC stage or pipeline |
| Run | Immutable framework execution contract; related attempts are collected by exact evidence manifests, with no single DVC experiment revision |
| ExecutionAttempt | One `dvc exp run` process or scheduler job, linked to its resulting DVC experiment revision |
| Observations | DVC metrics and plots |
| Large evidence | DVC-tracked artifacts |

A DVC experiment revision is recorded as an external identity of the
`ExecutionAttempt` that produced or resolved it. It represents neither a
framework `Experiment` nor the immutable framework `Run`, and it does not
replace the framework attempt identity. Retrying the same unchanged Run may
create another attempt and another DVC experiment revision without mutating the
Run. Framework records store DVC identifiers and references rather than copying
DVC's metrics, plots, dependency graph, or artifact state.

An `ExperimentSpec` should normally reference a named DVC stage. A direct
argument-array execution target remains valid when a project does not use a DVC
pipeline.

## Consequences

- CLI and MCP interfaces can expose the same terms and lifecycle semantics.
- Infrastructure retries remain distinguishable from changes to scientific
  inputs.
- Run manifests can be immutable while execution progress is represented by
  append-only attempt and lifecycle records.
- DVC can manage experiment revisions and artifacts without becoming the owner
  of study design or synthesis.
- Comparisons and syntheses must name exact specification revisions, immutable
  Run references, and evidence-manifest references. This increases
  record-keeping but prevents conclusions from drifting when specifications or
  accumulated Run evidence change.
- The implementation needs separate models for `RunPlan`, `Run`, and
  `ExecutionAttempt`; collapsing them into one mutable record would violate this
  decision.
- Exact identifier formats, storage locations, promotion rules, and error
  categories must be decided in later ADRs before their dependent milestones
  are implemented.

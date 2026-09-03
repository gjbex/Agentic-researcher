# ADR 0003: DVC stage references and direct execution

- Status: accepted
- Date: 2026-09-03

## Context

An `ExperimentSpec` must identify how its scientific program is invoked without
making the core domain depend on DVC or duplicating a pipeline definition. Most
repository-centred experiments should use the dependencies, outputs, caching,
metrics, plots, and experiment revisions already described by `dvc.yaml`.
However, the local walking skeleton and projects without a DVC pipeline still
need a small, safe direct-execution path.

DVC and the framework express commands differently. A DVC stage owns a command
string that may use shell syntax. The framework's direct execution contract is
an argument vector and must not invoke a shell. Treating those forms as
interchangeable would either duplicate DVC configuration or weaken the direct
executor's safety boundary.

This decision defines the two execution-target forms, their validation and
freezing rules, and the common outcome expected from their adapters. Exact DVC
version compatibility, error taxonomy, and filesystem confinement are decided
separately.

## Decision

### Execution-target forms

`ExperimentSpec.execution` is a closed, discriminated choice in the first
release:

| Kind | Meaning | Required project capability |
|---|---|---|
| `dvc-stage` | Reference one named stage in an existing, version-controlled `dvc.yaml` | Enabled DVC execution and pipeline adapter |
| `argv` | Execute one program directly from an explicit argument vector | Enabled local executor |

An experiment declares exactly one kind. The framework does not infer a kind
from repository contents and does not silently fall back from one kind to the
other.

A missing DVC installation, missing stage, invalid parameter mapping, or
unsupported DVC feature is a validation or capability failure for a
`dvc-stage` experiment. It is not permission to run a guessed direct command.
Likewise, enabling DVC does not convert an `argv` experiment into a DVC stage.

### DVC stage references

For `kind = "dvc-stage"`, the execution specification records:

- one concrete DVC target, either a stage name in the working directory's
  `dvc.yaml` or DVC's qualified `path/to/dvc.yaml:stage` form;
- a repository-relative working directory;
- the planned framework parameter overrides; and
- explicitly declared runtime environment settings.

The target is data, not a fragment of command-line syntax. Wildcards, recursive
directory targets, multiple targets, and injected DVC options are not accepted
as a single stage reference. DVC may still reproduce the target's required
upstream dependency graph according to its normal stage semantics.

The existing `dvc.yaml` is authoritative for the stage command, dependencies,
outputs, parameter dependencies, metrics, and plots. The framework:

- does not copy the stage command into `ExperimentSpec`;
- does not generate or rewrite `dvc.yaml` in the first release;
- does not independently reinterpret the stage dependency graph; and
- invokes DVC through an argument vector, never by interpolating a shell
  command around the target or override values.

DVC stage commands themselves may contain shell syntax. They are treated as
trusted, version-controlled project code. The framework does not parse them to
claim shell-free execution. A future approval for a DVC-backed run must be tied
to the exact frozen code and pipeline identities so that a changed stage
command invalidates the approval.

The DVC adapter uses `dvc exp run <target>` for a concrete execution attempt.
This preserves DVC's experiment tracking rather than treating a plain
`dvc repro` invocation as the framework run identity. Whether DVC executes the
stage command or restores an unchanged result from its cache is an operational
fact recorded on the `ExecutionAttempt`; either outcome still requires output
identity and validation checks.

### DVC parameter overrides

Scientific parameter values remain typed domain values. A parameter sweep in
an `ExperimentSpec` produces separate `RunPlan` instances, and freezing a plan
selects exactly one value for every DVC override in that `Run`.

Before freezing, the DVC adapter validates that each framework parameter maps
to exactly one parameter dependency declared for the target stage. The
resolved mapping includes the parameter-file path and key. A missing or
ambiguous mapping is an error. The adapter serializes the frozen typed value to
a `--set-param` (`-S`) argument; callers cannot supply raw override expressions
or additional DVC flags through a parameter value.

The exact resolved parameter mapping, parameter-file identity, `dvc.yaml`
identity, and relevant `dvc.lock` identity are captured with the frozen run's
dependency or environment identities. DVC's temporary update of a parameter
file during `exp run` does not become an unrecorded source of scientific
configuration.

The first adapter implementation supports scalar string, Boolean, integer, and
finite floating-point values already represented by the domain model. DVC or
Hydra sweep expressions are not passed through: sweeps are expanded into
framework runs before execution.

### Direct argument-vector execution

For `kind = "argv"`, the execution specification records:

- a non-empty argument vector whose first item identifies the program;
- a repository-relative working directory; and
- explicitly declared runtime environment settings.

The local executor passes the vector directly to a process API with shell
evaluation disabled. It does not join arguments into a command string. Shell
evaluation forms such as `sh -c` or `bash -c` are outside the first-release
contract; a version-controlled script file may be invoked as an ordinary
argument when a project genuinely needs shell scripting.

The executor applies project resource limits, timeout and cancellation policy,
path confinement, and environment filtering before launch. It captures stdout
and stderr separately and records process identity, UTC timestamps, exit
status or termination reason, and produced artifact identities on the
`ExecutionAttempt`.

Direct execution does not change artifact ownership. Its outputs, logs, and
finalized records follow ADR 0002 and may still be registered with a DVC-backed
artifact store after execution.

### Validation and freezing

Run-plan validation is side-effect free. It establishes that:

- the project enables the executor required by the declared kind;
- the target or program is structurally valid and available through that
  executor's capability checks;
- the working directory and declared inputs and outputs are within project
  policy;
- every planned parameter value is within its scientific domain;
- every DVC parameter mapping is unique and declared by the target stage; and
- required environment and dependency identities can be resolved.

Freezing records the exact execution kind, target or argument vector, working
directory, environment settings, selected parameter values, code identity,
pipeline and dependency identities, and value origins. Changing any of those
frozen values creates a new `Run`. Changing the execution form or the designed
stage/program normally also requires a new `ExperimentSpec` revision.

A DVC experiment revision does not exist when the run is frozen. The adapter
records each resulting DVC experiment revision as an external identity of the
corresponding `ExecutionAttempt` and links it to the immutable `Run`. Retrying
the same run may therefore produce another DVC revision without mutating the
run contract.

### Common execution boundary

Both execution kinds implement the same application-facing executor port. The
application submits a frozen `Run` and receives operational facts for an
`ExecutionAttempt`; it does not call DVC or process APIs directly.

Both adapters must preserve the same distinctions:

```text
executor invocation succeeded
!= declared outputs were found and identified
!= scientific validation checks passed
!= evidence was promoted
```

Adapter-specific identifiers and cache behavior are recorded as provenance,
but observations and validation results use the same domain models regardless
of execution kind.

## Consequences

- DVC-backed experiments reuse one authoritative pipeline definition instead
  of duplicating commands, dependencies, and outputs in framework TOML.
- The direct executor remains small, shell-free, and suitable for the local
  walking skeleton and projects without DVC pipelines.
- DVC stages and direct commands have honestly different trust boundaries: a
  versioned DVC stage may use shell syntax, while direct execution may not.
- Typed framework sweeps create distinct frozen runs instead of delegating
  scientific run identity to opaque DVC or Hydra sweep expressions.
- Missing DVC capabilities fail explicitly; fallback cannot silently change
  provenance, caching, or execution semantics.
- The application layer can coordinate both paths through one executor port,
  while DVC and subprocess details remain in adapters.
- Plan validation for DVC-backed experiments requires stage and parameter
  inspection, which is more work than accepting an arbitrary command string
  but prevents ambiguous overrides and configuration drift.

The following remain deferred:

- supported DVC versions and feature-detection rules;
- exact error categories exposed by the application, CLI, and MCP layers;
- path canonicalization, symlink handling, and executable allowlists;
- DVC queueing, remote execution, and scheduler integration;
- multiple targets or arbitrary pipeline slices in one run; and
- additional workflow engines such as Nextflow.

## References

- [DVC `exp run` command](https://dvc.org/doc/command-reference/exp/run)
- [DVC `dvc.yaml` files and stage definitions](https://dvc.org/doc/user-guide/project-structure/dvcyaml-files)
- [DVC `repro` command and target syntax](https://dvc.org/doc/command-reference/repro)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)

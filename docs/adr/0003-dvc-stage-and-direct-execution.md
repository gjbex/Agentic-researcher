# ADR 0003: DVC stage references and direct execution

- Status: accepted
- Date: 2026-09-03
- Amended: 2026-09-15 (first DVC adapter identity, repository-state, and
  inspection contracts)
- Amended: 2026-09-18 (isolated execution baseline, ADR 0011)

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

For the application/CLI milestone, [ADR 0011](0011-application-cli-and-local-workspaces.md)
selects fresh independent execution checkouts at an admitted clean baseline.
Expected parameter/lock effects below occur within that execution replica;
the user's source checkout is preserved. Exact experiment revisions and objects
must be transferred and verified through declared durable owners before
finalization. The library adapter's existing recorded-dirty path is unchanged;
dirty-state isolation is initially unsupported by production CLI composition.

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

### DVC experiment and repository identities

The durable external identity of a DVC experiment revision is a
`NamedIdentity` with:

```text
id       = "dvc-experiment-revision"
kind     = "dvc-experiment-revision-v1"
value    = <project_uid> "@git-" <object_format> ":" <experiment_oid>
```

`project_uid` is the canonical lowercase UUIDv4 from the exact ProjectSpec.
`object_format` is the lowercase Git object format reported by the repository,
initially `sha1` or `sha256`, and `experiment_oid` is the full lowercase commit
object ID returned by the structured experiment query and verified as a commit
by Git. Short hashes, DVC-generated display names, `refs/exps/...` paths,
workspace rows, and aliases such as `latest` are locators or diagnostics, not
this identity.

The attempt also records one repository-baseline identity:

```text
id       = "dvc-repository-baseline"
kind     = "dvc-repository-baseline-v1"
value    = <project_uid> "@git-" <object_format> ":" <baseline_oid>
           "/" ("clean" | "dirty-sha256:" <lowercase_sha256>)
```

The full baseline commit is resolved before freezing. A dirty digest uses the
`git-dirty-tree-v1` projection: normalized Git porcelain-v2 entries for every
non-ignored tracked change and untracked path, sorted by logical POSIX path and
rename source. Each entry includes index and worktree states, rename source when
present, object mode, and either the SHA-256 digest of exact file bytes, the
exact symlink target, or an explicit absent marker. Non-UTF-8 paths or symlink
targets are unsupported. The projection is serialized and digested with
`ar-jcs-v1`.
Ignored DVC cache/tmp state and framework runtime state are not part of this
projection. Repository and worktree physical paths remain diagnostic and do
not enter the portable identity.

The baseline and experiment identities are both required to interpret an
attempt. The experiment commit must resolve in that exact Project repository
and have the recorded baseline as its DVC experiment baseline. A matching Git
object ID in another Project namespace does not silently substitute for the
recorded external identity.

### Repository-state admission and drift

Repository state is classified before freeze, immediately before the mutating
command, and after the command:

| State | Admission and required behavior |
|---|---|
| Clean baseline | Admitted. Freeze the full baseline object ID and `clean`; any later Git-visible change is post-freeze drift. |
| Recorded dirty baseline | Admitted only when Project policy allows dirty DVC execution. Freeze `git-dirty-tree-v1`; the exact projection must match immediately before submission. |
| Unrecorded dirty state at planning | Reject with `state.dirty-repository`. The caller must clean the tree or explicitly plan and freeze the dirty state. |
| Post-freeze drift | Reject before submission with `reference.stale` and `effect = none`. An intentional change requires a new Run; the frozen Run is never edited to follow the workspace. |
| Expected DVC experiment effects | Admit creation of one experiment commit/ref and workspace changes matching that commit. Git-tracked changes may contain only the frozen parameter files and relevant `dvc.lock`; declared DVC outputs, metrics, and plots are verified separately as owned payloads. |
| Unexpected tracked metadata change | A change to `dvc.yaml`, `.dvc` pointer or project configuration, source, specifications, or any other non-allowlisted tracked path is `conflict.concurrent-change`. Reconcile the observed experiment before retrying; an intentional metadata change requires a new Run. |

Expected experiment effects are attempt facts, not a mutation of the Run.
Creating the DVC experiment may have succeeded even if later verification
fails, so errors observed after submission use `partial`, `complete`, or
`unknown` effect semantics from ADR 0007 and name the reconciliation query.
No unresolved attempt permits speculative resubmission.

### DVC 3.67.1 inspection and command surface

The first adapter uses only the following version-scoped surfaces. Every
argument is constructed by the adapter and passed without shell evaluation.
JSON means UTF-8 JSON validated against an adapter-owned projection; bounded
text means UTF-8 text with at most 1 MiB, 4,096 lines, and 4,096 bytes per line.
JSON stdout is limited to 8 MiB and rejects duplicate members, non-finite
numbers, unsafe integers, trailing data, and an unexpected projected shape.
Project policy may impose smaller limits.

| Operation | DVC 3.67.1 surface | Semantic contract |
|---|---|---|
| Version admission | `dvc --version` | Bounded one-line version grammar. `dvc version` may be retained as diagnostics, but its prose is not parsed as a capability contract. |
| DVC-root check | `dvc root` | Bounded one-line path, cross-checked with the anchored Git/Project roots and `.dvc` metadata. No mutation. |
| Stage discovery | `dvc stage list --name-only --fail [<dvc.yaml>]` | Bounded newline-delimited names. There is no JSON form; exact target grammar and unique membership are checked independently. |
| Workspace/cache status | `dvc status --json --no-updates [<target>]` | Projected JSON. Import update checks are disabled so admission does not contact an unapproved source. |
| Local-cache materialization | `dvc checkout --with-deps <target>` | Exit status only; prose is diagnostic. Anchored paths and exact payload bytes are verified before and after. |
| Explicit-remote materialization | `dvc pull --with-deps --remote <name> <target>` | Exit status only; prose is diagnostic. The milestone admits only an explicitly bound local-filesystem test remote, then verifies exact bytes. |
| Synchronous experiment | `dvc exp run --name <attempt_name> --no-hydra [--set-param <mapping>]... <target>` | Exactly one target and one internally encoded scalar per frozen mapping. No JSON result; stdout/stderr are diagnostics and never supply the experiment identity. |
| Experiment lookup and metrics | `dvc exp show --json --sha --rev <baseline_oid>` | Projected JSON. Embedded per-revision `error` objects are explicit unavailable facts; an error for a required selected-revision field fails that operation even when the command exits zero. Before/after inventories must identify exactly one expected new full commit ID. |
| Parameter and metric comparison | `dvc exp diff --json --all --param-deps <a_oid> <b_oid>` | Projected JSON tied to the two exact attempt revisions and their declared parameter/metric paths. |
| DVC-owned path comparison | `dvc diff --json --show-hash <a_oid> <b_oid>` | Projected JSON is supporting provenance only; framework SHA-256 verification of materialized payload bytes remains authoritative. |
| Retention branch creation | `dvc exp branch <experiment_oid> <branch_name>` | Exit status only; prose is diagnostic. The exact Git ref is read back and verified under ADR 0005. |

The adapter uses Git's machine-oriented plumbing to pin and verify the Git
root, full baseline and experiment commits, object format, porcelain-v2 dirty
projection, before/after tracked diff, and retention ref. These Git facts are
part of repository admission, not substitutes for DVC experiment lookup.

DVC 3.67.1 has no accepted JSON surface for stage listing, materialization,
experiment execution, or retention-branch creation. It has no `dvc params show`
command. Queueing (`--queue`, `--run-all`, and `dvc queue ...`), Hydra or raw
sweep expressions, multiple/recursive/pipeline targets, network-backed remote
operations, pass-through flags, and destructive commands are unavailable to
this adapter milestone. Whether DVC executed a stage or restored it from cache
is recorded as `unavailable` unless a supported structured query proves it.
Plots are treated as declared, materialized artifacts and verified by exact
bytes; human or Vega rendering output is not parsed as durable plot identity.

### Selected-stage parameter dependency projection

Because DVC 3.67.1 does not expose an adequate machine-readable command for
selected-stage parameter dependencies, the adapter reads the exact pinned
`dvc.yaml` bytes without rewriting them. The `dvc-parameter-dependencies-v1`
projection is deliberately narrow:

1. the file is UTF-8, no larger than 1 MiB, and contains one YAML document;
2. duplicate mapping keys, aliases, anchors, merge keys, and explicit tags are
   rejected as `capability.unsupported` for this projection;
3. the top-level `stages` value and selected concrete stage are mappings;
4. only that stage's `params` sequence is interpreted;
5. a scalar entry denotes one key in DVC's default `params.yaml`; a mapping
   entry contains exactly one portable parameter-file path and a non-empty
   sequence of scalar dotted keys; and
6. whole-file dependencies, templated/expanded stage definitions, collection
   values, duplicate `(file, key)` pairs, and every other ambiguous shape are
   unsupported.

The resulting ordered `(parameter_file, key)` pairs are matched one-to-one
with the ExperimentSpec mappings and digested with the exact `dvc.yaml` and
parameter-file identities before the Run freezes. The adapter does not project
or reinterpret `cmd`, `deps`, `outs`, `metrics`, `plots`, `foreach`, `matrix`,
or graph semantics. `dvc stage list` remains the independent check that the
concrete target exists.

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
- [DVC `exp show` command](https://dvc.org/doc/command-reference/exp/show)
- [DVC `exp diff` command](https://dvc.org/doc/command-reference/exp/diff)
- [DVC `stage list` command](https://dvc.org/doc/command-reference/stage/list)
- [DVC `status` command](https://dvc.org/doc/command-reference/status)
- [DVC `diff` command](https://dvc.org/doc/command-reference/diff)
- [DVC `checkout` command](https://dvc.org/doc/command-reference/checkout)
- [DVC `pull` command](https://dvc.org/doc/command-reference/pull)
- [DVC `exp branch` command](https://dvc.org/doc/command-reference/exp/branch)
- [DVC `dvc.yaml` files and stage definitions](https://dvc.org/doc/user-guide/project-structure/dvcyaml-files)
- [DVC `repro` command and target syntax](https://dvc.org/doc/command-reference/repro)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)

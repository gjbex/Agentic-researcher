# Milestone 2 Implementation Plan: DVC Adapter

- Status: complete (local library scope; hosted compatibility results pending)
- Prepared: 2026-09-14
- Roadmap correspondence: [PLAN.md](../../PLAN.md) Milestone 3, "DVC adapter"
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  and the [accepted decisions](../adr/)
- Depends on: completed [Milestone 1 implementation plan](M1_PLAN.md), including
  its tiny local study and final acceptance packages

## Outcome

Milestone 2 will leave the repository with one narrow, offline-testable DVC
adapter behind backend-independent ports. The adapter will inspect an exact
Git/DVC repository, admit a supported DVC executable and required capabilities,
materialize and verify declared inputs, resolve one named DVC stage and its
typed parameter mappings, execute a frozen `Run` through `dvc exp run`, and
link the resulting DVC experiment revision to one immutable
`ExecutionAttempt`.

The same application evidence path used by the local executor will finalize
logs and outputs, evaluate the Run's declared checks, and create an immutable
`RunEvidenceManifest`. Two separately frozen parameterized Runs will be
comparable through exact DVC metric and experiment identities without treating
a DVC experiment revision as a framework Experiment or Run.

The milestone also provides the DVC-side primitive for creating and verifying
a durable retention root selected by a later framework promotion service. It
does not expose a public CLI, perform autonomous promotion, configure a network
remote, or implement garbage collection.

Milestone 2 is complete only when the tiny study can be restored into a clean
temporary checkout from a local test remote, executed through its named DVC
stage, reloaded as exact framework evidence, compared across two parameterized
Runs, and recovered safely after injected failures without parsing human DVC
output as a durable contract.

## Numbering note

The implementation-plan files use the zero-based sequence established by
`M0_PLAN.md` and `M1_PLAN.md`. Consequently, this `M2_PLAN.md` implements the
roadmap section currently titled "Milestone 3: DVC adapter" in `PLAN.md`.
Roadmap and plan-file references should always include the capability name when
there is any risk of ambiguity.

## Starting point

The current implementation provides:

- the backend-independent domain contract, exact references, canonical digests,
  immutable evidence records, lifecycle projections, and schema registry from
  implementation milestone 0;
- strict TOML discovery and loading, deterministic Run planning and freezing,
  exact filesystem repositories, anchored path authorization, artifact
  finalization, validation, and recoverable orchestration from implementation
  milestone 1;
- a common executor port and a direct-`argv` local adapter that uses exact
  argument arrays with shell evaluation disabled;
- a DVC-shaped `ExperimentSpec` execution variant whose frozen Run selects one
  typed value for each declared parameter override; and
- a Project fixture that declares DVC as an executor and durable owner, plus two
  declarative DVC-stage experiments.

The verified repository baseline after local-walking-skeleton acceptance on
2026-09-15 is 642 passing tests under CPython 3.11.16 and uv 0.12.10, with
schema freshness, lock freshness, Ruff lint, and Ruff formatting passing.

Work packages 1 through 10 establish the governing contract, executable
admission, typed port, closed command grammar, bounded subprocess boundary, and
offline Git/DVC fixture, real repository/stage inspection and exact DVC
planning identities, and bounded file-object restoration and exact-revision
artifact registration/verification, and synchronous experiment execution with
shared framework evidence and restart-safe reconciliation, followed by
exact-attempt scalar metric queries and native/framework comparison, then
caller-authorized create-once local retention, and clean-clone acceptance:

- concrete read-only DVC port operations now inspect the pinned repository and
  selected stage; file-only materialization and artifact verification are
  implemented, as are the DVC executor, exact-attempt comparison, and local
  protected retention primitive;
- the tiny study fixture now has reviewable Git-owned DVC metadata, a
  DVC-tracked analytic input, and passing, scientific-failure, and
  process-failure stages exercised in disposable repositories;
- the injected DVC planning resolver independently checks a real concrete
  stage and its bounded parameter dependencies before freezing;
- orchestration selects the frozen execution kind without cross-backend fallback
  and shares policy, lifecycle, finalization, validation, and manifests;
- the executor queries exact experiment revisions using the narrow JSON
  inventory projection; selected-revision parameter/scalar metric queries and
  native diffs now feed immutable framework Comparisons. Sequence measurements
  use verified artifact bytes rather than omitted DVC report values; broad
  workspace histories, rendered plot histories, and status remain unavailable;
- the protected-ref primitive roots an exact authorized execution manifest and
  complete native-file inventory, persists an immutable receipt, and rechecks
  protection on redelivery without force updates or native resubmission.
- the clean-Git-clone end-to-end family materializes input through the port,
  executes controlled success/failure cases, reloads complete typed evidence,
  proves same-key redelivery/conflict, comparison, local retention, and recovery.
  Endpoint compatibility CI is configured; hosted matrix results are not local
  acceptance evidence and are required before release-wide compatibility claims.

A globally installed DVC 3.67.1 executable was available while preparing this
plan. It is useful for read-only contract discovery but is not compatibility
evidence. The implemented reference environment must come from the exact
repository `dvc-test` dependency group or an explicitly bound external
executable whose identity, version, and capabilities are recorded.

Implementation milestone 1's tiny-study end-to-end and documentation acceptance
packages are complete. The DVC work therefore extends a proven local
application path and must continue to reuse its Git-owned scientific program
rather than introducing a separate solver.

## Contract reconciliation completed by work package 1

The accepted documents originally left two boundaries that had to be made
literal before a mutating adapter could be implemented:

1. `PLAN.md` previously listed running or queueing an experiment while ADR 0003
   deferred DVC queueing. The roadmap now requires one synchronous
   `dvc exp run`; queue flags and commands remain deferred.
2. ADR 0005 previously deferred exact backend ref naming. It now defines
   `refs/heads/agentic-researcher/retained/v1/<project_uid>/<promotion_id>`,
   immutable create/conflict behavior, and read-back verification. This
   milestone implements only that adapter primitive against an already
   authorized exact selection; it does not implement promotion policy or a
   public promotion command.

ADR 0003 now names the supported DVC 3.67.1 machine-readable and bounded-text
surfaces. The reference executable provides JSON for `dvc status`,
`dvc exp show`, and `dvc exp diff`; `dvc stage list` provides a documented
`--name-only` form but no JSON form, and `dvc params show` is not available in
3.67.1. Parameter dependencies therefore use the explicit bounded read-only
`dvc-parameter-dependencies-v1` projection instead of an assumed JSON command.

## Milestone boundaries

### In scope

- Exact DVC 3.67.1 reference installation in a non-default `dvc-test`
  dependency group, plus admission of compatible `>=3.67.1,<3.68` externally
  bound executables.
- Side-effect-free executable, version, plugin, operation-capability, Git/DVC
  repository, and metadata inspection before mutation.
- Narrow backend-independent DVC ports and a subprocess-based adapter that
  invokes only documented commands through explicit argument arrays.
- Named and qualified single-stage resolution without generating or rewriting
  `dvc.yaml`.
- A bounded, tested parameter-dependency inspection contract and serialization
  of frozen scalar values to individual `--set-param` arguments.
- Exact identities for the Git revision and dirty state, DVC executable and
  version, adapter capability report, `dvc.yaml`, relevant `dvc.lock`, parameter
  file, selected stage, inputs, and outputs.
- Offline input materialization and artifact verification from a disposable
  local filesystem DVC remote.
- Synchronous `dvc exp run` execution through the common application-facing
  executor boundary.
- Capture of stdout, stderr, exit status, timeout, cancellation, experiment
  revision, cache/execution facts that can be proven, and structured errors.
- Retrieval of metrics and experiment comparisons through documented JSON
  output, followed by backend-independent Observation, ValidationResult,
  Comparison, and manifest construction.
- A small Git-owned DVC pipeline fixture plus one small DVC-owned input and
  generated results; all ownership must be explicit and reviewable.
- A DVC-side primitive that creates and verifies one protected local Git/DVC
  retention root for an exact authorized evidence closure.
- Unit, adapter-contract, local integration, clean-checkout, fault-injection,
  and library-level end-to-end tests that require no network service.

### Deferred

- A public CLI and its human/JSON rendering and exit-code mapping.
- MCP tools, resources, SDK dependencies, and transport parity.
- DVC queueing, `--run-all`, Hydra sweeps, multiple targets, recursive targets,
  arbitrary pipeline slices, and scheduler or remote execution.
- Network-backed DVC remotes, `dvc exp push`, `dvc push`, credentials, and
  provider-specific DVC plugins or extras.
- Automatic generation, normalization, migration, or rewriting of `dvc.yaml`,
  `dvc.lock`, `.dvc` pointer files, or parameter files outside DVC's documented
  experiment operation.
- Importing DVC's Python package or private APIs into the framework.
- The complete `run promote` application service, promotion approval,
  publication, sharing, archive transfer, withdrawal, and synthesis retention
  roots.
- `dvc exp remove`, local or remote `dvc gc`, deletion planning, force flags,
  and any operation that can remove an authoritative or sole copy.
- Cross-project shared-cache inventory, disaster recovery, replication policy,
  and remote retention guarantees.
- DVC versions outside the accepted 3.67 release line and compatibility claims
  for every later 3.67 patch until release CI provides evidence.
- Process-level filesystem sandboxing. Framework-managed paths remain confined,
  while the DVC process and its version-controlled stage command are recorded
  honestly as not sandboxed unless a future executor proves otherwise.

## Design rules for implementation

1. Keep domain and application code independent of DVC. DVC-specific command,
   repository, revision, cache, and output details remain behind ports or in
   adapter-owned values that are converted to existing domain identities.
2. Invoke the selected `dvc` executable through exact argument arrays with
   shell evaluation disabled. Never import DVC internals or offer arbitrary
   caller-supplied flags.
3. Treat `dvc.yaml` as the authoritative pipeline definition. The framework
   neither copies the stage command into its TOML nor independently executes or
   rewrites the DVC dependency graph.
4. Treat a DVC experiment revision as an external identity of one
   `ExecutionAttempt`, never as the framework Experiment, Run, attempt ID, or
   promotion decision.
5. Freeze every identity that can change scientific meaning before execution.
   A changed DVC version, stage, pipeline file, parameter mapping, parameter
   file, relevant lock state, code state, or materialized input creates or
   requires a new Run rather than another attempt of the old Run.
6. Expand framework sweeps into separate typed Run requests. Pass exactly one
   scalar value for every frozen DVC override; do not forward Hydra, comma,
   range, expression, or raw override syntax.
7. Prefer documented JSON output. A non-JSON DVC surface is accepted only when
   package 1 defines a narrow grammar, size bound, encoding, version scope, and
   failure behavior covered by fixture outputs.
8. Keep human-formatted stdout and stderr as bounded diagnostic artifacts.
   Never derive durable experiment identity, metric meaning, or mutation
   success solely from prose output.
9. Inspect and pin repository state before mutation and verify it immediately
   before execution. Distinguish an already recorded dirty tree from unrecorded
   post-freeze drift and from metadata changes created by the admitted DVC
   operation.
10. Reuse the anchored path resolver for the repository, working directory,
    parameter file, input, output, log, and temporary paths. Reject symlinks in
    framework-mediated materialization and verification paths.
11. Preserve DVC's native ownership boundary. Git owns DVC metadata and source;
    DVC owns selected data and generated payloads; `.research/`, `.dvc/cache/`,
    and `.dvc/tmp/` remain transient local state.
12. Verify exact artifact bytes independently of DVC status. A DVC hash or
    cache hit locates data; the framework's recorded content digest verifies
    the exact payload it cites.
13. Make every mutating operation idempotent and recoverable. Journal intent,
    command submission, observed DVC revision, registered artifacts, and
    durable completion so redelivery cannot create a second experiment merely
    because process memory was lost.
14. Keep process success, DVC experiment creation, output availability,
    validation, comparison, promotion, and retention-root verification as
    separate facts.
15. Never run cleanup or deletion as an incidental repair. Corrupt or missing
    cache objects, refs, metadata, or outputs produce typed evidence or errors
    and preserve diagnostics.
16. Add no dependency outside the explicit DVC contract. The base installation
    must remain importable and testable without DVC, and remote extras remain
    absent until their own contract tests exist.

## Target application flows

### DVC-backed execution

```text
discover and pin Project and Git/DVC repository roots
  -> load exact Project/Study/Experiment TOML
  -> resolve the explicitly bound DVC executable
  -> admit version and operation capabilities without mutation
  -> inspect repository identity, dirty state, target, and parameter mapping
  -> materialize and verify declared DVC-owned inputs
  -> resolve typed values and freeze pipeline, parameter, tool, and input identities
  -> persist the immutable Run and policy decision
  -> reserve one attempt ordinal under the canonical request key
  -> revalidate repository, executable, and authorized paths
  -> invoke dvc exp run for exactly one target with exact scalar overrides
  -> identify the resulting DVC experiment revision through a structured query
  -> finalize logs, metrics, plots, outputs, and attempt provenance
  -> evaluate every frozen validation check
  -> persist exact evidence and a graph-valid RunEvidenceManifest
  -> return framework refs plus the namespaced DVC revision identity
```

### Comparison

```text
resolve two exact Runs, manifests, selected attempts, and DVC revisions
  -> verify both revisions remain available and belong to those attempts
  -> invoke the bounded DVC experiment-diff query in JSON mode
  -> validate returned parameter and metric identities
  -> construct and persist one backend-independent Comparison record
  -> append a successor evidence manifest rather than mutating either Run
```

### Retention-root primitive

```text
receive one already authorized exact selection and protected evidence closure
  -> verify the selected successful attempt and DVC revision
  -> verify every required DVC-owned object locally
  -> create the accepted protected Git/DVC ref idempotently
  -> resolve the ref back to the exact experiment state
  -> record a receipt containing exact ref and object identities
```

The retention primitive is not callable from a public interface in this
milestone. The later promotion application service supplies the policy
decision, promotion record, closure calculation, and user-facing operation.

## Work plan

The packages are dependency-ordered. Each package finishes with focused tests
passing and any affected schemas, compatibility declarations, or fixture
metadata regenerated and reviewed.

### 1. Reconcile the DVC contract and create the traceability map

- Status: complete (2026-09-15)

- Add a Milestone 2 contract map to `tests/README.md` linking every roadmap exit
  criterion and applicable ADR rule to a unit, adapter-contract, integration,
  or end-to-end test destination.
- Reconcile the queueing mismatch between `PLAN.md` and ADR 0003. The default
  resolution is synchronous experiment execution in this milestone and
  explicit deferral of queueing.
- Amend or extend the accepted retention decision with the exact protected-ref
  namespace, immutable naming inputs, create/conflict semantics, and read-back
  verification required by the adapter primitive. Do not invent these rules
  only inside adapter code.
- Define the exact namespaced external identity used for a DVC experiment
  revision and the exact repository/baseline identity needed to interpret it.
- Define the repository-state matrix: clean; recorded dirty state frozen into
  the Run; unrecorded post-freeze drift; expected DVC experiment changes; and
  unexpected tracked metadata changes. State which cases are admitted, which
  require a new Run, and which are errors.
- Inventory every required DVC command on the 3.67.1 reference executable.
  Record which surfaces are JSON, which have a bounded documented text grammar,
  and which requested capabilities are unavailable.
- Decide the smallest parameter-dependency inspection contract. If DVC 3.67.1
  exposes no adequate machine output, allow a narrow read-only YAML projection
  of only the selected stage's declared parameter dependencies; keep commands,
  dependencies, outputs, and graph semantics opaque to the framework.
- Define operation-specific error mappings to ADR 0007 for missing executable,
  incompatible version, unsupported output, missing repository, missing or
  ambiguous stage, dirty-state conflict, stale metadata, failed command,
  timeout, cancellation, missing object, corrupt artifact, and partial effect.

Exit evidence: the governing documents, test map, external-identity grammar,
dirty-state matrix, retention-ref contract, and reference CLI capability table
agree before a mutating DVC command is added.

Completion evidence: `PLAN.md` now limits this milestone to synchronous
execution; ADR 0003 defines the namespaced revision/baseline identities,
repository-state matrix, DVC 3.67.1 command surfaces, and bounded parameter
projection; ADR 0005 defines the immutable local retention namespace and
read-back semantics; ADR 0007 defines operation-specific errors; and
`tests/README.md` maps every roadmap exit criterion to planned test layers.
The command inventory was checked against an installed DVC 3.67.1 executable,
but that global installation is discovery evidence only and does not satisfy
package 2's lock-backed compatibility requirement.

### 2. Add the reproducible DVC profile and capability admission

- Status: complete (2026-09-15)

- Add `[dependency-groups].dvc-test = ["dvc==3.67.1"]` and update `uv.lock`
  with the repository-required uv 0.12.10. Do not add DVC to base runtime
  dependencies or import it from framework code.
- Extend project metadata tests to prove the exact reference pin, admitted
  `>=3.67.1,<3.68` range, and absence of DVC from the base dependency set.
- Resolve either the explicitly selected site executable or the lock-backed
  reference executable. Once an explicit executable is selected, never fall
  back silently to another `dvc` on `PATH`.
- Capture executable bytes or stable installation identity, full parsed DVC
  version, adapter version, Python/runtime identity where observable, and
  operation-specific capabilities without recording host paths as portable
  identity.
- Probe each required command and output mode without rewriting repository
  metadata. Version admission is necessary but not sufficient.
- Keep read-only inspection available where safe for an incompatible version,
  but reject all mutation with `capability.incompatible` or the more specific
  unavailable/unsupported code.
- Add deterministic fake-executable tests for missing, malformed, prerelease,
  below-range, above-range, and locally modified version output, plus real
  reference-version tests under the `dvc-test` group.

Exit evidence: the base package imports and tests without DVC, while the exact
group admits DVC 3.67.1 and rejects unsupported versions and missing
operation-specific capabilities before side effects.

Completion evidence: `pyproject.toml` and `uv.lock` now provide the non-default,
exact `dvc-test` reference profile without adding DVC to runtime or development
dependencies. `adapters/dvc/admission.py` resolves only the selected executable,
fingerprints its exact bytes, parses the admitted `>=3.67.1,<3.68` version range,
records the adapter and explicitly unavailable runtime identity, and probes all
ten package-1 command surfaces using side-effect-free `--help` invocations.
Mutation admission rejects incompatible versions and unavailable or unsupported
operation capabilities with typed, no-effect framework failures. Deterministic
fake-executable tests cover missing and explicit-path selection, malformed,
prerelease, below-range, above-range, and modified versions, trusted executable
identity, every probe argv, and mutation rejection. The lock-backed real DVC
3.67.1 executable passes the same admission path under `--group dvc-test`; the
base profile passes with the real-executable test skipped because DVC is absent.

### 3. Define DVC ports and the bounded command boundary

- Status: complete (2026-09-15)

Expected modules include `ports/dvc.py` and adapter-owned command/result types
under `adapters/dvc/`.

- Define narrow operations for capability inspection, repository snapshot,
  stage binding, input materialization, status, synchronous experiment
  execution, experiment lookup, metric retrieval, comparison, artifact
  verification, and retention-root creation/verification.
- Use immutable typed request/result values. Include exact repository and
  working-directory capabilities, argument vectors, timestamps, exit status,
  bounded diagnostic refs, parsed output version, and effect/reconciliation
  facts where applicable.
- Keep adapter types out of domain records. Convert repository, DVC executable,
  stage, experiment revision, cache, and output facts into existing
  `NamedIdentity`, `ArtifactRef`, and attempt provenance values at the
  application boundary.
- Implement one subprocess command runner that accepts only adapter-constructed
  argument tuples, a pinned executable, an authorized working directory, a
  filtered environment, bounded timeout/cancellation policy, and framework-
  owned log streams.
- Set `shell=False`, close and reap every child, preserve stdout and stderr
  separately, and do not accept command strings, caller options, environment
  interpolation, or arbitrary DVC pass-through flags.
- Bound all captured machine output and diagnostics. Reject invalid UTF-8,
  duplicate JSON members, non-finite numbers, unsafe integers, trailing data,
  and schema shapes outside the adapter's tested versioned parsers.
- Add fake-runner contract tests that assert the exact argv and prove no shell,
  global cwd, ambient environment, or unapproved flag can enter an operation.

Exit evidence: every planned DVC capability has one typed port method and a
bounded command construction test; neither domain nor application modules
import DVC or execute ad hoc subprocess commands.

Completion evidence: `ports/dvc.py` defines immutable request/result values and
twelve typed methods spanning all eleven planned capability areas, with exact
repository and working-directory capabilities, domain-facing identities and
artifacts, command evidence, diagnostic references, timestamps, effect state,
and reconciliation facts. `adapters/dvc/commands.py` owns a closed factory for
the ten admitted DVC 3.67 command surfaces; direct construction is guarded and
operands reject option, wildcard, abbreviated-revision, unsafe-ref, and raw
parameter-mapping forms. `adapters/dvc/runner.py` is the sole DVC subprocess
boundary, rechecks executable bytes, revalidates the anchored working directory,
filters the environment, fixes `shell=False` and all process options, captures
stdout and stderr separately through bounded readers, and terminates, kills,
and reaps on cancellation, timeout, or output failure. Its immutable results
record exact argv, UTC timestamps, exit status, output-contract version,
diagnostic references, bounded byte counts, effect, and reconciliation need.
`adapters/dvc/output.py` implements the versioned bounded-text and strict JSON
envelopes, rejecting invalid UTF-8, duplicate members, non-finite numbers,
unsafe integers, trailing data, excessive size/lines, and non-object roots.
WP2 version/help admission now uses the same runner. Unit and fake-launcher
contract tests verify every argv, fixed subprocess options, authorized cwd,
ambient-environment exclusion, guarded construction, output bounds, strict
parsing, stale identity rejection, capability-before-mutation admission,
cancellation/timeout reconciliation, and child reaping. Package-layout tests
prove domain and application modules import neither DVC nor `subprocess`.

### 4. Build the offline tiny Git/DVC fixture

- Status: complete (2026-09-15)

- Start only after implementation milestone 1's Git-owned scientific program,
  local direct-`argv` fixtures, and acceptance run are complete. Reuse that
  scientific implementation rather than adding a second solver for DVC.
- Initialize the tiny study as a normal Git/DVC repository and commit the
  minimal `.dvc/` metadata, `dvc.yaml`, `dvc.lock`, `params.toml`, DVC pointer
  metadata, ignore rules, source, and explanatory documentation.
- Keep `dvc.yaml` hand-reviewable and authoritative. Define named stages for
  the passing scientific case and controlled scientific-failure case, with
  explicit dependencies, scalar parameter dependencies, metrics, plots, and
  outputs that agree with the Experiment specifications.
- Add one small, documented analytic reference input owned by DVC even though
  its test payload is small. Git owns the pointer and provenance explanation;
  DVC owns the payload and its exact content identity.
- Keep source, TOML specifications, `params.toml`, pipeline metadata, and small
  explanatory fixtures in Git. Keep materialized results and DVC cache/tmp
  state out of Git.
- Do not commit a host-specific default remote or credentials. Test helpers
  create an isolated local filesystem remote, seed it with the fixture input,
  and configure it only inside disposable repositories.
- Add a fixture builder that creates a fresh Git/DVC repository or clone,
  verifies tracked metadata is clean, and never runs against the source
  checkout's DVC cache or result paths.
- Document what the analytic reference, metric history, plot, passing stage,
  scientific-failure stage, and process-failure fixture prove and do not prove.

Exit evidence: a disposable repository using DVC 3.67.1 can materialize the
input and execute each named fixture stage offline, while Git status remains
clean except for the exact DVC experiment effects expected by the test.

Completion evidence (2026-09-15): the tiny study reuses the local
finite-difference program through a hand-reviewable `dvc.yaml`, committed lock
state and parameter file, and a Git-owned pointer for one exact analytic
reference payload. The fixture builder excludes checkout runtime state, creates
fresh Git, DVC cache, site-cache, local-config, and local-remote paths, seeds
the documented payload, deletes its materialization and cache, and restores it
offline before returning a clean repository. Integration tests under the exact
locked DVC 3.67.1 profile execute `simulate` and `simulate-invalid`, assert the
deterministic metric and plot identities, and preserve the nonzero diagnostic
from `simulate-process-failure`; 3 focused tests pass. No remote or credentials
are committed. The full base/profile-visible suite passes all 645 tests. This
fixture test does not claim the repository adapter, `dvc exp run`,
metric-history retrieval, or framework evidence integration.

### 5. Inspect repository, stage, parameters, and frozen identities

- Status: complete (2026-09-17)

- Inspect and pin the Git root, DVC root, baseline Git revision, recorded dirty
  state, `.dvc/config` identity where relevant, selected executable, and
  operation capability report without mutation.
- Parse only the closed DVC target grammar: one stage name in the declared
  working directory or one qualified `path/to/dvc.yaml:stage`. Reject absolute
  paths, traversal, wildcards, directories, multiple targets, options, empty
  components, and ambiguous spellings before calling DVC.
- Verify named and qualified stages through the package-1 inspection contract.
  A missing stage or unsupported stage-list surface is a typed capability or
  reference failure, never a cue to execute a guessed command.
- Resolve every frozen framework parameter to exactly one selected-stage
  parameter dependency containing a portable parameter-file path and key.
  Reject missing, duplicate, ambiguous, undeclared, collection, and unsupported
  mappings.
- Serialize Boolean, integer, finite binary64, and string values through one
  reviewed scalar encoder. Produce one adapter-owned `--set-param` argument per
  mapping; no caller supplies raw `path:key=value` text.
- Capture raw-octet identities of `dvc.yaml`, the parameter file, relevant
  `dvc.lock`, DVC pointer metadata, selected input objects, and stage-binding
  projection in the Run's dependency identities before freeze.
- Extend the planning identity resolver and capability checks so a DVC Run
  freezes only after real adapter inspection. Preserve the local resolver path
  and keep both execution kinds explicit.
- Re-read every mutable identity immediately before execution. A changed
  binding fails with a stale-state error and requires re-planning; it never
  mutates the frozen Run to match the workspace.
- Test named and qualified targets, each scalar type, exact argument ordering,
  missing/ambiguous mappings, target injection, clean and recorded-dirty
  states, and post-freeze pipeline/parameter/input drift.

Exit evidence: one DVC-backed Run freezes with exact pipeline, parameter,
toolchain, repository, and input identities, and any relevant change produces a
new Run or a typed stale/conflict error before mutation.

Implementation evidence (2026-09-17): `DvcRepositoryInspector` implements the
read-only repository-snapshot and stage-binding port operations;
`DvcPlanningIdentityResolver` integrates them with `RunConfigurationService`
and supplies `verify_run` for the later executor's pre-submission check. Git
plumbing uses a closed, bounded, shell-free read-only boundary. Inspection
cross-checks pinned Project/Git/DVC roots, re-reads the admitted DVC version,
captures full baseline and `git-dirty-tree-v1`, and pins config, pipeline,
lock presence/bytes, parameter files, explicit input bindings, payload SHA-256,
and pointer metadata. Exact toolchain and capability identities enter the Run.

The portable declarations now retain explicit `parameter_file` and `key` fields
on DVC overrides; omission remains representable for declarative domain
fixtures, while actual DVC planning rejects it. The two DVC Experiment fixture
revisions and their Study plan were advanced together. Project policy exposes
`allow_dirty_dvc_execution = false` by default; recording a dirty baseline also
requires the resolver's explicit `record_dirty=True`. Local identity resolution
remains an explicit injected path. The application validates selected scalar
values through an optional backend-neutral planning protocol.

PyYAML is a declared, locked runtime dependency for the bounded read-only
projection; no DVC Python API is imported. The projection rejects aliases,
anchors, tags, duplicate/merge keys, multiple documents, expanded stages,
stage-specific `wdir`, collection values, and ambiguous mappings. Scalar strings
use DVC's documented
[basic override quoting](https://hydra.cc/docs/advanced/override_grammar/basic/#quoted-values)
rather than JSON escaping;
process-control, interpolation, and missing-value expressions are unsupported.
Qualified pipeline mappings become cwd-relative CLI file operands.

The 96 focused unit/contract checks cover target grammar, YAML bounds and
shapes, scalar encoding, mapping order/conflicts, portable dirty states,
renames, symlink targets, deleted paths, version drift, planning/freeze checks,
and local resolver dispatch. Offline DVC 3.67.1 integration tests freeze an
actual Run, reject pipeline/parameter/input/pointer/lock/config drift, admit
explicitly authorized dirty baselines, resolve nested stages and working
directories, and verify all four scalar types through a disposable experiment
probe. Input materialization, DVC object integrity, executor orchestration,
experiment-revision discovery, and framework evidence remain packages 6 onward.

Completion validation: the full isolated locked DVC profile passes all 751
tests; the isolated base profile passes 737 tests with 14 DVC-only checks
skipped. Ruff lint/format, schema freshness, offline lock freshness, and
`git diff --check` pass. MCP, scheduler, and network-service integration tests
were not run. Exact suite commands:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest -q
```

### 6. Implement input materialization and DVC artifact verification

- Status: complete (2026-09-17)

- Implement DVC-owned input materialization through the DVC port using only
  authorized Project paths. Prefer checkout from an already available cache;
  use pull only when an explicitly configured remote and network policy permit
  it. The contract suite uses a local filesystem remote and no network.
- Record whether each payload was already materialized, restored from local
  cache, or fetched from the configured local test remote. Do not describe a
  materialized file or cache object as an additional authoritative owner.
- Reject symlinks or path replacement at every framework-mediated destination.
  Revalidate the anchored entry before and after DVC materialization and before
  hashing.
- Implement the DVC-backed artifact-store behavior needed by existing
  finalization and validation ports: exact capture/registration where DVC owns
  the result, byte readback, content hashing, availability inspection, and
  verification against both the framework ArtifactRef and DVC state.
- Define stable DVC artifact locators that contain enough repository, revision,
  and path identity to resolve the payload without using `latest`, workspace
  state, or display names as durable identity.
- Preserve the separation between DVC object identity and the framework's
  SHA-256 over exact payload octets. A cache locator cannot override a digest
  mismatch.
- Make materialization idempotent for identical requests and return a conflict
  for the same key with another input identity, repository, remote, or path.
- Add clean-clone tests for present cache, local-remote restoration, missing
  remote, missing object, corrupt cache object, wrong bytes, path escape,
  symlink materialization, partial write, and redelivery.

Exit evidence: the exact declared input and a finalized output can be restored
and verified from a clean temporary checkout using only Git metadata plus the
disposable local DVC remote, with corruption reported distinctly from absence.

Implementation evidence (2026-09-17): `DvcInputMaterializer` implements exact
file-object restoration through the typed DVC materialization operation. It
prefers verified workspace/cache bytes, permits pull only from an explicitly
bound configured filesystem remote, and records per-path origins. Its injected
journal binds the request key to repository, baseline, Project, metadata,
destination, remote identity, and exact MD5/SHA-256/size expectations. Submission
intent, observed process evidence, and the terminal materialization checkpoint
survive restart; recovery verifies bytes without re-running a completed write
or inventing a lost exit status. Paths, parents, metadata, and the baseline are
checked around submission. Local-remote replicas are independently verified
with no-follow directory-relative IO before DVC can obscure corruption as a
failed fetch. Partial failures retain diagnostics and reconciliation context;
no force, network remote, push, or cleanup operation is introduced.

`DvcArtifactStore` implements the existing capture/read/verify artifact-store
port and the DVC artifact-verification operation. Capture registers an already
DVC-owned cached payload without copying it into a second owner or rewriting
DVC metadata. Its canonical locator binds Project UID, full Git commit,
metadata file, selected stage where applicable, and exact payload path. Bounded
Git plumbing reads metadata at that commit; readback verifies cache bytes
against both DVC MD5 and the framework SHA-256/size, independently of workspace
state. Missing cache bytes are an explicit unavailable result, while corrupt
bytes and unavailable revision metadata remain distinct typed errors.

The implemented boundary is deliberately file-only: standalone output-only
pointers and concrete cached stage outputs with Git-owned source and standalone
pointer dependencies. Directory objects, imports, upstream stage dependency
graphs, advanced/noncached output options, redirected caches, and hardlink or
symlink cache modes fail closed. DVC system/global configuration is isolated;
only canonical lowercase Project/local config sections and copy/reflink cache
materializations are admitted. The DVC child remains not sandboxed. See the
[supported file-object contract](../dvc-artifacts.md) for constructors, locator
semantics, supported metadata, and recovery limitations. Tiny-study Project
revision 4 authorizes its `data` writable root without changing ownership.

The 66 focused checks pass under locked DVC 3.67.1: 39 file-data unit checks,
15 command/boundary contract checks, and 12 offline integration checks. They
cover exact workspace/cache/remote origins, same-key conflicts for another
identity/path/remote/repository, symlinks and escapes, cache and remote
corruption versus absence, partial writes, parent/metadata replacement,
checkpoint loss, and restart redelivery. The clean-clone test uses the existing
artifact-finalization service, reloads its exact ArtifactRef records, and
restores the input, metrics and plot from Git metadata plus the disposable
local remote. Workspace drift cannot change exact-revision readback.

Completion validation: the full locked DVC profile passes all 802 tests; the
final base profile passes 776 tests with 26 DVC-only checks skipped. The final
focused DVC slice, Ruff lint/format, schema freshness, offline lock freshness,
and `git diff --check` pass. MCP, scheduler, and network-service integration
tests were not run. DVC execution orchestration, experiment discovery,
structured metric/history queries, comparison, and retention remain packages
7 onward. Exact suite commands:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_data.py tests/contract/test_dvc_commands.py \
    tests/integration/test_dvc_materialization.py -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest -q
```

### 7. Execute and recover DVC-backed Runs

- Status: complete (2026-09-17)

Expected modules include a DVC implementation of the existing executor port
and a backend-neutral orchestration selection above the current local-only
service.

- Implement the DVC executor through the common application-facing executor
  contract. Admit only a frozen `dvc-stage` Run and one enabled DVC executor;
  never fall back to the direct-`argv` adapter.
- Construct exactly one synchronous `dvc exp run <target>` invocation with the
  adapter-generated scalar override arguments, approved environment, and no
  queue, sweep, force, recursive, pipeline, or arbitrary pass-through options.
- Record `STAGED` and `SUBMITTED` before the command can have an ambiguous
  effect, then record the DVC control process and `RUNNING` state. Apply the
  same bounded timeout, cooperative cancellation, child reap, and separate log
  handling as the local executor.
- Snapshot the relevant experiment inventory before submission and query it
  through documented structured output after completion. Identify one exact
  resulting DVC experiment revision without scraping `dvc exp run` prose.
- Record the DVC revision as a namespaced external attempt identity, together
  with the exact argument vector, DVC version, repository/baseline identity,
  parameter mapping, timestamps, exit status, and capability report.
- Record whether execution or cache restoration occurred only when the adapter
  can prove that distinction from supported structured state. Otherwise record
  it as unavailable rather than infer from terminal text.
- Generalize orchestration by executor selection while preserving the proven
  local behavior. Keep shared lifecycle, artifact, validation, manifest,
  policy, idempotency, and reconciliation logic in the application layer.
- On interruption after DVC submission, reconcile the experiment inventory and
  exact revision before deciding whether execution completed, failed, remains
  active, or is lost. Never launch another DVC experiment while a prior effect
  is unresolved.
- Preserve unsuccessful attempts and available logs/diagnostics. DVC command
  failure, scientific validation failure, output finalization failure, timeout,
  cancellation, and lost reconciliation remain distinct.
- Inject failures before and after submission, revision discovery, artifact
  registration, attempt sealing, validation, and manifest publication; prove
  same-request redelivery does not create a duplicate DVC revision or framework
  record.

Exit evidence: one frozen DVC Run produces one finalized attempt linked to one
exact DVC experiment revision and one graph-valid manifest; every injected
boundary is absent or recoverable without speculative re-execution.

Implementation evidence (2026-09-17): `DvcProcessExecutor` implements the common
executor port for one frozen `dvc-stage` Run, one admitted DVC executable, and
one enabled DVC executor. The closed command factory constructs exactly one
synchronous invocation with an attempt-stable name and typed scalar overrides.
Frozen identities and anchored paths are rechecked before submission. The
adapter journals submission intent before launch, records the control PID and
strong process token, and applies bounded timeout/cancellation with private
process-group termination, child reap, and separate bounded logs. The child is
not filesystem-sandboxed; CPU/memory/GPU limits remain unavailable.

The narrow DVC 3.67 inventory projection validates the documented JSON array,
requested baseline, full revision IDs, and selected parameter values. Required
structured errors fail closed even on CLI exit zero. Before/after inventory
and Git checks identify one expected new experiment commit; unexpected source,
input, configuration, index, mode, or baseline drift remains unresolved. Exact
namespaced revision/baseline identities, invocation, version/capabilities,
environment identity, timestamps, exit status, and runtime context are retained.
Execution versus cache restoration is explicitly unavailable, not inferred
from terminal prose. This identity projection is not the metric/history/diff
service planned in package 8.

`RunApplication` and `RunRuntime` select the executor without cross-backend
fallback and reuse shared policy, lifecycle, finalization, validation, and
manifest publication. Existing local API aliases and journal namespaces are
preserved. `DvcAttemptArtifactStore.bind_attempt` selects the observed commit
for the common finalizer and validator, never HEAD or the baseline. Without a
proven revision, unsuccessful attempts preserve logs rather than speculative
DVC outputs. Recovery reloads the persisted frozen Run instead of replanning
against modified parameter/lock files, queries structured inventory, and never
resubmits a recorded DVC effect. A live process or ambiguous inventory blocks;
missing command outcome, or command success without an exact revision, is LOST
rather than an invented successful exit. Another DVC invocation requires a
new explicitly planned request rather than an automatic retry.

The 38 executor unit checks cover malformed/ambiguous inventory, frozen-input
and post-submission drift, distinct failure/timeout/cancellation/lost outcomes,
live-process reconciliation, and before/after adapter checkpoints. Real
subprocess checks prove control/child cleanup and pipe draining on timeout and
cancellation. The 13 offline integration checks use locked DVC 3.67.1 and the
disposable repository fixture. They prove exact-revision artifact capture,
graph-valid manifest publication, scientific failed findings independently of
command success, and full service reconstruction after ten lifecycle/journal
and immutable-record publication interruptions. Same-request redelivery
creates at most one DVC invocation/revision and one attempt/manifest record.
See the [developer execution/recovery contract](../dvc-artifacts.md) and
`tests/integration/test_dvc_execution.py` for explicit runtime wiring.

Completion validation: the final full locked DVC profile passes all 853 tests,
including the 51 new execution/recovery checks. The final base profile passes
814 tests with 39 DVC-only checks skipped. Ruff lint/format, schema freshness,
offline lock freshness, and `git diff --check` pass. MCP, scheduler, and
network-service integration tests were not run. This is developer/library
execution, not a public CLI or MCP workflow. Metric/history retrieval,
comparison, and retention remain packages 8 onward. Exact suite commands:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest -q
```

### 8. Retrieve metrics and compare two parameterized Runs

- Status: complete (2026-09-17)

- Implement version-scoped parsers for the documented JSON forms of
  `dvc exp show` and `dvc exp diff`. Preserve raw output as diagnostic evidence
  when parsing or validation fails.
- Resolve DVC revision selectors from exact attempt identities, never from a
  mutable workspace row, experiment display name, `latest`, or unverified short
  alias.
- Validate returned metric paths, parameter paths/keys, scalar types, and
  revision identities against the frozen Runs and their declared outputs.
  Reject unknown, duplicate, missing, non-finite, unsafe, or trailing values.
- Reference authoritative DVC metrics and plots by exact ArtifactRef rather
  than copying the entire DVC experiment state into framework JSON records.
- Reuse the validation engine to create Observations and ValidationResults from
  verified bytes. DVC's report is an additional provenance/query source, not a
  substitute for framework scientific checks.
- Add a transport-neutral comparison application operation that accepts two
  exact Runs/manifests/attempts, requests the DVC-native diff, validates the
  returned values, and persists one `Comparison` plus successor manifests where
  applicable.
- Execute two separately frozen Runs with different typed step-size values.
  Prove that they have different Run IDs and DVC revisions while retaining the
  same ExperimentSpec revision and comparable metric semantics.
- Cover changed and unchanged parameters, passing and failing validation,
  missing revisions, incompatible experiments, malformed JSON, missing metrics,
  renamed paths, and same-key redelivery.

Exit evidence: two parameterized tiny-study Runs can be reloaded and compared
through the framework, with one exact Comparison record whose inputs resolve to
the correct Runs, manifests, attempts, DVC revisions, metrics, and limitations.

Implementation evidence (2026-09-17): `DvcEvidenceQueries` implements typed
exact-attempt retrieval/comparison behind the existing DVC port and a new
backend-neutral comparison port. The admitted DVC 3.67 projection validates
required revision, path, key, scalar type/value, and native old/new/difference
facts against the frozen Run and verified exact-revision ArtifactRefs. Required
embedded errors fail even on exit zero. Bounded raw diagnostics remain with
the injected framework log owner and their locators accompany failures. Unknown,
duplicate, missing, renamed, unsafe, non-finite, trailing, and non-Unicode
values fail closed. No mutable workspace/name/latest selector is used.

DVC reports omit sequence-valued metrics. The supported flat JSON projection
validates its scalars without treating that omission as scientific data loss;
the common validator independently creates Observations and ValidationResults
from authoritative metric artifact bytes. Nested/dotted metric objects and
ambiguous parameter flattening remain unsupported. Plots are exact verified
ArtifactRefs, not parsed renderings or copied backend history.

`RunComparisonApplication` resolves two exact Run/manifest/attempt selections,
checks specification/output/criterion semantics, requests the native diff,
re-evaluates shared frozen checks, and publishes one immutable Comparison plus
two graph-valid successor manifests. It records changed frozen members,
compatibility/acceptance findings, pointwise observation differences, native
argv/version/digest/diagnostic provenance, interpretation criteria, and limits.
Successors preserve every predecessor member without rewriting attempts,
evidence, or DVC payloads. Saved query facts, time, and deterministic IDs permit
restart after publication faults; aggregate effects remain partial until the
operation completes. Completed redelivery performs no new query/publication,
same-key different selections conflict, and independent operation/key scopes
receive noncolliding generated record identities.

The focused tests cover strict scalar/diff JSON, exact parameter projection,
domain numeric categories, changed/unchanged parameters, failed scientific
acceptance separately from successful processes, incompatible experiment
revisions, wrong attempt selections, and interruption before/after query,
manifest checkpoints, and each immutable record publication. Maximum-length
authored member IDs receive bounded deterministic labels; a secondary journal
read failure preserves the original publication failure and partial effect.
Offline DVC
acceptance executes two framework Runs at step sizes 0.1 and 0.05 with the same
ExperimentSpec revision and distinct Run/DVC revisions, reloads and validates
the Comparison and successor graphs, rejects mutable/short aliases, and reports
missing experiment inventory with diagnostics. Fixture-only baseline
parameter/lock restoration between executions is explicit test setup, not a
new reset/checkout service. See the [developer comparison contract](../dvc-artifacts.md).

Validation under CPython 3.11.16, uv 0.12.10, and locked DVC 3.67.1: the
complete DVC profile passes 920 tests. The final-source focused comparison
slice passes 67 tests, including the real passing/failing scientific
comparisons after the identity/error-handler review fixes. The final-source
base profile passes 878 tests with 42 DVC-only checks skipped. Ruff lint and
format, schema freshness, offline lock freshness, and `git diff --check` pass.
MCP, scheduler, and network-service integration tests were not run; those
capabilities remain outside this work package. Exact validation commands:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_queries.py tests/unit/test_run_comparison.py \
    tests/integration/test_dvc_comparison.py -q
```

### 9. Create and verify the DVC retention-root primitive

- Status: complete (2026-09-18)

- Implement only after package 1 establishes the protected-ref contract. The
  operation accepts one exact already authorized selection, selected DVC
  revision, and complete protected DVC-owned object inventory.
- Verify the Run is VERIFIED, the selected attempt SUCCEEDED, the manifest and
  attempt are exact and durable, the DVC revision belongs to that attempt, and
  every protected payload is present with matching content identity.
- Materialize the experiment state as a durable Git/DVC garbage-collection root
  using the accepted protected-ref mechanism and documented DVC/Git commands.
  Do not treat a mutable experiment name or local cache as the retention root.
- Create the protected ref idempotently. The same request and exact selection
  returns the existing verified root; a different selection at the same ref or
  idempotency key is a conflict and never force-updates it.
- Read the ref back, resolve its DVC metadata and protected objects, and return
  an immutable receipt suitable for inclusion in the later promotion record.
- Do not push, publish, remove experiment refs, or invoke any garbage
  collection. Local availability proves only the local retention primitive,
  not remote durability or disaster recovery.
- Test missing objects, incomplete closure, wrong attempt/revision, existing
  matching ref, conflicting ref, partial ref creation, verification failure,
  and redelivery in disposable repositories.

Exit evidence: an exact selected DVC experiment can be rooted and verified
locally without mutation of its Run or evidence records, and no destructive or
network DVC operation is reachable through the primitive.

#### Implementation notes and verification

`DvcRetentionRoots` implements the typed create/verify operations with injected
exact record/specification repositories, lifecycle journal, durable artifact
owners, anchored resolver, admitted executable, bounded runner, diagnostic
streams, and generated-state recovery journal. `DvcRetentionSelection` carries
the allocated promotion UUID and exact Run, execution-manifest, successful
attempt, and allowed PolicyDecision refs. The trusted caller supplies the
authorization; the adapter does not make a promotion decision. The allowed
decision binds the allocated ID and `retention_request_digest(request)`.

The primitive requires a VERIFIED Run but deliberately permits failed
scientific checks. It validates the manifest graph, finalized attempt artifact
coverage, lifecycle references, exact specifications, frozen Project/toolchain
and baseline, selected commit ancestry, declared outputs, every frozen input,
and complete duplicate-free durable native-file inventory. Metadata SHA-256,
native object identity/size, and payload SHA-256 are verified before and after
native creation. The accepted full ref namespace is enforced exactly.

Per-ref immutable selection binding spans caller idempotency keys. A unique
durable submission intent prevents overlapping deliveries from both launching
DVC. Matching existing roots do not invoke DVC; foreign refs conflict without
force updates. Interrupted creation reconciles a proven root without another
command. An intent with no proven ref remains UNKNOWN, including interruption
before native launch; automatic resubmission is intentionally unavailable.
Post-creation verification/publication failure is PARTIAL. Completed redelivery
rechecks the full closure and original receipt; changed/removed roots are
integrity failures. Verification never changes the protected ref or scientific
records. The backend receipt is frozen and versioned, not a new public domain
record/schema root; later promotion can embed it.

Scope remains local native file objects and exact execution manifests.
Cross-Run comparison successors require separately authorized peer roots and
are rejected rather than claiming incomplete protection. Linked worktrees,
external/shared Git object stores, directory objects, external DVC caches/imports,
and pipeline dependency graphs are unsupported. Existing metadata/ref paths
are checked without following links; native children are not filesystem-sandboxed.
Remote durability, publication, complete promotion, removal, and garbage
collection remain deferred. See the [developer retention contract](../dvc-artifacts.md).

Focused unit fault injection covers before/after intent, command, receipt, and
completion writes, native uncertainty, overlapping deliveries, selection
conflicts across keys, receipt integrity, and strict full-ref parsing/path
admission. Disposable Git/DVC integration roots passing and scientifically
failing Runs, reloads receipts, accepts an exact existing root without DVC,
reconciles interrupted native creation, rejects missing/corrupt objects and
incomplete/denied/wrong selections, detects changed/removed roots, and proves
Run/evidence records stay unchanged. The combined clean-checkout acceptance
matrix remains package 10.

Final-source retention verification passes 49 checks (46 unit and 3 real
Git/DVC integration cases). The final-source base profile passes 924 tests with
45 optional DVC checks skipped, under CPython 3.11.16, uv 0.12.10, and locked
DVC 3.67.1. The complete DVC regression run passes all 966 tests collected at
launch; the final-source reruns also cover the three unit cases added during
review. Ruff lint/format, schema freshness, offline lock freshness, and
`git diff --check` pass. MCP, scheduler, network-service, remote durability, and
broad scientific integration tests were not run; they remain outside this
work package.

Exact validation commands:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_retention_roots.py \
    tests/integration/test_dvc_retention.py -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test pytest -q
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test pytest -q
```

### 10. Prove the clean-checkout workflow and run acceptance

- Status: complete

Delivered clean-clone acceptance: `tests/e2e/test_tiny_study_dvc.py` passes
12 cases under uv 0.12.10, CPython 3.11.16, and locked DVC 3.67.1. Its fixture
asserts an initially cold Git clone, invokes the materialization port, and
byte-compares the source fixture before/after each case. Comparison, retention,
and publication-recovery assertions reuse the existing acceptance family with
independent test-owned clones. No runtime or public schema changes were needed.
The immutable-action CI workflow covers base Python 3.11–3.14 and DVC endpoints;
the upper endpoint fails closed if official PyPI exposes a newer admitted patch
than the reviewed lock. These hosted jobs have not been run locally.
See [the acceptance guide](../dvc-acceptance.md) for exact commands and limits.

Final acceptance on 2026-09-18 used uv 0.12.10, CPython 3.11.16, and locked
DVC 3.67.1, with pytest 9.1.1 and Ruff 0.16.5:

- complete base profile: **926 passed, 57 expected native skips** in 40.49s;
- complete DVC profile: **983 passed, no skips** in 1136.92s;
- focused clean-clone family: **12 passed** in 331.11s;
- schema freshness, lock freshness, Ruff lint/format, and `git diff --check`
  passed; CI YAML, immutable action pins, endpoint matrix, read-only permissions,
  and changed-document local links were checked;
- official [PyPI metadata](https://pypi.org/pypi/dvc/json) confirmed the newest
  admitted patch is 3.67.1; the
  CI guard passed against that metadata;
- generated schema payloads, `uv.lock`, and tracked fixture source, TOML,
  pipeline, lock, pointer, and DVC configuration are unchanged. The fixture
  README is the only intentional source-fixture documentation edit.

The first full DVC run was interrupted after the fixture guard caught a
concurrent intentional README edit; the complete passing run above was started
after that edit settled. No guard was weakened. Test reports were written to
task-specific files under `/tmp`, not repository-owned scientific evidence.
Hosted compatibility jobs, Python 3.14 native execution, CLI, MCP, queues,
schedulers, network remotes/plugins, publication, complete promotion,
garbage collection, deletion, process sandboxing, and broad scientific workloads
were not run and are not claimed by this local acceptance.

Exact full-profile commands used a writable cache and isolated environments:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --no-group dvc-test \
  pytest --junitxml=/tmp/agentic-wp10-base.xml
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest --junitxml=/tmp/agentic-wp10-full-dvc.xml
```

- Add a library-level end-to-end test that starts from a clean temporary Git
  clone, configures only the disposable local DVC remote, materializes the
  input, loads the exact specifications, freezes a Run, executes the named DVC
  stage, finalizes evidence, discards process memory, and reloads and validates
  the complete graph.
- Add separate end-to-end cases for a passing scientific result, a controlled
  scientific failure after successful DVC execution, process/DVC command
  failure, timeout, cancellation, dirty or stale repository state, corrupt
  input/output, same-key redelivery, and same-key/different-payload conflict.
- Add the two-Run comparison and protected-retention-root cases to the same
  clean-checkout fixture family without sharing mutable state between tests.
- Verify Git ownership of source, TOML, `params.toml`, `dvc.yaml`, `dvc.lock`,
  and pointer metadata; DVC ownership of the declared input and outputs; and
  ignored ownership of caches, workspaces, journals, and materialized results.
- Update `README.md`, `tests/README.md`, the tiny-study README, schema
  documentation, `PLAN.md`, and this plan only after the end-to-end evidence
  passes. Describe DVC as an application/library adapter capability, not as a
  CLI or MCP feature.
- Document exact local materialization, execution, inspection, and test
  commands; owner boundaries; dirty-state policy; revision linkage; comparison
  semantics; recovery limits; and retention-root limits.
- Add CI for the exact DVC 3.67.1 reference profile on the lowest supported
  framework Python and the newest admitted 3.67 patch on the highest supported
  Python before making a release compatibility claim.
- Run the complete base and DVC-profile checks with uv 0.12.10, record the
  CPython and DVC versions, and inspect schema, lock, fixture metadata, and
  generated-state diffs.
- State explicitly that CLI, MCP, queueing, schedulers, network remotes, remote
  plugins, publication, complete promotion orchestration, garbage collection,
  deletion, process sandboxing, and broad scientific workloads were not tested
  because they remain outside this milestone.

Exit evidence: all roadmap exit criteria are demonstrated from clean disposable
repositories, documentation matches implemented capability, and both the base
and exact DVC profiles pass their complete acceptance commands without changing
the source fixture.

## Delivery slices

Keep reviews small and aligned with externally observable capability:

1. Contract reconciliation, traceability map, and DVC CLI output fixtures.
2. Exact DVC test profile, executable binding, version admission, and capability
   probes.
3. Typed DVC ports and the bounded subprocess command runner.
4. Git/DVC tiny-study metadata, DVC-owned input, local-remote fixture builder,
   and ownership documentation.
5. Repository/stage/parameter inspection and freeze-time identity completion.
6. Input materialization and DVC artifact-store verification.
7. DVC execution, experiment-revision linkage, shared orchestration, and crash
   recovery.
8. Metric retrieval, validation integration, and exact two-Run comparison.
9. Protected local retention-root creation and verification.
10. Clean-checkout end-to-end matrix, CI profile, documentation reconciliation,
    and final acceptance.

Each slice includes focused tests and the schema, lock, fixture, or
documentation changes needed to describe only the capability proven in that
slice. Do not combine dependency-profile setup, fixture generation, adapter
execution, and final documentation into one unreviewable change.

## Verification strategy

Run the smallest unit or contract module first. The intended test layers are:

| Layer | Purpose | External requirements |
|---|---|---|
| Unit | Target grammar, scalar encoding, version parsing, output schemas, dirty-state rules, error mapping | None; fake command runner |
| Port contract | Exact argv, capability admission, repository snapshots, materialization, revision lookup, artifact verification | DVC 3.67.1 from `dvc-test`; temporary filesystem |
| Integration | Real Git/DVC metadata, local cache/remote, experiment execution, timeout/cancellation, recovery | Local OS and Git only; no network |
| End to end | Clean-clone tiny study, exact framework evidence, comparison, retention root | Local OS, Git, exact DVC profile; no network |
| Compatibility | Claimed Python/DVC combinations and distribution installation | Explicit CI matrix |

The base profile remains authoritative for DVC-independent behavior:

```bash
uv lock --check
uv run --locked python scripts/generate_schemas.py --check
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

The exact DVC contract profile uses an explicit group:

```bash
uv sync --locked --group dvc-test
uv run --locked --group dvc-test dvc --version
uv run --locked --group dvc-test pytest tests/contract tests/integration tests/e2e
```

If the repository retains all tests under `tests/unit/` during an early slice,
use exact module paths instead of creating empty layer directories. Introduce a
new test directory only with its first real test.

Use task-specific writable uv and DVC cache/config directories. Every test that
can mutate Git, DVC metadata, experiment refs, cache objects, parameters, or
results must operate in an explicitly created temporary repository. Never point
the contract suite at the source checkout's `.dvc`, `.git`, `.research`, or
`results` state.

Machine-output golden fixtures are version-scoped, minimal, and paired with one
real reference-version producer test. They test the fields the adapter consumes
rather than snapshotting entire unstable DVC responses. Human terminal output
is tested only for bounded diagnostic preservation, never semantic parsing.

The final inventory must cover:

- base installation and import without DVC;
- exact reference DVC profile and supported-window admission;
- missing, incompatible, prerelease, modified, and malformed DVC executables;
- operation-specific capability probing and unavailable output modes;
- named and qualified stage targets plus all target-injection rejections;
- exact scalar parameter mapping and `--set-param` construction;
- Git revision, clean/dirty state, DVC metadata, parameter, lock, executable,
  adapter, and input identity capture and stale-state rejection;
- materialization from cache and local remote, byte verification, absence,
  corruption, symlinks, and path replacement;
- exact experiment argv, environment, logs, exit, timeout, cancellation,
  child-reaping, revision linkage, and honest sandbox/resource facts;
- JSON experiment/metric/diff parsing, malformed data, missing revisions, and
  framework validation/comparison semantics;
- finalized ArtifactRefs, attempts, Observations, ValidationResults,
  Comparisons, and predecessor-linked manifests after reload;
- idempotent redelivery and reconciliation at every mutation boundary;
- protected local retention-ref creation, conflict, readback, and complete
  object verification; and
- absence of DVC imports from domain/application code and absence of network,
  deletion, queue, CLI, or MCP behavior from the adapter milestone.

## Milestone exit checklist

- [x] The queueing and retention-root contract ambiguities are resolved in the
  governing documents before implementation.
- [x] The base package imports and passes its tests without DVC installed.
- [x] The exact `dvc-test` profile installs DVC 3.67.1 from the lock, and
  compatible external executables undergo the same admission checks.
- [x] Version and operation-capability admission occurs before every mutating
  DVC command.
- [x] The tiny study contains reviewable Git-owned DVC metadata, parameter file,
  source, and pointer metadata with unambiguous Git/DVC/ignored ownership.
- [x] The framework does not generate or rewrite `dvc.yaml` and does not import
  DVC's Python APIs.
- [x] One named or qualified stage and every parameter dependency resolve
  exactly before the Run freezes.
- [x] The frozen Run captures exact Git, dirty-state, DVC toolchain, pipeline,
  lock, parameter, input, stage, and value-origin identities.
- [x] Input materialization and exact-byte artifact verification succeed from a
  clean temporary checkout using a disposable local remote.
- [x] Framework-mediated DVC paths pass anchored lexical and physical checks,
  and symlink materializations are rejected.
- [x] One frozen Run executes through exactly one synchronous `dvc exp run`
  invocation with adapter-constructed scalar overrides and no shell.
- [x] The resulting DVC experiment revision is a namespaced external identity
  of one finalized ExecutionAttempt belonging to that immutable Run.
- [x] Passing, scientific-failing, DVC/process-failing, timeout, cancellation,
  lost/reconciled, missing-object, corrupt-artifact, and dirty/stale-state
  outcomes remain distinct.
- [x] Metrics, plots, outputs, stdout, stderr, and diagnostics have exact
  identities and authoritative owners and can be verified after reload.
- [x] Every declared validation check has an immutable result, and DVC command
  success is not treated as scientific success.
- [x] Same-key redelivery cannot create another DVC experiment revision, Run,
  attempt, artifact, validation result, comparison, or manifest.
- [x] Two typed parameter selections produce two immutable Runs and two DVC
  revisions that compare through one exact framework Comparison record.
- [x] The DVC retention primitive creates and reads back one immutable protected
  local ref for the exact authorized evidence closure without push, removal, or
  garbage collection.
- [x] All generated schemas and DVC/Git metadata are committed, complete, and
  fresh; caches, journals, and materialized results remain ignored.
- [x] Full base and DVC-profile tests, schema freshness, lock freshness, Ruff
  lint, and Ruff format checks pass under the recorded reference environment.
- [x] Documentation states what was proven locally and that CLI, MCP, queueing,
  schedulers, network remotes, remote plugins, complete promotion, deletion,
  process sandboxing, and broad scientific integration remain deferred.

## Main risks and controls

| Risk | Control |
|---|---|
| DVC human output becomes a hidden API | Prefer JSON; otherwise define a versioned bounded grammar and preserve prose only as diagnostics |
| A DVC revision is mistaken for a framework Run | Store it only as a namespaced external identity of one exact ExecutionAttempt |
| Framework and DVC duplicate pipeline semantics | Treat `dvc.yaml` as authoritative and inspect only target and parameter bindings needed for admission |
| Parameter values inject DVC options or sweep syntax | Encode typed scalars internally and emit one fixed `--set-param` argument per declared mapping |
| A dirty or changing workspace invalidates frozen provenance | Freeze exact identities, define the dirty-state matrix, and recheck immediately before mutation |
| Redelivery launches a second experiment | Journal before submission and reconcile structured experiment inventory before any retry |
| DVC cache state is mistaken for durable ownership | Keep owner, replica, materialization, locator, and exact-byte digest as separate facts |
| DVC reports success while outputs are missing or corrupt | Finalize and verify each ArtifactRef independently before validation or manifest creation |
| Contract tests mutate the source checkout | Build disposable repositories and local remotes under temporary roots and assert the source tree is unchanged |
| DVC leaks into the base dependency or domain | Use an explicit test group, CLI boundary, import guards, and base-without-DVC tests |
| A protected ref is force-updated or incomplete | Use immutable deterministic naming, conflict-on-change, closure verification, and readback receipts |
| Retention work grows into unsafe garbage collection | Expose no removal, force, or GC operation in this milestone |
| A global DVC happens to pass locally | Require the lock-backed 3.67.1 profile and explicit compatibility CI evidence |
| Remote credentials or host paths enter records | Keep remotes local in tests, credentials in site bindings, and physical paths diagnostic/redacted |
| The DVC fixture obscures the science | Reuse the tiny analytic solver and document the purpose and limitation of each input, metric, plot, and failure case |

# Tiny study fixture

The clean-clone DVC library acceptance is implemented in
`tests/e2e/test_tiny_study_dvc.py`. Run it from the repository root:

```bash
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -v
```

It clones Git-owned declarations into a fresh temporary checkout, restores the
input through the materialization port from a disposable local remote, freezes
and executes Runs, reloads exact evidence, compares two Runs, and verifies a
protected local retention root. Fault cases never mutate this source fixture.
See [the acceptance guide](../../docs/dvc-acceptance.md) for focused commands,
dirty-state policy, revision linkage, ownership, recovery, and retention limits.
The separate installed-CLI acceptance is
`tests/e2e/test_tiny_study_cli.py`; it provisions a disposable copy as described
below rather than presenting this historical multi-milestone fixture as a
checkout-to-run CLI example. MCP remains deferred.

This directory contains the small deterministic study used by contract,
integration, and end-to-end tests throughout the implementation plan. Its
standard-library finite-difference program is shared by the local walking
skeleton and the DVC adapter fixture.

The fixture follows the portable layout selected by ADR 0009:

```text
.dvc/
  config
data/
  analytic-reference.json.dvc
dvc.yaml
dvc.lock
params.toml
project.toml
programs/
  finite_difference.py
research/studies/finite-difference-convergence/
  study.toml
  experiments/
    mesh-convergence.toml
    failing-validation.toml
    local-mesh-convergence.toml
    local-failing-validation.toml
    local-process-failure.toml
    local-slow-execution.toml
```

These files conform to the currently implemented `ProjectSpec`, `StudySpec`,
and `ExperimentSpec` schemas. The specifications, program, parameter file, DVC
pipeline and lock file, and DVC pointer are Git-owned. The materialized analytic
reference and generated stage outputs are DVC-owned and ignored by Git. The
`mesh-convergence` and `failing-validation` specifications select the two
successful DVC stages; the `local-*` specifications exercise the implemented
direct-`argv` path through the same solver.

## Scientific cases

The passing program evaluates the centered finite difference

```text
(sin(x + h) - sin(x - h)) / (2 h)
```

at `x = 0.5` for step sizes from `0.1` through `0.00625`. `cos(0.5)` is the
independent analytic derivative. The local checks require finite and decreasing
absolute errors, compare the analytic value with an explicit numerical
tolerance, and require every observed order to lie in the inclusive range
`[1.8, 2.2]`. This demonstrates the expected second-order behavior only for
this smooth function and truncation-error-dominated range; it does not establish
behavior after floating-point roundoff dominates.

The controlled scientific-failure mode writes a first-order error sequence and
exits successfully. Its failed convergence finding proves that process success
does not imply scientific acceptance. The process-failure mode exits with
status 7 before producing a metric and preserves its stderr diagnostic. The
slow mode lets tests persist distinct timeout and cancellation reasons. These
operational fixtures test evidence handling, not the numerical method.

## Storage and reproducibility

During a copied test run, `.research/` contains transient attempt work areas,
capture logs, lifecycle journals, idempotency reservations, and recovery
checkpoints. Finalized stdout, stderr, metrics, diagnostics, and generated
records are owned by the durable `local-results` backend under
`results/artifacts` and `results/records`. Both runtime trees are ignored by
Git. Configuration loading and execution leave the TOML sources byte-identical.

The DVC fixture makes a separate ownership boundary literal. Git records the
pipeline, parameters, lock state, and pointer metadata. DVC owns the exact input
payload and declared metric and plot outputs. `.dvc/cache`, `.dvc/tmp`, local
remote configuration, materialized input data, and generated results are all
ignored. The committed `.dvc/config` deliberately contains no remote or
credentials; integration tests bind a new local filesystem remote only inside
their disposable repository.

The local executor receives the declared argument tuple unchanged, disables
shell evaluation, filters the child environment, and records the interpreter,
program digest, filesystem bindings, and enforcement facts. Framework-managed
paths are confined, but the ordinary child process is explicitly recorded as
`not-sandboxed`; wall timeout and cancellation are enforced, while CPU, memory,
and GPU limits are not.

Run the local library workflow with:

```bash
uv run --locked pytest tests/e2e/test_tiny_study_local.py -q
```

The test operates only on disposable copies, reloads the immutable evidence
graph from disk, and proves that same-key redelivery returns the original
records without launching another child.

The installed DVC researcher workflow is:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp13-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp13-dvc-site \
  uv run --isolated --locked --group dvc-test \
  pytest tests/e2e/test_tiny_study_cli.py -q
```

Fixture setup creates the isolated Git/DVC repository and local remote, upgrades
the copied Study/Experiment to the implemented v2 exact-input contract, and
materializes the declared input through the framework adapter. Every researcher
action thereafter uses the installed `agentic-researcher` command: inspect,
validate, plan, submit, status, compare, reproduce, promote, query, and assemble
a draft review. The workflow therefore proves the CLI sequence for a provisioned
Project; it does not prove checkout-to-run data provisioning. It does not reset
or restore researcher files and does not imply accepted synthesis.

## Offline DVC fixture

`data/analytic-reference.json` is the canonical UTF-8 JSON encoding of
`cos(0.5)` and its evaluation point. Its DVC MD5 is
`8e76f685b940cce27a477a57dcc85001`; its exact-octet SHA-256 is
`3caa33270b9b28418177e92965cb1340fe902b47bf89b8182036ec88056841ec`.
The integration builder creates those documented bytes, checks that the
committed pointer does not change, seeds a disposable local remote, deletes the
local materialization and cache, and restores the input from that remote.

The `simulate` stage proves deterministic second-order metrics and produces a
small deterministic PNG representation of the error sequence. The PNG is a
fixture for plot ownership and byte identity, not a publication-quality
scientific visualization. `simulate-invalid` exits successfully while
producing first-order metrics, preserving the distinction between execution
success and scientific failure. `simulate-process-failure` exits before an
output exists, proving a third operational outcome. `dvc.lock` records the
baseline identities, while the metric and plot declarations make those outputs
available to later DVC history queries. The execution adapter now runs the
shared framework validation/evidence path. Exact-attempt parameter/scalar metric
queries and comparison are implemented through the library application API;
broad workspace histories and rendered plot histories remain deferred.

Run the offline fixture acceptance slice with the exact DVC profile:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/integration/test_dvc_fixture.py -q
```

Every test receives a fresh Git/DVC repository, cache, site cache, local
configuration, and remote under pytest's temporary directory. No network
remote is configured or contacted, and the source checkout is never used as a
DVC working repository.

## DVC planning and frozen identities

The DVC Experiments now declare their parameter mapping explicitly:

```toml
[[execution.parameter_overrides]]
parameter_id = "step-size"
parameter_file = "params.toml"
key = "simulation.step_size"
values = [0.1, 0.05, 0.025, 0.0125, 0.00625]
```

`parameter_file` is relative to the selected pipeline's directory. A qualified
target such as `nested/dvc.yaml:simulate` produces a cwd-relative override
operand such as `nested/params.toml:simulation.step_size=0.1`. The adapter
accepts one concrete stage and one scalar for each frozen mapping; callers
cannot supply raw override expressions.

`DvcPlanningIdentityResolver`, injected into `RunConfigurationService`, inspects
the admitted executable and the actual Git/DVC repository before planning. Its
explicit `DvcPlanningInput` binding connects `analytic-reference` to
`data/analytic-reference.json` and its Git-owned `.dvc` pointer. The Study's
dataset definition remains distinct from the captured payload SHA-256. The Run
also pins the baseline, dirty projection, pipeline, lock availability and
bytes, parameter files, config, toolchain, and stage-binding projection.

The Project's `allow_dirty_dvc_execution` defaults to false. Dirty planning
requires both that portable policy field set to true and the resolver's
explicit `record_dirty=True`. Freeze rechecks identities; `verify_run` checks
the frozen contract again before submission and returns adapter-encoded scalar
overrides or a typed stale-state failure. An injected local identity resolver
continues to handle `argv` Experiments explicitly.

The read-only YAML projection uses the declared PyYAML runtime dependency and
rejects ambiguous YAML features. Stage-specific `wdir`, expanded stages,
collection parameters, interpolation expressions, and strings containing NUL,
CR, or LF are unsupported. DVC itself remains an optional test dependency.

Run the repository-planning acceptance slice with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/integration/test_dvc_repository.py -q
```

These tests freeze a real DVC-backed Run, verify dirty-state admission and
post-freeze drift rejection, resolve nested pipelines, and check scalar types
through a disposable CLI experiment probe. Synchronous DVC execution and
experiment evidence are now covered by WP7 below.

## DVC file materialization and artifact verification

The library-level WP6 adapter restores the exact analytic input from workspace,
cache, or an explicitly admitted local remote. Project revision 4 authorizes
the `data` writable root for this operation; DVC metadata and payload ownership
are unchanged. `DvcArtifactStore` registers existing DVC-owned results through
the common finalization service and resolves exact-revision artifact locators
from verified cache bytes, independently of the current workspace.

See [the file-object contract](../../docs/dvc-artifacts.md) for supported shapes,
idempotency, failure behavior, and the exact focused acceptance command. The
clean-clone test restores the passing stage's metrics, plot, and analytic input
using only Git metadata and the disposable filesystem remote. That restoration
test does not itself execute a framework Run or implement history/promotion.

## Synchronous DVC execution and recovery

WP7 wires `DvcProcessExecutor` into `RunApplication.execute_run` and binds
`DvcAttemptArtifactStore` to the resulting exact experiment commit. The shared
finalizer, validator, immutable records, and manifest path are unchanged in
ownership. The source checkout is never the execution workspace.

Run the disposable execution/recovery acceptance with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_executor.py tests/integration/test_dvc_execution.py -q
```

The tests cover process success versus scientific failed findings and restart
boundaries from submission through manifest publication. Interrupted submission
is reconciled, never rerun; unknown outcomes remain LOST without invented exit
status. Ambiguous/active effects block, and automatic DVC retries are disabled.
This historical library slice does not itself exercise the public CLI, MCP, or
promotion orchestration. The installed workflow above now covers CLI promotion;
MCP remains deferred. WP9 supplies the separate caller-authorized local
retention primitive described in the linked DVC contract; execution alone does
not establish protected retention.
See the linked DVC contract for developer wiring and current limits.

## Exact metrics and framework comparison

WP8 retrieves exact-attempt parameter/scalar metric projections and validates
the native diff for two separately frozen Runs with step sizes 0.1 and 0.05.
They retain the same ExperimentSpec revision and have distinct Run and DVC
revision identities. The shared validator evaluates the authoritative metric
artifact's sequences; DVC's reports omit those sequences. One immutable
Comparison and two append-only successor manifests preserve exact observations,
changed parameters, scientific findings, native provenance, and limitations.

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_queries.py tests/unit/test_run_comparison.py \
    tests/integration/test_dvc_comparison.py -q
```

The acceptance also proves failed scientific checks independently of command
success, missing experiment inventory, rejected mutable/short selectors, and
same-key redelivery. Unit fault injection covers native query checkpoints and
each immutable publication boundary. This is library/developer wiring, not a
public command or protected availability guarantee.

## Local protected retention

WP9's disposable-repository acceptance roots the exact execution manifest,
successful attempt, input, metrics, and plot. It verifies immutable receipt
reload/redelivery, passing and failing scientific checks, interrupted creation,
matching/conflicting refs, denied/incomplete selectors, missing/corrupt objects,
and changed/removed protected refs. It leaves Run and evidence records unchanged
and never pushes, removes, or garbage-collects through the adapter.

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_retention_roots.py \
    tests/integration/test_dvc_retention.py -q
```

This remains developer/library wiring and local protection, not a promotion
workflow or a remote durability guarantee. Comparison successor manifests need
separate peer roots; this primitive accepts the exact execution manifest.

Study-synthesis orchestration is not part of the local walking skeleton. When
that later workflow is implemented, optional `synthesis.toml` and
`synthesis.md` files beside `study.toml` will be editable Git-owned drafts.
Accepting a draft will create an immutable generated `StudySynthesis`; it will
not turn either source file into durable evidence.

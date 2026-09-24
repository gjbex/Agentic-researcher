# Production bootstrap and composition

M3 WP3 provides the production composition root, WP4 adds its safe DVC
execution workflow, WP6 exposes preview and durable semantic submission, WP7
adds the installed read-only CLI slice, and WP8 wires synchronous submission,
status, foreground cancellation, and recovery. WP9 wires exact local and DVC
comparison, WP10 adds explicit linked reproduction, and WP11 adds
policy-controlled local promotion. WP12 adds exact read-only Study review
draft assembly, in
`agentic_researcher.bootstrap`.
`ProductionBootstrap` discovers and pins one Project, loads one explicitly
selected or conventionally discovered Site profile, validates owner roots, and
composes the existing application services through public ports. Site selection
uses this no-merge precedence:

1. the explicit CLI/library bootstrap selection (`--site-config`);
2. `AGENTIC_RESEARCHER_SITE_CONFIG`; then
3. `${XDG_CONFIG_HOME:-$HOME/.config}/agentic-researcher/site.toml` when present.

An invalid explicit or environment-selected file fails without falling back.
If the conventional file is absent, the runtime has no Site bindings and
operations requiring an executable or DVC workspace report that capability as
unavailable.

Execution requires an absolute Site executable binding with an exact
`raw-file-sha256` identity. Direct-`argv` composition selects the binding named
by `argv[0]`; DVC composition requires the binding named `dvc`. DVC is never
selected from ambient `PATH`, and local composition does not import or probe an
installed DVC command. Executable identity is checked at composition, planning,
executor preparation, and immediately before local launch.

The composition exposes only backend IDs and capability limitations as its
public effective-binding projection. Host paths and live handles remain inside
the composition. Read-only DVC command diagnostics use framework-owned,
one-MiB bounded in-memory streams with a bounded stream count, so planning does
not create diagnostic files or contaminate a future JSON transport.

## Bound owners and state

The configured durable generated-record backend must currently be a `file:`
owner. Production records and exact historical Spec snapshots are scoped by
Project UID below `results/records/<project-uid>/`. Delivery descriptors,
operation checkpoints, lifecycle journals, finalization state, and locks are
scoped below `results/operations/<project-uid>/`; they do not rely on
`.research/` as their sole copy. Attempt work areas remain recoverable generated
state below the Project's configured generated-state root.

Every existing prefix of a trusted owner root is checked before composition.
Symlinks and non-directory components fail before repository or process
effects. Subsequent filesystem operations retain the existing anchored and
directory-relative no-follow checks.

## Input and planning identity

Production execution composition requires the v2 regular-file input contract
implemented by WP2. Missing bindings fail explicitly; v1 descriptive identity
text is not promoted to a checksum. File bindings use the configured file
owner verifier. DVC bindings must carry an explicit `DvcInputLocator`; the
composition derives `DvcPlanningInput` from its payload and pointer/lock paths
rather than guessing metadata names.

Local planning records a full Git commit, a content-aware dirty-tree projection
when present, the pinned Git executable, the exact program executable, verified
input SHA-256 values, the framework version, Python runtime, and effective
executor capabilities. It rechecks Git state and executable/input identities
during planning and freeze.

## Isolated DVC execution

Direct-`argv` and DVC Runs execute through `ProductionComposition.runs`. DVC
execution additionally requires a trusted Site binding with three non-secret
values:

```toml
schema_version = 1
profile_id = "local-reference"

[[projects]]
project_uid = "00000000-0000-4000-8000-000000000001"
approval_rules = []

[projects.dvc_workspace]
allocation_root = "/srv/agentic-researcher/workspaces"
object_remote_root = "/srv/agentic-researcher/dvc-objects"
remote_name = "durable"

[[projects.executables]]
id = "dvc"
path = "/opt/agentic-researcher/bin/dvc"

[projects.executables.identity]
kind = "raw-file-sha256"
value = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
```

Replace the Project UID, absolute roots, executable path, and placeholder digest
with the selected Project and exact installed executable. The digest is SHA-256
over the executable's raw bytes. Unknown fields—including currently unsupported
credential, external-data-root, and scratch-root catalogs—fail strict v1
validation.

Both roots must already exist as absolute, distinct, non-overlapping,
symlink-free directories outside the Project. Each attempt receives a private
independent `git clone --no-hardlinks` detached at the frozen full commit. The
adapter binds copy-mode materialization and its admitted cache/remote only in
that clone, restores explicit `.dvc` inputs, and runs the exact parameterized
stage there. It never resets or restores the researcher checkout.

On success, the adapter pushes the explicit stage and input objects to the
bound local remote, reads back every declared output object, and transfers the
exact native experiment ref/commit into the source Project's Git object owner.
Only after the outcome and transfer checkpoints are durable does it remove the
authenticated attempt allocation. Finalization and later comparison read the
exact revision from the native owner and exact bytes from the admitted cache or
bound object remote, so workspace removal is not evidence loss.

Allocation, submission, transfer, outcome, and release are idempotently
journaled. A replay reopens only matching ownership metadata; conflicting,
partial, symlinked, overlapping, stale-baseline, occupied-ref, or corrupt
checkpoints fail explicitly. Cleanup is limited to the exact authenticated
allocation and does not invoke Git reset, experiment deletion, or DVC GC.

New callers use `composition.submission`: `preview` is read-only, while
`submit` atomically stores semantic intent and the generated full request before
handing off to the existing execution state machine.

```python
from agentic_researcher.application import RunSubmitIntent
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.ports import OperationContext

intent = RunSubmitIntent(
    schema_version=1,
    actor="researcher:example",
    idempotency_key="mesh-0.05",
    experiment={
        "kind": "current",
        "study_id": "finite-difference-convergence",
        "experiment_id": "local-mesh-convergence",
    },
    parameters=({"id": "step-size", "value": 0.05},),
)
context = OperationContext(
    correlation_id="00000000-0000-4000-8000-000000000001",
    operation="run.submit",
)
with ProductionBootstrap(
    project_selection=project_root,
    site_selection=site_file,
    context=context,
) as bootstrap:
    composition = bootstrap.compose(
        study_id="finite-difference-convergence",
        experiment_id="local-mesh-convergence",
    )
    preview = composition.submission.preview(intent, context=context)
    result = composition.submission.submit(intent, context=context)
```

The durable descriptor is keyed by Project, operation, and caller key. It
contains the `request-intent-v1` digest and payload, exact
Project/Study/Experiment targets, and the original UUID/time-bearing
`RunRequest`. A completed replay first verifies the original execution evidence,
then compares the stored public result. Changed semantic intent conflicts; a
lost `.research/` tree or changed current Experiment cannot redirect completed
delivery. Before a new delivery, the composition also rejects source drift from
the exact Experiment it bound.

The lower-level `composition.runs` service remains available to callers that
already own a canonical `RunRequest`:

```python
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.ports import OperationContext

context = OperationContext(
    correlation_id=request.id,
    operation="runtime.bootstrap",
)
with ProductionBootstrap(
    project_selection=project_root,
    site_selection=site_file,
    context=context,
) as bootstrap:
    composition = bootstrap.compose(
        study_id=request.experiment_spec.study_id,
        experiment_id=request.experiment_spec.experiment_id,
    )
    result = composition.runs.execute_run(
        request,
        project_selection=project_root,
        site_selection=site_file,
    )
```

`ProductionBootstrap.application()` supplies the backend-independent public
facade used by the installed command. The CLI currently wires `project inspect`,
`study validate`, `study plan`, `study get`, `experiment validate`,
`experiment plan`, `run submit`, `run status`, `run compare`, `run reproduce`,
`run promote`, and `study synthesize`; planning and submission compose the selected Experiment before
dispatch. Submission waits
for a terminal attempt, finalization, and verification. The first foreground
SIGINT requests bounded executor cancellation; a second remains host
interruption. Same-key redelivery enters the existing durable reconciliation
path, while status remains read-only and never resumes execution.

Comparison composition reads only the two exact Run references before selecting
one common execution backend; it never resolves mutable Study/Experiment labels
or workspace values. It reloads and validates each exact manifest and finalized
attempt, verifies every artifact payload, and re-evaluates the frozen scientific
checks before preview or publication. DVC Runs additionally use exact native
revision queries. Direct-argv Runs intentionally report native projection as
unavailable and compare the verified artifact observations instead of inventing
zero or workspace-derived values. Preview creates no delivery or evidence
record. Execution stores the semantic request, immutable Comparison, both
successor manifests, and an exact replay result.

Reproduction begins from one exact successful Run/manifest/attempt selection. It
verifies the complete source evidence graph and artifact payloads, loads all
historical Spec snapshots, and derives the scientific values and resources from
the immutable source Run. The prepared checkout must already match those Specs,
inputs, code, executable, dependencies, and redacted Site-profile identity: the
service does not checkout a revision, mutate parameters, rebuild dependencies,
or change validation checks.
Preview reports identity readiness and proposed effects without reserving a
delivery. Execution creates one distinct `RunV2` carrying the exact
`reproduction_source`, executes through the ordinary runtime, and, after a
successful invocation, publishes the exact comparison with the source.
Same-key replay reuses the linked Run and comparison. Runtime-environment drift
is the sole supported change and requires `--allow-environment-change`; both the
result and Comparison disclose it.

Promotion composition starts from the exact source Run and uses the same pinned
record, lifecycle, historical-Spec, and durable artifact owners. Read-only
preview computes deterministic input ArtifactRefs and the entire protected
closure. Execution persists the exact policy decision and frozen input records,
then either verifies filesystem content-addressed owners or creates the
namespaced create-once DVC retention branch through the existing local primitive.
The immutable Promotion snapshots the pre-promotion VERIFIED lifecycle, failed
as well as passed scientific findings, exact closure, approval digest, and
backend evidence. Same-key replay reconstructs and verifies those effects in a
fresh process. It does not push, publish, remove refs, run GC, or supersede an
effective promotion.

Study review composition starts from the exact Study reference and explicit
included or reasoned-excluded evidence selections. It reloads each exact Run,
manifest, finalized attempt, validation result, comparison, and artifact record;
it verifies available payload owners and reports missing or unavailable closure
members without reconstructing current workspace state. The service emits only
a typed draft with conservative candidate associations and limitations. It
does not evaluate narrative predicates, edit Git-owned drafts, create an
accepted `StudySynthesis`, add retention, or complete a Study. CLI handlers
depend on the facade, not adapters or bootstrap internals.

# DVC execution, file materialization, and artifacts

Implementation milestone 2, work packages 6 through 9 provide library-level
file-object restoration, exact artifact verification, and synchronous
DVC-stage Run execution/recovery, exact-attempt metrics, and framework
comparison, and create-once local retention roots. These M2 library contracts
now support the installed CLI and promotion service implemented by M3; MCP
transport remains deferred.

## Execute and recover one Run

`RunApplication.execute_run` uses the injected `ExecutorPort`. DVC-stage Runs
select one enabled DVC executor; direct-argv Runs retain the local path. There
is no cross-backend fallback. `LocalRunApplication`, `LocalRunRuntime`, and
`execute_local_run` remain compatibility names. The original application
journal namespace is retained for redelivery compatibility.

For a DVC runtime, inject `DvcProcessExecutor` with the admitted executable,
`DvcPlanningIdentityResolver`, exact `PlanningContext`, anchored resolver,
explicit bounded runner environment, framework-owned inspection log factory,
and a filesystem idempotency journal beneath generated state. The runtime's
`ExecutableBinding` must identify `dvc` and match the frozen executable digest.
Planning currently needs verified inputs already materialized; restore missing
inputs through the separate materialization port before planning/freezing.

The executor rechecks frozen identities immediately before submission. It
builds one `dvc exp run --name <stable-attempt-name> --no-hydra
[--set-param <encoded-scalar>]... <target>` command, with no raw flags, force,
queue, sweep, recursive target, or shell evaluation by the framework. DVC's
version-controlled stage command remains DVC's responsibility. Declared
environment settings cannot redirect the DVC/Git/Python control plane.

The common application checkpoints STAGED and SUBMITTED, and the adapter
records the control PID plus boot/start-time token before RUNNING. Its journal
preserves the before inventory, tracked/source/input/config identities, exact
argv, parameter mapping, environment identity, process result, and observed
revision. The DVC 3.67 inventory is a bounded JSON **array**; required baseline,
revision, and selected-parameter errors fail closed, even on exit zero.
Unrelated metric errors are not metric-retrieval facts in this package.

Exactly one expected new full commit must occur under the frozen baseline.
Git verifies it as a commit and checks that the workspace matches it; only the
frozen parameter files and relevant `dvc.lock` may change. Unexpected metadata,
source, input, mode, configuration, or baseline drift remains an unresolved
effect. The attempt records the namespaced `dvc-experiment-revision-v1` and
`dvc-repository-baseline-v1` identities, DVC version/capabilities, exact
invocation, timestamps, exit status, and runtime context. Whether computation
ran or DVC restored cached results is explicitly `unavailable`: terminal prose
does not prove that distinction.

Wire `DvcAttemptArtifactStore.bind_attempt` to `RunRuntime.prepare_artifacts`.
Supply explicit output-path to `(dvc.lock, stage)` bindings and include the
store in both the common finalizer and validator. This selects the observed
experiment commit for capture; it never substitutes HEAD or the baseline.
Without a proven revision, unsuccessful attempts retain logs but do not
register speculative DVC outputs. Logs/records use their declared filesystem
owners. See the complete disposable wiring in
`tests/integration/test_dvc_execution.py`.

Unfinished redelivery reloads the persisted Run and admission decision rather
than replanning against DVC's changed workspace. After submission, recovery
queries the inventory and never launches another experiment. A strongly
identified live process or active/ambiguous inventory blocks with an unknown
effect. Missing process outcome, or command success without an exact new
revision, becomes LOST; an experiment commit alone never invents exit status
zero. Known command failure,
timeout, cancellation, scientific failed findings, and artifact-finalization
errors remain separate. Automatic DVC retries are deliberately disabled in
this bounded package, including after definitive command failures; another
invocation requires an explicitly planned new request.

The runner bounds and separates logs, terminates/kills the private process
group on timeout/cancellation, and reaps its control child. DVC and stage
children are not filesystem-sandboxed, and CPU/memory/GPU limits are unavailable.
Exact revisions/cache bytes are available evidence, not a retention or
promotion guarantee. The separate retention primitive below provides a local
protected root only after verifying its exact authorized closure.

Run the offline execution/recovery acceptance with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_executor.py tests/integration/test_dvc_execution.py -q
```

## Protect and verify an exact local selection

`DvcRetentionRoots` implements `create_retention_root` and the read-only
`verify_retention_root` typed DVC operations. Inject exact record/specification
repositories, the Run lifecycle journal, a filesystem idempotency journal,
anchored resolver, admitted DVC executable, durable artifact owners, bounded
runner, and framework-owned diagnostic streams. Store recovery descriptors
beneath generated `.research/`, not among immutable scientific records.

The trusted caller allocates the promotion UUID and supplies
`DvcRetentionSelection`: exact Run, execution-manifest, successful finalized
attempt, and allowed `PolicyDecision` refs. The Run must be VERIFIED (all checks
evaluated, not necessarily passed). The decision must authorize
`artifact-promotion` for this exact Run and request: use the allocated promotion
ID as `PolicyDecision.request.id` and `retention_request_digest(request)` as its
`ar-jcs-v1` digest, then attach the persisted decision ref. The digest excludes
that authorization ref to avoid a cycle. This is caller-provided authorization
evidence, not a promotion-policy or researcher-approval service.

`DvcRetentionRootRequest` also binds the anchored location, full selected
experiment OID, short branch name, and complete DVC-owned artifact inventory.
Include every DVC-owned artifact in the manifest plus exact registered input
artifacts matching each frozen input binding, pointer SHA-256, and payload
SHA-256. Local durable logs and other manifest artifacts are independently
verified through their declared owners; a Git branch does not own those bytes.
The primitive rejects duplicates, missing members, incompatible revisions,
unavailable/corrupt payloads, stale specifications, and denied authorization
before native creation. It verifies the selected commit descends from the
frozen baseline and roots the same native file objects as each exact locator.

The full ref is exactly
`refs/heads/agentic-researcher/retained/v1/<project_uid>/<promotion_id>`;
both identifiers are canonical lowercase UUIDv4 values. The only mutation is
bounded `dvc exp branch <full-oid> <suffix-after-refs/heads/>`. A matching existing
commit requires no DVC invocation; a different object is
`conflict.already-exists` with no force update. Global per-ref selection binding
also prevents another idempotency key from replacing the protected scope.

A durable unique submission intent precedes creation. Interrupted or overlapping
deliveries never submit that intent again: a matching ref can be reverified and
reconciled; an absent/unproven ref remains UNKNOWN until external state changes
or the caller explicitly selects a new promotion ID. A failure after a proven
ref but before receipt publication is PARTIAL. The immutable receipt records
the full ref, exact selection/authorization, Project/promotion IDs, baseline and
experiment identities, object format, native object IDs/sizes, metadata and
payload SHA-256 digests, creation/reconciliation result, time, and available
native command evidence. Completed redelivery rechecks the ref and full closure
and returns the original receipt. A ref removed or changed after a receipt is
`integrity.digest-mismatch`, not permission to repair or delete anything.

This is a local native-file-object primitive, not remote durability, publication,
disaster recovery, or complete promotion orchestration. Cross-Run comparison
manifests need separately authorized peer roots and are rejected: select the
exact execution manifest instead. Directory objects, external/shared Git object
stores, linked worktrees, external DVC caches/imports, and pipeline dependency
graphs remain unsupported. Existing Git metadata/ref paths are checked without
following links; native children are not filesystem-sandboxed. There is no push,
remove, rename, force-update, or garbage-collection operation here.

Run the disposable-repository retention acceptance with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_retention_roots.py \
    tests/integration/test_dvc_retention.py -q
```

## Retrieve exact metrics and compare Runs

`DvcEvidenceQueries` implements the existing DVC metric-retrieval/comparison
operations and the backend-neutral `RunComparisonPort`. Inject the anchored
resolver, admitted executable/report, bounded runner, exact DVC artifact stores,
and framework-owned diagnostic log factory. Requests require a frozen Run and
its finalized successful attempt, not just an unverified revision string.
The full namespaced attempt revision and frozen baseline determine selectors;
HEAD, display names, short aliases, and `latest` are not accepted substitutes.

The version-scoped DVC 3.67 projection cross-checks the selected revision's
mapped parameter files/keys against the frozen Run, and its required metric
paths/scalar members against verified exact artifact bytes. Other declared
pipeline metrics can be unavailable without invalidating an unselected stage;
unknown paths, required embedded errors, missing/renamed keys, contradictory
values, duplicate JSON members, non-finite/unsafe numbers, trailing data, and
non-Unicode scalar strings fail explicitly. Diagnostic stdout/stderr are retained
by the injected log owner and their locators accompany failures.

The first projection supports flat JSON metric objects with scalars and
nonempty numeric sequences, plus explicitly mapped scalar parameter members.
Nested/dotted metric objects and ambiguous parameter flattening are unavailable.
DVC's `exp show` and `exp diff` omit sequence-valued metrics: their scalar
projection is supporting provenance, not the complete scientific measurement.
The shared validation engine reads verified authoritative artifacts to create
sequence Observations and ValidationResults, using the frozen checks and their
declared tolerances. Plots remain verified exact ArtifactRefs, not parsed images
or a copied DVC plot history.

`RunComparisonApplication.compare_runs(left, right, context=...)` takes two
`ComparisonSelection(run, manifest, attempt)` values containing exact RecordRefs.
Inject the existing immutable record/idempotency repositories, validator, and
query port. Use an `OperationContext` with operation `run.compare`, an explicit
idempotency key, and reconciliation operation `run.compare`. It resolves and
validates both evidence graphs, requires identical scientific specification,
output, and check semantics, and requests one closed native
`dvc exp diff --json --all --param-deps <left_oid> <right_oid>` comparison.
Every returned old/new scalar and numeric difference must match its exact
selected revision; unknown, absent, or renamed paths/keys are not inferred.

The immutable Comparison names its input Runs/manifests, changed frozen
parameters/inputs/seeds, compatibility and scientific-acceptance findings,
pointwise Observation differences, interpretation criteria, and limitations.
Native argv, projection version/digest, and diagnostic locators are recorded
in its native-query finding. Sequence positions must align; no unit conversion,
uncertainty model, statistical significance, or plot-rendering comparison is
inferred. Process success remains distinct from passing scientific checks.

Each input gets a successor manifest containing the new Comparison,
Observations, and ValidationResults while preserving every predecessor member.
Attempts, earlier records, and DVC payloads are not rewritten or copied. A
same-key different selection conflicts; restart redelivery uses stable IDs,
saved timestamps, and saved native provenance to finish interrupted immutable
publication. Independent operation/key scopes receive separate generated record
identities. Completed redelivery returns the same records without new queries.
These evidence/availability facts are not protected retention roots or promotion.

Run the disposable comparison acceptance with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_queries.py tests/unit/test_run_comparison.py \
    tests/integration/test_dvc_comparison.py -q
```

See `tests/integration/test_dvc_comparison.py` for complete wiring. Its two
framework executions use step sizes 0.1 and 0.05 with one ExperimentSpec
revision. Test-only restoration of baseline parameter/lock bytes between
executions is explicit fixture setup, not a framework workspace-reset service.

## Input restoration

`DvcInputMaterializer` implements `DvcPort.materialize_input` and reuses the
repository inspector, admitted executable, closed command factory, bounded
runner, anchored path resolver, and existing finalization-journal protocol.
Its constructor requires an injected journal and log factory. Framework
callers must place the journal and logs in their authorized generated state;
the supplied filesystem journal must not point through a symlink.

A request names one cwd-relative standalone `.dvc` pointer or concrete stage,
and supplies `expected_artifacts` for the entire restoration closure. Each
expectation carries a Project-relative file path, exact DVC MD5 object ID,
framework SHA-256 over exact octets, and size. A stage closure includes all its
cached outputs and standalone pointer-owned dependencies, not just one output.
The caller cannot forward flags, unbounded targets, or raw remote URLs.

Already materialized bytes are verified without checkout. Missing files are
restored with `dvc checkout --with-deps` when their exact cache objects exist.
When an object is missing, `dvc pull --with-deps --remote` is allowed only if the
request selects a named remote whose configured URL matches an explicit
operator-supplied `local_remotes` binding to an existing local directory.
There is no implicit default remote, network access, push, force, or cleanup.
Per-path `sources` distinguish workspace, cache, and remote restoration; the
summary `source` is remote if any path required the remote, otherwise cache if
any path required cache restoration. These are availability facts, not new
ownership claims or scientific validation.

All payloads are checked independently against MD5, SHA-256, and size. An
explicitly bound remote replica is read with no-follow directory-relative IO
and verified before pull, so DVC's rejection of a corrupt fetch cannot obscure
the distinction between corruption and absence. Corrupt
workspace/cache bytes fail admission rather than being overwritten or silently
re-fetched. Missing objects produce `reference.not-found`; contradictory bytes
produce `integrity.digest-mismatch`. Failures after submission preserve partial
effects, diagnostic references, and reconciliation context.

The idempotency digest binds the Project reference, physical repository,
baseline commit, cwd, target, metadata/source identities, configured local
remote and its directory identity, and exact expectations. The journal records
origins, submission intent, observed process evidence, and the terminal
`dvc.materialized` checkpoint. Redelivery verifies bytes before returning that
checkpoint. Recovery after a successful write does not need another DVC
command. Lost process evidence remains an unknown exit status requiring
reconciliation; it is never reconstructed from DVC prose.

## Exact artifact ownership

`DvcArtifactStore` implements the existing `ArtifactStorePort`, so the common
artifact-finalization service can register and reload its `ArtifactRef` records
without a DVC-specific finalizer. Capture requires a full Git commit ID and an
explicit path-to-`(metadata_file, stage)` binding. Use a standalone `.dvc` file
with `stage=None`, or a schema-2 `dvc.lock` with one concrete stage. For actual
execution outputs, the executor provides the resulting experiment
commit, not substitute the baseline or a display name.

Capture registers an already DVC-owned file and verifies both its source and
its exact cache object. It neither copies the payload into a second artifact
store nor generates/rewrites DVC metadata. Non-DVC-owned diagnostics and logs
continue to use the selected filesystem owner.

The canonical `dvc+artifact` locator contains the Project UID, full commit,
Project-relative payload path, metadata path, and optional stage. Query members
are canonically URL-encoded. Readback loads immutable metadata from that exact
commit through bounded, closed Git plumbing and verifies its local cache
object. It never resolves `latest`, a workspace file, or an experiment label.
The same locator works in another checkout of the same Project and commit.

`verify_artifact` implements the DVC availability/verification port operation.
Absent cache bytes return `available=False` and `observed=None`; unavailable
revision metadata is a reference error, and corruption is an integrity error.
Readback and verification never implicitly pull or alter a checkout. Explicit
restoration of the matching metadata closure is a separate materialization
request.

## Supported file-object boundary

The bounded YAML projection uses the same 1 MiB, single-document, unambiguous
mapping contract as repository inspection. It accepts standalone output-only
pointers and schema-2 lock entries with canonical relative paths, MD5 file
hashes, and explicit sizes. Pipeline outputs must match the selected lock
outputs. Sources are Git-owned files or standalone pointer-owned dependencies;
upstream pipeline-stage dependency graphs, directory objects, imports,
external caches, noncached outputs, advanced output options, and untracked DVC
graph metadata fail closed as unsupported. No DVC private Python API is used.

The local cache must use the reference `.dvc/cache/files/md5` layout. Redirected
cache directories and hardlink/symlink cache modes are unsupported; only copy
and reflink materializations and canonical lowercase config sections are
admitted. The runner isolates DVC system and
global configuration in a private empty directory, preventing ambient settings
from redirecting the admitted repository configuration.

Framework-mediated paths reject symlinks and replaced parents. Every path DVC
can restore is admitted for writing, with capabilities checked immediately
before submission and file/parent identities inspected again afterward.
Metadata and baseline identities are checked on both sides of restoration.
The DVC child is not process-sandboxed; these checks do not promise containment
against arbitrary concurrent hostile filesystem writes.

## Offline acceptance

Run the focused acceptance slice with the exact locked reference profile:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_data.py \
    tests/contract/test_dvc_commands.py \
    tests/integration/test_dvc_materialization.py -q
```

The integration tests create only disposable repositories and local remotes.
They verify workspace/cache/remote origins, restart redelivery, missing and
corrupt objects, symlink rejection, network-remote denial, common artifact
finalization and record reload, and output restoration/readback in a clean
clone. Unit fault injection covers partial writes, parent/metadata replacement,
checkpoint loss, invalid locators, and request conflicts. Scientific checks,
experiment identities, durable retention, MCP, schedulers, and network-service
integration remain outside this acceptance slice.

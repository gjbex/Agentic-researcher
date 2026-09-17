# DVC file materialization and artifacts

Implementation milestone 2, work package 6 provides library-level file-object
restoration and artifact verification. It does not yet provide a DVC executor,
experiment discovery, public CLI, MCP transport, or promotion service.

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
execution outputs, the later executor must provide the resulting experiment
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

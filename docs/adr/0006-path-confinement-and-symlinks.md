# ADR 0006: Path confinement and symlink handling

- Status: accepted
- Date: 2026-09-04
- Amended: 2026-09-18 (trusted isolated Project-replica roots, ADR 0011)

## Context

The framework accepts paths from versioned TOML, CLI and MCP requests, DVC
metadata, executor output, and generated records. It uses those paths to read
inputs, create isolated work directories, capture logs, materialize artifacts,
and eventually plan cleanup and deletion. A lexical check for `..` is not
enough to keep those operations inside a Project: absolute paths, alternate
separators, symlinks, changed directory entries, and backend-specific file
locators can all redirect an apparently safe path.

Path handling is also part of the reproducibility contract. Absolute checkout
paths are machine-specific, while silently normalizing a non-canonical path can
make two specifications that look different address the same file. A frozen
Run needs portable logical paths, but an execution attempt must bind those
paths safely to physical storage before performing side effects.

Not every scientific input belongs inside the checkout. Research groups and
computing sites commonly provide large, read-only reference datasets through a
shared filesystem: examples include genome indexes, observational archives,
and centrally maintained simulation inputs. Copying such data into each
Project or DVC cache may be impossible because of size, quota, licensing, or
site policy. A blanket repository-root restriction would therefore exclude an
important class of legitimate scientific workflows.

Large temporary data create the inverse problem. Checkpoints, decompressed
intermediates, shuffle files, and solver work arrays may exceed the quota of
the filesystem containing the Project even though they are not required after
a successful run. Sites commonly provide node-local or shared scratch storage
for this purpose. Some of those files can still be valuable for diagnosing a
failed or cancelled attempt, so treating all scratch as either durable evidence
or immediately disposable loses an important lifecycle distinction.

The existing decisions establish that:

- a Project is the operational and policy boundary;
- Project paths are human-authored, repository-relative values;
- application services, rather than CLI or MCP wrappers, enforce confinement;
- direct and DVC-backed execution must validate working, input, and output
  paths before launch;
- generated state and results have declared writable roots; and
- routine cleanup must not follow symlinks or leave Project boundaries.

This decision defines the first-release local-filesystem path model, including
trusted bindings for external read-only data and bounded writable scratch,
root resolution, symlink behavior, and checks required around reads, writes,
materialization, traversal, and removal. It does not make an unsandboxed child
process safe, define remote object-store authorization, select executable
allowlists, or specify the public error taxonomy.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) extends trusted root
bindings with framework-owned independent Project-replica allocations. Their
execution root, allocation root, and durable native/object/record owners are
pinned separately by bootstrap, with no scientific request choosing host roots.
The no-follow authorization/revalidation rules below apply independently at
each root and transfer boundary. This adds no child-process sandbox capability.

### Separate portable paths from physical root bindings

Every path in a portable ProjectSpec, StudySpec, ExperimentSpec, RunPlan, or
Run uses canonical POSIX syntax relative to a declared logical root. A path in
the checkout is relative to the Project root. A path in shared external data is
relative to a named external data root. A temporary path is relative to the
attempt's allocated scratch root. This remains true on platforms whose native
separator is not `/`.

The accepted forms are `.` for the logical root or a non-empty sequence of
ordinary path components such as `data/input.csv` or `results/metrics.json`.
A portable path must not:

- be absolute or include a drive, UNC prefix, URI scheme, or leading `/`;
- contain an empty component, `..`, a NUL byte, a backslash, or `.` except when
  `.` is the complete value;
- use repeated or trailing separators; or
- rely on case folding, Unicode normalization, tilde expansion, environment
  expansion, or shell expansion.

The framework rejects a non-canonical value; it does not silently rewrite it.
An absolute path is never accepted as an experiment input, artifact path,
RunPlan override, or ordinary CLI or MCP request. Absolute paths are permitted
only when a trusted site or executor binding maps a declared logical root to
physical storage.

Remote artifact URIs remain a separate typed namespace. A `file:` backend
locator must be Project-relative or name a preconfigured external filesystem
backend; it never embeds an absolute path in a portable specification. Another
URI scheme is validated and authorized by its owning adapter.

Human-authored specifications and immutable records store logical paths, not
host-specific absolute paths or `realpath` results. Logical path comparison is
component-based rather than string-prefix-based, so `results-old` is not under
`results`.

### Declare external data roots without embedding site paths

A version-controlled ProjectSpec may declare an external data root by stable
identifier. The declaration contains its intended data class, purpose, owner
or provider, required access mode, and acceptable identity evidence, but not a
machine-specific path. External roots are read-only inputs in the first
release; they cannot contain generated state, results, logs, temporary files,
or deletion targets.

For example, the portable Project configuration and an Experiment input may
contain fields equivalent to:

```toml
[[external_data_roots]]
id = "group-bioinformatics-databases"
access = "read-only"
identity_requirement = "versioned-manifest"

[[inputs]]
kind = "external-path"
root_id = "group-bioinformatics-databases"
path = "uniprot/2026_03/uniprot.fasta"
expected_identity = "manifest-sha256:example"
```

A separately managed site or user configuration binds that identifier to a
physical directory:

```toml
[external_data_roots.group-bioinformatics-databases]
path = "/research/shared/bioinformatics/databases"
```

The binding is deployment configuration, not part of the portable scientific
specification or input identity. It may be supplied only through a trusted
bootstrap or administrative configuration boundary. An Experiment, RunPlan,
CLI call, or MCP caller cannot introduce a new binding or replace an approved
one. ADR 0009 will define the location, precedence, omission, and editing rules
for site-local configuration.

Each external input is addressed by the tuple of external-root identifier and
relative path. A configured external filesystem backend is the authoritative
framework owner of the payload, accessed through its adapter; DVC may track a
small manifest or provenance record without copying or claiming ownership of
the externally managed bytes.

A physical location alone is not a reproducible input identity. Before a Run
is frozen, the binding must resolve the declared input to sufficiently exact
evidence such as a content digest, the digest of a verified provider manifest,
an immutable filesystem snapshot identifier, or an equivalent adapter-
specific identity. For a dataset too large to hash on every use, the framework
may verify a curated manifest or snapshot rather than reread every payload
byte. A mutable alias such as `latest`, a modification timestamp, or an
administrator's claim without recorded evidence is insufficient. If exact
identity cannot be established, freezing fails rather than silently claiming
reproducibility.

Identity and current availability do not prove retention. Promotion under ADR
0005 additionally requires the external backend to provide a sufficient
durability and retention commitment, or an authorized transfer to another
durable owner. A researcher may execute against a verified shared input
without copying it, but the framework must not claim that promoted evidence is
protected when the external provider can replace or remove its only copy.

### Allocate external scratch as bounded attempt state

A version-controlled ProjectSpec may declare one or more logical scratch
requirements without embedding a machine path. A requirement identifies the
purpose, required executor capability, requested capacity, preferred locality,
and whether best-effort post-failure retention is requested. Site
configuration maps it to a permitted scratch class or root; a scheduler or
executor may complete the physical binding only when an attempt is allocated
to a worker.

For example, portable configuration may contain fields equivalent to:

```toml
[[scratch_requirements]]
id = "large-checkpoints"
requested_capacity_mb = 500000
locality = "node-or-shared"
retain_after_failure_hours = 48
```

Site configuration may bind that requirement to an absolute root or to a
trusted executor-provided allocation mechanism:

```toml
[scratch_roots.large-checkpoints]
path = "/scratch/research-runs"
maximum_retention_hours = 72
```

Environment-variable or scheduler expansion is performed only by the trusted
adapter. A portable specification cannot name `$TMPDIR`, interpolate an
environment variable, or replace the selected binding through an ordinary CLI
or MCP request.

The scratch request counts against the Project's storage and autonomy budgets.
The allocated byte and, where relevant, inode limits are the most restrictive
of the Run request, Project policy, site binding, scheduler allocation, and
available capacity. The attempt records which limits are enforced by a quota
or sandbox and which are only monitored. Observed free space is not treated as
an entitlement; policy may deny an allocation that cannot be bounded safely.

The framework or executor allocates a fresh private directory below the bound
scratch root for each ExecutionAttempt. Its name is derived from generated,
path-safe Project, Run, and attempt identifiers rather than caller-supplied
text. The allocator verifies ownership and permissions, prevents reuse of an
unverified prior directory, pins the allocation as a writable root, and grants
the attempt no framework-mediated write access to the scratch root outside
that directory.

Scratch is runtime state, not an authoritative artifact backend. Files written
there are not outputs or evidence merely because they exist, and the framework
does not hash or register the complete scratch tree by default. A successful
attempt must transfer every declared output, required log, and other durable
artifact to its configured owner and verify that transfer before its scratch
allocation becomes cleanup-eligible.

After a failed or cancelled attempt, policy may retain the allocation under a
bounded **diagnostic lease**. The attempt record stores the lease deadline,
site retention limit, current availability, total size where available, and a
bounded inventory or selected relative diagnostic locators marked as
transient. This is best-effort debugging state, not durable evidence: a site
purge, node loss, or quota event may remove it before the requested deadline
and, when detected, must be reported as `unavailable`, not as successful
framework cleanup.

Anything that must outlive the diagnostic lease is explicitly captured from
scratch into a durable artifact backend, content-identified, and linked to the
attempt before the scratch copy is removed. Capture may stream directly from
scratch to the configured backend without first copying through the Project
filesystem. It may be manual or a bounded policy action, but it is not implied
by failure and must respect storage and approval limits. A promoted Run cannot
rely on an uncaptured scratch file.

A checkpoint used only for debugging remains transient scratch. A checkpoint
used to resume another invocation must first be content-identified and recorded
as a transient recovery dependency of the new attempt. That dependency blocks
framework cleanup while it is active; it is captured durably if the scratch
lifetime cannot cover its use. Reuse remains within the same Run only when the
executor contract declares restart equivalence and no frozen scientific input
or setting changes; otherwise the resume requires a new Run. The exact
restart-equivalence validation is deferred to the executor and retry decision.

On success, routine cleanup may remove the exact attempt allocation after
finalization and verified durable registration, subject to an optional short
debugging grace period. On failure or cancellation, framework-initiated cleanup
waits until the diagnostic lease expires or an authorized actor releases it.
Because scratch is non-authoritative, removing an eligible allocation is
routine cleanup under ADR 0005 rather than deletion of scientific evidence.
Cleanup still records the allocation identity, reason, time, and result and
never follows links or crosses outside the pinned attempt directory.

### Establish and pin every physical root

The application bootstrap selects one existing directory as the Project
anchor, either explicitly or through a defined Project-discovery procedure.
It resolves operating-system indirection in the path used to reach that anchor
once, opens or otherwise pins the resulting directory, and treats that
physical directory as the base for the operation. The current working
directory, a path supplied inside Project configuration, or a later `chdir`
must not silently replace the selected anchor.

All fields in `ProjectPaths` are interpreted in the logical namespace rooted
at that anchor. `repository_root` identifies the outer Project boundary;
`readable_roots` and `writable_roots` must be within it; every writable root
must also be readable; and `generated_state_root` and `results_root` must be
within a writable root. The conventional root-level `project.toml` therefore
uses `repository_root = "."`.

At runtime, each declared root must resolve to, or be safely creatable beneath,
the pinned physical Project root. The loader rejects configuration when two
logical roots resolve ambiguously, when a root has changed during validation,
or when the selected ProjectSpec is not itself inside the Project boundary.
Moving or cloning a Project may change its physical root without changing its
portable specification; the new binding is checked afresh for each operation.

The bootstrap also resolves each required external-root binding to one
existing physical directory, verifies that it satisfies the Project
declaration and site policy, and pins it for the operation. A binding path may
pass through a site-managed mount or symlink while being established. The
resolved physical directory becomes the root; links below it remain subject to
the no-follow rule. If an alias such as `/shared/databases/latest` is rebound,
the change cannot alter an already frozen Run and must be resolved and verified
as a new input identity.

External roots must not overlap a Project writable root. Two external-root
identifiers must not ambiguously authorize the same physical tree. A Project
may require an external root without assuming that every collaborator or CI
environment has it; capability inspection reports an unavailable binding
before run planning or execution.

A scratch root follows the same trusted-binding rules, but its per-attempt
physical path may be resolved later by the executor on the assigned worker. The
executor must verify the binding and available capacity before launching work,
record that capacity is only an admission-time observation rather than a
guarantee, and fail before launch when the required allocation cannot be made.
A scratch allocation must not overlap a Project tree, external data root, or
another active attempt allocation.

### Enforce both lexical and physical confinement

Path authorization has two stages:

1. **Lexical validation** validates the portable form and proves that the
   logical path is component-wise within a root allowed for the requested
   operation.
2. **Physical validation** walks the actual filesystem from the selected
   pinned root and proves that existing components have the expected types and
   cannot redirect access outside that root.

Both stages are required. A readable path must be within a declared readable
Project root, an available external data root, or the attempt's scratch
allocation. Any operation that may create, replace, rename, link, truncate, or
remove an entry requires a declared Project writable root or that exact scratch
allocation. Creating generated state or normal scientific output additionally
requires the appropriate generated-state or results root; those artifacts
cannot remain only in scratch. Read permission never implies write permission,
and an external data root never becomes writable through a more permissive run
request.

The same application-layer resolver and authorization result are used by CLI,
MCP, executor, filesystem, and DVC application services. Adapters receive an
already authorized operation and anchored path representation rather than
independently joining an unchecked string to a root. An adapter must still
revalidate conditions that can change at its side-effect boundary.

Validation happens during planning where possible and again immediately before
each filesystem side effect. Approval of a plan authorizes only the exact
logical paths, operation kinds, ProjectSpec revision, and relevant filesystem
identities recorded by that plan. A path or parent that changes before use
invalidates the authorization instead of triggering automatic re-resolution.

### Reject symlink traversal in the first release

The first release does not follow a symbolic link or platform-equivalent
reparse point below a pinned physical Project, external data, or allocated
scratch root for a framework-mediated read, write, materialization, hash,
promotion, archive, or recursive operation. This includes intermediate
components and the final file or directory. Symlinked ancestors used to
establish a trusted root binding are resolved only during bootstrap or
allocation; they do not make links inside the bound tree acceptable.

Directory inspection may report a symlink as metadata without following it.
A cleanup or deletion plan may name the symlink entry itself, provided its
parent is authorized for writing; execution unlinks that entry and never
touches or uses the target. If a directory declared as an input or artifact
contains a symlink, recursive identity calculation fails rather than omitting
the entry or hashing content outside the declared tree.

This fail-closed rule is deliberately stricter than allowing links whose
current targets appear to be internal. It avoids target changes between check
and use and gives consistent behavior on platforms without equivalent secure
path-resolution primitives. A future ADR may add an explicit, capability-
checked internal-symlink mode.

DVC materialization that exposes a symlink is therefore unsupported in the
first release. The DVC adapter must select or require a safe materialization
mode, such as copy, reflink, or a suitably protected hard link, and verify the
result before returning it. Adapter metadata or a cached digest does not waive
the filesystem check.

Hard links are not treated as path traversal because they cannot be detected
or attributed portably. Framework writes use new files followed by atomic
replacement rather than mutating an existing regular file in place. Adapters
that use hard links remain responsible for protecting immutable cache content,
and executors must not receive write access to declared inputs merely because
an adapter materialized them inside a writable tree.

### Make creation and replacement race resistant

Filesystem implementations must anchor operations to a verified directory and
use no-follow, directory-relative primitives where the platform provides them.
They must not implement authorization as only `resolve()`, a string-prefix
comparison, and a later ordinary `open()`.

For a new path, the resolver walks the existing ancestor chain without
following links, verifies that the nearest existing parent is inside the
required writable root, and creates missing directories one component at a
time with restrictive initial permissions. Files are written to a new
same-directory temporary entry, flushed as required by the durability
contract, verified, and atomically renamed into place. Existing destinations
are not overwritten unless the authorized operation explicitly permits
replacement and revalidates their identity and type.

Scratch cleanup may unlink a symlink entry created by the attempted program,
but it never follows that entry. It walks from the pinned allocation, removes
only entries belonging to that exact allocation, and then removes the
allocation directory itself. An unexpected mount or entry whose ownership or
identity cannot be established stops cleanup and produces a partial-failure
record.

Recursive traversal never follows links or crosses filesystem entries that
cannot be safely identified. Recursive cleanup and deletion operate only on
the exact bounded tree captured in their plan, recheck each entry before
removal, and stop on an unexpected mount, link, type, owner, or identity. A
partial failure is recorded; broad force or best-effort behavior must not turn
it into success.

If a platform or adapter cannot provide the primitives needed to uphold the
declared confinement level, the capability is unavailable for that operation.
The framework must fail before the side effect rather than weaken confinement
silently.

### Treat execution paths and process sandboxing as different guarantees

Before launching either an argv execution or a DVC stage, the framework
authorizes and binds the working directory, declared inputs, declared outputs,
external input roots, allocated scratch directory, log destinations, temporary
directory, and framework-managed environment paths. It may expose the scratch
allocation to the process through an executor-defined environment variable or
typed execution setting. It opens stdout and stderr destinations itself and
verifies produced paths before registering them as artifacts. Unexpected files
do not become declared outputs merely because they appeared beneath a readable
or writable root.

An argument vector and a DVC stage command are otherwise opaque program input.
A path-like substring in an argument cannot be reliably discovered or
authorized by string inspection. More importantly, a normal local child
process retains the operating-system permissions of its launcher and may open
undeclared paths regardless of its working directory.

Consequently, path validation confines framework-mediated I/O but is not a
security sandbox for executed research code. The local-process and local DVC
executors may run only code trusted under Project policy and must not claim
that the process itself was confined. A policy requiring enforced process
confinement needs an executor with an explicit filesystem-sandbox capability,
such as an appropriately configured container or operating-system sandbox.
Whether such an executor is available is recorded in the Run and attempt. A
logical read-only external root is protected from the child process only when
the underlying permissions or executor sandbox also enforce read-only access.
Likewise, an unsandboxed child may ignore its allocated scratch directory and
write anywhere permitted by the operating system; the framework must not claim
process-level confinement unless the executor enforces it.

### Record the binding without making it portable identity

A frozen Run records canonical logical working, input, output, and relevant
backend paths together with the exact ProjectSpec revision. An external input
records its root identifier, relative path, owning adapter, and verified
dataset, manifest, release, or snapshot identity. Content identities remain
the authority for scientific inputs and produced artifacts.

The Run also records its logical scratch requirement, capacity and locality
request, and whether scratch placement is scientifically or only operationally
relevant. The host path is not frozen because scheduler or node placement may
determine it for each attempt. The resolved post-failure diagnostic lease is
attempt policy metadata rather than a scientific input.

An ExecutionAttempt records the confinement mode and resolver implementation,
the physical Project-root, external-root, and scratch-allocation bindings used
on that host, the checked logical roots, and any stable local filesystem or
mount identities needed to audit races or failures. It also records observed
scratch capacity and usage, lease and cleanup state, and any diagnostics
captured durably from scratch. Host-specific absolute paths are diagnostic
provenance; they are not included in portable object identifiers. Another site
may reproduce the Run by binding the same logical roots to different physical
locations and verifying the recorded input identities and required
capabilities.

Rejected operations fail before avoidable side effects and identify the
logical path, requested operation, and violated boundary. Interfaces must not
expose sensitive content discovered beyond the boundary. ADR 0007 will assign
the stable CLI and MCP error category and representation.

## Consequences

- Project paths remain portable and compare deterministically across clones and
  operating systems.
- Large, centrally managed datasets can be consumed in place through explicit
  read-only external-root bindings; neither the Project nor DVC must copy the
  payload.
- Large checkpoints and intermediates can use site or node scratch without
  consuming the Project filesystem quota, while every framework-mediated write
  remains confined to a private attempt allocation.
- Successful runs transfer declared outputs before scratch cleanup; failed and
  cancelled attempts may retain bounded, best-effort diagnostics without
  misrepresenting them as durable evidence.
- Portable specifications identify external data by logical root, relative
  path, and verified dataset identity, while machine-specific absolute paths
  remain site-local diagnostic provenance.
- Configuration validation must require every `ProjectPaths` root to be within
  `repository_root`. External data and scratch use separate declaration and
  trusted-binding types; the current lexical model checks are necessary but not
  sufficient runtime authorization.
- Project and generated schemas will need external-root declarations, scratch
  requirements and bindings, external input references, diagnostic leases, and
  identity-evidence types. A read-only filesystem backend becomes an explicit
  artifact owner through its adapter, while scratch remains runtime state.
- Reads and writes require a shared anchored resolver, operation-specific path
  capabilities, and side-effect-time revalidation across application services
  and adapters.
- A trusted root binding may resolve a site-managed symlink once, but symlinks
  below a pinned root and DVC symlink-cache materializations are rejected in
  the first release. Users must bind an immutable release root or materialize
  data in a supported form.
- Recursive hashing, promotion, archive, and deletion cannot silently traverse
  outside the selected bound root or omit an unsafe entry.
- Safe atomic replacement reduces both partial-write risk and unintended
  mutation of hard-linked content, but adapter contracts must still account
  for hard links explicitly.
- CLI and MCP callers receive the same confinement behavior because neither
  surface performs its own filesystem policy.
- A local execution can be reproducible without being sandboxed. Reports and
  policy checks must preserve that distinction rather than claiming stronger
  isolation than the executor provides.
- Platforms that cannot enforce a requested operation safely expose a missing
  capability instead of receiving a less secure fallback.
- Site scratch retention is an upper bound on what Project policy can request,
  not a durability promise. Important checkpoints and diagnostics require an
  explicit verified capture to a durable owner.

The following remain deferred:

- the site-configuration location, precedence, omission, and editing rules,
  which belong to ADR 0009;
- general writable external roots and managed shared-output locations beyond
  bounded attempt scratch;
- checkpoint-format validation and executor-specific restart-equivalence
  rules;
- a capability-checked mode for trusted symlinks confined within a pinned
  root;
- executable allowlists and resolution through `PATH`;
- container, namespace, or operating-system sandbox selection and policy;
- mount-point, network-filesystem, and platform-specific case-collision policy;
- remote object-store namespaces, credentials, and server-side authorization;
- special files, sockets, devices, extended attributes, and access-control-list
  preservation in portable evidence bundles; and
- the stable error codes and public diagnostic fields for path failures.

## References

- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)

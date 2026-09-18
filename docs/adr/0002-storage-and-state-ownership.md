# ADR 0002: Storage and state ownership

- Status: accepted
- Date: 2026-09-03
- Amended: 2026-09-18 (durable deliveries and exact Spec replicas, ADR 0011)

## Context

The framework coordinates records that naturally belong in different systems:
human-authored scientific specifications, Git revisions, DVC-managed data,
runtime lifecycle events, logs, metrics, plots, and finalized evidence. Several
of those systems can store similar content. Without an explicit owner, copies
can drift and a researcher cannot know which value should be used to reproduce
or interpret a result.

The first release is repository-centred and DVC-first, but the domain and
application layers must remain independent of DVC. A project may instead use a
different artifact-store adapter. Local indexes, work directories, and caches
must remain disposable without making scientific evidence disposable.

This decision assigns authoritative ownership and defines the transition from
active runtime state to finalized evidence records and manifests. It does not decide how
long evidence is retained, when it may be promoted or deleted, or how paths and
symlinks are resolved; those are separate decisions.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) adds durable request
delivery/recovery descriptors and verified immutable historical Spec replicas.
Git remains the sole editable Spec owner; generated delivery state must survive
loss of `.research/`. It also distinguishes isolated execution replicas from
the durable native Git, object-storage, record, and artifact owners.

### Ownership principles

Each logical record or artifact has one authoritative owner at a time:

- authoritative content is read from and reconciled against its declared
  owner;
- other systems store references, content identities, or disposable replicas
  rather than competing authoritative copies;
- every `ArtifactRef` names exactly one configured storage backend and records
  its URI, digest, size, media type, and role;
- a digest establishes content identity and integrity, not scientific
  correctness; and
- caches and query indexes may be deleted and rebuilt from authoritative
  records.

`ProjectSpec` declares the available adapters and storage backends. Its storage
rules provide one default owner for each artifact role. A specific immutable
record may select another configured backend, but it must still name exactly
one owner.

### Ownership by data class

| Data class | Authoritative owner | Repository representation |
|---|---|---|
| Source code, `ProjectSpec`, `StudySpec`, `ExperimentSpec`, policy configuration, rationale, synthesis drafts, and synthesis narrative | Git | Tracked source, TOML, and Markdown |
| Generated JSON Schemas that define public interfaces | Git | Tracked schema files with a deterministic regeneration command |
| DVC pipeline and pointer metadata | Git | Tracked `dvc.yaml`, `dvc.lock`, parameter files, and `.dvc` files |
| Large or changing input data | Configured durable artifact backend, DVC by default | Content identity and DVC or backend pointer metadata |
| Generated scientific outputs, metrics, and plots | Configured durable artifact backend, DVC by default | Materialized under `results/` or another declared project path and referenced by digest |
| Frozen Runs, finalized attempt records and event histories, observations, validation results, comparisons, `RunEvidenceManifest` snapshots, accepted `StudySynthesis` records, promotions, and retention records | Configured durable artifact backend | Immutable JSON records and JSONL event histories, normally referenced from DVC-managed evidence storage |
| Active attempt journals, locks, temporary files, and work directories | Framework runtime store | Ignored files below `.research/`; recoverable but not durable evidence |
| Local query indexes, including a future SQLite index | Framework runtime cache | Ignored files below `.research/`; always rebuildable |
| Credentials and machine-specific secrets | External credential or site-configuration mechanism | Never committed or embedded in manifests; project files contain references only |

Small, stable, documented test fixtures may be owned by Git when keeping them
there makes tests self-contained. Large fixtures and production data use the
artifact backend.

### Git and DVC boundaries

Git records the declarations needed to understand and regenerate work. DVC
records the identities and versions of data and generated evidence. Therefore:

- DVC metadata is committed to Git, while DVC-managed payloads and its cache are
  not;
- root-level `results/` contains materialized DVC-managed outputs and evidence
  manifests and is not ordinary Git content;
- `data/` may contain DVC-managed inputs or deliberately small Git-owned
  fixtures, but each path must have unambiguous ownership;
- `.research/`, `.dvc/cache/`, and `.dvc/tmp/` are ignored local state;
- a DVC experiment revision is recorded as an external identity of the
  framework `ExecutionAttempt` that produced or resolved it; it replaces neither
  the attempt identity nor the Run's scientific contract; and
- metrics, plots, and large artifacts already owned by DVC are referenced by
  other integrations rather than uploaded again.

If a project does not enable DVC, another adapter implementing the artifact
store interface assumes the same ownership obligations. No domain model gains
a DVC-specific field solely because DVC is the default backend.

### Active state and finalization

While an attempt is active, the execution service appends lifecycle and audit
events to a per-attempt JSONL journal below `.research/`. Outputs are written to
temporary paths and moved atomically into their declared locations when
complete. The active journal is the recovery record until finalization, but it
is not a long-term evidence store.

When an attempt reaches a terminal state, attempt finalization must:

1. preserve its exit status or termination reason and all available log and
   diagnostic references;
2. compute and verify identities for produced artifacts;
3. seal an immutable attempt record containing the exact `Run` reference, the
   complete attempt history, provenance, and produced-artifact references;
4. register the attempt record and its artifacts with their configured owners;
5. verify durable registration before transient recovery files become eligible
   for cleanup.

Failed and cancelled attempts are included in the history even when a later
attempt succeeds. A finalization failure leaves recovery state in place and is
reported as a storage failure; it must not be presented as durable evidence.

A citable Run-evidence snapshot is finalized as an immutable
`RunEvidenceManifest` containing the exact Run reference and exact references to
its included finalized attempts, observations, validation results, comparisons,
and artifacts. Each exact attempt reference transitively binds its finalized
event history and provenance. Later finalization or evidence creates a new
manifest linked to its predecessor rather than rewriting the Run or an earlier
manifest. A separately requested reproduction is a new linked Run even when its
resolved scientific values equal the original, as specified by ADR 0001.

Finalized records refer to large artifacts by content identity rather than
embedding them. Append-only event history is retained as history; a derived
current-state projection or SQLite index is never authoritative.

### Copies, transfers, and conflicts

A local DVC cache, downloaded file, or metrics-view copy is a replica, not an
additional owner. Transferring an artifact to a new owner creates a new
immutable `ArtifactRef` plus an explicit provenance link to the prior reference;
it does not rewrite the old reference. Promotion, retention, and deletion rules
for those references will be defined separately.

After writing an artifact, the framework verifies its digest against the
recorded identity before treating the write as complete. If Git, DVC, a
manifest, and a local cache disagree, the framework reports the discrepancy and
uses the declared authoritative owner. It does not silently select the newest
copy or overwrite evidence to make the systems agree.

## Consequences

- Researchers can determine which system is authoritative for every
  specification, runtime record, and artifact.
- Git history remains reviewable because bulk generated outputs and caches are
  excluded while the declarations and pointer metadata remain tracked.
- DVC can provide data versioning and restoration without absorbing study
  design, scientific validation semantics, or lifecycle control.
- Failed attempts remain auditable, while `.research/` and local indexes stay
  disposable after durable finalization.
- Finalization requires explicit hashing, registration, and verification steps;
  execution success alone is insufficient.
- Optional tracking systems must reference existing content or be deliberately
  selected as the owner, which avoids accidental duplicate storage.
- Implementations need recovery handling for the interval between terminal
  execution and durable evidence registration.

The following remain deferred:

- promotion, retention periods, deletion, and garbage-collection rules;
- path canonicalization, confinement, and symlink handling;
- DVC remote selection and site-specific credential configuration;
- mirroring and disaster-recovery policy; and
- portable evidence-bundle or research-object export formats.

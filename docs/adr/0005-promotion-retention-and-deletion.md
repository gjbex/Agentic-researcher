# ADR 0005: Promotion, retention, and deletion

- Status: accepted
- Date: 2026-09-04
- Amended: 2026-09-15 (first local DVC retention-ref contract)
- Amended: 2026-09-18 (operator-approved local promotion slice, ADR 0011)

## Context

The framework creates more scientifically relevant material than should be
kept forever: frozen runs, repeated execution attempts, logs, metrics, plots,
large outputs, failed validations, comparisons, and transient work products.
Some of that material is indispensable evidence; some is useful only while a
study is active; and some is a disposable replica or cache. Treating all three
classes alike either makes storage grow without bound or permits cleanup to
destroy the basis of a scientific conclusion.

The existing decisions establish several constraints:

- finalization seals immutable attempt records and `RunEvidenceManifest`
  snapshots in their configured durable owner;
- a run may have several attempts, but only one attempt may supply its promoted
  evidence;
- promotion is distinct from process success, validation, study synthesis, and
  publication;
- finalized records and artifacts use exact identities and content digests;
- human-authored and generated identifiers are never silently reused; and
- local runtime state and caches are disposable only after durable
  registration has been verified.

DVC adds two further distinctions. A DVC experiment reference, a Git reference,
a local cache object, and an object in DVC remote storage have different
lifetimes. Removing an experiment reference does not by itself define whether
its data may be collected, while garbage collection can irreversibly remove
remote objects if its preservation scope omits a needed revision. The framework
must therefore derive retention from its scientific records, not from whichever
refs happen to be visible in one checkout.

This decision defines promotion, retention roots, routine cleanup, archival,
and deletion for the first release. It does not define portable evidence-bundle
packaging, institutional archive deposit, legal-record schedules, backup and
disaster recovery, or a general-purpose object-store lifecycle system.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) bounds the first public
promotion service to local execution-only evidence closure, with an explicit
operator decision bound to the canonical preview plan. Comparison-bearing
selections are rejected before retention effects until peer closure is
implemented. This does not weaken the closure/eligibility rules below or grant
publication, supersession, GC, deletion, or autonomous-controller approval.

### Finalization, promotion, sharing, and archiving are distinct

The framework uses the following terms:

- **Finalization** seals the immutable record of a terminal attempt and its run.
  Every attempt is finalized where possible, including failed and cancelled
  attempts. Finalization is required for audit and recovery; it is not a
  judgment that the result deserves long-term scientific use.
- **Promotion** selects one finalized attempt of a Run and one exact
  `RunEvidenceManifest`, then protects the referenced evidence needed to
  interpret and reproduce that result. Promotion is an append-only scientific
  curation decision.
- **Sharing or publication** transfers or exposes an exact promoted record to
  another party or system. A result can be promoted without being public, and
  publication does not replace a promotion record.
- **Archiving** transfers ownership to, or confirms preservation by, a declared
  long-term backend. Archiving changes availability and stewardship, not the
  scientific meaning or validity of the record.
- **Cleanup** removes transient state, rebuildable indexes, or verified
  replicas without removing an authoritative record or the last durable copy
  of referenced content.
- **Deletion** makes an authoritative payload unavailable from one of its
  owners or removes a durable external reference. It is a distinct,
  destructive operation even when a backend calls it garbage collection.

`PROMOTED` therefore does not mean "passed," "correct," "supports the
hypothesis," or "published." A successfully executed run whose validation
criteria fail may be promoted as important negative evidence. Its failed checks
and stated limitations remain visible. A failed or cancelled attempt may be
retained or archived as diagnostic evidence, but it cannot be represented as a
successful scientific result.

### Promotion eligibility and selected evidence

Promotion applies to one exact immutable `Run` and one exact
`RunEvidenceManifest`, not to a mutable experiment name, workspace, branch tip,
`latest` alias, or current file path. A promotion request must identify exactly
one finalized `ExecutionAttempt` contained in that manifest as the source
attempt for the Run. Once a source attempt has been promoted, another attempt or
later evidence manifest cannot silently replace it. A later preference is
recorded as a new curation decision that supersedes the earlier decision while
preserving both histories.

Before promotion, the application service must verify that:

1. the Run is `VERIFIED`, the selected attempt is `SUCCEEDED`, and the attempt
   and selected `RunEvidenceManifest` are durably finalized;
2. the exact ProjectSpec, StudySpec, and ExperimentSpec references resolve and
   their canonical digests match;
3. the manifest names the exact Run, contains the selected attempt, and every
   included observation, validation result, comparison, event history, and
   artifact reference is internally consistent;
4. all validation checks required by the frozen Run were evaluated and
   recorded, including an explicit reason for any `unavailable` outcome;
5. every protected payload is present in its declared durable backend and
   matches its recorded content identity;
6. the requested retention destinations and required adapter capabilities are
   available; and
7. project policy authorizes `artifact-promotion` and any separate publication
   or network action.

Checks need not pass for promotion. The promotion record states which checks
passed, failed, or could not be evaluated so that selection does not conceal
unfavorable evidence.

Promotion creates an immutable record containing at least:

- a generated promotion identifier and schema version;
- the exact Run, selected `RunEvidenceManifest`, and selected-attempt
  references;
- the promoting actor, UTC timestamp, rationale, and intended evidential use;
- the validation summary without replacing the underlying detailed results;
- the exact protected record and artifact set;
- the ProjectSpec revision and policy decision that authorized the operation;
- backend-specific durable references and verification results; and
- any related Study claim, comparison, synthesis, sharing, or archive
  reference.

The operation is idempotent for the same idempotency key and canonical request.
A re-delivered request returns the existing promotion; a different request
using that key conflicts. Promotion appends records and retention roots; it
does not rewrite the Run, attempt, observations, validation results, or
existing artifact references. At most one promotion selection is effective for
a Run: a later selection must explicitly supersede the earlier selection, whose
record and protected closure remain preserved.

### The protected evidence closure

Each promotion creates a **retention root**. The protected evidence closure of
that root contains:

- the promotion record;
- the frozen Run, selected `RunEvidenceManifest`, and selected finalized
  attempt, including its event history;
- the exact specification revisions and policy decision needed to interpret
  them;
- recorded observations, validation results, comparison inputs used in the
  promotion decision, and provenance;
- all inputs and produced artifacts referenced by the selected attempt and
  manifest, including logs and diagnostics; and
- every manifest, directory object, or other content-addressed object needed
  to resolve those records and artifacts.

The default is deliberately conservative: all artifacts referenced by the
selected finalized attempt are protected. A future schema may distinguish
regenerable or supplementary payloads, but the first release must not infer
that an artifact is dispensable from its filename, media type, size, or DVC
role.

Additional retention roots are created by an accepted `StudySynthesis`, a
published or exported evidence manifest, an archive receipt, an active hold, or
a declared durable comparison baseline. An accepted synthesis names exact
`StudySpec`, Run, `RunEvidenceManifest`, selected-attempt, claim-member, and
other evidence references for every inclusion or exclusion. Such a record
protects the transitive closure of the exact references it designates.
References in prose, mutable aliases, draft synthesis files, and derived query
indexes are not retention roots.

The application computes this closure from authoritative records. Backend
refs, tags, indexes, and inventories are checked against the result but do not
independently determine scientific reachability. A missing object, digest
mismatch, ambiguous owner, or incomplete inventory blocks promotion and
destructive collection.

### Retention classes and conservative defaults

Retention policy is versioned human-authored Project configuration. A frozen
Run records the ProjectSpec revision in force, and a promotion or deletion
records the ProjectSpec revision and resolved policy used for that action.
Changing retention policy never retroactively edits an existing record or
shortens an active minimum period already promised by that record.

The first release recognizes these classes:

| Class | Examples | Default lifetime |
|---|---|---|
| Transient | active work directories, locks, temporary outputs, recovery journals | Until finalization and verified durable registration, then cleanup-eligible |
| Replica/cache | local DVC cache objects, downloads, materialized outputs, query indexes | Cleanup-eligible only after rebuildability or another verified durable copy is established |
| Finalized candidate | durable payloads of unpromoted runs and attempts | Retained until an explicit approved deletion; logical metadata remains and there is no implicit time-based expiry |
| Protected evidence | promotion closures, synthesis evidence, publication/export closures, holds, and declared baselines | Indefinite; not eligible for routine deletion |
| Archived evidence | protected evidence transferred to a declared archive | For at least the archive's recorded retention commitment; source replicas may be cleaned only after transfer verification |

A configured number of days is a **minimum retention period**, not an automatic
deletion instruction. Retention begins at the durable finalization timestamp
for finalized candidates, the promotion timestamp for promoted evidence, and
the archive receipt timestamp for an archive commitment. A hold or a longer
downstream commitment always wins. Clock uncertainty or a missing authoritative
timestamp makes the item ineligible for expiry.

Project deletion, study archival, experiment retirement, a newer run, a
superseding result, or a failed validation does not by itself release any
retention root. Nor does the absence of an object from one clone prove that it
is unreferenced elsewhere.

Logical records are retained even when an eligible payload is deleted. In the
first release, Project, Study, and Experiment specification revisions; Run and
attempt identities; promotion, synthesis, publication, archive, hold, and
deletion records; and identifier tombstones are not hard-deleted through the
framework. They may be marked archived, superseded, withdrawn, or unavailable,
but identifiers remain reserved and exact historical references continue to
resolve to metadata explaining what happened.

### Withdrawal, supersession, and correction

Promotion is not reversed by mutating or erasing its record. If evidence is
later found defective, unethical, withdrawn by its source, or superseded, the
framework appends a status record containing the reason, actor, time, and exact
affected references. Inspection interfaces must surface that status beside the
original promotion.

Withdrawal prevents new use or publication under normal policy but preserves
the record and protected payloads needed to audit the problem. A corrected or
replacement result is a new Run and, when selected, a new promotion linked to
the earlier record. Retraction is therefore visible provenance, not deletion.

Exceptional removal required outside ordinary scientific policy, for example
to address unlawful or dangerously sensitive content, is an administrative
incident process rather than routine framework cleanup. If such removal is
performed, the framework preserves the maximum lawful non-sensitive tombstone
and marks affected promotions, syntheses, and reproductions incomplete. The
first release does not automate this process.

### Deletion planning and execution

Authoritative payload deletion is disabled by default and always uses the
`destructive-cleanup` policy action. A CLI flag, MCP caller, retention age, or
backend force option cannot bypass that policy. The first release requires an
explicit approval for each bounded deletion plan; a later policy model may
authorize narrowly defined recurring collection without weakening the same
reachability and audit requirements.

Deletion is a two-phase operation:

1. **Plan.** Under a consistent inventory snapshot, enumerate exact candidate
   records, refs, and content identities; calculate their reference closure;
   exclude active work, minimum-retention items, protected evidence, holds,
   archive commitments, and content shared with any retained object; state the
   backend operations, estimated bytes, reversibility, and available replicas;
   and produce an immutable plan with an expiry time.
2. **Approve and execute.** Authorize the exact plan, acquire the applicable
   repository and backend locks, refresh the inventory, reject any changed or
   newly reachable target, execute only the still-valid operations, verify the
   result, and append a deletion receipt.

The plan and receipt record the initiating and approving actors, reason,
ProjectSpec and policy revisions, timestamps, exact targets, backend responses,
and any partial failures. Deletion is idempotent when an object is already
absent and its prior deletion receipt matches the requested identity. An absent
object without such evidence is reported as missing or corrupt, not silently
reclassified as successfully deleted.

Partial deletion never rewrites a manifest to pretend that the remaining
subset was the original result. The receipt identifies which replicas or
payloads were removed, and affected records resolve to an explicit
`payload-unavailable` condition while their immutable metadata and tombstones
remain. The framework does not reuse the released identifier, URI, or logical
path for unrelated content.

### Cleanup and archive transfer

Routine cleanup may remove:

- temporary files that were never authoritative;
- active recovery journals after their terminal record was durably finalized
  and verified;
- query indexes that can be rebuilt from authoritative records; and
- a cache or materialized replica after the adapter verifies an exact durable
  copy remains retrievable.

If any of those conditions cannot be proven, the operation is treated as
authoritative deletion and follows the two-phase process. Cleanup must not
follow symlinks or leave the configured project boundaries; path confinement
is specified by a separate decision.

An archive transfer first writes the payload and immutable metadata to a
declared archive backend, verifies content identities, records the archive's
owner, locator, receipt, and retention commitment, and creates new immutable
artifact references linked to the source references. Only then may source
copies become deletion candidates. Archive unavailability, an unverified
receipt, or a weaker-than-required retention commitment blocks source cleanup.

### DVC adapter behavior

For a DVC-backed run, the DVC experiment revision is an external identity of an
attempt. It is not the promotion decision or the sole retention registry.
`dvc exp push` can share the custom experiment ref and associated cached data,
but promotion succeeds only after the framework also verifies the required
remote objects and records its exact protected closure.

The DVC adapter must materialize every promoted DVC revision as a durable
garbage-collection root visible from Git/DVC metadata, such as a protected Git
ref whose commit contains the promoted DVC state. The promotion record is the
authority for why that root exists. Removing, force-updating, or failing to
fetch such a ref is an integrity problem; it is not evidence that the
underlying content became disposable.

For the first local DVC adapter, that root is an ordinary Git branch with the
exact full ref:

```text
refs/heads/agentic-researcher/retained/v1/<project_uid>/<promotion_id>
```

Both identifiers are canonical lowercase UUIDv4 values. `project_uid` binds the
root to the Project namespace and `promotion_id` is the generated identifier of
the immutable promotion record that authorizes the exact Run, manifest,
attempt, experiment revision, and protected closure. The adapter primitive may
be implemented before the complete promotion service, but its caller must
supply that already allocated identifier and the exact authorized selection;
the adapter does not make the promotion decision.

The short branch name passed to DVC is the suffix after `refs/heads/`. The
adapter creates it with
`dvc exp branch <full-experiment-oid> <short-branch-name>` only after verifying
the selected experiment revision and every locally required DVC-owned object.
Using `refs/heads/` is deliberate: the result is a normal Git reachability root
and is included when a later, separately approved preservation calculation asks
DVC to retain all branches. This milestone does not invoke garbage collection.

The retention ref is immutable under framework control:

- if the ref does not exist, the adapter records intent, invokes the bounded
  create operation once, and reads the full ref back as a commit;
- if it already resolves to the exact selected experiment commit, creation is
  idempotently complete and no DVC command is repeated;
- if it resolves to any other object, creation fails with
  `conflict.already-exists`, `effect = none`, and the ref is never force-updated;
- if command completion is uncertain, the adapter reads the ref before deciding
  whether the effect is `complete`, `partial`, or `unknown`; and
- a ref that disappears or changes after a successful receipt is
  `integrity.digest-mismatch`, not cleanup eligibility.

Read-back verification resolves the exact full ref, requires a commit in the
recorded Git object format, compares its full object ID with the selected DVC
experiment identity, re-resolves the DVC metadata at that commit, and verifies
the complete protected DVC-owned object inventory and framework SHA-256 payload
digests. The immutable receipt records the full ref, Project and promotion
identifiers, baseline and experiment identities, selected exact framework
references, protected-object identities, creation/reconciliation result, and
verification time. A matching ref without a complete verified closure is not a
successful retention root.

The protection in this milestone is local and contractual: framework code has
no remove, rename, or force-update path for this namespace. Remote push, server
branch-protection configuration, replication, and disaster-recovery guarantees
remain deferred. A local receipt must not be represented as proof of remote
durability.

DVC operations are classified as follows:

- `dvc exp remove` removes experiment refs. Removing a durable ref follows an
  approved deletion plan; removing a disposable local ref is cleanup only when
  a verified durable equivalent remains. In either case it is forbidden for a
  sole locator or retention root of protected evidence, and it does not by
  itself authorize deletion of cached or remote payloads.
- Local `dvc gc` is replica cleanup only when every candidate object needed by
  a retained record has a verified durable copy. Otherwise it is destructive
  deletion.
- `dvc gc --cloud` or equivalent remote collection is always authoritative
  deletion and must use an approved framework deletion plan.

Before any DVC garbage collection, the adapter builds the preservation scope
from framework retention roots and checks it against the Git commits, tags,
branches, DVC experiment refs, workspaces, and other projects that share the
cache or remote. It records and compares DVC's dry-run output when available,
but human-formatted terminal output is diagnostic and never becomes the
authoritative deletion plan or a permanent adapter contract. Broad flags such
as `--force` cannot replace framework approval, and `--all-commits` does not
include DVC experiments unless they are separately included or rooted.

The framework must not expose unrestricted pass-through DVC deletion options
through the CLI or MCP. Shared caches and remotes require a complete inventory
of participating projects; if that inventory is unavailable, remote garbage
collection is refused.

## Consequences

- Finalization remains routine and comprehensive, while promotion becomes an
  explicit, auditable selection rather than an accidental consequence of a
  successful command.
- Scientifically useful negative results can be promoted without claiming that
  their checks passed or hypotheses were supported.
- Promoted results protect the specifications, provenance, logs, inputs,
  outputs, metrics, and validation records needed to interpret them.
- Storage will grow conservatively because finalized candidates have no
  default automatic expiry and protected evidence is retained indefinitely.
  Projects that need aggressive lifecycle management must declare and review a
  policy rather than inherit a surprising deletion default.
- Supersession and withdrawal remain visible, so correction does not erase the
  history that led to a study conclusion.
- Garbage collection requires a framework-level reachability calculation and
  cannot rely only on one checkout's workspace or current Git branch.
- Logical metadata and tombstones outlive eligible payloads, preventing silent
  identifier reuse and making unavailable evidence distinguishable from a
  result that never existed.
- Adapters need inventories, reachability checks, locks, dry-run comparison,
  deletion receipts, durable-ref verification, and partial-failure recovery.
- The ProjectSpec and generated schemas will need retention and hold policy
  types, while promotion, withdrawal, archive, deletion-plan, and
  deletion-receipt records become part of the domain model.
- CLI and MCP deletion operations must be narrow, idempotent, dry-run capable,
  and governed by the same application service and policy decision.

The following remain deferred:

- concrete minimum-retention values for particular projects or institutions;
- storage quotas and automated eviction order among unpromoted candidates;
- backup, replication-count, and disaster-recovery requirements;
- legal holds, privacy erasure, and records-management policy beyond the safe
  first-release behavior described here;
- archive packaging, DOI deposition, signatures, and authenticity;
- naming and protection mechanisms for non-DVC backends and remote enforcement
  of the local DVC retention namespace; and
- policy-driven automatic remote garbage collection.

## References

- [DVC `exp push` command](https://dvc.org/doc/command-reference/exp/push)
- [DVC `exp branch` command](https://dvc.org/doc/command-reference/exp/branch)
- [DVC `exp remove` command](https://dvc.org/doc/command-reference/exp/remove)
- [DVC `gc` command](https://dvc.org/doc/command-reference/gc)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)

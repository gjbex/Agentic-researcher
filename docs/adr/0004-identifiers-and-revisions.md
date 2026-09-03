# ADR 0004: Identifiers, revisions, and exact references

- Status: accepted
- Date: 2026-09-03

## Context

Framework objects are named in human-authored TOML, linked from immutable run
manifests, exposed through CLI and MCP interfaces, and eventually moved between
Git repositories and artifact stores. An identifier that is only unique in one
file, or a reference to an unspecified "latest" revision, is insufficient once
records leave their original working tree.

Human-readable names cannot be assumed globally unique. Two researchers can
independently create a Project named `climate-model-validation`, and repository
clones must remain recognizable as replicas of the same Project. The framework
therefore needs a portable root namespace in addition to scoped, human-authored
identifiers.

Several values that resemble versions have different meanings:

- a specification revision records a change to one declared Project, Study, or
  Experiment;
- a schema version selects the serialization and validation contract;
- a Git revision identifies source and configuration history;
- a DVC experiment revision identifies one external execution result; and
- an execution-attempt ordinal orders invocations of one immutable Run.

Those values must not be substituted for one another. The framework also needs
readable names for researcher-designed objects, collision-resistant identifiers
for generated records, and content digests that detect a changed record without
making file paths or mutable titles part of identity.

This decision defines first-release identifier syntax, namespace and revision
rules, canonical exact references, and behavior for renaming, reparenting, and
retries. It does not define path confinement, retention, deletion, or trust and
signature policy.

## Decision

### Three forms of identity

The framework uses three complementary forms of identity:

1. **Stable identifiers and namespaces** answer which logical object or
   generated record is being discussed.
2. **Specification revisions and schema versions** answer which declared form
   of a Project, Study, or Experiment is being discussed and how to interpret
   it.
3. **Content digests** verify the exact content referred to by an immutable
   record.

No one form replaces the others. In particular, a digest is not a convenient
researcher-facing name, and an identifier plus revision is not sufficient to
detect corruption or an illicit overwrite.

### Human-authored identifiers

The human-authored `project_id`, `study_id`, `experiment_id`, and identifiers
for named members of their specifications use an ASCII lowercase kebab-case
slug:

```text
^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$
```

The length is 1 through 63 characters. `current` and `latest` are reserved for
interface aliases and cannot be stored as identifiers. Examples include
`finite-difference-convergence`, `mesh-convergence`, and `step-size`.

An identifier is explicitly supplied; it is not regenerated from a title,
filename, directory name, or current display label. Once the object has been
committed or referenced, its identifier is immutable and is never reused for a
different object, including after archival or deletion.

Human-authored identifiers have the following scopes:

| Object | Human lookup key | Durable stable identity |
|---|---|---|
| Project | `project_id` within a framework installation | `project_uid` |
| Study | `study_id` within its Project | `(project_uid, study_id)` |
| Experiment | `experiment_id` within its Study | `(project_uid, study_id, experiment_id)` |
| Named specification member | its identifier within its member kind | `(owner identity, member kind, member_id)` |

Named specification members include claims, evidence requirements, datasets,
parameters, inputs, outputs, checks, executors, adapters, and storage backends.
Identifiers are unique within each typed collection of one owning object. The
same spelling may be used by different member kinds because references name the
kind, but an `output_id` from one Experiment does not collide with an
identically named output from another Experiment. When a member identifier is
carried into a later specification revision, it continues to denote the same
logical member; a removed identifier is not reused for unrelated content.

The repository-centred first release normally has one current Project, so local
configuration may omit ancestry that is unambiguous from its container. Durable
records, exported bundles, and public application interfaces must retain or be
able to reconstruct the full stable identity. They must not assume that a
human-authored Project, Study, or Experiment identifier is globally unique.

### Project namespace identity

`ProjectSpec` contains a `project_uid` generated once by `project init` as a
canonical lowercase UUID version 4 string. It is committed with the Project and
remains unchanged across all ProjectSpec revisions. The `project_id` remains
the concise human-authored name used in local commands and displays.

A repository clone retains the same `project_uid` because it is another copy of
the same logical Project. Creating an intentional independent fork assigns a
new `project_uid` and records a provenance link to the source Project. Copying
files does not itself create a new identity, and changing only `project_id`
cannot disguise an existing Project as a new one.

Within one framework installation, each human `project_id` resolves to at most
one registered Project and each `project_uid` resolves to at most one logical
Project. Different installations and independent bundles may use the same
`project_id`; their UUID namespaces keep durable Study and Experiment
references distinct.

### Uniqueness enforcement

Uniqueness is enforced by the application and repository boundaries shared by
the CLI and MCP interfaces, rather than being inferred from filenames:

1. Model validation rejects identifiers that violate the slug or UUID syntax
   and rejects duplicate member identifiers within each typed collection.
2. Creating a Project, Study, or Experiment queries its complete enclosing
   namespace. An occupied lookup key is an identity conflict; the framework
   does not normalize it, silently add a suffix, or select the newest object.
3. Repository adapters reserve and persist the scoped key atomically. A
   database adapter uses a unique constraint; a file adapter uses an exclusive
   create or serialized update and then verifies the stored record.
4. A repository-wide validation command scans Git-owned specifications and
   their declared revisions. CI runs the same validation so independently valid
   branches cannot merge two objects or two contents under one scoped key
   unnoticed.
5. Archived objects remain in the namespace. Before hard deletion is
   supported, the retention decision must provide a durable tombstone or
   registry entry so the identifier cannot be reused.

For specifications, an unseen stable identity may begin at revision 1 and an
existing identity may only add its next valid revision. An existing
`(full identity, revision, schema_version)` with the same canonical digest is
the same immutable record and may be handled idempotently. The same key with a
different digest is an integrity conflict. UUID collisions are rejected and a
new UUID is generated only for a creation operation that has not already
succeeded under the same idempotency key.

Filesystem layout may make common collisions visible, but paths are not the
authority: repositories can be reorganized, and filesystems differ in case and
normalization behavior.

### Generated identifiers

`RunPlan`, `Run`, `ExecutionAttempt`, job, and other top-level generated record
identifiers use canonical lowercase UUID version 4 strings:

```text
xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx
```

where the UUID variant determines the allowed value of `y`. UUIDv4 is available
in the Python standard library, does not introduce a sequencing service or new
dependency, and does not make wall-clock order part of identity. The entity
type is carried by the field or resource kind rather than embedded as a string
prefix. `project_uid` uses the same representation but is a persistent namespace
identity created during Project initialization, not a workflow-record
identifier.

Generated identifiers are opaque. Interfaces must not infer creation time,
parentage, status, or ordering from them. Recorded UTC timestamps, attempt
ordinals, and event sequence numbers are authoritative for those facts.

A `RunPlan` is a mutable, single-use preparation object and is not revisioned.
Freezing it creates one immutable Run with a new identifier and closes the plan.
A Run is also not revisioned: a changed frozen field creates a new Run. A
re-delivered freeze or create request with the same idempotency key returns the
previous result, or conflicts if its payload differs, rather than silently
allocating another identifier.

Two independently requested Runs may resolve to equal scientific values but
remain distinct recorded intentions. They must be explicitly linked when one
reproduces or derives from the other. Re-invoking one unchanged Run for an
operational retry creates a new ExecutionAttempt, not a new Run.

Each ExecutionAttempt has its own UUID and a positive, contiguous ordinal
within its Run, starting at 1. The pair `(run_id, ordinal)` is an additional
human-readable lookup key but does not replace `attempt_id`. Attempt event
sequence numbers follow the same starting-at-1 and no-reuse rule within an
attempt.

### Specification revisions

`ProjectSpec`, `StudySpec`, and `ExperimentSpec` revisions are positive integers
scoped to the object's full stable identity. They start at 1 and increase by
exactly 1 for each accepted modeled-content change. Revision numbers are not
timestamps and are not shared counters across objects.

Every validated model field is revisioned, including narrative fields and the
schema version. Changing a title, claim, criterion, parameter domain, execution
target, policy, or schema version therefore creates the next revision. TOML
comments, whitespace, key order, and the repository path containing a
specification are not modeled content and do not create a revision when the
parsed canonical model is unchanged.

A revision becomes immutable when it is committed as a declared revision or
referenced by another durable record. It cannot be overwritten, renumbered, or
assigned different content. Creating a new revision with no modeled-content
change is rejected. If concurrent branches assign different content to the
same next revision, the conflict must be resolved before merge; a revision that
has already been durably published is never renumbered merely to make histories
fit.

`schema_version` remains separate from `revision`: it selects the parser and
validation contract rather than identifying a change within one logical
object. Because a schema migration changes modeled content or its
interpretation, the migrated specification receives a new object revision as
well as the applicable schema version. Historical references retain both.

References to a stable parent do not by themselves select a parent revision.
For example, an Experiment belongs permanently to a Study identity without
creating a revision cycle between `StudySpec` and `ExperimentSpec`. A RunPlan
and its frozen Run bind the exact compatible StudySpec and ExperimentSpec
revisions together. Later policy decisions must similarly record the exact
ProjectSpec revision on which they rely.

### Exact references and canonical content

A durable specification reference contains:

- the specification kind, `project_uid`, and scoped human identifiers required
  for its full stable identity;
- its positive revision;
- its schema version; and
- the SHA-256 digest of its canonical validated model.

A durable Run reference contains its UUID, schema version, and canonical model
digest. Generated records that refer to an attempt contain its UUID and exact
Run reference; they do not use the attempt ordinal alone.

The first-release canonical JSON encoding is schema-versioned and is produced
from the validated model in JSON mode with:

- declared field names and JSON-native values;
- object keys sorted lexicographically;
- compact comma and colon separators;
- UTF-8 encoding without forced ASCII escaping;
- array order preserved; and
- non-finite floating-point values forbidden.

The SHA-256 value is encoded as 64 lowercase hexadecimal characters. Canonical
encoding fixtures must be shared by every adapter or other-language
implementation. A given `(full identity, revision, schema_version)` may have
only one digest. Equal copies are replicas; a different digest for that key is
an integrity conflict and must not be resolved by choosing the newest copy.

The digest covers modeled content, including identifiers, revisions, schema
versions, and timestamps where those fields exist. It deliberately excludes
TOML presentation, file location, Git commit, DVC revision, and storage URI
unless such a value is itself a field of the model. Digests establish content
identity and integrity, not authenticity or scientific validity.

### Renaming, reparenting, and aliases

A display-name change creates a new specification revision. A human identifier
rename instead creates a new logical object at revision 1 and records an
explicit `supersedes`, `derived-from`, or equivalent provenance link. Renaming
a Project therefore also assigns a new `project_uid`; changing `project_id`
while retaining the old UID is invalid. The old object and its references
remain valid.

Reparenting follows the same rule. Moving an Experiment to another Study or a
Study to another Project creates a new object under the new full identity with
explicit provenance; it does not mutate or alias the original identity. Moving
an unchanged specification file within one repository changes neither its
identity nor its revision.

Contextual aliases such as `current` or `latest` may be accepted at interactive
CLI and MCP read boundaries. They are resolved immediately to an exact
reference and are never written into a Run, attempt, evidence record,
synthesis, or exported bundle. Aliases do not authorize mutation of the object
to which they currently resolve.

### Resource locators and external identities

Canonical resource locators reflect the full scope and exact revision when one
exists. Initial forms are:

```text
project://<project-uid>/spec/<revision>
study://<project-uid>/<study-id>/spec/<revision>
experiment://<project-uid>/<study-id>/<experiment-id>/spec/<revision>
run://<run-id>/manifest
attempt://<attempt-id>/record
```

Short forms such as `project://current` or a specification URI without a
revision are contextual lookup conveniences, not durable identities. Models
store structured identity fields rather than parsing scientific relationships
back out of a URI. Interfaces may display `project_id` beside a canonical URI,
but it does not replace `project_uid` in that URI.

Git commits, DVC experiment revisions, scheduler job identifiers, container
digests, DOI values, and identifiers issued by other systems are preserved as
namespaced external identities. Their spelling and case are not normalized,
and none replaces a framework Project, Study, Experiment, Run, or Attempt
identifier.

## Consequences

- Human-authored configuration has readable, path-safe identifiers while
  Project UUIDs and generated records can be created without a central counter.
- Full ancestry prevents a Study or Experiment reference from becoming
  ambiguous when evidence is exported or projects are combined.
- Repository clones retain identity, while intentional forks and unrelated
  Projects with the same human name remain distinguishable.
- Exact references remain stable when a current specification changes and
  detect a conflicting overwrite of an existing revision.
- UUIDs deliberately provide no chronological order; callers must use recorded
  timestamps, ordinals, or event sequences.
- Any modeled specification edit increments its revision, which creates more
  revisions but makes the rule mechanical and reviewable.
- Renames and reparenting require new objects and provenance links, so user
  interfaces may need alias or discovery support without persisting aliases.
- Existing models must distinguish slug identifiers from generated UUIDs and
  add `project_uid` to ProjectSpec and portable specification references.
- Creation services and repository adapters need atomic scoped-key checks, and
  CI needs repository-wide identity validation for direct TOML edits.
- Existing examples that use informal generated identifiers must migrate when
  validation for this decision is implemented.
- Canonical-encoding fixtures become part of the compatibility surface and
  must change deliberately with a schema version.

The following remain deferred:

- authenticity, signatures, and trust roots for manifests and bundles;
- a federation or globally registered Project namespace;
- user-facing alias storage and redirect lifetime;
- collision handling beyond rejecting an already occupied UUID;
- portable bundle naming and packaging; and
- promotion, retention, deletion, and the storage and lifetime of identifier
  tombstones required by the no-reuse rule established here.

## References

- [RFC 9562: Universally Unique IDentifiers](https://www.rfc-editor.org/rfc/rfc9562.html)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)

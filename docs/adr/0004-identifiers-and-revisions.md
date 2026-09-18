# ADR 0004: Identifiers, revisions, and exact references

- Status: accepted
- Date: 2026-09-03
- Amended: 2026-09-18 (semantic delivery identity and reproduction link, ADR 0011)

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
rules, canonical exact references for specifications and generated evidence
records, and behavior for renaming, reparenting, corrections, and retries. It
does not define path confinement, retention, deletion, or trust and signature
policy.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) distinguishes caller
semantic intent from the original canonical full request's generated delivery
facts, preserves both across redelivery, and requires a versioned immutable
source-evidence link on newly created reproduction Runs. Existing v1 records
remain readable and unchanged. An isolated execution replica retains the same
Project UID; physical roots and native refs are locators, not new identities.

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
`(full identity, revision, schema_version)` with the same canonicalization
profile and digest is the same immutable record and may be handled
idempotently. The same key with a different profile or digest is an integrity
conflict. UUID collisions are rejected and a new UUID is generated only for a
creation operation that has not already succeeded under the same idempotency
key.

Filesystem layout may make common collisions visible, but paths are not the
authority: repositories can be reorganized, and filesystems differ in case and
normalization behavior.

### Generated identifiers

`RunPlan`, `Run`, `ExecutionAttempt`, `ArtifactRef`, `Observation`,
`ValidationResult`, `Comparison`, `StudySynthesis`, `RunEvidenceManifest`,
`PolicyDecision`, job, promotion, archive, deletion, hold, publication, and
other top-level generated record identifiers use canonical lowercase UUID
version 4 strings:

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

The application assigns generated identifiers. A researcher may supply an
idempotency key and may later attach a display label where a schema permits it,
but neither is the record identifier. In particular, researchers name Projects,
Studies, Experiments, and their specification members; freezing a `RunPlan`
automatically assigns the resulting Run identifier. A display label is metadata
and never replaces an exact reference.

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

Other generated evidence records are immutable and are not revisioned. A
correction, reassessment, or replacement creates a new generated record with a
new UUID and an exact `supersedes` reference where applicable. A later snapshot
of an accumulating evidence set similarly creates a new `RunEvidenceManifest`
with an exact `predecessor` reference; it does not revise or overwrite the
earlier manifest.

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

Durable records use two closed reference families. A `SpecificationRef`
contains:

- the specification kind, `project_uid`, and scoped human identifiers required
  for its full stable identity;
- its positive revision;
- its schema version;
- the canonicalization profile `ar-jcs-v1`; and
- the `sha256:<lowercase-hex>` digest of its canonical validated model.

A `RecordRef` for an immutable generated record contains:

- a closed record kind;
- its canonical UUIDv4 record identifier;
- its schema version;
- the canonicalization profile `ar-jcs-v1`; and
- the `sha256:<lowercase-hex>` digest of its canonical validated model.

For example:

```json
{
  "kind": "study-synthesis",
  "id": "00000000-0000-4000-8000-000000000000",
  "schema_version": 1,
  "canonicalization": "ar-jcs-v1",
  "digest": "sha256:0000000000000000000000000000000000000000000000000000000000000000"
}
```

The first-release reference rules are:

| Referenced entity | Durable exact reference | Revision behavior |
|---|---|---|
| `ProjectSpec`, `StudySpec`, `ExperimentSpec` | `SpecificationRef` | A modeled edit creates the next specification revision |
| `Run` | `RecordRef` with kind `run` | Never revisioned; a changed frozen contract is a new Run |
| Finalized `ExecutionAttempt` | `RecordRef` with kind `execution-attempt`; its terminal model binds the content identity of its finalized event history | Never revisioned; another invocation is another attempt |
| `Observation`, `ValidationResult`, `Comparison`, or `PolicyDecision` | A `RecordRef` with the corresponding kind | Never revisioned; a correction is a new superseding record |
| `StudySynthesis`, promotion, archive or deletion record, hold, publication, or export manifest | A `RecordRef` with the corresponding kind | Never revisioned; a correction or changed decision is a new superseding record |
| `RunEvidenceManifest` | `RecordRef` with kind `run-evidence-manifest` | Never revisioned; a later evidence snapshot names its predecessor |
| `ArtifactRef` | `RecordRef` with kind `artifact-ref` | Never revisioned; transfer or changed metadata creates a new reference record |
| Artifact payload | Algorithm-qualified content digest recorded by its `ArtifactRef` | Content identity, not a framework record revision |

An attempt UUID and ordinal may be used to inspect an active attempt, but an
active attempt has no durable exact `RecordRef` until its terminal record and
event history are finalized and hashed. Evidence, promotion, synthesis,
publication, and export records must use the finalized exact reference rather
than only the attempt UUID or ordinal.

A reference to a named member contains the exact `SpecificationRef` or
`RecordRef` of its owner, the member kind, and the member identifier. A Study
claim, validation check, output, or other member is never cited by its local
identifier alone in durable evidence.

### Run evidence manifests

A `Run` is the immutable execution contract and is not mutated to append
attempts or evidence. A `RunEvidenceManifest` is an immutable generated snapshot
of the durable evidence associated with one exact Run at a particular point. It
contains at least:

- its own generated identifier and schema version;
- the exact Run reference;
- an optional exact predecessor-manifest reference;
- exact references to the finalized attempts included in the snapshot;
- exact references to included observations, validation results, comparisons,
  and artifacts; and
- its creation time.

Each finalized attempt reference transitively binds the attempt's immutable
event history and provenance. The manifest's canonical digest is computed over
its canonical validated model and carried by exact references to the manifest;
it is not a self-referential field in the hashed model.

Creating or finalizing another attempt, validation result, or other evidence
does not mutate an existing manifest. When a new citable snapshot is needed, the
application creates another manifest linked to its predecessor. A promotion or
accepted StudySynthesis identifies the exact manifest and, where one attempt is
selected as the source of results, the exact finalized attempt reference. A Run
reference alone identifies configuration and intent; it does not identify a
particular body of observed evidence.

The manifest is a graph of exact references, not necessarily a physical archive
package. A backend may store the referenced records and payloads together, but
portable evidence-bundle packaging remains a separate decision.

### Normative canonical digest profile

The first release uses the canonicalization profile `ar-jcs-v1`. This profile
is normative for specification digests, generated-record digests, the site
projection in ADR 0009, and the dependency projection in ADR 0010. An
implementation claiming compatibility must produce the same bytes and digest
for every fixture in
[`fixtures/canonical-digest-v1.json`](fixtures/canonical-digest-v1.json).

`ar-jcs-v1` consists of these steps, in order:

1. Validate the source with its exact schema version. Unknown fields, duplicate
   object member names, invalid Unicode including lone surrogates, and an
   unsupported value type are errors; they are not repaired during hashing.
2. Construct the schema-defined **digest projection**. Unless a more specific
   projection is defined by an ADR, it contains every modeled field, including
   identifiers, revisions, schema versions, timestamps, explicit nulls, and
   schema defaults materialized by validation. A schema may exclude only fields
   explicitly designated as reference-envelope, signature, or replica-location
   metadata. The `canonicalization` and `digest` fields of an exact reference
   are therefore not fields of the referenced model and cannot make its digest
   recursive. Adding, removing, or changing a projected field requires an
   applicable schema-version or named projection-version change.
3. Convert the projection to the RFC 8785 I-JSON data model using the rules
   below. A generic serializer must not invent conversions for domain types.
4. Serialize that value exactly with the JSON Canonicalization Scheme in RFC
   8785. Object member names are sorted recursively by UTF-16 code units; array
   order is preserved; strings and binary64 numbers use the RFC's exact
   spelling; no inter-token whitespace or byte-order mark is emitted; and the
   result is encoded as UTF-8.
5. Compute SHA-256 over those exact bytes. Store the result as the ASCII string
   `sha256:` followed by 64 lowercase hexadecimal characters, and store
   `canonicalization = "ar-jcs-v1"` alongside it in every exact reference.

The schema-to-I-JSON conversion rules for this profile are:

- null, Boolean, string, object, and ordered-array values map directly;
- every omitted modeled field is materialized to its schema default before the
  projection is built, so omission and an explicit equal default hash alike;
- strings are preserved as their original Unicode scalar-value sequence and
  are not NFC-, NFD-, case-, or whitespace-normalized;
- integers must be in the inclusive range
  `-9007199254740991..9007199254740991`, and floating-point values must be
  finite IEEE 754 binary64 values; NaN and infinities are rejected;
- RFC 8785 serializes negative zero as `0`. A schema for which the sign of zero
  is scientifically material must use a schema-defined exact string encoding
  of the floating-point bits instead of a JSON number;
- arbitrary-precision integers, decimal quantities, binary values, durations,
  and other non-I-JSON scalar types are rejected unless their schema defines a
  single canonical string representation;
- UUIDs use lowercase RFC 9562 text; aware timestamps are converted to UTC and
  encoded as `YYYY-MM-DDTHH:MM:SS.ffffffZ`; naive timestamps are rejected; dates
  use `YYYY-MM-DD`; enums use their schema-declared JSON scalar; and portable
  paths use the normalized POSIX spelling required by ADR 0006; and
- arrays are ordered. If a domain collection is unordered, its schema-defined
  projection must sort it by an explicit stable key before JCS processing;
  neither JCS nor the generic framework canonicalizer sorts array elements.

TOML spelling, comments, key order, and source paths never enter a validated
model projection. Git revisions, DVC revisions, storage URIs, and similar values
enter a digest only when the applicable schema declares them as modeled fields.
Raw file and artifact digests do not use `ar-jcs-v1`: they apply SHA-256 to the
exact stored octets and use the same `sha256:<lowercase-hex>` representation.

A given specification `(full identity, revision, schema_version)` or generated
record `(kind, id, schema_version)` may have only one canonicalization profile
and digest. Equal copies are replicas; a different profile or digest for that
key is an integrity conflict and must not be resolved by choosing the newest
copy. Digests establish content identity and integrity, not authenticity or
scientific validity.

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
run-evidence://<manifest-id>/manifest
record://<record-kind>/<record-id>
artifact-ref://<artifact-ref-id>/record
content://sha256/<content-digest>
```

Short forms such as `project://current`, a specification URI without a revision,
or a Run lookup by display label are contextual lookup conveniences, not
durable identities. A resource locator locates a record; the structured exact
reference and digest verify it. Models store structured identity fields rather
than parsing scientific relationships back out of a URI. Interfaces may display
`project_id` beside a canonical URI, but it does not replace `project_uid` in
that URI.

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
- Typed generated-record references make Runs, finalized attempts, evidence
  snapshots, syntheses, promotions, and retention records citable without
  inventing revisions for immutable records.
- Run evidence can accumulate through immutable predecessor-linked manifests
  without mutating the Run or making a mutable bundle the target of a citation.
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
- RFC 8785 support and the canonical-encoding fixtures become part of the
  compatibility surface. A future canonicalization profile is a deliberate
  migration and never silently changes an existing exact reference.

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
- [RFC 8785: JSON Canonicalization Scheme](https://www.rfc-editor.org/rfc/rfc8785.html)
- [RFC 7493: The I-JSON Message Format](https://www.rfc-editor.org/rfc/rfc7493.html)
- [FIPS PUB 180-4: Secure Hash Standard](https://doi.org/10.6028/NIST.FIPS.180-4)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)

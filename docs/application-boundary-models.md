# Implemented application boundary and exact-source contracts

M3 WP2 implements the request/result models named in the
[command matrix](application-command-contracts.md). The public DTOs live in
`agentic_researcher.application.contracts`; the complete implemented schema
registry contains their individual roots. They are application boundary values,
not independently citable scientific records. The public facade and installed
CLI consume these models without making them transport-specific.

Selectors distinguish current, scoped human identifiers from exact references.
An Experiment slug always carries its Study. Run status separates current
projection, active-attempt facts, available exact records, and an explicitly
selected snapshot. Planning results carry resolved scientific fields, actual
identities or readiness findings, source traces, capability limits and proposed
effects. They contain no live `PreparedRunPlan`, repository, executable handle,
physical owner root, or adapter-private object.

Mutating requests retain a sorted `supplied_fields` projection, including nested
resource fields, through JSON round trips. `semantic_intent_digest` implements
`request-intent-v1`: it sorts named parameter/seed selections, tags Boolean,
integer, float and string parameter values, and excludes the delivery key and
display/preview flags. Actor, exact selectors, scientific values, environment
change opt-in remain intent. Promotion approval is execution control that binds
the exact preview digest; it is excluded from semantic intent so preview and
execution share one stable promotion identity. Full requests use ordinary typed
JSON so `1.0` remains a float; JCS bytes are for digest calculation.
WP6 now persists that projection, the original generated `RunRequest`, resolved
exact targets, and the verified public result in the Project-scoped durable
operations owner. Redelivery compares semantic intent and reuses the stored
request without resolving a completed current selector again.

WP9 applies the same durable-delivery contract to `RunCompareRequest`. Preview
verifies both exact evidence selections and artifact payloads without creating a
descriptor or scientific record. Execution and replay return the exact
Comparison reference, both append-only successor manifest references, and typed
compatibility/readiness findings. Scalar and sequence differences remain in the
immutable Comparison graph rather than being duplicated into the boundary DTO.

WP10 applies it to `RunReproduceRequest`. Preview verifies the exact successful
source graph, payloads, historical Specs, prepared scientific contract, code,
toolchain, runtime environment, and capability limits without reserving a
delivery. Execution derives an internal request from the immutable source,
freezes a distinct linked `RunV2`, and returns its exact evidence plus the source
comparison. The only supported changed identity is the runtime environment, and
only after the explicit request opt-in; the typed result records the change.

WP11 applies the durable-delivery contract to `RunPromoteRequest`. Preview
verifies the exact execution-only evidence graph, historical Specs, lifecycle,
checks, durable payload owners, effective Project/Site policy, full record and
artifact closure, and any native destination without reserving a delivery or
creating a retention root. Execution requires `--approve-plan` for that exact
canonical preview, allocates a stable promotion identity before backend effects,
records the exact policy decision, protects frozen inputs and finalized outputs,
creates the immutable `Promotion`, and appends the PROMOTED lifecycle event.
Scientifically failed checks remain visible and eligible; process failure,
incomplete closure, policy denial, changed payloads, comparison-bearing
manifests, or changed native roots block the operation.

WP12 wires `StudySynthesizeRequest` to the read-only `StudyReviewDraft`. The
request names one exact Study and explicitly included or reasoned-excluded
Run/manifest/finalized-attempt triples. The result inventories exact declared
evidence requirements, candidate associations, negative outcomes, missing or
unavailable closure members, exclusions, and limitations. It deliberately does
not evaluate narrative support/rejection predicates, accept claim dispositions,
persist a `StudySynthesis`, add retention, or complete the Study; those
capabilities remain in roadmap milestone 6.

## Explicit v2 declarations and Run contracts

`StudySpec`, `ExperimentSpec`, `RunPlan` and `Run` retain their original v1
shapes. `StudySpecV2`, `ExperimentSpecV2`, `RunPlanV2` and `RunV2` explicitly opt
into the added bindings/linkage. Version-discriminated `StudySpecification`,
`ExperimentSpecification`, `RunPreparation` and `RunContract` readers support
both shapes. The filesystem TOML loader dispatches Study/Experiment versions
deliberately; Project/Site versions remain 1. Exact Study/Experiment references
admit versions 1 and 2; generated record references admit version 2 only for Runs.
Existing reference fields and v1 digest projections are unchanged. Their schemas
now also describe the admitted exact targets.

An authored dataset or path-input `binding` is an `InputContentContract`:

```toml
[inputs.binding]
schema_version = 1
kind = "regular-file"
logical_path = "inputs/reference.txt"
backend_id = "local-results"
sha256 = "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
size_bytes = 13

[inputs.binding.locator]
kind = "file"
path = "inputs/reference.txt"
```

The digest above illustrates the format; calculate the actual raw-octet SHA-256
and exact length before using a binding. Place the table beneath the relevant
`[[inputs]]` declaration in an Experiment with `schema_version = 2` and a new
revision. For a Study dataset, use `[datasets.binding]` beneath its
`[[datasets]]` declaration in a revised v2 Study. A `study-dataset` input inherits
that dataset's binding; it cannot replace it with another direct binding.

The resolved `PortableInputBinding` adds an exact `SpecificationMemberRef` to
the selected input/dataset declaration. Keeping that reference out of the
authored content avoids a self-referential Spec digest. The backend ID must name
a configured owner. File locators identify the declared logical file. A DVC
locator instead has `kind = "dvc"`, `metadata_path` naming an explicit `.dvc`
pointer or `dvc.lock`, and `member_path` selecting the logical file. No pointer
is guessed from catalog text. DVC locator parsing is implemented; production
production adapter composition now consumes these bindings; isolated execution
workspace materialization remains WP4.

`InputVerificationPort` consumes the closed binding and returns its verified
SHA-256 and length. `FileInputVerifier` reuses anchored no-follow file hashing;
it checks owner/Project selection, digest and size, and refuses another adapter's
locator. `verify_declared_inputs` rejects missing bindings and undeclared owners
before consulting a verifier. Descriptive `identity`/`expected_identity` strings
never serve as this content contract. Directory, URI and generated bindings are
unsupported.

`RunConfigurationService` accepts an explicitly configured input verifier. V2
planning verifies content and produces bound v2 inputs; freeze verifies content
again. A v2 frozen input carries its exact binding and raw SHA-256. The existing
v1 developer fixtures remain readable and usable through their established
library paths; they are not evidence that descriptive declarations are ready
for the new production verification path.

`RunV2.reproduction_source` is an optional exact `EvidenceSelection` containing
Run, manifest and finalized-attempt references. Freeze preserves it unchanged.
`validate_evidence_selection` verifies exact digests and membership against
resolved records; `validate_reproduction_source` additionally requires a
SUCCEEDED source, a distinct Run and common Project/Study/Experiment ancestry.
WP10 orchestration calls the latter with the resolved source graph; reference
kinds alone cannot prove ancestry or attempt success. Reproduction requests have
no scientific override fields, and execution preserves this exact linkage
through the ordinary freeze and evidence path.

## Historical specifications

Git owns editable TOML. A `SpecificationSnapshot` is a verified immutable
semantic replica containing the exact Spec reference, versioned typed content,
logical source path, raw source digest and optional exact Git revision. It is
not an editable configuration owner or a separate citable scientific record.

`SpecificationSnapshotRepository` extends exact `SpecificationRepository`
retrieval with exclusive snapshot creation. The filesystem implementation binds
a trusted durable root and Project UID, publishes through the existing rooted
no-follow I/O, and verifies snapshots on every read. One scoped Spec revision
has one occupied identity across schema versions; different content cannot
replace it. Identical content is idempotent and preserves the first source
trace. Missing history is `reference.not-found`, differing occupied content is
`integrity.digest-mismatch`, and malformed/unverified stored content is
`integrity.corrupt-record`. Historical reads never substitute current TOML.

`RunConfigurationService(..., snapshots=repository)` persists all three selected
Specs after source/identity checks and before closing the plan into a Run.
Planning creates no snapshots. Existing library callers may omit this new
binding; WP3's production composition provides the durable owner. Historical
replicas survive scratch and checkout loss. Exact Git reads are an allowed
alternative, not implemented by this package.

Committed fixtures under `tests/fixtures/m3-contracts/` retain original v1
values/digests and show explicit v2 declaration migrations with revised
Experiment membership. No loader rewrites TOML or automatically upgrades stored
records. Tests cover strict roots, scalar/presence intent, snapshot conflicts,
concurrent creation, current-source loss, real-byte verification and linkage.

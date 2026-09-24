# ADR 0009: TOML configuration resolution and editing

- Status: accepted
- Date: 2026-09-05
- Amended: 2026-09-24 (Site discovery precedence and implemented v1 shape;
  scientific parity and portable input binding remain governed by ADR 0011)

## Context

The framework reads human-authored Project, Study, and Experiment declarations,
combines inherited defaults with explicit Run choices, and binds portable names
to site-specific resources. Those values affect scientific interpretation,
execution authority, and reproducibility. A configuration loader therefore
cannot be only a convenience wrapper around a TOML parser.

Several kinds of configuration have different ownership and trust boundaries:

- portable scientific declarations and Project policy belong in Git;
- machine paths, installed executables, credential providers, and site limits
  belong to a local deployment boundary;
- an explicit Run request may select values only within the design and policy
  already declared by the Project, Study, and Experiment; and
- a frozen Run and its attempts need resolved machine-readable records rather
  than another mutable configuration file.

Treating all of these as one merged dictionary would allow a convenient local
setting to change scientific intent or weaken policy. Conversely, requiring
absolute paths and credentials in committed Project files would make a Project
non-portable and risk exposing secrets.

TOML also has properties that must be reflected in the domain contract. It has
no null value, parsed types must not be silently coerced, and a normal semantic
parse discards comments, ordering, quoting choices, and other source
presentation. Reading a file into a model and serializing the model back to
TOML is therefore not a lossless edit. The configuration rules must distinguish
an omitted value from an explicit false, zero, empty collection, or named
disable mode.

The implementation plan establishes this scientific-value precedence:

```text
built-in defaults
  < project defaults
  < study defaults
  < experiment values
  < explicit run overrides
```

ADRs 0002, 0004, and 0006 further require Git ownership of portable
specifications, exact revision and digest references, repository-relative
portable paths, and trusted site bindings for external data and scratch. ADR
0007 requires CLI and MCP callers to receive equivalent structured failures.

This decision defines configuration classes, file discovery, precedence,
omission and merge behavior, site-local bindings, resolved provenance, and the
first-release editing policy. It does not define the dependency and lockfile
mechanism, a general secrets service, an executable allowlist, or remote
configuration distribution.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) defines TOML/CLI parity
over resolved scientific values while preserving different value origins and
delivery facts. It requires a versioned explicit portable input-content binding;
descriptive catalog strings are not verified checksums. Historical exact Spec
snapshots are immutable replicas, not another editable configuration owner.

### Keep four configuration classes separate

The framework recognizes four classes of configuration:

| Class | Examples | Authority and lifetime |
|---|---|---|
| Portable declarations | Project policy and defaults, Study defaults, Experiment design and values, and synthesis drafts | Human-authored TOML owned by Git; specifications are revisioned under ADR 0004 |
| Site configuration | Executable locations, isolated-DVC workspace roots, site ceilings, and approval rules; later schemas may add external-root catalogs and credential-provider references | Trusted local bootstrap input; never part of portable scientific identity |
| Run request | Parameter selections, seeds, and permitted resource or environment overrides | Typed application request, validated once and consumed when a Run is frozen |
| Resolved records | Frozen Run, value origins, capability report, attempt bindings, evidence manifests, and accepted syntheses | Generated JSON or JSONL owned and finalized under ADR 0002 |

These classes are parsed and validated separately. The loader does not combine
all TOML and environment values into an untyped tree. Portable declarations
cannot supply physical external paths or secret values; site configuration
cannot redefine scientific parameters, acceptance criteria, output ownership,
or an execution target; and a Run request cannot add a new adapter, root,
credential, or policy rule.

Project approval and resource policy remain part of `ProjectSpec` and are
stored in `project.toml` in the first release. A separate, independently
revisioned `policy.toml` would require its own identity and rules for composing
Project revisions and is deferred. Site restrictions are deployment controls,
not a second Project policy specification.

### Use one conventional portable layout

The Project root contains the discovery marker and ProjectSpec source:

```text
project.toml
research/
  studies/
    <study-id>/
      study.toml
      experiments/
        <experiment-id>.toml
      synthesis.toml
      synthesis.md
```

`project.toml`, `study.toml`, and each Experiment file contain their own stable
identifiers and revisions. A directory or filename is not identity, but the
conventional path segment must match the contained identifier so a misplaced
or copied file fails repository validation instead of creating a surprising
alias.

`synthesis.toml` is an optional human-authored `StudySynthesisDraft`, and
`synthesis.md` is its narrative companion. Git versions those source files, but
the draft is not a specification revision, accepted scientific evidence, or a
retention root. Accepting a synthesis resolves every included and excluded
result to the exact references required by ADR 0004 and emits an immutable JSON
`StudySynthesis` with an automatically assigned UUIDv4, schema version, and
canonical digest in its configured durable owner. Correcting or replacing an
accepted synthesis creates a new record with an exact `supersedes` reference;
it never rewrites either record. Neither synthesis source participates in
Run-value inheritance.

Project discovery starts from an explicit application bootstrap path or the
current directory and walks upward for the nearest regular `project.toml`.
Discovery stops at the filesystem root. An explicitly selected path must name
the Project root or its `project.toml`; it is not combined with a second Project
found by upward search. Nested Projects are distinct boundaries, and the
nearest marker wins only for implicit discovery.

The selected Project root and all specification paths are then checked under
ADR 0006. Symlinks are not followed below the pinned Project root. The first
release does not support TOML includes, remote imports, glob-selected
specifications, alternate marker names, or multiple files contributing fields
to one specification. This makes the complete Git-owned input set reviewable
and deterministic.

The compact `examples/tiny-study/` fixture may continue to be loaded by exact
paths in unit tests while configuration loading is not implemented. Before it
is used to test Project discovery or the end-to-end application path, it must
adopt the conventional layout above.

### Parse TOML 1.0 into schema-specific source models

Human-authored framework configuration is UTF-8 TOML 1.0. The initial Python
implementation uses the standard-library `tomllib` parser for reads and then
validates the result with a schema-version-specific model. Parsing TOML is not
validation of a Project, Study, Experiment, or site profile.

Each document must declare `schema_version` at its root. The loader selects an
explicitly supported schema before interpreting the rest of the document and
rejects an absent, malformed, or unsupported version. Within the selected
schema:

- unknown keys are errors at every nesting level;
- duplicate TOML keys are parse errors;
- types are strict, so strings are not converted to numbers or Booleans and
  integers are not silently narrowed;
- non-finite numbers and date or time values are accepted only if the domain
  schema explicitly declares them; and
- domain relationships, identifiers, paths, limits, and references are
  validated after structural parsing.

The configuration vocabulary does not add string interpolation, environment
expansion, executable substitution, or an `include` directive on top of TOML.
A string containing `$NAME`, `~`, a shell fragment, or a relative include is an
ordinary literal unless its typed field defines some narrower non-shell
meaning. Scientific parameters are never discovered from process environment
variables.

Source models preserve whether an inheritable field was present. They must not
collapse omission into a generic `None` before resolution. Canonical domain
models and frozen records remain fully typed; a required field that is still
unresolved after applying defaults is an error.

JSON Schema describes the parsed semantic contract and remains a generated,
reviewable interface artifact. It does not imply that users author JSON, and
it cannot by itself validate TOML syntax, source presence, cross-file
relationships, or the resolved precedence result.

### Resolve only schema-declared inheritable fields

Precedence is applied field by field, not by replacing whole files and not by
performing a generic recursive dictionary merge. Only a field explicitly
marked inheritable by its schema participates in the precedence stack.
Identifiers, revisions, claims, evidence criteria, variable roles, execution
kind and target, expected outputs, owning backends, and policy rules cannot be
changed merely because a higher-precedence input uses the same field name.

For an inheritable value, resolution examines these layers from highest to
lowest:

1. a typed explicit Run override;
2. an Experiment value;
3. a Study default;
4. a Project default; and
5. a schema-versioned built-in default.

The first present, valid value wins. A built-in default is versioned framework
behavior, not an invisible fallback: it is exposed by configuration inspection
and recorded when selected. If no layer supplies a required value, planning
fails before a Run is frozen.

Merge behavior is part of each field's schema:

- a scalar or discriminated object is replaced as a unit;
- an ordinary array is replaced as a unit and is never concatenated
  implicitly;
- a collection keyed by stable member identifier may merge by identifier only
  when its schema explicitly declares that behavior; and
- two values at the same layer for one logical field are a conflict, not an
  invitation to use file or command-line order as a tie breaker.

An explicitly supplied value records that layer as its origin even when it is
equal to a lower-layer value. This preserves the researcher's declared intent
and ensures that removing the explicit setting is visible as a configuration
change.

Run overrides use typed application fields, not arbitrary dotted TOML keys or
free-form `key=value` fragments. Initially they may select declared parameter
values and seeds and may reduce or request resources within declared bounds.
They cannot revise the Experiment design. A requested value must satisfy its
parameter domain, planned sweep or selection rule, Project policy, site
constraints, and enabled executor capabilities before freezing.

### Give omission one meaning

An omitted TOML field means only **not specified at this layer**. For an
inheritable field, resolution continues at the next lower layer. For a
non-inheritable required field, omission is an input error. Omission never
means an empty string, zero, false, an empty collection, deletion of an
inherited member, or permission to obtain a value from the environment.

Because TOML has no null value, schemas express clearing and disabling through
domain values. Examples include `enabled = false`, a named mode such as
`mode = "disabled"`, or an explicitly empty array where an empty collection is
valid. A collection that supports inherited named members must define an
explicit disable or removal operation; a magic string, sentinel table, or
untyped null equivalent is not accepted.

Empty values remain subject to domain validation. For example, an empty owner
list or argument vector can still be invalid even though it was explicitly
written. The loader reports whether a field was absent, explicit but invalid,
or inherited; it does not describe all three cases as missing.

### Treat site configuration as binding and constraint, not precedence

Site configuration sits outside the scientific-value precedence stack. The
architecture permits versioned SiteProfile schemas to:

- bind a Project-declared external data root to a physical read-only root;
- bind a scratch requirement to a bounded root or allocator;
- map a declared executor or tool identifier to an installed executable or
  managed service;
- name a credential provider and the reference needed to query it; and
- impose site capability, resource, network, retention, or approval limits.

It may not supply or replace a hypothesis, scientific parameter, seed,
acceptance criterion, expected output, storage owner, logical input path, or
portable Project policy. A site file cannot make an undeclared Project
capability available merely by naming it.

Effective authorization is the intersection of built-in safety rules, Project
policy, and site constraints. Resource ceilings use the most restrictive
applicable bound. For approval decisions, `deny` is more restrictive than
`require-approval`, which is more restrictive than `allow`. A site profile may
deny or further bound an operation but cannot weaken a Project denial or an
unbypassable framework invariant. A conflict is reported before an avoidable
side effect; site configuration does not silently rewrite the requested Run.

The first release loads at most one site file. Selection precedence is:

1. one explicit bootstrap selection, exposed by the local CLI as
   `--site-config <absolute-path>`;
2. the exact absolute path in `AGENTIC_RESEARCHER_SITE_CONFIG`; then
3. the platform's per-user configuration directory, conventionally
   `${XDG_CONFIG_HOME:-$HOME/.config}/agentic-researcher/site.toml` on Unix-like
   systems.

Other operating-system locations remain part of the deferred platform-support
policy. An explicit bootstrap or environment selection must exist and validate;
there is no fallback or merge after either is selected. A missing conventional
default means that the Site profile is absent.

An MCP or shared service fixes its site-file selection before accepting
requests. MCP tool arguments and application operations cannot select another
file or add bindings. No site file is discovered inside the Project, and
`.research/` is never an implicit configuration source because it is
disposable generated state. With no selected or default site file, the site
profile is empty and any operation needing a binding or restricted capability
reports it as unavailable.

The site file has its own `schema_version` and stable `profile_id`. Project-
specific bindings are scoped by the `project_uid` established by ADR 0004, not
only by a reusable human `project_id`. The implemented first-release shape is a
strict array of Project bindings:

```toml
schema_version = 1
profile_id = "local-hpc"

[[projects]]
project_uid = "00000000-0000-4000-8000-000000000000"

[projects.dvc_workspace]
allocation_root = "/scratch/agentic-researcher/workspaces"
object_remote_root = "/research/agentic-researcher/dvc-objects"
remote_name = "durable"

[[projects.executables]]
id = "dvc"
path = "/opt/agentic-researcher/bin/dvc"

[projects.executables.identity]
kind = "raw-file-sha256"
value = "sha256:0000000000000000000000000000000000000000000000000000000000000000"

[[projects.approval_rules]]
action = "artifact-promotion"
decision = "require-approval"
reason = "A local operator must approve the exact promotion plan."
```

The current `SiteProfile` supports executable bindings, isolated-DVC workspace
bindings, resource ceilings, and approval rules. External-data roots, scratch
root catalogs, credential providers, and secret lookup are extension points, not
members of schema version 1. They require a later schema version and adapter
contract; unknown fields fail strict validation rather than being ignored.

Site configuration is validated and pinned at bootstrap. Its canonical
redacted digest, schema version, profile identifier, selected Project section,
and non-secret binding identities are retained with planning provenance. The
physical bindings actually used are recorded on the ExecutionAttempt under ADR
0006. A changed relevant site value or changed physical binding invalidates
prior admission and requires revalidation; it does not mutate an already frozen
Run.

The redacted site digest uses the normative `site-provenance-v1` projection and
then the `ar-jcs-v1` canonicalization and SHA-256 procedure from ADR 0004. Given
one validated SiteProfile and the current `project_uid`, the projection is
an object with exactly these members (representative values shown):

```json
{
  "schema_version": 1,
  "profile_id": "local-hpc",
  "project_uid": "00000000-0000-4000-8000-000000000000",
  "global": {},
  "project": {},
  "redacted_fields": []
}
```

`schema_version` and `profile_id` come from the validated profile.
`project_uid` is the exact current Project namespace. `global` contains every
validated site-wide binding and constraint field other than the identity and
`projects` fields, with schema defaults materialized. `project` contains the
complete validated subtree for that `project_uid`, again with defaults
materialized, or an empty object when the profile has no section for that
Project. Other Projects' sections, the site file path, TOML presentation, and
environment or secret lookup results are excluded.

The first-release SiteProfile schema accepts no secret-bearing fields, so
`redacted_fields` is always an empty array. Encountering secret material or an
unknown credential-provider field in the source is a validation error rather
than an instruction to hash a replacement value. Supporting source fields whose
values must be redacted requires a new SiteProfile schema and canonicalization
projection that defines their JSON Pointer entries and replacement rules. With
no selected site file, provenance records `site_profile = null` and no site
digest; it does not hash an invented empty profile.

The `site-provenance-v1` fixture in
[`fixtures/canonical-digest-v1.json`](fixtures/canonical-digest-v1.json) is
normative and is generated from the supported SiteProfile v1 fields. The
separate `historical-site-shape-canonicalization` vector preserves the
canonical bytes and digest of an earlier proposed shape solely as an
`ar-jcs-v1` compatibility vector; its external-root, scratch-root, and
credential members are not accepted SiteProfile v1 input and are not part of
the current site-provenance projection. Credential values obtained at runtime
never enter the normative projection.
Planning provenance stores `projection = "site-provenance-v1"`,
`canonicalization = "ar-jcs-v1"`, and the algorithm-qualified digest so a
future projection cannot be mistaken for this one.

### Record the complete resolution without recording secrets

Before a Run can be frozen, the application produces a resolved configuration
view. For every resolved scientific or operational value that becomes part of
the Run contract, it records:

- the canonical field or member identity;
- the resolved typed value;
- the selected precedence layer;
- the exact ProjectSpec, StudySpec, or ExperimentSpec reference and canonical
  digest when that layer is a portable specification;
- a safe field path or member identifier within the source; and
- whether the value was explicit or supplied by a built-in default.

The typed Run request and its idempotency identity are recorded for selected
Run overrides. The framework version identifies built-in defaults. Site
profile and capability provenance are linked separately so a machine binding
is not mistaken for portable scientific identity.

Secret values are neither resolved into the domain configuration tree nor
included in canonical serialization. A durable record may contain a redacted
credential reference, provider identity, and availability result, but never
the credential. Diagnostics apply the redaction rules in ADR 0007.

Configuration inspection exposes both the resolved value and its origin in
human-readable and machine-readable forms. It can also show lower-precedence
values that were shadowed, except for secret material. The CLI, library, and MCP
interfaces call the same resolver and receive the same canonical result; no
interface implements its own precedence rules.

If a source specification, Run request, site profile, relevant capability, or
path binding changes between validation and freezing, the plan fails with a
stale or concurrent-change error and must be resolved again. After freezing,
changing a resolved scientific value, relevant toolchain component, or
scientifically relevant environment setting creates a new Run under ADRs 0001
and 0008. Operational attempt bindings may differ only where the frozen Run
explicitly permits that variability, and the attempt records the difference.

### Do not rewrite existing TOML in the first release

The first release parses and validates existing TOML but does not serialize a
semantic model back over a human-authored file. `tomllib` is intentionally a
read-only semantic parser and cannot preserve comments, ordering, whitespace,
numeric spelling, or quoting style.

Initialization and example-generation commands may create a new TOML file from
a versioned template only when the destination does not exist. They use stable
repository formatting and then parse and validate the generated file. They do
not overwrite, normalize, or opportunistically migrate an existing file.

Commands that help change configuration may emit a proposed patch or a new
candidate file, but the researcher reviews and applies the change through the
normal Git workflow. A no-op validation, inspection, planning, or execution
command performs no source edit. Schema migration is likewise explicit and
produces reviewable output rather than silently changing the current
specification.

A future in-place editor is acceptable only if it:

1. uses a concrete-syntax representation capable of preserving comments,
   ordering, and stable formatting;
2. checks a pre-edit source digest to prevent overwriting concurrent human
   changes;
3. changes only the requested semantic field;
4. writes through an atomic same-directory replacement under ADR 0006;
5. reparses and validates the result before replacement is committed;
6. shows the semantic and textual diff; and
7. leaves the original file unchanged on any failure.

Its dependency, if any, is selected through ADR 0010. The acceptance tests must
include byte-identical no-op round trips, comment and ordering preservation,
all supported TOML scalar and collection forms, concurrent-edit detection, and
semantic equality after edits. Until those conditions are implemented and
tested, refusal to edit is the supported behavior.

Specification revision rules follow ADR 0004. A modeled-content edit requires
the next specification revision; a comment-only, whitespace-only, or key-order
change does not. The configuration validator compares canonical modeled content
rather than guessing revision significance from a textual diff.

### Validate resolution as a public contract

Tests for the configuration boundary include:

- valid TOML 1.0 examples for every portable and site document kind;
- malformed TOML, unsupported schema versions, duplicate and unknown keys, and
  strict type failures;
- every precedence pair and a complete five-layer resolution fixture;
- explicit false, zero, empty collections, and omission at every permitted
  layer;
- required values left unresolved and explicit disable or clearing behavior;
- collection replacement, any explicitly supported keyed merge, and same-layer
  conflicts;
- rejection of environment interpolation, includes, arbitrary dotted
  overrides, and site attempts to change scientific values;
- Project discovery, nested Projects, identifier-to-path agreement, and path
  confinement;
- absent, invalid, changed, and Project-mismatched site profiles;
- restrictive combination of Project and site limits and approval decisions;
- complete, deterministic value-origin and redacted site-provenance records;
  and
- proof that validation and no-op operations leave source bytes unchanged.

Contract fixtures feed the same resolver through the library, CLI, and MCP
interfaces. Canonical resolved records must agree exactly; only presentation
and transport envelopes may differ.

DVC parameter files remain owned by the DVC pipeline contract. The framework
does not treat `params.toml` as another implicit precedence layer or rewrite it
as general configuration. It maps a frozen typed value to a declared DVC
parameter under ADR 0003 and records the parameter-file identity used by the
attempt.

## Consequences

- Researchers get one visible, explainable resolution order for scientific
  values, independent of whether they use the CLI, library, or MCP interface.
- Portable specifications remain reviewable in Git and do not acquire host
  paths or credentials.
- In SiteProfile v1, site administrators can bind installed tools and isolated
  DVC workspace roots and can impose stricter resource or approval limits
  without becoming authors of scientific intent. Shared external-data catalogs
  and credential-provider bindings remain deferred to a later schema.
- An absent field has a precise meaning, while explicit false, zero, empty, and
  disable values remain distinguishable.
- Generic deep merge, environment overlays, includes, and arbitrary dotted
  overrides are unavailable; some concise configuration idioms require more
  explicit domain fields.
- The first release cannot perform convenient in-place TOML updates. It favors
  reviewable proposed changes over source-destroying serialization.
- `project.toml` is the sole Project marker, Project policy stays within its
  ProjectSpec, and versioned Study and Experiment sources use one conventional
  `research/studies/` layout.
- The current compact tiny-study fixture must migrate before it becomes a
  Project-discovery or end-to-end configuration fixture.
- Source-layer models or presence metadata must represent omission until
  resolution; fully resolved Run models must not accept unresolved values.
- `ValueOrigin` and planning provenance will need exact source references,
  field/member identities, built-in-version details, and separate redacted site
  profile provenance.
- Configuration loading and resolution become shared application services;
  thin CLI and MCP adapters cannot merge configuration themselves.
- Site-profile changes require fresh capability and policy admission, while
  historical Runs retain enough non-secret provenance to explain the
  environment that was used.
- Supporting a lossless editor later adds a concrete-syntax dependency and a
  substantial preservation and concurrency test surface.

The following remain deferred:

- the dependency and lockfile choice, including any future lossless TOML editor,
  which belongs to ADR 0010;
- distribution, signing, and trust roots for centrally managed site profiles;
- system-wide and per-user site-file layering or multiple active site profiles;
- a general secret-store API and credential refresh;
- executable allowlists and `PATH` resolution;
- independently revisioned Project policy files;
- remote configuration imports and organization-wide default services;
- automated in-place schema migration;
- dynamic configuration reload in a long-running MCP service; and
- alternate portable Project layouts.

## References

- [TOML v1.0.0](https://toml.io/en/v1.0.0)
- [Python `tomllib` documentation](https://docs.python.org/3/library/tomllib.html)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)
- [ADR 0007: Error taxonomy and interface semantics](0007-error-taxonomy-and-interface-semantics.md)
- [ADR 0008: Python and DVC compatibility policy](0008-python-and-dvc-compatibility.md)

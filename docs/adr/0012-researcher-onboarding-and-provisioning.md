# ADR 0012: Researcher onboarding, provisioning, and source ownership

- Status: accepted
- Date: 2026-09-24
- Scope: implementation M4 / roadmap milestone 5, researcher onboarding and
  provisioning

## Context

Milestone M3 supplies an installed CLI for a Project that already has valid
portable specifications, exact input bindings, a trusted Site profile, admitted
executables, durable owners, and materialized data. Its end-to-end acceptance
deliberately provisions those prerequisites before the researcher command
sequence. A new researcher therefore cannot yet move safely from an empty
directory or fresh checkout to the first verified Run using public framework
operations alone.

Closing that gap crosses several established ownership and trust boundaries:

- Git owns portable Project, Study, Experiment, environment-lock, DVC pipeline,
  and DVC pointer metadata that a researcher reviews and commits.
- DVC owns registered payloads, its cache, and materialized pipeline data; a
  host-specific remote path does not belong in committed configuration.
- Site configuration owns non-portable executable and workspace bindings and is
  selected before execution, but it cannot define scientific values.
- Generated operation state and immutable provisioning provenance are not
  editable source specifications or scientific evidence.
- `.research/`, environments, caches, and workspaces are generated local state,
  not durable or portable authority.

ADR 0009 also prohibits lossy rewriting of existing human-authored TOML. ADR
0011 requires typed application services, preview without effects, semantic
idempotency, exact replay, thin CLI handlers, and honest effect/error reporting.
Convenient setup must not bypass either decision, execute an unreviewed tool, or
silently overwrite a researcher's files.

This decision establishes the onboarding application/CLI contract. Acceptance
does not establish implementation of the commands or public boundary models;
those belong to later M4 work packages.

## Decision

### Add one bounded onboarding command family

The installed command remains `agentic-researcher`. The normative
[onboarding command/service matrix](../onboarding-command-contracts.md) defines
these stable operations:

```text
project init          project doctor
environment prepare  environment verify
site init             site verify
data register         data materialize
study add             experiment add
```

Their stable application operation names are respectively `project.init`,
`project.doctor`, `environment.prepare`, `environment.verify`, `site.init`,
`site.verify`, `data.register`, `data.materialize`, `study.add`, and
`experiment.add`.

The application facade owns typed methods with the same dotted operation names.
CLI handlers parse strict input, call those methods, and render typed results or
`FrameworkError`; they do not create templates, hash data, invoke `uv`/DVC,
select owners, or enforce policy themselves. The later MCP adapter may expose
the same services but cannot define a second onboarding path.

`project doctor`, `environment verify`, and `site verify` are read-only.
Every other operation is mutating and requires nonempty `actor` and
`idempotency_key` fields. Actor text is provenance, not authentication or
authorization.

### Bootstrap Project identity without pretending a Project already exists

`project init` is the only operation that runs without discovering an existing
`project.toml`. It selects one exact destination resolved against the authorized
invocation directory. The destination must be absent or an existing empty
directory. A Git repository, DVC repository, nested Project, symlink, or any
other occupied entry is not adopted implicitly.

The initial supported template is the versioned `local-dvc-v1` operational
profile. Caller-supplied Project ID, title, owner list, and the template produce
a complete strict ProjectSpec and deterministic starter layout. Preview assigns
the UUIDv4 Project UID and returns the complete proposed bytes and effects in a
`ProjectInitializationPlan`. Execution consumes that exact plan from a strict
JSON plan file plus its canonical `--approve-plan` digest; it does not generate
a different Project UID or re-resolve template defaults.

The template supplies conservative, visible Project policy and storage/executor
declarations, not a research question, hypothesis, parameter, validation
criterion, or accepted capability. It may include inactive example Study and
Experiment documents outside the discoverable `research/studies/` tree.
Placeholders are never valid active science. The framework neither initializes
nor commits Git during Project initialization; ordinary Git review, `git init`,
commit, and push remain explicit researcher actions.

Before the Project's generated owners exist, `project init` journals its
delivery under the platform user-state directory, conventionally
`${XDG_STATE_HOME:-$HOME/.local/state}/agentic-researcher/bootstrap/`, keyed by
the canonical destination and caller idempotency key. This local bootstrap store
contains no secrets and is not portable Project state. Once the generated owner
exists, completion publishes the immutable provisioning manifest there and the
bootstrap descriptor retains only its exact result reference and destination
identity for replay.

### Create new sources; never normalize occupied human-authored TOML

Onboarding follows ADR 0009's first-release editing policy:

- `project init` creates a new complete `project.toml` and absent starter files
  from exact reviewed bytes.
- `study add` and `experiment add` read complete researcher-authored UTF-8 TOML,
  validate the supported schema and relationships, and copy the exact source
  bytes to the conventional absent destination.
- The add operations do not merge, normalize, migrate, or partially rewrite an
  occupied document. Exact same-key replay verifies the already-created bytes;
  any different occupied bytes are a conflict.
- Data registration returns the exact v2 `InputContentContract` and a proposed
  source fragment, but cannot patch an occupied Study or Experiment. A complete
  reviewed document must pass through `study add` or `experiment add`.

Source files used by add operations are invocation inputs, not durable
identities. Plans pin their raw-octet SHA-256, size, parsed schema kind/version,
and intended conventional destination. Execution reopens and verifies those
facts immediately before creation. The installed bytes must match the reviewed
source exactly, including comments and presentation.

### Make bootstrap tool trust explicit

Environment preparation precedes Site creation, so an absent Site profile
cannot bootstrap trust in `uv`. `environment prepare` therefore requires an
explicit absolute regular-file `uv` path. Preview hashes its exact octets,
checks its admitted version, pins the selected Python interpreter, `pyproject.toml`
and `uv.lock`, and includes all closed arguments and proposed environment
destination in the approved plan. Execution rechecks the executable and inputs
immediately before invoking it with `shell=False` and `--locked` semantics.
There is no ambient `PATH` lookup, shell string, Project install hook, fallback
resolver mode, or alternate installer after admission fails.

`site init` runs after the environment exists. Its reviewed plan fingerprints
each explicit absolute executable, including the prepared interpreter and DVC
when DVC execution is selected, and defines exact non-overlapping workspace and
local object-remote roots. It creates a complete strict SiteProfile v1 at an
explicit absent location. It does not merge another Project into an occupied
Site file, create secret/credential fields, or place Site configuration inside
the Project. A multi-Project Site editor requires a later lossless-editing
contract.

Subsequent DVC operations use only the exact `dvc` binding admitted by the Site
profile. DVC is invoked through its documented CLI. Its project-local remote is
bound through `.dvc/config.local` or equivalent local-only configuration; a host
path or credential is never committed in `.dvc/config`.

### Preserve explicit input ownership and provenance

`data register` initially accepts one explicit local regular-file source and one
portable Project-relative target. It never accepts a directory, symlink, special
file, URL, implicit glob, or stdin stream. The external source remains owned by
the researcher and is never moved, edited, or deleted.

The registration plan records:

- exact source SHA-256 and size plus a local source token for drift detection;
- caller-supplied origin description and optional licence/access note;
- portable target and the intended scoped Study dataset or Experiment input
  member that the later complete v2 Spec must declare;
- owning backend and explicit file or DVC locator;
- proposed payload copy/materialization and Git/DVC metadata effects; and
- the Site-selected DVC executable, local remote, and relevant owner identities.

Registration does not fabricate an exact Spec reference before that reviewed
Spec exists. It returns the exact `InputContentContract` and proposed TOML
fragment; `study add` or `experiment add` subsequently installs the complete
declaration, and readiness resolves the full exact `PortableInputBinding`.

Execution verifies source bytes before and after copy/import. For a DVC-owned
input, DVC owns the target payload and object; Git owns the `.dvc` pointer or
pipeline/lock metadata and ignore rules; the host-specific remote and caches are
local state. The returned `InputContentContract` uses SHA-256 over the exact
payload plus byte size as authoritative identity. DVC hashes are supporting
backend provenance only.

`data materialize` restores an already-declared exact binding. It cannot create
or revise a scientific declaration. It verifies the metadata/owner and target
absence or exact equality, materializes through the existing port, and checks
the final SHA-256 and size. An occupied differing target is a conflict, never an
overwrite instruction.

### Separate environment preparation from reproducibility claims

The initial environment profile is Python/uv only. It is rooted in exact
committed `pyproject.toml` and `uv.lock` bytes, selected interpreter identity,
the reviewed `uv` executable, closed sync arguments, and a declared local
environment destination. Preparation may use configured package indexes and
caches, but reports network need before mutation when determinable and never
configures credentials.

A successful preparation proves that this admitted locked environment was
created and verified on this host. It does not promise bitwise scientific
reproduction, portable availability of packages, or reconstruction of system
libraries, compilers, MPI, GPU drivers, containers, Conda, Spack, or Nix.
`environment verify` distinguishes exact identity matches, scientifically
relevant differences, performance-only differences when known, unavailable
facts, and unsupported requirements.

### Use exact plans for broad mutations and bounded authority for restoration

Preview is always read-only and creates no operation descriptor, destination,
environment, local configuration, cache entry, DVC state, or generated UUID
outside the returned plan. It returns the full typed proposed effects, pinned
source/tool identities, readiness findings, canonicalization profile, and
algorithm-qualified `plan_digest`.

These broad mutations require execution from the exact preview plan and an
explicit `--approve-plan <sha256:digest>`:

- `project init` because it creates portable Project source and identity;
- `environment prepare` because it invokes a package manager and creates an
  executable environment;
- `site init` because it writes machine-local trust bindings and roots;
- `data register` because it creates payload/DVC metadata and local-remote state;
- `study add` and `experiment add` because they create Git-owned scientific
  declarations.

Approval is a local operator assertion, not authentication. Execution verifies
the supplied plan schema/digest, operation, actor-visible intent, target and
all pinned identities, then rechecks current policy immediately before effects.
A stale plan requires a new preview. No interactive yes/no prompt substitutes
for the plan digest.

`data materialize` is the sole mutating operation that does not require a plan
digest: its authority is the already-reviewed exact portable binding and its
effects are limited to creating or verifying that one declared payload at its
confined target. It still requires preview support, actor, idempotency key,
policy/capability admission, exact owner/metadata verification, and durable
recovery. Any effect beyond exact restoration is forbidden.

### Give onboarding its own durable operational provenance

Every mutating operation uses a versioned delivery descriptor scoped by
operation, Project UID when available, and caller idempotency key. The semantic
intent projection includes actor, exact target/destination, selected template or
profile, pinned source and tool identities, all typed options, and the approved
plan digest when required. It excludes the idempotency key, correlation ID,
rendering mode, preview flag, generated timestamps, and diagnostic paths not
part of authority. It is canonicalized with `ar-jcs-v1`.

Before effects, execution durably stores the exact plan/request, intent digest,
resolved targets, and effect inventory. Same-key matching intent resumes or
returns the verified stored result; different intent is
`conflict.idempotency`. Checkpoints identify each completed external effect so
cold recovery never guesses whether to repeat a package, DVC, file, or directory
operation.

Successful completion publishes one immutable `ProvisioningManifest` with:

- schema version, manifest UUIDv4, operation, Project UID when established,
  actor, intent digest, approved plan digest when applicable, and timestamps;
- exact input/source, tool, environment, Site, template and binding identities
  relevant to the operation;
- an ordered effect list naming ownership class, logical target, effect kind,
  before/after identity, and completion result;
- created portable paths, local binding identifiers, generated-record owner,
  and exact child manifests for composed operations; and
- limitations and unsupported/unverified facts that remain after completion.

The manifest is generated operational provenance. It is not a Project/Study/
Experiment specification, Run input, scientific result, evidence manifest,
promotion root, authentication token, or permission to repeat effects. Absolute
host paths may appear only in the Project-scoped local generated owner and safe
diagnostics; portable source and public summaries use logical paths and binding
identities. Retention follows operational-record policy, not scientific evidence
promotion.

### Reuse policy and error semantics

Onboarding cannot weaken built-in safety, Project policy, Site restrictions, or
path invariants. Preview may report ordinary readiness gaps; requesting a
blocked effect returns the existing ADR 0007 category and CLI exit mapping.
Notably:

- malformed invocation/source is exit 2;
- missing or stale selected input/plan is exit 3;
- occupied destinations, idempotency mismatch, or concurrent drift are exit 4;
- missing approval or policy denial is exit 5;
- unavailable/incompatible tool or environment capability is exit 6;
- checksum, executable, plan, or record integrity failure is exit 7;
- filesystem, package materialization, DVC persistence, or finalization failure
  is exit 8;
- an admitted `uv` or DVC subprocess that fails is exit 9; and
- safe translation of an unexpected outer-boundary failure remains exit 70.

Exit 10 is reserved for completed scientific/verification assertions and is not
used for onboarding readiness. `project doctor` returns exit 0 with typed ready,
blocked, and unsupported findings unless the requested inspection itself cannot
complete. Verify operations return a typed valid result or the applicable input,
reference, capability, or integrity error; they do not silently repair state.

Human output goes to stdout and safe diagnostics to stderr. `--json` emits one
schema-valid result or `FrameworkError` document on stdout. Native tool output
is bounded and captured as referenced diagnostics; it cannot corrupt JSON.

## Consequences

- The first public onboarding slice is local, explicit, and scriptable. It adds
  steps, previews, and approvals where convenience could otherwise overwrite
  source or execute an unreviewed tool.
- Project initialization can recover before Project ownership exists, at the
  cost of one clearly bounded user-state bootstrap store.
- Researchers can preserve TOML comments and presentation because reviewed
  source bytes are installed exactly; arbitrary occupied documents remain
  uneditable until a lossless-editing contract exists.
- Local data are copied/registered rather than moved. This may temporarily use
  extra storage but prevents onboarding from taking ownership of the source.
- Exact locks and hashes establish identity and traceability, not scientific
  correctness, authenticity, licence permission, or universal reproducibility.
- Site files remain single-file v1 documents. Adding a Project to an existing
  Site profile is intentionally not hidden behind lossy serialization.
- The immutable provisioning manifest makes setup and recovery auditable without
  conflating operational preparation with Run evidence.

The following remain deferred:

- lossless editing or schema migration of occupied TOML;
- arbitrary network downloads, URL datasets, remote DVC/object storage,
  credentials, and secret providers;
- alternate environment/package managers, system packages, compilers, MPI,
  accelerators, containers, schedulers, and remote execution;
- automatic Git commits, pushes, resets, branch management, or repository
  adoption;
- inference of scientific intent, adaptive experiment creation, accepted Study
  synthesis, publication, and autonomy; and
- MCP exposure until the application/CLI onboarding services are implemented
  and accepted.

## References

- [Roadmap](../../PLAN.md)
- [M4 implementation plan](../implementation_plans/M4_PLAN.md)
- [Onboarding command contracts](../onboarding-command-contracts.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)
- [ADR 0007: Error taxonomy and interface semantics](0007-error-taxonomy-and-interface-semantics.md)
- [ADR 0008: Python and DVC compatibility policy](0008-python-and-dvc-compatibility.md)
- [ADR 0009: TOML configuration resolution and editing](0009-toml-configuration-and-editing.md)
- [ADR 0010: Dependency management and lockfile policy](0010-dependency-management-and-locking.md)
- [ADR 0011: Application commands and local workspaces](0011-application-cli-and-local-workspaces.md)

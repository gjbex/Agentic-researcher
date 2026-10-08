# ADR 0010: Dependency management and lockfile policy

- Status: accepted
- Date: 2026-09-05

## Context

The framework is a Python package, command-line application, MCP server, and
orchestrator for scientific programs that may use entirely different runtime
stacks. Its own environment must be repeatable enough to parse specifications,
freeze Runs, invoke adapters, and validate evidence consistently. It must not,
however, claim ownership of every Python, R, Julia, compiler, MPI, CUDA, or
container dependency used by an Experiment.

The repository already uses a `src/` package layout, `pyproject.toml`, the
`uv_build` backend, a `.python-version` development default, `uv` commands in
the contribution workflow, and a committed `uv.lock`. Runtime requirements and
developer tools are declared separately. The current lock resolves the package,
Pydantic, pytest, Ruff, and their transitive dependencies, but the repository
does not yet depend on DVC or the MCP SDK.

Several related artifacts answer different questions:

- `pyproject.toml` states what versions and optional features the distributed
  package is compatible with;
- `uv.lock` states the exact resolution used by this repository's reference
  development, CI, integration, and deployment profiles;
- the installed environment states what actually ran on one machine; and
- a scientific program's environment contract states what the Experiment itself
  needs.

Conflating those roles creates opposite failure modes. Exact pins in published
runtime metadata unnecessarily prevent downstream security and compatibility
updates, while broad ranges without a committed resolution allow the control
plane to change between Runs. A lockfile alone also does not capture the Python
interpreter, operating system, system libraries, selected optional groups, or
an externally managed DVC executable.

ADR 0008 defines the supported framework Python range, integrates DVC through
its CLI, selects DVC 3.67.1 as the first reference version, and requires exact
toolchain provenance. ADR 0009 assigns portable configuration and generated
records to different trust boundaries. This decision supplies the dependency
manager, lockfile, installation profiles, update procedure, and provenance
rules those decisions deferred.

It does not select scientific-program environment formats, container tooling,
operating-system packages, DVC remote credentials, a vulnerability scanner, or
a release publication service.

## Decision

### Use uv as the single repository dependency manager

The first release uses `uv` for:

- creating and synchronizing the repository's Python environment;
- resolving and updating Python dependencies;
- maintaining the committed `uv.lock`;
- running development and validation commands in the selected environment; and
- building source and wheel distributions through the declared `uv_build`
  backend.

The repository does not maintain parallel Poetry, Pipenv, Conda, `pip-tools`,
or hand-edited requirements workflows for the framework environment. A
`requirements.txt`, `pylock.toml`, CycloneDX document, or similar export may be
generated for a concrete consumer, deployment, or software bill of materials,
but it is derived from `pyproject.toml` and `uv.lock`. It is not a second input
to dependency resolution. A committed export must have a deterministic
regeneration command and a CI freshness check.

`uv` is a bootstrap and project-contract tool rather than a dependency of the
`agentic-researcher` package. It may be installed as an isolated user tool or by
CI, a development container, or a site module. It is not added to
`[project.dependencies]` or installed into the environment it manages.

The local `.venv/` and uv cache are disposable generated state. Neither is
committed, treated as a lock, or used as evidence that the declared lock can be
recreated. Deleting and synchronizing the environment from the committed files
is a supported recovery operation.

### Pin the bootstrap and build frontend deliberately

The reference tool is uv 0.12.23, matching the current system toolchain and
`uv_build` release line. The earlier 0.12.10 reference was updated in a focused
toolchain change on 2026-10-08. `pyproject.toml` enforces the current version
with:

```toml
[tool.uv]
required-version = "==0.12.23"
```

An incompatible uv exits before it resolves, synchronizes, or rewrites the
lockfile. CI also installs uv 0.12.23 explicitly; a setup action is pinned by
immutable action revision as well as by the requested uv version. Documentation
may recommend an isolated global installation as a convenience, but the
repository requirement remains authoritative.

The build backend is independently declared because PEP 517 frontends do not
derive it from the uv executable. The first release uses the exact reference
backend:

```toml
[build-system]
requires = ["uv_build==0.12.23"]
build-backend = "uv_build"
```

Updating uv or `uv_build` is a focused toolchain change. The change updates the
required version and build requirement, regenerates the lock with the new uv,
builds and installs both distribution forms, runs the complete test matrix, and
records any lock-format or artifact differences. The two versions normally move
together, but neither is inferred from the other.

An exact bootstrap pin reduces resolver and lockfile drift; it does not imply
that uv itself is captured by `uv.lock`. Installation provenance for CI and
release jobs records how the uv executable was obtained and its reported
version. Checksums or attestations for downloaded bootstrap binaries belong to
the CI or release supply-chain procedure.

### Keep declarations, resolutions, and observations distinct

Dependency information has three authorities:

| Artifact | Authority | Change rule |
|---|---|---|
| `pyproject.toml` | Direct requirements, compatibility ranges, package metadata, groups, extras, and uv policy | Human-reviewed source change |
| `uv.lock` | Exact uv-managed resolution, sources, hashes, and marker-specific alternatives for the repository environment | Generated only by the required uv version and committed with the declaration change |
| Environment provenance | Exact interpreter and distributions actually used for a validation, build, service, Run, or attempt | Generated observation; never fed back as an implicit requirement |

The lockfile is committed at the repository root beside `pyproject.toml`. It is
managed by uv and is never edited manually, normalized by a general TOML tool,
or subjected to ADR 0009's human-authored round-trip editing policy. A lockfile
diff is nevertheless reviewed as executable supply-chain input.

`pyproject.toml` uses compatible ranges for published runtime dependencies.
Those ranges state a support claim that must be exercised in CI; they are not
chosen only because a resolver accepts them. The lock selects exact versions
inside those ranges for repository workflows. An exact direct pin is reserved
for a reference tool, a required compatibility boundary, or a documented
temporary mitigation.

Transitive dependencies are not copied into `pyproject.toml` merely to mirror
the lock. A transitive constraint or override is added only for a documented
compatibility, security, or integrity reason, with a regression test and a
removal condition. Overrides must not be used to conceal an unsatisfied upstream
requirement.

### Classify dependencies by who needs them

Python dependencies use these locations:

| Kind | Declaration | Installation meaning |
|---|---|---|
| Base runtime | `[project.dependencies]` | Required to import and use the base library and core CLI |
| Published optional feature | `[project.optional-dependencies]` | Installed by an end user who selects that package feature |
| Repository-only tool or test stack | `[dependency-groups]` | Used for development, CI, integration tests, documentation, or release work; not published as a package dependency |
| Build backend | `[build-system]` | Used by a PEP 517 frontend to build the distribution |
| Scientific-program dependency | Experiment environment contract | Not installed or locked merely because the framework may execute that Experiment |

The baseline `dev` group contains the small set needed by the documented local
quality workflow and remains a default uv group. The current pytest and Ruff
requirements belong there. New groups are created only when they enable a real
workflow with tests and documentation; empty or speculative groups are not
added.

An optional feature belongs in `[project.optional-dependencies]` only when
installing the distributed package with that feature requires importing or
running the dependency. When the MCP server is implemented, its official SDK
is initially exposed through an `mcp` extra so the domain library and core CLI
remain installable without the server transport. Its supported range is stated
in `pyproject.toml`, its exact reference resolution is in `uv.lock`, and MCP
contract CI installs that extra explicitly.

Repository-only tools do not become runtime extras for convenience. Formatting,
testing, type checking, documentation, release, and adapter contract tools use
named dependency groups. The group names and their inclusion rules are part of
the documented developer workflow.

All extras and dependency groups included in the root project must resolve in
the universal lock. If two genuine profiles cannot share one resolution, the
conflict is declared explicitly and each profile is tested. If their executables
or transitive packages must be isolated rather than merely selected, they move
to a deliberately separate tool project with its own `pyproject.toml` and
`uv.lock`; the root environment is not made incoherent through undocumented
manual installs.

### Keep DVC optional, pinned, and behind the CLI boundary

DVC is a project-contract tool for DVC adapter behavior but is not imported by
the framework and is not a base or published optional Python dependency. The
first DVC adapter contract suite introduces a non-default `dvc-test` dependency
group containing the exact ADR 0008 reference version:

```toml
[dependency-groups]
dvc-test = ["dvc==3.67.1"]
```

The reference integration profile selects the `dvc` executable from the
synchronized environment and invokes it through the same subprocess adapter
boundary used for an external installation. This gives CI an exact, lock-backed
DVC dependency graph without coupling application imports to DVC internals.

DVC remote extras are added only for implemented remote contract tests. Each
remote profile declares its exact DVC extra and plugin requirements in a named
group and is tested separately. Credentials remain outside the lock and follow
ADR 0009's site-binding and redaction rules.

An administrator or researcher may instead bind a supported external DVC
executable installed with an environment module, container, isolated uv tool,
pipx, or another managed mechanism. The adapter performs ADR 0008's version and
capability admission and records the actual installation. It never claims that
the root `uv.lock` describes that external executable, and it never silently
falls back from an explicitly configured DVC to the lock-backed reference.

A globally isolated DVC is acceptable for casual read-only inspection. It is
not the CI reference or evidence for adapter compatibility unless its complete
environment is itself pinned and recorded.

If DVC's dependency graph later conflicts materially with the framework or MCP
environment, `dvc-test` moves to a small repository-owned tool project such as
`tools/dvc-reference/`. That project receives its own uv lock and produces an
isolated executable binding. A second lock is justified only by that explicit
environment boundary; it is not introduced pre-emptively.

### Do not absorb Experiment environments into the framework lock

The root `uv.lock` describes the Agentic Researcher control plane and its
selected repository workflows. It does not describe the program launched by an
`argv` Experiment or DVC stage merely because the framework starts that
process.

Every Experiment that needs a managed runtime declares an environment contract
appropriate to its language and platform. Examples may include another
`pyproject.toml` and `uv.lock`, a Conda lock or environment definition, Julia
`Project.toml` and `Manifest.toml`, R `renv.lock`, a container image digest, a
compiled binary and toolchain manifest, or a site module collection. The
framework treats that contract as an input with an owning backend and exact
identity; it does not translate all formats into uv or combine them into the
root lock.

An Experiment may intentionally use the framework environment only when its
specification says so. That choice makes the selected root lock, installation
profile, interpreter, and actual distribution inventory part of the frozen Run
environment. It is not inferred from a Python-looking command.

Environment creation and dependency download are planning or materialization
operations with their own network, storage, and approval effects. A missing
environment is not permission to install packages during scientific execution.
The Run is frozen only after the required environment identity and availability
have been resolved.

### Treat uv.lock as a universal reference, not universal proof

`uv.lock` resolves all supported Python markers and selected package profiles
under the `requires-python` range established by ADR 0008. The Project must
first update `requires-python` to `>=3.11,<3.15`; `.python-version` remains the
local reference interpreter selection and does not narrow or prove the support
matrix.

The lock retains platform- and interpreter-conditioned alternatives where
needed. CI installs from it on every claimed Python minor and required platform
class. A successful universal resolution is necessary but does not prove that a
wheel exists, a source distribution builds, imports work, native libraries are
compatible, or numerical behavior is acceptable on every target. Those are
installation, contract-test, and scientific-validation claims.

The lock records package sources and distribution hashes supplied by the
resolver. Repository workflows do not disable hash or TLS verification to make
an installation succeed. Git and URL dependencies use immutable commit or
content identities; mutable branches, tags without verified immutability, and
unversioned local directories outside the repository are not accepted for a
release profile.

Private indexes, if later required, are named and scoped in version-controlled
uv configuration so a package cannot silently switch between public and private
sources. Index credentials are site secrets and are never committed to
`pyproject.toml`, `uv.lock`, command output, or provenance. The exact private-
index and dependency-confusion policy is deferred until such an index has a
concrete use.

An available uv cache can make installation faster or allow a previously
downloaded artifact to be reused, but it is not an authoritative dependency
store or a reproducibility record. Offline recreation succeeds only when every
required artifact is already available from a verified cache or durable mirror;
the lockfile does not promise availability by itself.

### Make normal use non-mutating and updates explicit

Normal setup and validation consume the committed lock without changing it.
The documented developer path is:

```bash
uv sync --locked
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

`--locked` makes stale metadata a failure instead of allowing an ordinary test
or lint command to update `uv.lock`. A writable uv cache is an operational
requirement, not permission to change dependency declarations.

CI and release jobs separate freshness checking from installation:

```bash
uv lock --check
uv sync --frozen
uv run --frozen pytest
uv run --frozen ruff check .
uv run --frozen ruff format --check .
```

`uv lock --check` proves that the committed lock agrees with project metadata.
`--frozen` then installs and runs from that lock without re-resolution. CI uses
an exact synchronization so undeclared packages left in a reused environment
cannot satisfy imports accidentally. Jobs use fresh or explicitly cleaned
environments when exact synchronization cannot be established.

Profiles are selected explicitly. For example, DVC contract CI uses
`--group dvc-test`; MCP contract CI uses `--extra mcp`; a deployment uses only
the runtime extras it serves and excludes developer groups. The exact profile
selection appears in the job configuration and its evidence. `--all-groups` or
`--all-extras` is not the default release or deployment profile because it
tests a larger environment than many users install.

A dependency change uses `uv add`, `uv remove`, or a reviewed
`pyproject.toml` edit followed by the required uv version. The author then runs
`uv lock --check`, the smallest affected tests, and the complete local checks.
The declaration and lock changes are committed together.

Routine updates preserve unrelated locked versions. A targeted update uses
`uv lock --upgrade-package <name>` and is reviewed with its transitive diff. A
full `uv lock --upgrade` is a deliberate dependency-refresh change, never an
incidental consequence of running tests. Automated update tools may propose
such changes but do not merge them based only on successful resolution.

Lock conflicts, removed artifacts, build failures, and security exclusions are
reported as dependency or capability failures. The implementation does not
delete the lockfile and accept a fresh solution as an automatic repair. An
emergency security update may be expedited, but it still records the affected
versions, lock diff, validation, and compatibility impact.

### Validate distributions separately from the editable environment

`uv sync` installs this repository in editable mode for development. Passing
tests there does not prove that the source distribution or wheel contains the
right files or installs cleanly.

Release validation therefore:

1. checks the lock and synchronizes the release-test profile without resolving;
2. builds both the source distribution and wheel with the pinned uv and
   `uv_build` versions;
3. records the build interpreter, platform, tool versions, and artifact hashes;
4. installs each artifact into a fresh environment using only its published
   metadata;
5. runs package import, CLI smoke, schema-freshness, and applicable contract
   tests against the installed artifacts; and
6. verifies that generated artifacts and the source tree are unchanged.

Release artifacts contain compatible dependency metadata, not a demand that
downstream library users install from this repository's `uv.lock`. A wheel
consumer may use pip, uv, Conda packaging, or another standards-compliant
installer. Repository deployments and reference services use the committed
lock; downstream applications resolve the published ranges in their own lock.

The pure-Python `uv_build` backend remains suitable while the package has no
native extension. Adding compiled code, vendored libraries, or platform-specific
wheel repair requires a new build-system review rather than silently extending
this lockfile policy.

### Record both intended and actual environments

For every framework validation, integration, release, or deployed service
environment retained as evidence, the record includes at least:

- the raw-octet SHA-256 digest and uv format revision of `uv.lock`;
- the `dependency-declaration-v1` canonical digest of dependency-relevant
  `pyproject.toml` content, including its projection and canonicalization
  identifiers;
- the exact uv and Python implementations and versions;
- the selected dependency groups and package extras;
- whether synchronization was locked or frozen and exact or inexact;
- the installed distribution names, versions, sources, and direct-URL or editable
  identities where applicable; and
- the operating system, architecture, and material external library facts not
  captured by the Python resolution.

The `uv.lock` digest is SHA-256 over the file's exact stored octets, including
its line endings and whether it has a final newline. It is represented as
`sha256:<64 lowercase hexadecimal characters>`. The lock is not parsed,
reformatted, newline-normalized, or passed through JSON canonicalization before
hashing.

The dependency declaration digest uses the normative
`dependency-declaration-v1` projection followed by the `ar-jcs-v1` procedure in
ADR 0004. The input is `pyproject.toml` parsed as TOML 1.0 and validated for the
first-release project contract. The projection has exactly these four members
(representative values shown):

```json
{
  "build-system": {},
  "project": {},
  "dependency-groups": {},
  "tool": {"uv": {}}
}
```

- `build-system` is the complete parsed `[build-system]` table, or `null` if it
  is absent.
- `project` contains only the present `name`, `version`, `dynamic`,
  `requires-python`, `dependencies`, and `optional-dependencies` fields from
  `[project]`. Other project metadata does not enter this projection. The first
  release rejects dynamic `dependencies` or `optional-dependencies`, because
  their values would not be present to hash.
- `dependency-groups` is the complete parsed `[dependency-groups]` table, or an
  empty object if it is absent.
- `tool.uv` is the complete parsed `[tool.uv]` subtree, including sources,
  indexes, workspace settings, constraints, overrides, conflicts, environments,
  and every other uv setting accepted by that schema version, or an empty object
  if it is absent. Using the whole validated subtree is deliberately
  conservative: changing any uv project policy changes the declaration digest.

TOML comments, table and key order, quoting style, and insignificant source
whitespace are absent after parsing. Strings inside dependency declarations and
the order of array elements are not semantically rewritten or sorted; their
parsed values enter the projection exactly. Unsupported TOML scalar types in a
projected field are rejected under `ar-jcs-v1`. Adding another source section
whose contents can affect dependency resolution requires a new projection
version rather than an implicit expansion of `dependency-declaration-v1`.

The `dependency-declaration-v1` and `raw-file-bytes` entries in
[`fixtures/canonical-digest-v1.json`](fixtures/canonical-digest-v1.json) are
normative contract vectors. Environment provenance stores
`projection = "dependency-declaration-v1"`,
`canonicalization = "ar-jcs-v1"`, and the algorithm-qualified declaration
digest. The raw lock digest has no projection or canonicalization identifier.

The complete installed-distribution inventory may be stored as a referenced
environment manifest rather than repeated inline. Its digest and owning
artifact reference are retained with the validation or Run provenance. When
the inventory is a framework JSON record, its record digest uses `ar-jcs-v1`;
when it is an opaque artifact, its content digest covers its exact stored
octets.

A framework Run records the control-plane lock digest and actual framework
environment. A DVC-backed Run separately records ADR 0008's DVC executable and
capability identity. The Experiment environment is separately frozen under its
own contract. Equal package names across those environments do not imply that
they are the same installation.

A lock digest without the selected groups, interpreter, platform, and installed
inventory is incomplete provenance. Conversely, an environment inventory
without the declaration and lock identities cannot explain how the environment
was intended to be recreated. Neither is evidence of scientific correctness.

### Test dependency and lock behavior as a repository contract

CI and release checks cover:

- enforcement of the required uv version;
- `uv lock --check` with no source changes;
- frozen, exact installation of the baseline development profile;
- installation and tests on every supported Python minor from ADR 0008;
- every implemented extra and non-default integration group;
- DVC reference-version and capability admission once that group exists;
- absence of DVC and MCP from the base installation unless their explicit
  profiles are selected;
- source distribution and wheel build, clean installation, imports, and CLI
  smoke tests;
- generated schema and lock freshness;
- rejection or deliberate handling of incompatible groups and unavailable
  artifacts;
- capture and redaction of environment provenance; and
- canonical dependency-projection and raw-lock digest fixtures, including
  sensitivity to dependency arrays, uv settings, line endings, and final
  newlines.

At least one CI job builds from an empty package cache or otherwise proves that
the environment does not rely on undeclared local installations. Offline or
mirror-only installation is tested only when the Project claims that capability.
A lockfile freshness check is not presented as a vulnerability audit, license
review, package-authenticity guarantee, or scientific validation.

## Consequences

- Contributors have one environment command path and one committed dependency
  resolution instead of competing requirements files and environment managers.
- Published dependency ranges remain usable by downstream projects, while
  repository development, CI, and deployments use exact locked versions.
- uv and `uv_build` 0.12.23 are explicit project-contract tools and require a
  focused update rather than changing implicitly on a runner or workstation.
- Normal tests and linting fail on a stale lock instead of rewriting it.
- DVC remains absent from base package imports but gains an exact, reproducible
  integration-test profile when its adapter is implemented.
- MCP is installed only through an explicit package extra when its interface is
  implemented.
- The universal lock covers the supported Python range, but compatibility still
  requires installation and contract tests on each claimed environment.
- Scientific-program environments remain independent inputs and can use tools
  appropriate to their languages, binary stacks, and computing sites.
- Release validation must test built artifacts in clean environments; the
  editable developer environment is insufficient evidence.
- Environment manifests and lock digests add provenance storage and collection
  work but distinguish intended resolution from what actually ran.
- A future hard dependency conflict may justify a separately locked tool
  project, especially for DVC, but not a collection of undocumented global
  environments.

The repository will need focused follow-up changes to:

- set `requires-python = ">=3.11,<3.15"` and add the compatibility declaration
  required by ADR 0008;
- add `[tool.uv].required-version = "==0.12.23"`;
- change the `uv_build` requirement to the exact reference version;
- update contributor and CI commands to use locked or frozen modes;
- introduce `mcp` and `dvc-test` only with their implementations and contract
  tests; and
- add clean distribution-installation and environment-provenance tests.

The following remain deferred:

- environment-contract schemas and materializers for scientific programs;
- Conda, container, compiler, MPI, accelerator, and system-package locking;
- private package-index and dependency-confusion policy;
- vulnerability, malware, license, and software-bill-of-materials tooling;
- artifact signing, attestations, provenance standards, and release publishing;
- multi-platform binary-wheel policy and native-extension build tooling;
- durable mirrors for offline or long-term dependency reconstruction;
- automated dependency-update scheduling and merge policy; and
- criteria for retaining historical framework environments after support ends.

## References

- [uv project structure and lockfile](https://docs.astral.sh/uv/concepts/projects/layout/)
- [uv locking and synchronization](https://docs.astral.sh/uv/concepts/projects/sync/)
- [uv dependency declarations and groups](https://docs.astral.sh/uv/concepts/projects/dependencies/)
- [uv `required-version` setting](https://docs.astral.sh/uv/reference/settings/#required-version)
- [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/)
- [Python dependency groups specification](https://packaging.python.org/en/latest/specifications/dependency-groups/)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)
- [ADR 0007: Error taxonomy and interface semantics](0007-error-taxonomy-and-interface-semantics.md)
- [ADR 0008: Python and DVC compatibility policy](0008-python-and-dvc-compatibility.md)
- [ADR 0009: TOML configuration resolution and editing](0009-toml-configuration-and-editing.md)

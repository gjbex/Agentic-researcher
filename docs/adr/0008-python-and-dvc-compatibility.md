# ADR 0008: Python and DVC compatibility policy

- Status: accepted
- Date: 2026-09-05

## Context

The framework is implemented in Python and uses DVC as its default adapter for
repository experiment mechanics, large artifacts, metrics, plots, and
reproduction. Both projects evolve independently. A lower bound in
`requires-python`, a DVC executable found on `PATH`, or a dependency lock
created on one workstation does not by itself establish which combinations the
framework supports.

Compatibility has several distinct meanings:

- package metadata can permit an installation without that combination having
  passed the repository's tests;
- an executable can report a suitable version while lacking a required remote
  plugin or command capability;
- a DVC release can read a repository but change tracked metadata when it
  performs an operation; and
- the Python used by the framework, the Python used internally by DVC, and any
  Python used by the scientific program can be different interpreters with
  different environments.

Overly broad version ranges turn users into compatibility testers and risk
changing run provenance. Exact pins everywhere create the opposite problem:
they prevent use in managed computing environments and imply that a lockfile
for the framework must also own every scientific runtime and storage plugin.
The first release needs a narrow, evidence-backed support policy with a clear
path for admitting new versions.

At the date of this decision, CPython 3.11 through 3.14 are upstream-supported
release lines, while 3.15 is a prerelease. The repository currently declares
Python `>=3.11` and its verified local environment uses CPython 3.11. DVC
3.67.1 is the available and current public DVC release; its package metadata
requires Python 3.9 or newer and declares support through Python 3.14. The
repository does not yet depend on DVC or implement its adapter.

This decision defines framework-interpreter support, the initial DVC CLI
compatibility window, installation and environment boundaries, capability
checks, CI evidence, provenance capture, and version-update rules. It does not
select the general dependency lock mechanism, define scientific-program
environment capture, or establish compatibility for future schedulers,
workflow engines, remote services, or optional MLflow integration.

## Decision

### Treat installable, supported, tested, and recorded as different claims

The project uses these terms precisely:

- **Installable** means package metadata and the dependency resolver permit a
  combination. It is not a claim that tests passed.
- **Supported** means the combination is inside the committed compatibility
  policy and failures are treated as framework defects when the documented
  prerequisites are satisfied.
- **Tested** means the repository's applicable automated contract suite passed
  for an exact combination in CI or a recorded release build.
- **Recorded** means the exact runtime versions and capabilities used for a Run
  or attempt appear in its provenance. Recording an unsupported version does
  not make it supported.

The committed compatibility declaration is the authority for support. The
README and generated documentation summarize it but do not define a separate
range. CI verifies that package metadata, test matrices, documented versions,
and the compatibility declaration agree.

The first-release target matrix is:

| Component | Supported range | Reference or test policy |
|---|---|---|
| Framework interpreter | CPython `>=3.11,<3.15` | Latest maintained patch of 3.11, 3.12, 3.13, and 3.14 |
| Alternative Python implementations | None | PyPy and other interpreters are untested and unsupported |
| DVC CLI for the DVC adapter | DVC `>=3.67.1,<3.68` | Reference version 3.67.1; test the newest available patch in the range before release |
| Python running DVC itself | Owned by the DVC installation | Record it when reported; it need not equal the framework interpreter |
| Scientific-program runtime | Declared by the Experiment and Run | Independent of this compatibility matrix |

This table is a first-release target, not a claim about the current scaffold.
It becomes an implemented support claim only after the relevant CI jobs and
adapter contract tests exist and pass.

### Support four CPython minor lines deliberately

The framework package sets `requires-python = ">=3.11,<3.15"` and declares
CPython 3.11, 3.12, 3.13, and 3.14 classifiers. The upper bound prevents a new
Python minor from becoming implicitly supported merely because installation
happens to succeed. The code and schemas continue to use Python 3.11 as their
minimum language level; formatting and static-tool configuration target that
minimum unless an accepted decision raises it.

Only CPython is supported in the first release. This does not imply that the
code deliberately depends on CPython internals; it limits the untested matrix.
Alternative implementations may be inspected or tested experimentally but are
not advertised as supported until added to the committed matrix.

For each supported minor line, CI uses the latest available maintenance or
security patch. Older patch releases remain installable when allowed by the
specifier but are not individually tested or guaranteed. A defect reproduced
only on an obsolete patch should first be rechecked on the latest patch of that
minor line.

Python 3.11 remains supported while it receives upstream security maintenance
and the framework's direct dependencies support it. Dropping a Python minor is
a deliberate compatibility change made in a framework feature release, with a
documented migration notice; it does not happen silently when a developer
regenerates a lockfile.

The framework interpreter is control-plane provenance. It parses and
canonicalizes specifications, freezes Runs, invokes adapters, and writes
records. A DVC stage or direct argv target may execute Python from a separate
environment or may execute R, Julia, compiled software, or another declared
runtime. The framework's Python range neither constrains nor substitutes for
the Experiment's environment contract.

### Integrate DVC through its CLI, not its private Python API

The DVC adapter invokes an explicitly resolved DVC executable through argument
arrays. It does not import DVC's Python package, use undocumented internal
modules, or require DVC to share the framework's virtual environment. This
keeps the adapter boundary aligned with DVC's user-facing command contract and
allows an isolated tool installation, environment module, container, or
administrator-managed executable.

The adapter prefers documented machine-readable output when a command provides
it. Any necessary parser for human-readable output is version-scoped, fixture-
tested, and treated as an adapter implementation detail. It must not expose raw
DVC text as the framework's permanent schema or infer success from text when a
documented status or exit value is available.

DVC remains a project-contract tool once the adapter is implemented because
its version can affect experiment revisions, pipeline behavior, metadata, and
scientific artifacts. Casual global installation is acceptable for read-only
inspection, but CI, release validation, and the documented DVC development
workflow use the exact reference version selected through the dependency and
lock mechanism established by ADR 0010.

The base framework package does not gain a mandatory DVC Python dependency.
The reproducible development and integration environment provides DVC as an
explicit optional tool group or equivalent project-pinned environment. An
operator may instead configure a supported external DVC executable. The
framework records which installation was selected and never silently falls
back from an explicitly configured executable to another `dvc` on `PATH`.

### Begin with the DVC 3.67 release line

The first implemented DVC adapter supports `>=3.67.1,<3.68`. The narrow minor-
line window is deliberate: 3.67.1 provides a current baseline for the adapter
contract without claiming that all historical DVC 3.x behavior is equivalent.
Later stable patch releases in the 3.67 line remain inside the supported window
after the side-effect-free admission check. The newest available patch is added
to release CI before a framework release, and it becomes the reference pin only
after the contract suite passes. A new DVC minor or major version is not
accepted automatically.

The version window applies to the DVC CLI and core local capabilities. Optional
remote implementations such as S3, Azure, Google Cloud Storage, SSH, or other
site-specific backends require their corresponding DVC plugin or extra in the
same DVC installation. They are capability-tested and version-recorded
separately. The project does not install every remote extra by default or place
private remote credentials in its lockfile or repository configuration.

A version outside the window, a prerelease, a locally modified build, or an
unparseable DVC version may be used only in an explicit developer compatibility
test. Normal planning may inspect and report it, but DVC-backed state changes
fail with the ADR 0007 code `capability.incompatible`. A force flag, MCP caller,
or successful `dvc --version` command cannot bypass the committed support
window.

### Require version and capability admission before side effects

Before the first DVC-backed operation in a process, and again when the selected
executable or environment changes, the adapter performs a side-effect-free
admission check:

1. resolve the configured executable without shell interpolation;
2. record its physical identity for local diagnostics;
3. obtain and parse the DVC version and relevant component or plugin versions;
4. reject a version outside the committed window;
5. probe the capabilities required by the requested operation;
6. inspect the target repository and DVC metadata without rewriting them; and
7. return a structured capability report tied to the adapter version.

Version admission is necessary but not sufficient. Missing experiment support,
required remote plugins, usable machine-readable output, safe dry-run behavior,
or another operation-specific capability produces `capability.unavailable` or
`capability.unsupported` even when the DVC version is admitted.

Inspection and capability reporting remain available when possible for an
incompatible DVC version. Mutating commands do not invoke that version in the
hope that it will work. An adapter may test an unsupported version in a
disposable repository under developer mode, but the result does not amend the
support policy or authorize production work.

The adapter does not automatically migrate `dvc.yaml`, `dvc.lock`, `.dvc`
files, experiment refs, cache metadata, or remote configuration as part of an
ordinary Run. If an admitted DVC command proposes tracked metadata changes,
the application previews and records them under the operation's normal dirty-
state, approval, and idempotency rules. An unexpected format change stops the
operation and preserves the diagnostic diff.

### Define compatibility by contract tests, not version strings alone

The Python matrix runs at least:

- package build and installation;
- unit and schema tests;
- deterministic serialization and canonical-digest fixtures;
- CLI machine-output tests once the CLI exists; and
- MCP schema and in-memory parity tests once the MCP interface exists.

The DVC adapter contract suite uses disposable local Git/DVC repositories and
the tiny study. It runs offline unless a test is explicitly classified as a
remote integration and verifies at least:

- capability detection and version rejection;
- named and qualified stage resolution;
- typed parameter override mapping;
- input materialization and content verification;
- one DVC experiment execution and framework-attempt linkage;
- metric, plot, output, and experiment-revision capture;
- comparison and restoration from a clean temporary checkout;
- dirty-repository behavior and metadata-diff detection;
- missing executable, missing plugin, corrupt artifact, timeout, and
  cancellation translation to ADR 0007 errors; and
- preservation of failed attempts and idempotent redelivery behavior.

Release CI tests every supported Python minor for the framework-independent
suite. For DVC integration it tests, at minimum, the lowest supported framework
Python with DVC 3.67.1 and the highest supported framework Python with the
newest available 3.67 patch. The full cross-product is run when dependency or
platform evidence suggests an interaction and before expanding either boundary.

The exact versions resolved in release CI are retained with the test evidence.
A passing test on one developer workstation, successful `dvc version`, or DVC's
own Python classifiers does not substitute for the adapter contract suite.

### Keep one machine-readable compatibility declaration

The ranges and reference versions are committed in `pyproject.toml` using
`requires-python` plus a project-specific compatibility table equivalent to:

```toml
[project]
requires-python = ">=3.11,<3.15"

[tool.agentic-researcher.compatibility]
python-implementation = "cpython"
python-minors = ["3.11", "3.12", "3.13", "3.14"]
dvc = ">=3.67.1,<3.68"
dvc-reference = "3.67.1"
```

CI reads or validates this declaration rather than maintaining an unrelated
hard-coded matrix. The exact reference development environment is pinned by
the mechanism selected in ADR 0010. Human documentation identifies the setup
command and links to the declaration; it does not use aliases such as `latest`
as a reproducibility guarantee.

The compatibility declaration changes only in a focused compatibility update
that includes test evidence, lock updates where applicable, documentation, and
release notes. Dependency automation may propose such a change but does not
merge a new support claim based only on successful resolution.

### Record the actual toolchain used by every DVC-backed Run

Freezing a DVC-backed Run records at least:

- the framework package version and source revision;
- framework Python implementation and full version;
- DVC version and normalized component/plugin capability report;
- adapter version and selected executable identity;
- the exact DVC stage and repository identities required by ADR 0003; and
- whether each component was inside the supported and tested matrix.

Host-specific executable paths are diagnostic provenance rather than portable
identity. The durable record uses versions, component identities, environment
or executable digests where available, and exact repository references.

The framework and DVC versions are part of the frozen execution toolchain for a
DVC-backed Run. Changing either version for a later invocation creates a new
Run rather than an ExecutionAttempt of the old Run, unless a future ADR defines
and validates a narrower equivalence rule. This conservative default follows
ADR 0001's rule that a changed execution environment does not silently reuse a
frozen scientific identity.

### Admit and retire versions deliberately

Python and DVC updates follow these rules:

- A new Python minor may run in advisory prerelease CI, but it enters the
  supported range only after its stable release, dependency resolution, and
  complete framework test matrix pass.
- A new stable DVC patch in the supported minor line may be used after runtime
  admission and is tested before becoming the reference pin or a framework
  release-test ceiling.
- A new DVC minor requires the full adapter contract suite, repository-format
  diff review, updated compatibility declaration, and release note.
- A DVC major requires an explicit compatibility decision because command and
  metadata contracts may change substantially.
- Dropping a Python or DVC line requires notice, removal from CI and metadata,
  and a framework feature release. Existing immutable records remain readable
  even when reproducing them requires an older tool environment.
- A security or data-integrity defect may justify an immediate excluded version
  or raised minimum. The exclusion, reason, remediation, and affected records
  are documented rather than hidden by a lockfile refresh.

The framework may inspect an old Run whose tool versions are no longer
supported. Reproduction planning reports the compatibility gap and may propose
an isolated historical environment; it does not silently substitute the
current Python or DVC version.

## Consequences

- The first release targets CPython 3.11 through 3.14 but does not implicitly
  support Python 3.15, PyPy, or another interpreter.
- `pyproject.toml` will need an upper Python bound, classifiers, and a checked
  compatibility table; CI will need a four-minor Python matrix.
- DVC 3.67.1 is the initial reference and minimum, with later 3.67 patches
  admitted at runtime by version and capability checks and exercised in release
  CI.
- The base package remains usable without DVC, while DVC development and CI use
  an exact project-contract installation selected with ADR 0010.
- Administrators can supply a compatible isolated DVC executable without
  forcing its dependency graph into the framework environment.
- DVC remote extras and credentials remain site-specific capabilities rather
  than an oversized default installation.
- New DVC minor releases require deliberate review, which adds maintenance work
  but avoids silently changing pipeline, experiment, and metadata behavior.
- Supported combinations have concrete CI evidence; merely installable or
  locally observed combinations are labeled accurately.
- Run provenance records the control-plane toolchain separately from the
  scientific program's environment.
- Retired versions remain interpretable in historical records even when they
  are no longer accepted for new execution.

The following remain deferred:

- the dependency manager, optional-group spelling, and lockfile workflow owned
  by ADR 0010;
- minimum Git version and Git implementation compatibility;
- operating-system, architecture, filesystem, and container support matrices;
- PyPy or other Python implementations;
- remote-specific DVC plugin version matrices and live service tests;
- DVC 3.68 or 4.x compatibility;
- complete scientific-program environment and binary-compatibility capture;
  and
- distribution of prebuilt environments or containers for historical
  reproduction.

## References

- [Status of Python versions](https://devguide.python.org/versions/)
- [DVC 3.67.1 package metadata](https://pypi.org/project/dvc/3.67.1/)
- [DVC installation documentation](https://dvc.org/doc/install)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)
- [ADR 0007: Error taxonomy and interface semantics](0007-error-taxonomy-and-interface-semantics.md)

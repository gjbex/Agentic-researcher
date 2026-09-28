# Milestone 4 Implementation Plan: Researcher Onboarding and Provisioning

- Status: complete locally; hosted compatibility pending (2026-09-28)
- Prepared: 2026-09-24
- Updated: 2026-09-28 (WP8 installed checkout-to-first-run closure)
- Roadmap correspondence: [PLAN.md](../../PLAN.md) Milestone 5,
  "researcher onboarding and provisioning"
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  and the [accepted decisions](../adr/)
- Depends on: the locally completed [M3 application API and CLI plan](M3_PLAN.md)

## Outcome

Milestone 4 turns the provisioned M3 command workflow into a safe
checkout-to-first-run experience. A technically competent researcher can start
from an empty directory or diagnose a compatible checkout, establish the
portable Project structure and local execution bindings, register one local
input, prepare a locked reference environment, and reach a verified first Run
without test helpers, hand-authored Site plumbing, or direct DVC commands.

This milestone improves onboarding; it does not infer scientific intent. The
researcher remains responsible for the research question, assumptions,
scientific code, parameter domains, validation criteria, and interpretation.
Every generated or proposed scientific declaration remains visible and
reviewable before execution.

## Numbering note

Implementation plans are zero-based. This `M4_PLAN.md` supplies roadmap
milestone 5. Inserting this milestone preserves the identities of completed
implementation plans M0 through M4. Guided skills are implementation M5 /
roadmap milestone 6, the MCP interface moves to implementation M6 / roadmap
milestone 7, study synthesis and advanced skills to M7 / roadmap milestone 8,
and bounded autonomy to M8 / roadmap milestone 9.

## Starting point

The checkout already provides:

- an installed `agentic-researcher` CLI for inspection, validation, planning,
  synchronous execution, status, comparison, linked reproduction, local
  promotion, and draft-only Study review;
- strict conventional Project, Study, Experiment, and Site schemas;
- exact raw-octet input identities and immutable historical Spec snapshots;
- direct-`argv` and isolated local-DVC execution through public application
  services;
- safe DVC input materialization and exact output verification through ports;
  and
- distribution checks proving that the base CLI installs independently of DVC.

The missing user path is provisioning. Current acceptance begins only after a
test helper has upgraded the fixture, created the Site profile and local DVC
remote, and materialized the declared input. Reproduction verifies an already
prepared checkout and environment; it does not prepare them.

## Milestone boundaries

### In scope

- Deterministic creation of a new Project layout and strict starter documents.
- Read-only adoption/readiness diagnosis for an existing checkout.
- Creation of a new local Site profile with exact executable identities and
  confined local owner/workspace roots.
- Bounded preparation and verification of one locked Python/uv environment
  profile.
- Registration of local regular-file inputs with exact SHA-256 and size.
- Local DVC initialization, pointer creation, local-remote binding, and initial
  materialization through documented DVC CLI operations.
- Safe installation of researcher-authored Study/Experiment documents at their
  conventional locations after strict validation.
- Preview, effect reporting, idempotent recovery, and typed conflicts for every
  multi-step mutating operation.
- Installed-command checkout-to-first-run and fresh-checkout reproduction
  acceptance, with researcher documentation.

### Deferred

- Inferring claims, hypotheses, parameters, checks, or conclusions from source
  code or prose; guided scientific design belongs to the later skills milestone.
- Arbitrary URL download, network DVC remotes, object-store credentials, secret
  management, or organization-wide Site provisioning.
- Conda, Spack, Nix, containers, system packages, compilers, MPI, GPU drivers,
  and scheduler environments; these require separate admitted profiles.
- Executing Project-supplied install scripts or arbitrary shell hooks.
- Lossless modification of arbitrary existing TOML. This milestone may create
  absent files and install complete researcher-reviewed documents, but it does
  not normalize or partially rewrite an occupied human-authored file.
- Automatically committing, pushing, resetting, or rewriting Git history.
- Remote execution, queues, sweeps, MCP, accepted Study synthesis, publication,
  and bounded autonomy.

## Governing design rules

1. Onboarding is an application capability. CLI commands remain thin and the
   later MCP layer must call the same services.
2. Preview returns an exact typed effect plan. Execution rechecks source bytes,
   destination absence, executable identity, policy, and root confinement.
3. Existing files, Git/DVC metadata, environments, and directories are never
   silently overwritten, reset, adopted, or deleted. Occupied destinations are
   either an exact idempotent replay or a typed conflict.
4. Portable Git-owned declarations, local Site configuration, generated
   records, DVC objects, and transient workspaces remain separate owners.
5. Scientific configuration comes from researcher-reviewed strict documents;
   Site and environment discovery cannot supply scientific values.
6. File identity is SHA-256 over exact octets plus size. DVC hashes remain
   supporting backend provenance, never the framework's scientific identity.
7. Environment preparation uses an explicit absolute admitted `uv` executable,
   an exact lockfile, a closed argument builder, and `shell=False`. It never
   evaluates a Project command string.
8. Network need is reported before mutation. The offline acceptance uses a
   populated package cache and local DVC remote; credential discovery is not
   hidden inside onboarding.
9. Generated templates contain no fabricated scientific claim. Placeholder or
   incomplete drafts cannot pass validation or execution readiness.
10. Onboarding records what was created, reused, verified, or left for the
    researcher; it does not convert setup success into scientific evidence.

## Target researcher flow

WP1 freezes exact command names, but the supported operation sequence is:

```text
project init preview / execute
  → project doctor
  → environment prepare preview / execute / verify
  → site init preview / execute / verify
  → data register preview / execute
  → study add / experiment add from researcher-reviewed strict TOML
  → project doctor (execution ready)
  → experiment plan
  → run submit
  → fresh checkout: environment/site prepare → data materialize → run reproduce
```

Ordinary Git review and commits remain visible researcher actions. The framework
does not commit generated declarations or local bindings on the researcher's
behalf.

## Dependency-ordered work plan

### Work package 1: accept onboarding contracts and ownership boundaries

- Add an ADR reconciling new-file generation with ADR 0009's editing policy,
  defining bootstrap trust for `uv`/DVC, local-input ownership, preview and
  replay identity, and the portable/local/generated ownership split.
- Freeze the public command/service matrix, request/result models, exit codes,
  source selectors, and actor/idempotency requirements.
- Define which effects require explicit plan-digest approval and which are safe
  absent-file creation under an exact preview.
- Specify an onboarding manifest or equivalent durable record that captures
  exact requested effects and completed steps without becoming Run evidence.

Exit evidence: accepted decision and command matrix cover every target-flow
operation; no command requires an untyped override dictionary, command string,
ambient executable lookup, or undocumented write.

### Work package 2: add typed plans, previews, and recoverable delivery

- Add strict public request, preview, result, effect, and readiness models.
- Project effect plans onto canonical digests and persist multi-step delivery
  descriptors before mutation.
- Reuse the existing error taxonomy, confinement primitives, exact file tokens,
  and idempotency/recovery patterns rather than creating a second transaction
  system.
- Test exact replay, changed-intent conflicts, concurrent destination creation,
  partial failure, cold restart, and truthful effect reporting.

Exit evidence: all onboarding operations can be previewed without mutation and
their durable execution can reconcile or fail safely after every injected
checkpoint.

### Work package 3: implement safe Project initialization and adoption diagnosis

- Create deterministic root metadata, ignore rules, conventional research
  layout, and versioned starter assets only at absent paths.
- Keep scientific starter documents visibly incomplete until the researcher
  supplies claims, assumptions, inputs, parameters, expected outputs, and checks.
- Add a read-only `project doctor` path for new and existing checkouts that
  reports schema, Git, DVC, input, environment, Site, owner, and execution
  readiness independently.
- Never initialize within another Project boundary or adopt an ambiguous nested
  repository without an exact selection.

Exit evidence: repeated initialization is exact replay, any differing occupied
path is a conflict, invalid/incomplete starters cannot execute, and doctor makes
no authoritative-file or repository-state changes.

### Work package 4: prepare and verify the locked reference environment

- Support one explicit Python/uv profile rooted in committed `pyproject.toml`
  and `uv.lock` identities.
- Invoke an explicitly selected and fingerprinted `uv` through a closed command
  builder; synchronize only with `--locked` semantics into a declared local
  environment destination.
- Record interpreter, lockfile, tool and installed-environment identities needed
  by later Site binding and Run planning.
- Report unavailable packages, network need, incompatible Python, occupied
  environment, and post-install drift without silently relaxing the lock.

Exit evidence: a fresh environment is prepared from the exact lock in the
offline fixture, a second verification is idempotent, and lock/tool/interpreter
drift blocks readiness with no fallback install mode.

### Work package 5: create and verify local Site/tool bindings

- Generate a complete strict SiteProfile v1 at an explicit absent path or the
  conventional per-user path after preview.
- Fingerprint exact absolute executables and bind the selected Project UID.
- Create only explicitly approved, non-overlapping, symlink-free workspace and
  local object-owner roots; verify their identities and permissions.
- Never write secrets, credential placeholders, unsupported v1 fields, or a
  Site file inside the Project.

Exit evidence: the resulting Site file round-trips through the public model,
passes production bootstrap, admits the prepared local/DVC executor, and fails
safely for changed executables, unsafe roots, or occupied non-equivalent files.

### Work package 6: register and materialize one local dataset

- Accept one explicit local regular-file source and portable Project target.
- Copy/import with exact pre/post SHA-256 and size checks, safe path confinement,
  and no symlink or special-file acceptance.
- For DVC ownership, invoke documented DVC CLI operations, bind a configured
  Site-provided local filesystem remote through local DVC configuration, create
  the pointer/lock state, and reuse the existing framework materialization
  verifier. Never commit a host-specific remote path or credentials.
- Return the exact content contract and proposed binding fragment needed by a
  v2 Study/Experiment Spec; install a complete researcher-reviewed Spec only at
  an absent conventional path rather than editing an occupied TOML file.

Exit evidence: after deleting the materialized payload and local cache in a
fresh checkout, the installed framework restores and verifies the exact bytes
from the declared disposable local remote without a researcher-issued DVC
command.

### Work package 7: converge reviewed specifications and readiness

- Install complete researcher-authored Study and Experiment documents at their
  conventional locations after strict parse, relationship, path, version, and
  exact-binding validation.
- Offer deterministic templates and machine-readable diagnostics, but require
  the researcher to resolve every scientific placeholder.
- Make `project doctor` report a stable ordered checklist whose final ready
  state agrees with `experiment plan` admission.
- Prove that validation, planning, and onboarding share model dispatch and input
  verification rather than maintaining parallel rules.

Exit evidence: the reference Project progresses from explicit gaps to execution
ready, while fabricated defaults, stale bindings, invalid relationships, and
unsupported capabilities remain blocking findings.

### Work package 8: prove installed checkout-to-first-run usability

- Build wheel and source archive, install each outside the checkout, and run the
  onboarding workflow through independent `agentic-researcher` processes.
- Start once from an empty directory and once from a clean clone with no
  materialized data, prepared environment, Site profile, results, or transient
  framework state.
- Complete one verified Run, then reproduce and compare it from the fresh clone.
- Document every command, expected generated file, local-only prerequisite,
  review/commit boundary, output location, and unsupported capability.

Exit evidence: the acceptance uses no private test helper after fixture source
and offline package/data stores are supplied, no direct DVC command during
researcher steps, and no hand-authored Site or exact-binding plumbing. The final
Git diff contains only declared portable source changes; local Site state,
caches, environments, workspaces, and results remain correctly untracked or
external.

## Verification strategy

Run the smallest work-package tests first, followed by the complete locked base
and DVC profiles when their capability is affected. The closure gate includes:

```bash
uv run --isolated --locked --no-group dvc-test pytest -q
uv run --isolated --locked --group dvc-test pytest -q
uv run --isolated --locked --no-group dvc-test ruff check .
uv run --isolated --locked --no-group dvc-test ruff format --check .
uv run --isolated --locked --no-group dvc-test python scripts/generate_schemas.py --check
uv run --isolated --locked --no-group dvc-test python scripts/check_distribution.py \
  --project examples/tiny-study dist/*.whl dist/*.tar.gz
uv run --isolated --locked --no-group dvc-test python scripts/check_markdown_links.py
uv lock --check --offline
git diff --check
```

Add fault-injection coverage at every operation checkpoint and installed-process
tests for human/JSON output, exit categories, replay, and preview/no-effect
semantics. Network, credentials, schedulers, accelerators, system-package
installation, alternate environment managers, remote DVC storage, MCP, and
hosted compatibility are not implied by local closure and must be recorded as
unrun or unsupported.

## Milestone acceptance checklist

- [x] Governing ADR and public onboarding command contracts are accepted.
- [x] All mutating operations have exact preview/effect plans and safe replay.
- [x] Project initialization never overwrites or normalizes occupied files.
- [x] Existing-checkout diagnosis is read-only and actionable.
- [x] One locked Python/uv environment can be prepared and exactly verified.
- [x] A strict local Site profile can be safely created and admitted.
- [x] One local input can be registered, bound, removed, and restored exactly.
- [x] Researcher-authored strict Specs can be installed without hidden defaults.
- [x] Doctor readiness and experiment planning agree.
- [x] Empty-directory first Run and fresh-checkout reproduction both pass
  through installed commands without test-only setup or direct DVC commands.
- [x] Portable, local, generated, cached, and durable state remain separated.
- [x] Base/DVC tests, schema/lock freshness, Ruff, distribution, links, and diff
  checks pass with unsupported integrations stated explicitly.

## WP1 verification record (2026-09-24)

WP1 adds accepted
[ADR 0012](../adr/0012-researcher-onboarding-and-provisioning.md) and the
normative [onboarding command/service matrix](../onboarding-command-contracts.md).
Together they freeze ten stable application operations, their CLI forms, eleven
public contract model families, source/tool/input ownership, bootstrap trust,
plan-bound approval, the exact-binding exception for materialization, semantic
replay, error/exit behavior, and the immutable `ProvisioningManifest` boundary.

The contracts deliberately add no parser entries, boundary schemas, services,
tool invocation, filesystem mutation, or advertised runtime capability. Those
remain dependency-ordered WP2 through WP8 work. The roadmap, intent, README, ADR
index, M3 command-contract handoff, and implementation-plan index now point to
the accepted M4 boundary without presenting it as implemented behavior.

A focused contract audit found all **10** stable operations in both the ADR and
matrix and all **11** named public contract model families in the matrix. The
repository-local Markdown checker resolved **195** links. The final locked base
profile passed with **1261 tests and 62 expected native-DVC skips in 124.20s
(0:02:04)**. Repository-wide Ruff lint and format, generated-schema freshness,
offline lock freshness, and `git diff --check` passed.

The first direct `python scripts/check_markdown_links.py` invocation did not
start because the checkout's `.python-version` selects an ambient pyenv Python
3.11 that is not installed. Running the same checker through the required
isolated locked uv environment passed; this was an environment/bootstrap
failure, not a link failure. Native DVC, network data, credentials, alternate
environment managers, MCP, schedulers, accelerators, and hosted compatibility
were not run for this contract-only package.

## WP2 verification record (2026-09-24)

WP2 adds the strict public onboarding models in
[`application/onboarding.py`](../../src/agentic_researcher/application/onboarding.py)
and the [boundary/recovery guide](../onboarding-boundary-models.md). Seven
mutation families now have operation-specific preview plans, six plan-bound
families have exact approval requests, materialization retains its declared
exact-binding exception, and the three read-only operations have typed
request/report pairs. Thirty-eight new top-level roots are registered and
generated, bringing the installed public schema set to **94**.

The shared `ProvisioningDeliveryService` composes the existing durable delivery
and idempotency ports. It persists the exact plan and manifest identity before
the first effect, checkpoints ordered typed terminal effects, verifies prior
effects on cold restart, rejects changed intent at the same key, and re-verifies
completed effects before replay. It deliberately supplies no filesystem, uv,
Site, or DVC mutation implementation; those operation-specific planners and
effect executors remain WP3 through WP7.

Focused onboarding, schema-registry, and package-boundary verification passed
with **225 tests**. Fault injection passed after both checkpoints in the
two-effect reference delivery; exact replay, changed-intent conflict,
concurrent occupied-destination conflict, cold restart, and changed-byte replay
failure are covered. The complete locked base profile passed with **1355 tests
and 62 expected native-DVC skips in 172.84s (0:02:52)**. Repository-wide Ruff
lint and format, generated-schema freshness, the offline lock check, **201**
repository-local Markdown links, and `git diff --check` passed.

Fresh wheel and source archive installations outside the checkout both passed
the distribution check with DVC absent and all **94** schemas installed. The
wheel SHA-256 was
`6e4c9b9a5c0317b70fe17f755d8275af69ce70b779c202b7ac9a2e72380c2e11`; the
source archive SHA-256 was
`d2402e12df1299f4fbecc42dce6e5be8108afd1d9a5b4a71fba635e5af9db646`.
The plan's former argument-free distribution-check example produced the
expected argparse usage error because the current checker requires explicit
`--project` and artifact arguments; the verification command above is now
corrected. Native DVC, network data, credentials, alternate environment
managers, MCP, schedulers, accelerators, and hosted compatibility were not run
because WP2 adds no such integration.

## WP3 verification record (2026-09-24)

WP3 adds the exact `project init` planner/executor and read-only `project doctor`
through the existing `ResearchApplication` facade and installed CLI. The
`local-dvc-v1` preview assigns one Project UID and projects complete
`project.toml`, ignore rules, documentation, conventional directories, and
versioned inactive Study/Experiment drafting aids into exact UTF-8 bytes and an
ordered plan digest. Execution accepts only that supported template projection,
rechecks the absent/empty symlink-free destination, journals under the
destination-scoped platform bootstrap owner, creates with no-follow exclusive
file publication while rejecting symlinked path components and never replacing
existing directory entries, and publishes immutable provisioning provenance
under the new Project's generated record root. It never invokes or initializes
Git/DVC.

Doctor performs no reservation or repair. It returns stable independent schema,
Git, DVC, exact-input, locked-environment, Site, generated-owner, and aggregate
execution findings, including a report with an unavailable Project UID when an
existing `project.toml` is invalid. Starter scientific documents remain outside
the active discovery tree and fail strict Study/Experiment validation until a
researcher replaces every incomplete scientific field through later reviewed
Spec installation.

Focused WP3/onboarding/CLI/schema/package verification passed with **269 tests**.
The complete locked base profile passed with **1362 tests and 62 expected
native-DVC skips in 215.44s (0:03:35)**. Repository-wide Ruff lint and format,
generated-schema freshness, the offline lock check, **202** repository-local
Markdown links, and `git diff --check` passed. Fresh DVC-free wheel and source
archive installations both exercised init preview, execution, replay, and
doctor; the installed schema count remained **94**. The wheel SHA-256 was
`7dc4a094fcb262e1f98c1c39ddbf3a0562754f2c350878627e33b332b59ab301` and
the source archive SHA-256 was
`d0015b7341e4d0843f94a910ce0e407a9583894873f31d52f707abc100f66608`.
The first final distribution-smoke invocation used a cache missing Pydantic and
failed on unavailable sandbox DNS before installation; the same fresh artifacts
passed through the established offline distribution cache. Native DVC, network
data, credentials, environment preparation, Site creation, alternate environment
managers, MCP, schedulers, accelerators, and hosted compatibility were not run
because WP3 neither invokes nor changes those integrations.

## WP4 verification record (2026-09-24)

WP4 implements `environment prepare` preview/execution and read-only
`environment verify` through the public application facade and installed CLI.
The `python-uv-v1` plan pins exact `project.toml`, `pyproject.toml`, `uv.lock`,
physical uv, and physical CPython bytes; checks the lock without network or
persistent preview cache state; and exposes the only admitted sync arguments.
The command always uses `--locked`, excludes default dependency groups and the
Project package, disables managed-Python downloads and ambient uv configuration,
and derives offline versus configured network behavior from Project policy.

Execution rechecks every pinned identity, refuses an occupied destination,
invokes exact argv with `shell=False`, checkpoints the effect, publishes the
normal immutable provisioning manifest, and writes a local receipt binding the
prepared interpreter and normalized installed-distribution inventory. Same-key
recovery may reconcile only an exact uv-checked partial environment. Verification
performs no repair: it compares the latest manifest, receipt, Project sources,
tool/interpreter bytes, installed inventory, and `uv sync --check`. Lock, tool,
interpreter, receipt, and installed-package drift are blocking failures; cached
package unavailability in offline mode is reported separately from a generic uv
failure.

Focused onboarding/CLI/schema/package verification passed with **271 tests**,
including a real uv 0.12.10 preparation from the exact root lock with network
denied and the configured cache populated. The complete locked base profile
passed with **1370 tests and 62 expected native-DVC skips in 139.20s
(0:02:19)**. Repository-wide Ruff lint and format, generated-schema freshness,
the offline lock check, **203** repository-local Markdown links, and
`git diff --check` passed. Fresh DVC-free wheel and source archive installations
both exercised environment preview through the installed command while retaining
all **94** schemas. The wheel SHA-256 was
`449aee75374be56a586c33ee256762aedc62b8e90bac3c0ce320f70676f8b441`; the
source archive SHA-256 was
`5560cdbcb1844d5aeec9cd5414ea142c0af272635e7bc7fa81f0dfb6cc8cad87`.

An initial isolated preview invocation used a new cache that lacked pytest and
failed before the command started because sandbox DNS was unavailable; rerunning
through the established locked cache passed. Native DVC, credentials, alternate
environment managers, system packages, MCP, schedulers, accelerators, and hosted
compatibility were not run because WP4 adds only the bounded local Python/uv
profile and does not change those integrations.

## WP5 verification record (2026-09-25)

WP5 implements `site init` preview/execution and read-only `site verify` through
the public application facade and installed CLI. Preview pins the exact Project
UID and marker, fingerprints every explicit executable without `PATH` lookup,
renders a complete strict single-Project SiteProfile v1, and checks an absent
Site output plus optional absent, symlink-free, mutually non-overlapping DVC
workspace and object roots outside the Project.

Execution reconstructs the supported plan, rechecks executable bytes before
every effect, preflights all destinations, creates only the approved paths, and
uses invoking-user-only modes `0600` for the Site file and `0700` for roots.
Durable delivery checkpoints and the immutable provisioning manifest support
exact same-key recovery and replay without merging or overwriting an occupied
Site profile. Verification performs no repair: it loads the selected file through
the production configuration parser and checks the manifest, exact bytes,
single matching Project section, non-secret provenance projection, executable
identity/executability, root separation, ownership, and permissions.

Focused WP5/onboarding/CLI verification passed with **97 tests**; the broader
configuration/bootstrap/schema slice passed with **226 tests**. A locked native-
DVC compatibility slice passed with **42 tests in 356.34s (0:05:56)**, including
the production isolated-workspace flow. The complete locked base profile passed
with **1380 tests and 62 expected native-DVC skips in 222.11s (0:03:42)**.
Repository-wide Ruff lint and format, generated-schema freshness, the offline
lock check, **204** repository-local Markdown links, and `git diff --check`
passed. Fresh DVC-free wheel and source archive installations exercised Site
preview, execution, replay, and verification while retaining all **94** schemas.
The wheel SHA-256 was
`84de428e11c60a184563a066b73c732ad23fe95073ef2a6d1ee372f5e7e72f50`; the
source archive SHA-256 was
`9e6dd32b23ff240b3325ba23d2357b6f436bb834c2235bc8595cacf7dbcc3272`.

The complete native-DVC profile, credentials, remote DVC storage, network data,
MCP, schedulers, accelerators, and hosted compatibility were not run. WP5 only
creates and verifies local trust bindings; backend-specific DVC/plugin/remote
admission remains with the affected DVC operation.

## WP6 verification record (2026-09-25)

WP6 implements exact local regular-file registration and reviewed-binding
materialization through the public application facade and installed CLI.
Registration previews and rechecks the source's no-follow file identity,
SHA-256, size, Project/backend selection, exact DVC executable, and Site-bound
local object remote. Execution initializes DVC when needed, confines the copy,
keeps the host-specific remote path in `.dvc/config.local`, creates the
standalone pointer and ignore rule through documented DVC commands, pushes the
object, and independently verifies the source, payload, pointer, and remote
bytes. It returns an exact content contract and proposed fragment without
editing or fabricating a scientific declaration.

Materialization resolves an exact member-owned v2 Study or Experiment binding,
rejects backend/locator disagreement and differing occupied targets, configures
only the Site-selected local remote, and delegates restoration plus independent
SHA-256/size verification to the existing DVC materializer. Durable provisioning
delivery provides exact same-key recovery and replay. The installed-command
acceptance initializes DVC, registers an external binary file without changing
it, commits only portable pointer/ignore/Spec state, clones with
`--no-hardlinks`, starts without payload or DVC cache, restores from the
disposable local remote, replays, and proves that differing target bytes are not
overwritten.

Focused onboarding/CLI/contract/schema verification passed with **271 tests**;
the focused native-DVC and regression slice passed with **66 tests and 1
expected skip**. The installed-command WP6 acceptance passed in **89.41s**. The
complete locked base profile passed with **1380 tests and 63 expected native-DVC
skips in 146.84s (0:02:26)**. The complete locked native-DVC profile passed with
**1443 tests in 1737.10s (0:28:57)**.

Repository-wide Ruff lint and format, generated-schema freshness, the offline
lock check, **206** repository-local Markdown links, and `git diff --check`
passed. The default-cache lock check initially failed before resolution because
`/home/gjb/.cache/uv` was not writable in the sandbox; the same offline check
passed with the task-specific writable cache. Network DVC remotes, credentials,
directories, pipeline lock mutation, URLs, MCP, schedulers, accelerators, fresh
wheel/source-archive installation, and hosted compatibility were not run. WP6
deliberately admits only a local regular-file and local filesystem-remote
profile; fresh artifact installs and the complete onboarding workflow remain
WP8 acceptance.

## WP7 verification record (2026-09-28)

WP7 implements `study add` and `experiment add` through the public application
facade and installed CLI. Preview reads one explicit absolute regular-file
source without following links, dispatches through the existing strict
versioned Study/Experiment models, validates Project/Study ancestry, planned
revision, claims, output owners and policy, and uses the same exact input
verification service and backend verifiers as Run planning. Only complete
version-two declarations with current exact bindings can produce an executable
plan. The approved plan pins source identity and bytes, Project and Study
identity, conventional destination, ordered effects, policy and diagnostics.

Execution reconstructs every pinned input, copies the reviewed UTF-8 TOML bytes
unchanged to an absent conventional path through no-follow repository I/O,
publishes the normal immutable provisioning manifest, and supports exact
same-key recovery/replay. It never edits occupied TOML, generates scientific
defaults, or performs Git operations. Deterministic initialization templates
remain intentionally invalid active specifications; strict extra-field
rejection exposes their unresolved placeholder marker as a typed diagnostic.

`project doctor` retains its stable ordered checklist. For a selected complete
Study and Experiment, its final execution finding now delegates to the
production `experiment plan` path after the independent schema, Git, DVC,
payload, environment, Site and owner checks pass. This keeps onboarding and
planning on one model-dispatch, exact-binding and admission path instead of
maintaining a second executable-readiness rule set.

Focused WP7/onboarding/CLI/package/schema verification passed with **292
tests**. A focused locked native-DVC/shared-verifier slice passed with **29
tests in 291.31s (0:04:51)**. The complete locked base profile passed with
**1385 tests and 63 expected native-DVC skips in 148.16s (0:02:28)**.
Repository-wide Ruff lint and format, all **94** generated public schemas,
offline lock freshness, **207** repository-local Markdown links, and
`git diff --check` passed. The complete native-DVC profile, network data,
credentials, alternate environment managers, MCP, schedulers, accelerators,
fresh wheel/source-archive installation, the complete installed onboarding
workflow, and hosted compatibility were not run; installed whole-workflow
acceptance remains WP8.

## WP8 verification record (2026-09-28)

WP8 adds a public standard-library acceptance driver and extends the existing
distribution checker so the exact same workflow runs through independent wheel
and source-archive installations outside the checkout. Each journey starts with
an absent Project, uses preview/approval execution for every onboarding
mutation, records the researcher's explicit portable execution-policy review,
prepares and verifies the locked environment and Site bindings, registers one
local input, installs the reviewed v2 Study/Experiment, reaches ready doctor and
planning gates, and completes a scientifically satisfied first Run. It then
clones only committed portable sources, prepares new local bindings, receives
the supplied offline object store, restores the input through `data
materialize`, and completes a distinct satisfied linked reproduction with its
exact comparison.

The acceptance driver imports no framework package code and issues no direct DVC
command. Git remains an explicit researcher action; the Site TOML is generated
by `site init`; the exact binding comes from `data register`; and both completed
checkouts are Git-clean with the same **19** tracked portable paths. The base
artifact environments contain no DVC. The first-run exercise exposed and fixed
two boundary defects: generated `.dvcignore` no longer hides declared DVC
outputs beneath `results/`, and DVC reconciliation admits only the already
declared `dvc.lock` and parameter-file differences between a new experiment
revision and its unchanged baseline workspace. Dedicated regression tests prove
that any other revision path remains a typed concurrent-change failure. The
[checkout-to-first-Run guide](../checkout-to-first-run.md) records the commands,
review/commit boundary, expected state ownership, outputs, prerequisites and
unsupported capabilities.

Focused Project/DVC reconciliation verification passed with **47 tests in
8.49s**, and the final-checkout installed onboarding e2e passed in **275.43s
(0:04:35)**. The complete locked base profile passed with **1387 tests and 64
expected optional-DVC skips in 152.09s (0:02:32)**. The complete locked native
DVC 3.67.1 profile passed with **1451 tests in 2159.24s (0:35:59)**. Both fresh
artifact installations retained all **94** public schemas and completed the
whole onboarding journey. The wheel SHA-256 was
`adaae32cfbb366f9b350f919f4007122665042b491f13ae3a6bfb9be181514de`; the
source archive SHA-256 was
`ea00bb0246ca57b1cf4683d24db33b85c363dd537e7d302e717fdc4ba0946244`.
Repository-wide Ruff lint and format over **240** files, schema freshness,
offline lock freshness, **215** repository-local Markdown links, and `git
diff --check` passed.

Network data/remotes, credentials, alternate environment managers, system
packages, containers, MPI/GPU runtimes, MCP, schedulers, publication, hosted
compatibility and automatic Git operations were not run and remain unsupported
by this local milestone closure.

## Risks and controls

| Risk | Control |
|---|---|
| “Turnkey” implies inferred science | Require complete researcher-authored claims, parameters, inputs, outputs, and checks before readiness |
| Initialization destroys an existing repository | Absent-path creation, exact path tokens, preview, and occupied-destination conflicts |
| Environment convenience executes arbitrary code | Closed `uv --locked` adapter, explicit tool identity, no Project install hooks or shell strings |
| Site generation leaks secrets or host paths into Git | Site stays outside Project, strict v1 fields only, ownership checks and documentation |
| Data registration changes bytes or loses provenance | Exact pre/post SHA-256 and size, regular files only, typed owner/locator binding |
| Framework duplicates DVC | Documented DVC CLI only; DVC retains pointer/cache/pipeline ownership |
| Generated templates masquerade as valid science | Blocking placeholders and strict validation before planning/execution |
| Acceptance passes only through fixtures | Installed empty-directory and fresh-clone subprocess workflows with a declared pre-test boundary |
| Onboarding hides Git review | Never auto-commit/push/reset; expose portable changes for ordinary researcher review |

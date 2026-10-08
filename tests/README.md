# Test layout

Tests are added with the implementation milestone they validate:

- `unit/` covers domain models, lifecycle rules, configuration, and validation;
- `contract/` covers adapter implementations against shared behavior;
- `integration/` covers real local tools such as Git and DVC;
- `e2e/` covers complete application and installed-CLI workflows through the
  tiny study; equivalent MCP acceptance remains deferred.

Unit, adapter-contract, and local end-to-end tests exist. The local tiny-study
test copies the Project, runs only inside that disposable copy, reloads exact
records after reconstructing the application boundary, and requires no DVC or
network. The offline DVC fixture integration test also exists: it creates a
fresh Git/DVC repository, cache, and local remote for each test and never runs
DVC against the source checkout. Repository-adapter planning tests also freeze
real DVC-backed Runs and reject changed bindings before mutation. Framework DVC
execution, recovery, two-Run comparison, and local protected retention are
integration-tested. The combined clean-Git-clone end-to-end acceptance matrix
now covers port materialization, passing/scientific-failing/process-failing
execution, timeout, cancellation, dirty/stale admission, input/output corruption,
cold graph reload, redelivery/conflict, comparison, retention, and recovery.

M4 WP3 adds `unit/test_m4_project_onboarding.py`. It covers deterministic exact
preview with no destination or bootstrap-state creation, absent/empty boundary
admission, occupied and nested-Project rejection, approved CLI execution,
immutable manifest publication, exact same-key replay, concurrent occupation,
strict rejection of the inactive Study/Experiment drafting aids, stable
eight-dimension readiness findings, and a byte-for-byte proof that doctor makes
no Project changes. `scripts/check_distribution.py` repeats initialization
preview, execution, replay, and doctor through fresh wheel and source-archive
installations with DVC absent.

M4 WP4 adds `unit/test_m4_environment_onboarding.py`. It covers mutation-free
preview, exact source/tool/interpreter identities, policy-derived offline mode,
the closed no-hook uv command, real uv 0.12.23 synchronization from the exact
lock and configured cache, approved execution, manifest/receipt publication,
same-key replay, read-only verification, installed-inventory and lock drift,
incompatible Python, unavailable cached packages, occupied destinations, tool
drift, and recovery after an injected partial uv failure.

M4 WP5 adds `unit/test_m4_site_onboarding.py`. It covers mutation-free Site
preview, strict TOML projection, exact executable fingerprints, private
symlink-free DVC roots, approved execution, durable-manifest verification,
same-key replay, production Site loading, and file/tool/permission drift. The
distribution smoke executes and verifies the installed Site command without DVC.

M4 WP6 adds `integration/test_m4_data_onboarding.py` plus the new DVC command
contract cases. The offline exact-version acceptance registers a researcher-
owned binary through preview/approval/replay, verifies standalone pointer and
local-remote ownership, installs the returned binding in a reviewed v2 Study,
commits only portable metadata, clones without hardlinks, and restores exact
bytes from an empty payload/cache state through `data materialize` without a
researcher-issued DVC command.

M4 WP8 adds `e2e/test_m4_onboarding_cli.py` and
`scripts/check_onboarding.py`. The standard-library driver begins with an absent
directory, uses only installed `agentic-researcher` processes for framework
operations, completes a satisfied Run, clones only portable Git state, prepares
new local environment/Site bindings, restores the exact input, and completes a
satisfied linked reproduction with comparison. `scripts/check_distribution.py`
runs the same journey for independent wheel and source-archive installations
while confirming that DVC remains absent from the base distribution.

M5 WP2 adds `skills/test_skill_validation.py` and
`contract/test_skill_cli_bindings.py`. They copy the canonical
`plan-experiment-run` package into a disposable skill root, validate names,
frontmatter, UI metadata, confined resources, executable declarations and
prohibited bindings, then run all six declared operations through the installed
CLI against a disposable Git Project and Site profile. Valid, invalid-spec,
unavailable-capability, and missing-information paths create no `.research/`,
`results/`, Run, attempt, evidence, or user-global skill/Site state.

M5 WP3 adds `contract/test_design_skill_cli_bindings.py` for the Study and
Experiment design packages. M5 WP4 adds
`contract/test_input_skill_cli_bindings.py` and
`integration/test_m5_input_skill_cli.py`. The base-profile cases resolve all
five input-preparation operations and reject links, directories, special files,
and missing DVC Site capability before mutation. The optional-DVC case proves
exact-plan approval, stale-source rejection, researcher-owned Spec installation,
checksum failure, fresh-clone restoration, and occupied-target preservation
through the skill's installed-CLI vectors.

M5 WP5 adds `contract/test_execution_comparison_skill_cli_bindings.py`. Its
installed-process scenarios preserve the synchronous execution boundary and
exercise satisfied execution/status, deterministic process failure, timeout,
observed foreground cancellation, scientific exit 10, absent execution
authority, exact comparison preview/publication/replay, successful
noncomparability reporting, and missing exact evidence. The tests distinguish
typed submission outcomes from durable attempt termination and never treat a
comparison as causal interpretation.

M5 WP6 adds `contract/test_reproduction_audit_skill_cli_bindings.py`. It proves
exact-source preview, distinct linked-Run creation, comparison, same-key replay,
scientifically unsatisfied reproduction, rejection of a process-failed source,
and a blocked code-identity change. The audit scenarios execute all six
read-only public bindings, report missing Study evidence and a mutated declared
input, preserve exact selection references, and create no synthesis or promotion
state. The existing application test supplies the bounded runtime-environment
change case that cannot be injected into a separate installed CLI process.

M5 WP7 adds `skills/test_tiny_study_skill_flow.py`. It drives every canonical
skill through the installed JSON CLI over one disposable tiny-study Project:
read-only design/planning and input-materialization preview, two exact Runs,
comparison preview/publication, linked reproduction, and a read-only provenance
audit. It separately proves invalid Experiment, unavailable capability,
process-failed Run, scientifically unsatisfied Run, and missing exact evidence
paths. The skill validator now also rejects escaped links in supporting
resources, executable shell fences, private imports, human-output parsing, and
undeclared JSON CLI examples. The bounded changed-environment reproduction
continues to be covered by `unit/test_m3_bootstrap.py`, where the runtime
identity can be injected deterministically.

Run the focused slice with:

```bash
uv run --isolated --locked --no-group dvc-test \
  python scripts/check_skills.py --root skills
uv run --isolated --locked --no-group dvc-test \
  pytest -q tests/skills tests/contract/test_skill_cli_bindings.py \
  tests/contract/test_design_skill_cli_bindings.py \
  tests/contract/test_input_skill_cli_bindings.py \
  tests/contract/test_execution_comparison_skill_cli_bindings.py \
  tests/contract/test_reproduction_audit_skill_cli_bindings.py
uv run --isolated --locked --group dvc-test \
  pytest -q tests/integration/test_m5_input_skill_cli.py
```

M3 WP6 adds `unit/test_m3_delivery.py` and the production-composition cases in
`unit/test_m3_bootstrap.py`. They cover atomic durable delivery ownership,
payload/digest integrity, independent-process same-key replay without extra
records, semantic conflict, scratch loss, completed replay after current-source
change, and pre-execution source drift. `unit/test_m3_discovery.py` covers
read-only previews, visible approval requirements, declared future effects, and
equal resolved scientific values with truthful configuration/override origins.

M3 WP7 adds `unit/test_m3_cli.py`, CLI boundary checks in
`unit/test_package_layout.py` and `unit/test_project_metadata.py`, production
facade coverage in `unit/test_m3_bootstrap.py`, and independent installed-command
coverage in `integration/test_m3_cli_subprocess.py`. These tests cover the full
accepted grammar, confined exact-reference inputs, strict TOML scalar overrides,
public-facade dispatch, source-trace rendering, stream/exit classification, and
single-document JSON results and parser errors. Clean wheel and source-archive
installation without DVC is recorded in the M3 WP7 verification record.

M3 WP8 extends `unit/test_m3_bootstrap.py` with installed-process preview,
satisfied/scientifically-unsatisfied/process-failed/timeout/cancelled outcomes,
current and exact status selection, cold-process replay, and unavailable-sandbox
admission. `unit/test_m3_cli.py` verifies the two-stage foreground SIGINT
contract. `integration/test_m3_bootstrap_dvc.py` executes an installed DVC
submission and status query through the isolated production workspace. Existing
orchestration tests continue to inject interrupted finalization/running-state
recovery and prove that reconciliation does not launch a second child.

M3 WP9 adds `unit/test_m3_comparison_delivery.py`, installed local comparison in
`unit/test_m3_bootstrap.py`, and installed DVC comparison in
`integration/test_m3_bootstrap_dvc.py`. They verify read-only preview, exact
selection and artifact validation, typed local native-query unavailability,
native DVC readiness, immutable Comparison publication, both successor
manifests, same-key replay/conflict, payload-integrity failure, and independence
from mutable workspace parameter values.

M3 WP10 extends the installed local and DVC production cases with `run
reproduce`. They verify a read-only exact-source preview, complete source graph,
payload and historical-Spec checks, a distinct immutable source-linked Run,
normal execution evidence, automatic source comparison, same-key replay and
changed-intent conflict, no source-record mutation, and no leaked DVC workspace.
Local cases also prove that missing historical Specs, unavailable input bytes,
prepared-code or Site-profile drift, and an unapproved runtime-environment
change fail before launch; the explicit environment opt-in records and compares
the changed identity.

M3 WP11-WP12 add installed local promotion and read-only Study-review coverage
in `unit/test_m3_bootstrap.py`, plus native DVC protection in
`integration/test_promotion.py`. They prove plan-bound approval, complete
execution-only protection, replay/recovery, visible negative science, and a
draft inventory that cannot create an accepted synthesis or complete a Study.

M3 WP13 adds `e2e/test_tiny_study_cli.py`. Starting from a provisioned disposable
Git clone whose copied Specs are upgraded to the v2 exact-input contract and
whose DVC input is materialized through the framework port, every researcher
step is an independent installed `agentic-researcher` process. The test covers
inspection, strict validation, source-traced planning, pre-effect invalid input,
preview, two parameterized Runs, replay, current/exact status, comparison,
linked reproduction, native promotion, evidence query, and draft review. It
issues no researcher DVC command and never restores/reset source files. This is
not checkout-to-run data-provisioning evidence. `unit/test_m3_cli.py`
independently covers every ADR error category and nonzero completed outcome in
both human and JSON stream modes.

Run the final installed researcher acceptance with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp13-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp13-dvc-site \
  uv run --isolated --locked --group dvc-test \
  pytest tests/e2e/test_tiny_study_cli.py -q
```

Build/install acceptance uses `scripts/check_distribution.py` as documented in
the root README. CI runs it for both the wheel and source archive in fresh
base-only environments, copies and validates the canonical skill bundle in a
disposable root, drives all eight skills through the bounded JSON flow, and
uploads the built artifacts.

Run the WP10 exact reproduction slice with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp10-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp10-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/unit/test_m3_bootstrap.py \
  tests/unit/test_m3_contracts.py \
  tests/unit/test_m3_cli.py \
  tests/unit/test_m3_exact_sources.py \
  tests/unit/test_run_orchestration.py \
  tests/unit/test_m3_comparison_delivery.py \
  tests/unit/test_run_comparison.py \
  tests/integration/test_m3_bootstrap_dvc.py -q
```

Run the WP9 exact public-comparison slice with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m3wp9-uv-cache \
  DVC_SITE_CACHE_DIR=/tmp/agentic-researcher-m3wp9-dvc-site \
  uv run --isolated --locked --group dvc-test pytest \
  tests/unit/test_m3_comparison_delivery.py \
  tests/unit/test_m3_bootstrap.py \
  tests/integration/test_m3_bootstrap_dvc.py \
  tests/integration/test_dvc_comparison.py -q
```

Run the local tiny-study acceptance slice with:

```bash
uv run --locked pytest tests/e2e/test_tiny_study_local.py -q
```

Run the DVC fixture acceptance slice with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/integration/test_dvc_fixture.py -q
```

Run the exact-attempt metrics/comparison acceptance slice with:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_queries.py tests/unit/test_run_comparison.py \
    tests/integration/test_dvc_comparison.py -q
```

Run the combined clean-clone matrix with:

```bash
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -v
```

See [the acceptance guide](../docs/dvc-acceptance.md) for complete checks,
ownership, and CI scope. Native cases skip in the base profile, but the explicit
DVC profile must run them. Every fixture asserts that the source example remains
byte-for-byte unchanged.

The comparison slice proves strict native projections, separately frozen
parameterized Runs, authoritative artifact observations, failed scientific acceptance,
missing revisions, rejected aliases, immutable successor manifests, and
restart-safe same-key publication. It does not itself prove protected retention.
The separate retention slice is:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/unit/test_dvc_retention_roots.py \
    tests/integration/test_dvc_retention.py -q
```

It proves exact caller authorization, complete native-file closure, immutable
ref/receipt readback, scientific failures independent of process success,
missing/corrupt objects, matching/conflicting/changed/removed refs, create-once
recovery, and fault boundaries. It does not prove remote durability, comparison
peer retention, or complete promotion.

## Implementation Milestone 2 DVC-adapter contract map

This zero-based implementation milestone corresponds to roadmap Milestone 3,
"DVC adapter." Work package 1 established the governing contract, work package
2 added lock-backed executable admission, and work package 3 added typed ports
and the bounded command boundary. Work package 4 added the offline Git/DVC
fixture and disposable local-remote builder. Work package 5 adds actual
repository/stage inspection, typed scalar mappings, exact planning identities,
and frozen-Run revalidation. Packages 6 through 8 add file materialization,
exact artifacts, synchronous execution/recovery, and native/framework
comparison. Package 9 adds the create-once local retention primitive and receipt.
Package 10 adds the clean-clone matrix and locked endpoint CI configuration.
Accepted ADR text or a globally
installed DVC executable alone is not implementation evidence. A destination
is `existing` when its named tests pass, `partial` when only an earlier
package's portion exists, and `planned` when all named destinations remain
reserved.

| DVC contract or roadmap exit evidence | Authoritative decisions | Test destination | Status |
|---|---|---|---|
| Base installation remains importable without DVC; exact 3.67.1 profile and admitted range agree | ADR 0008, ADR 0010 | `unit/test_project_metadata.py`, `unit/test_dvc_admission.py` | existing |
| Git-owned fixture metadata, DVC-owned input, disposable local-remote restore, and three distinct stage outcomes | ADR 0002, ADR 0003, ADR 0005 | `integration/test_dvc_fixture.py` | existing |
| Missing, malformed, modified, prerelease, below-range, and above-range executables fail before mutation | ADR 0007, ADR 0008 | `unit/test_dvc_admission.py` | existing |
| Every required operation is capability-probed through the accepted JSON or bounded-text surface | ADR 0003, ADR 0007, ADR 0008 | `unit/test_dvc_admission.py`, `contract/test_dvc_commands.py` | existing |
| DVC commands are adapter-built argument tuples with no shell, ambient fallback, or caller flags | ADR 0003, ADR 0006, ADR 0008 | `contract/test_dvc_commands.py`, `unit/test_package_layout.py` | existing |
| Queue, sweep, multi-target, recursive, pipeline, network, and destructive operations are unreachable | ADR 0003, ADR 0005, PLAN roadmap Milestone 3 | `contract/test_dvc_commands.py` | partial |
| One named or qualified concrete stage resolves without copying or rewriting its pipeline definition | ADR 0003, ADR 0006 | `contract/test_dvc_stage_binding.py`, `integration/test_dvc_repository.py` | existing |
| Every typed scalar override maps once to the selected stage's bounded parameter-dependency projection | ADR 0003, ADR 0009 | `unit/test_dvc_parameters.py`, `contract/test_dvc_stage_binding.py`, `integration/test_dvc_repository.py` | existing |
| Git/DVC root, baseline, dirty projection, pipeline, lock, parameter, tool, and input identities freeze exactly | ADR 0003, ADR 0004, ADR 0006, ADR 0008 | `contract/test_dvc_repository_state.py`, `unit/test_configuration_resolution.py`, `integration/test_dvc_repository.py` | existing |
| Clean and explicitly recorded dirty states are admitted while unrecorded or post-freeze drift is rejected | ADR 0003, ADR 0007, ADR 0008 | `contract/test_dvc_repository_state.py`, `integration/test_dvc_repository.py` | existing |
| Input materialization works from cache and a bound local test remote in a clean temporary checkout | ADR 0002, ADR 0006, ADR 0008 | `unit/test_dvc_data.py`, `integration/test_dvc_materialization.py`, `e2e/test_tiny_study_dvc.py` | existing |
| Materialized and produced artifacts retain one owner and pass independent exact-byte verification | ADR 0002, ADR 0004, ADR 0005 | `unit/test_dvc_data.py`, `integration/test_dvc_materialization.py`, `integration/test_dvc_execution.py` | existing |
| The tiny study runs through exactly one synchronous named `dvc exp run` invocation | ADR 0001, ADR 0003, ADR 0008 | `unit/test_dvc_executor.py`, `integration/test_dvc_execution.py`, `e2e/test_tiny_study_dvc.py` | existing |
| The full namespaced DVC revision and repository baseline link one finalized attempt to one immutable Run | ADR 0001, ADR 0003, ADR 0004 | `unit/test_dvc_executor.py`, `integration/test_dvc_execution.py`, `e2e/test_tiny_study_dvc.py` | existing |
| Process/DVC failure, timeout, cancellation, missing object, corruption, dirty state, and scientific failure remain distinct | ADR 0001, ADR 0003, ADR 0007 | `unit/test_dvc_executor.py`, `integration/test_dvc_execution.py`, `integration/test_dvc_materialization.py`, `integration/test_dvc_repository.py`, `e2e/test_tiny_study_dvc.py` | existing |
| Interrupted or redelivered execution reconciles its experiment inventory before any resubmission | ADR 0003, ADR 0004, ADR 0007 | `unit/test_dvc_executor.py`, `integration/test_dvc_execution.py`, `e2e/test_tiny_study_dvc.py` | existing |
| Metrics, plots, outputs, logs, and diagnostics resolve through exact owned artifacts rather than human DVC output | ADR 0002, ADR 0003, ADR 0004 | `unit/test_dvc_queries.py`, `integration/test_dvc_execution.py`, `integration/test_dvc_comparison.py` | existing |
| Two typed selections create two Runs and DVC revisions that produce one exact framework Comparison | ADR 0001, ADR 0003, ADR 0004 | `unit/test_run_comparison.py`, `integration/test_dvc_comparison.py`, `e2e/test_tiny_study_dvc.py` | existing |
| An exact authorized selection creates or reuses one immutable local retention branch and verifies its complete closure | ADR 0004, ADR 0005, ADR 0007 | `unit/test_dvc_retention_roots.py`, `integration/test_dvc_retention.py`, `e2e/test_tiny_study_dvc.py` | existing |
| A conflicting retention ref never force-updates; partial creation is reconciled and no remove/push/GC command is reachable | ADR 0005, ADR 0007 | `contract/test_dvc_commands.py`, `unit/test_dvc_retention_roots.py`, `integration/test_dvc_retention.py` | existing |
| Git owns source and DVC metadata, DVC owns declared payloads, and cache/runtime/materialized state stays ignored | ADR 0002, ADR 0005 | `integration/test_dvc_repository.py`, `e2e/test_tiny_study_dvc.py` | existing |

The roadmap exit criteria are exercised by the end-to-end destination and
backed by smaller contract/integration tests: named-stage execution by the
execution rows; attempt linkage by the namespaced-identity row; clean-checkout
materialization and verification by the artifact rows; two-Run comparison by
the comparison row; and distinct missing/incompatible/corrupt/dirty errors by
the admission and failure rows.

## Implementation Milestone 1 local-walking-skeleton contract map

This map traces roadmap Milestone 2, "local walking skeleton," to its accepted
decisions and test destinations. `existing` means the named contract is
implemented. `planned` means the destination is reserved for the remaining
delivery that introduces the runtime behavior; accepted ADR text alone is not
implementation evidence.

| M2 contract or exit evidence | Authoritative decisions | Test destination | Status |
|---|---|---|---|
| Structured attempt bindings, resource enforcement, process identity, and explicit child sandbox status | ADR 0003, ADR 0006, ADR 0008 | `unit/test_execution_attempts.py` | existing |
| Project-required executor capabilities and explicit durable generated-record owner | ADR 0002, ADR 0006 | `unit/test_project_spec.py` | existing |
| Transport-neutral stable errors, retry advice, and side-effect state | ADR 0007 | `unit/test_framework_errors.py` | existing |
| Typed Run request restricted to parameter, seed, and resource selection | ADR 0001, ADR 0003, ADR 0009 | `unit/test_run_request.py` | existing |
| Trusted executable bindings and stricter non-secret site constraints | ADR 0006, ADR 0009 | `unit/test_site_profile.py` | existing |
| Explicit selected or absent site-profile provenance on frozen Runs | ADR 0006, ADR 0009 | `unit/test_runs.py` | existing |
| Project discovery, strict TOML loading, layout agreement, and source-staleness detection | ADR 0004, ADR 0006, ADR 0009 | `unit/test_configuration_loading.py` | existing |
| Deterministic value resolution, exact origins, identity completion, and Run freezing | ADR 0001, ADR 0003, ADR 0008, ADR 0009 | `unit/test_configuration_resolution.py` | existing |
| Exact immutable repositories, attempt ordinals, journals, and operation idempotency | ADR 0002, ADR 0004, ADR 0007 | `unit/test_filesystem_repositories.py`, `unit/test_run_orchestration.py` | existing |
| Lexical and physical Project-path confinement with no symlink traversal | ADR 0006 | `unit/test_path_resolution.py` | existing |
| Shell-free argv execution, separate logs, timeout, cancellation, and failed-attempt preservation | ADR 0001, ADR 0003, ADR 0006, ADR 0007 | `unit/test_local_executor.py`, `unit/test_artifact_finalization.py` | existing |
| Atomic artifact registration, exact-byte hashing, read-back verification, and recoverable finalization | ADR 0002, ADR 0004, ADR 0006, ADR 0007 | `unit/test_artifact_finalization.py` | existing |
| All eight structured check kinds with pass, fail, and permitted unavailable findings | ADR 0001, ADR 0007 | `unit/test_validation_engine.py` | existing |
| Immutable finalized attempt, observations, ValidationResults, and graph-valid RunEvidenceManifest | ADR 0001, ADR 0002, ADR 0004 | `unit/test_run_orchestration.py` | existing |
| Passing, scientific-failing, process-failing, timeout, and cancellation outcomes remain distinct | ADR 0001, ADR 0007 | `e2e/test_tiny_study_local.py` | existing |
| Same-key redelivery cannot duplicate a Run, attempt, artifact, result, or manifest | ADR 0004, ADR 0007 | `unit/test_run_orchestration.py` | existing |

The completed local walking skeleton provides exact local repositories, anchored
no-follow path capabilities, deterministic artifact finalization, and a direct
argv process adapter. The executor rechecks a trusted program digest before
launch, uses fixed shell-free process options, filters the child environment,
closes separate binary logs on every path, and returns structured status,
timeout, cancellation, launch, process, resource-enforcement, and sandbox facts.
The validation engine reads exact authoritative artifact bytes, parses strict
UTF-8 I-JSON through top-level member selectors, and emits graph-valid
Observations and ValidationResults in frozen check order. The application
orchestrator persists policy admission before execution, advances append-only
Run lifecycles, seals every attempt, creates predecessor-linked evidence
manifests, and resumes checkpointed work without repeating a reconciled child.
The Git-owned tiny-study program exercises this path through copied Projects;
no public interface is claimed.

## Milestone 1 contract map

This map is the implementation checklist for the domain-model milestone. An
`existing` destination already contains relevant tests; a `planned` destination
is the file in which the contract will be established when that model is added.
ADR paragraph references are authoritative; the test destination makes their
implementation evidence discoverable.

| Contract | Authoritative decisions | Test destination | Status |
|---|---|---|---|
| `ProjectSpec` boundaries, storage ownership, resources, and approval declarations | ADR 0002, ADR 0005, ADR 0006 | `unit/test_project_spec.py` | existing |
| `StudySpec` claims, evidence plan, revisions, and experiment graph | ADR 0001, ADR 0004 | `unit/test_study_spec.py` | existing |
| `ExperimentSpec` design, execution form, outputs, and checks | ADR 0001, ADR 0003 | `unit/test_experiment_spec.py` | existing |
| `RunPlan` resolution and single-use freezing | ADR 0001, ADR 0003, ADR 0009 | `unit/test_runs.py` | existing |
| Immutable `Run` contract | ADR 0001, ADR 0003, ADR 0004 | `unit/test_runs.py` | existing |
| Append-only `ExecutionAttempt` history | ADR 0001, ADR 0004, ADR 0007 | `unit/test_execution_attempts.py` | existing |
| `ArtifactRef` metadata and one owning backend | ADR 0002, ADR 0004, ADR 0006 | `unit/test_evidence_records.py` | existing |
| Slug, UUIDv4, schema-version, and qualified-digest value types | ADR 0004 | `unit/test_identifiers.py` | existing |
| `ar-jcs-v1` canonical bytes and structured/raw digest separation | ADR 0004 fixtures | `unit/test_canonicalization.py` | existing |
| `SpecificationRef`, `RecordRef`, and specification-member references | ADR 0004 | `unit/test_references.py` | existing |
| `Observation` | ADR 0001, ADR 0004, ADR 0007 | `unit/test_evidence_records.py` | existing |
| `ValidationResult` and typed scientific findings | ADR 0001, ADR 0004, ADR 0007 | `unit/test_evidence_records.py` | existing |
| `Comparison` and comparability findings | ADR 0001, ADR 0004 | `unit/test_evidence_records.py` | existing |
| Immutable predecessor-linked `RunEvidenceManifest` | ADR 0002, ADR 0004, ADR 0005 | `unit/test_evidence_manifest.py` | existing |
| `StudySynthesis` claim dispositions and exact evidence | ADR 0001, ADR 0004, ADR 0005 | `unit/test_study_synthesis.py` | existing |
| Durable `PolicyDecision` | ADR 0004, ADR 0005, ADR 0007, ADR 0009 | `unit/test_policy_decision.py` | existing |
| Study and Run lifecycle projections | ADR 0001 | `unit/test_lifecycles.py` | existing |
| Complete generated-schema registry and freshness | `PLAN.md` Milestone 1 | `unit/test_schema_registry.py` | existing |
| Backend-independent domain import boundary | `PLAN.md` Milestone 1 | `unit/test_package_layout.py` | existing |
| Python, DVC, uv, and build compatibility declarations | ADR 0008, ADR 0010 | `unit/test_project_metadata.py` | existing |

### Invariant coverage

| Milestone 1 invariant | Test destination |
|---|---|
| Every Experiment belongs to exactly one Study | `unit/test_experiment_spec.py` |
| Every Run binds exact immutable specification revisions | `unit/test_references.py`, `unit/test_runs.py` |
| Every artifact has exactly one owning backend | `unit/test_project_spec.py`, `unit/test_evidence_records.py` |
| Every durable record reference carries kind, UUIDv4, schema version, `ar-jcs-v1`, and qualified digest | `unit/test_references.py` |
| Structured records match the canonical vectors and files hash exact octets | `unit/test_canonicalization.py` |
| A Run is immutable and does not accumulate evidence | `unit/test_runs.py`, `unit/test_evidence_manifest.py` |
| A Run evidence snapshot names one Run and finalized evidence only | `unit/test_evidence_manifest.py` |
| Study completion requires an accepted synthesis | `unit/test_lifecycles.py`, `unit/test_study_synthesis.py` |
| Attempt success does not imply Run verification | `unit/test_lifecycles.py` |
| Run verification does not imply Study completion | `unit/test_lifecycles.py` |
| Retry attempts retain the same frozen scientific inputs | `unit/test_execution_attempts.py`, `unit/test_references.py` |
| Study acceptance criteria cannot change without a new revision | `unit/test_study_spec.py`, future repository contract tests |
| Supported schema version 1 is explicit and unsupported versions fail at the versioned model boundary | current model test modules; `unit/test_schema_registry.py` for completeness |

## Shared deterministic values

`domain_test_values.py` is the source of valid, deterministic UUIDv4, slug, UTC
timestamp, and qualified SHA-256 examples. Existing RunPlan, Run,
ExecutionAttempt, and ArtifactRef fixtures use those UUIDs so later identifier
validation can be enabled without obscuring its behavior change with unrelated
test-data churn.

`conftest.py` exposes the values as the session-scoped `domain_test_values`
fixture. `unit/test_domain_test_values.py` verifies the examples themselves
using Python standard-library parsers, while `unit/test_identifiers.py` verifies
the production constraints independently.

## Identity and canonicalization foundations

`domain/identifiers.py` defines the production slug, UUIDv4, positive-revision,
schema-version, canonicalization-profile, and qualified SHA-256 types. Existing
Project, Study, Experiment, and named-member fields use the slug type; existing
generated RunPlan, Run, ExecutionAttempt, and ArtifactRef fields use the UUIDv4
type. `ProjectSpec.project_uid` and exact specification ancestry use that same
UUIDv4 namespace type.

`domain/canonicalization.py` is the single `ar-jcs-v1` implementation. It
materializes Pydantic defaults and nulls, projects supported domain values into
I-JSON, delegates number and Unicode serialization to `rfc8785`, and exposes
separate structured, raw-octet, and raw-file digest operations. The tests cover
every committed ADR fixture plus rejected naive timestamps, non-finite and
unsafe numbers, lone surrogates, unordered or unsupported values, and ambiguous
object keys. Exact-reference hashes use these canonical bytes rather than sorted
ordinary JSON.

## Exact-reference families

`domain/references.py` defines closed Project, Study, and Experiment
`SpecificationRef` variants, `RecordRef`, and typed named-member references.
RunPlan and Run bind the exact Project, Study, and Experiment revisions with
full ancestry; ExecutionAttempt binds an exact Run; and an attempt cannot
produce its own exact reference before reaching a terminal state. Legacy
`SpecificationReference` and `RunReference` imports remain aliases to the new
families rather than retaining their preliminary shapes.

`ArtifactRef.content_digest` identifies exact payload octets, while an
ArtifactRef `RecordRef` identifies the canonical metadata record. The required
single `owning_backend` remains structurally distinct from both identities.
`unit/test_references.py` covers digest sensitivity, incomplete ancestry,
aliases, bare member IDs, invalid owner/member combinations, unqualified
digests, non-UUID generated IDs, and terminal-only attempt citation.

## Atomic evidence records

`domain/evidence.py` defines immutable Observation, ValidationResult, and
Comparison records plus typed uncertainty, context, tolerance, compatibility,
changed-variable, and observed-difference values. ArtifactRef supports exact
supersession for transfers or corrected metadata. Pure validators resolve
exact references against supplied Runs, finalized attempts, artifacts, and
atomic evidence; they reject wrong-Run or wrong-member attribution, absent or
incompatible observation sources, undeclared checks, incomplete comparisons,
and cross-scope corrections. Collections retain their declared order, while
duplicate logical identities are rejected.

## Study and Run lifecycle projections

`domain/lifecycles.py` defines immutable, versioned Study and Run lifecycle
events plus pure projection and idempotent append operations. Histories start at
`DRAFT` or `FROZEN`, use consecutive event numbers, nondecreasing UTC times, and
unique idempotency keys, and reject every transition outside the ADR 0001 state
graphs. Study completion requires an exact StudySynthesis reference; Run
execution, exhausted failure, verification, and promotion transitions carry
their distinct exact evidence. This keeps process success separate from
validation, promotion, and Study completion.

## Schema-version entry points

Every public root has an explicit supported-version boundary. Most established
records currently accept only `schema_version = 1`; M3 additionally implements
v2 `StudySpec`, `ExperimentSpec`, `RunPlan`, and `Run` contracts while preserving
v1 decoding and canonical digests. New top-level generated records must declare
their supported versions deliberately and be registered in
`agentic_researcher.schema_registry`.
`unit/test_configuration_loading.py` additionally proves root-version dispatch
before a parsed source is interpreted as a specific domain model.

## Complete public schema registry

`unit/test_schema_registry.py` independently enumerates every implemented public
schema root, verifies that the registry contains each root exactly once in
stable filename order, and compares every committed file with current Pydantic
output. One valid deterministic value per root must round-trip through JSON and
reject unknown fields and unsupported schema versions. The module also exercises
the generator's non-mutating `--check` behavior for a complete directory and for
simultaneous missing, stale, and unregistered files. The exact-reference roots
are committed independently even though their variants also appear under other
schemas' `$defs`.

`unit/test_package_layout.py` parses every domain module and permits only Python
standard-library, Pydantic, RFC 8785, and intra-domain imports. This keeps MCP,
DVC, schedulers, subprocess execution, networking, and sibling implementation
layers outside the domain dependency boundary without importing those systems
in the test itself.

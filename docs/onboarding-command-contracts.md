# Researcher onboarding and provisioning command contracts

- Contract status: accepted by
  [ADR 0012](adr/0012-researcher-onboarding-and-provisioning.md)
- Implementation status: M4 WP3-WP7 Project, environment, Site, data, reviewed
  specification, and converged readiness operations implemented
- Date: 2026-09-28

This matrix covers [roadmap milestone 5](../PLAN.md), implemented through the
zero-based [M4 plan](implementation_plans/M4_PLAN.md). Onboarding operations are
application services first. The CLI is a thin parser/renderer, and the later MCP
surface must reuse the same requests, plans, policy checks, owners, recovery and
results.

## Invocation and lifecycle

The installed command remains `agentic-researcher` and preserves the existing
global-option order:

```text
agentic-researcher [--project <directory>] [--site-config <absolute-path>]
  [--json] <noun> <verb> ...
```

`project init` is the sole operation that does not discover an existing Project.
It uses `--destination`, resolved against the authorized invocation directory.
All other operations use the existing exact/nearest Project discovery rules.
`site init` writes an explicit absolute `--output`; `--site-config` selects an
existing profile for doctor, verify, data and later execution operations.

Read-only operations execute directly. A plan-bound mutation has two phases:

```text
# Read-only preview: emit one strict operation-specific plan document.
agentic-researcher --json ... --actor <actor> --preview > plan.json

# Execute exactly that plan after local review.
agentic-researcher --json ... --plan plan.json \
  --approve-plan sha256:<digest> \
  --actor <same-actor> --idempotency-key <caller-key>
```

The JSON preview document is itself the strict plan accepted by `--plan`; no
JSON extraction or private field is required. Human preview is informative but
cannot be used as an execution plan. Execution rejects an operation mismatch,
unknown field, wrong schema version, changed actor, wrong canonical digest,
stale identity, or plan produced for another Project/destination.

`data materialize` is the bounded exception: it supports `--preview` but executes
from its exact binding selectors without `--plan`/`--approve-plan`. It still
requires actor and idempotency key and may create only the one already-declared
payload.

## Command forms and selectors

WP2 may add convenience aliases only if they map without ambiguity to these
typed fields. The accepted public forms are:

```text
project init
  --destination <directory> --template local-dvc-v1
  --project-id <slug> --title <text> --owner <text>... --actor <actor> --preview
project init
  --plan <project-init-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>

project doctor
  [--study <slug>] [--experiment <slug>]

environment prepare
  --profile python-uv-v1 --uv <absolute-file> --python <absolute-file>
  --environment <project-relative-directory> --actor <actor> --preview
environment prepare
  --plan <environment-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>
environment verify
  --environment <project-relative-directory>

site init
  --output <absolute-file> --profile-id <slug>
  --executable <id>=<absolute-file>...
  [--allocation-root <absolute-directory>
   --object-remote-root <absolute-directory> --remote-name <slug>]
  --actor <actor> --preview
site init
  --plan <site-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>
site verify

data register
  --source <absolute-file> --target <project-relative-file>
  --backend <declared-backend-id>
  (--dataset <slug> --study <slug> |
   --input <slug> --study <slug> --experiment <slug>)
  [--dvc-metadata <project-relative-.dvc-or-lock-file>]
  --origin <text> [--license-access <text>] --actor <actor> --preview
data register
  --plan <data-registration-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>
data materialize
  (--dataset <slug> --study <slug> |
   --input <slug> --study <slug> --experiment <slug>)
  --actor <actor> --preview
data materialize
  (--dataset <slug> --study <slug> |
   --input <slug> --study <slug> --experiment <slug>)
  --actor <actor> --idempotency-key <key>

study add --source <complete-study-toml> --actor <actor> --preview
study add --plan <study-add-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>

experiment add --study <slug> --source <complete-experiment-toml>
  --actor <actor> --preview
experiment add --plan <experiment-add-plan.json> --approve-plan <digest>
  --actor <actor> --idempotency-key <key>
```

Repeatable `--owner` and `--executable` options preserve their order in caller
input but are normalized by stable identity in semantic intent. Duplicate owners
or executable IDs are invalid. `--executable` splits only on its first `=`; the
identifier and absolute path are validated separately. No operation accepts a
shell command, arbitrary DVC/uv arguments, environment-variable assignments,
glob, catch-all configuration override, or implicit current input file.

`--study` plus `--dataset` identifies an intended Study dataset during
registration and an exact current dataset binding during materialization.
`--study`, `--experiment`, and `--input` similarly identify an Experiment input.
Registration precedes installation of the completed bound v2 Spec, so its result
is an `InputContentContract` plus proposed TOML fragment, not a fabricated exact
`PortableInputBinding`. Materialization resolves the installed exact Spec and
constructs/verifies the full binding before effects. Exact-reference file
selectors may be added in WP2 using the same forms as the M3 command contracts;
they cannot fall back to current mutable source.

For a DVC backend, `--dvc-metadata` is required and must explicitly name the
pointer or lock file and selected payload relationship; the application never
guesses a `.dvc` suffix. It is invalid for a plain file backend. Backend kind and
capability come from Project declarations and admitted bindings, not this flag.

The initial `python-uv-v1` profile permits only the selected Project-relative
environment destination, a committed `pyproject.toml` and `uv.lock`, the exact
absolute `uv`/Python files, and the closed locked-sync arguments defined by the
profile. It accepts no package name, index URL, credential, upgrade flag, or
Project command hook from the CLI. The implemented projection disables default
dependency groups, Project installation, managed-Python downloads, and ambient
uv configuration. Project `network-access = deny` adds `--offline`; any other
network mode still comes from reviewed Project policy rather than a CLI escape
hatch.

## Public boundary model catalog

WP2 implements these strict, frozen, versioned public models and registers every
top-level request/result/manifest schema. Names are fixed here so adapters cannot
invent transport-specific payloads.

### Shared models

| Model | Contract |
|---|---|
| `ProvisioningInputIdentity` | Kind, logical owner/target, raw-octet SHA-256, size when applicable, and safe source token/reference |
| `ProvisioningToolIdentity` | Tool ID, exact absolute path held only in local plans/records, raw-file SHA-256, observed version and admitted compatibility |
| `ProvisioningEffect` | Ordered effect ID, ownership class, effect kind, logical target, required before-state, proposed after identity, and reversibility/recovery facts |
| `ProvisioningReadinessFinding` | Stable code, `ready`/`blocked`/`unsupported`, actionable message, and optional exact related reference |
| `ProvisioningPlanBase` | Schema version, operation, actor, Project/destination binding, typed semantic request, pinned inputs/tools/policy, ordered effects and readiness; it is the value covered by plan approval |
| `ProvisioningPlanDocument` | Strict transport document containing one operation-specific plan body, `canonicalization = "ar-jcs-v1"`, and `plan_digest` equal to the canonical digest of that body |
| `ProvisioningExecutionRequest` | Schema version, exact operation-specific plan, matching actor, caller idempotency key, and supplied approved digest |
| `ProvisioningManifest` | Immutable completed operational provenance defined by ADR 0012; never a Run evidence or retention record |
| `ProvisioningResultBase` | Operation, status, manifest reference, exact created/verified identities, effects, limitations, and remaining readiness findings |

`ProvisioningEffect.ownership` is closed to `portable-git`, `site-local`,
`environment-local`, `dvc-payload`, `dvc-local-state`, `generated-durable`, and
`transient`. Effect kinds are closed and versioned; the first schema includes
`create-file`, `create-directory`, `copy-payload`, `invoke-uv`, `invoke-dvc`,
`write-dvc-metadata`, `write-local-binding`, `publish-record`, and
`verify-existing`. A plan cannot smuggle an adapter command through an effect.

### Operation-specific models

| Operation | Preview request → exact plan | Execution/result or read-only result |
|---|---|---|
| `project.init` | `ProjectInitPreviewRequest` → `ProjectInitializationPlan` | `ProjectInitExecutionRequest` → `ProjectInitializationResult` |
| `project.doctor` | — | `ProjectDoctorRequest` → `ProjectReadinessReport` |
| `environment.prepare` | `EnvironmentPreparePreviewRequest` → `EnvironmentPreparationPlan` | `EnvironmentPrepareExecutionRequest` → `EnvironmentPreparationResult` |
| `environment.verify` | — | `EnvironmentVerifyRequest` → `EnvironmentVerificationReport` |
| `site.init` | `SiteInitPreviewRequest` → `SiteInitializationPlan` | `SiteInitExecutionRequest` → `SiteInitializationResult` |
| `site.verify` | — | `SiteVerifyRequest` → `SiteVerificationReport` |
| `data.register` | `DataRegisterPreviewRequest` → `DataRegistrationPlan` | `DataRegisterExecutionRequest` → `DataRegistrationResult` |
| `data.materialize` | `DataMaterializeRequest(preview=true)` → `DataMaterializationPlan` | `DataMaterializeRequest(preview=false)` → `DataMaterializationResult` |
| `study.add` | `StudyAddPreviewRequest` → `StudyInstallationPlan` | `StudyAddExecutionRequest` → `StudyInstallationResult` |
| `experiment.add` | `ExperimentAddPreviewRequest` → `ExperimentInstallationPlan` | `ExperimentAddExecutionRequest` → `ExperimentInstallationResult` |

Each operation-specific plan document contains a plan body extending
`ProvisioningPlanBase` with a complete typed proposed result: exact
source/generated bytes for file creation, expected schema/model projections,
environment/tool identities, Site projection, input content contract, or
conventional destination as applicable. `plan_digest` never covers itself.
Internal file handles, repository objects, subprocess objects, credentials,
caches and adapter instances never cross the boundary.

The `ProvisioningManifest` schema has these required top-level members:

```text
schema_version, id, operation, project_uid?, actor,
intent_digest, approved_plan_digest?, started_at, completed_at,
inputs, tools, effects, created_portable_paths, local_bindings,
generated_records_owner?, child_manifests, limitations
```

Every effect records its proposed identity and terminal observed identity/status.
The manifest omits secrets and is canonicalized with `ar-jcs-v1`. A
Project-scoped manifest may retain physical paths in its local durable owner but
public summaries and portable files expose only logical targets/binding IDs.

## Command/service matrix

All handlers dispatch through public application methods named by replacing the
dot with an underscore. `E` means applicable ADR 0007 error/exit semantics.

| CLI / stable operation | Service and typed input → result | Effects, preview, approval and replay | Completion semantics |
|---|---|---|---|
| `project init` / `project.init` | Initialization service; preview/execution models → plan/result | Preview assigns Project UID and emits complete bytes/effects without writes. Execution requires exact plan approval, creates only an absent/empty destination, journals in the user bootstrap owner, then publishes the manifest in the new generated owner. Same-key replay verifies every created byte. No Git/DVC invocation. | 0 completed/replayed; E for invalid template/input, occupied/nested destination, stale plan, policy, storage or integrity failure |
| `project doctor` / `project.doctor` | Readiness service; `ProjectDoctorRequest` → `ProjectReadinessReport` | Read-only inspection of schemas, Git/DVC metadata, specs, bindings, lock/environment, Site, owners and execution capability. Missing optional prerequisites are typed findings; no repair or reservation. | 0 when the requested inspection completes, including blocked/unsupported findings; E only when required discovery/access/integrity prevents the report |
| `environment prepare` / `environment.prepare` | Environment service; preview/execution models → plan/result | Preview pins lock/project/tool/interpreter bytes and closed `uv --locked` effects. Execution requires exact approval and never falls back, upgrades, runs a Project hook, or adopts a differing environment. Durable checkpoints surround tool invocation and verification. | 0 exact prepared/replayed; 3 stale pinned source, 4 occupied/drift conflict, 5 policy, 6 incompatible tool/runtime, 7 identity failure, 8 materialization/finalization, 9 admitted uv failure; E otherwise |
| `environment verify` / `environment.verify` | Environment query; request → `EnvironmentVerificationReport` | Read-only exact verification against lock, tool/interpreter and latest preparation manifest. It reports relevant/unknown environment facts and never repairs or syncs. | 0 exact verified; E for invalid source, missing/stale/incompatible/integrity failures |
| `site init` / `site.init` | Site provisioning service; preview/execution models → plan/result | Preview hashes explicit executable files, validates v1 projection and proposed non-overlapping roots/output. Execution requires exact approval, creates only absent roots/file, and never merges, writes secrets, or uses `PATH`. | 0 exact created/replayed; E for occupied output/root conflict, stale executable, unsafe path, unsupported v1 field, policy/storage/integrity failure |
| `site verify` / `site.verify` | Site query; request → `SiteVerificationReport` | Read-only bootstrap load, schema/projection/digest, executable and root recheck for the selected Project. It does not create missing roots or modify Site TOML. | 0 exact verified; E for malformed, missing, stale, unsafe, incompatible or integrity-invalid selected Site state |
| `data register` / `data.register` | Data registration service; preview/execution models → plan/result | Preview hashes the local source, pins intended member/target/backend/metadata and enumerates copy/DVC/local-binding effects. Execution requires exact approval, copies rather than moves, uses admitted DVC CLI, writes host remote only locally, verifies final bytes, and returns an exact `InputContentContract` plus proposed TOML fragment. | 0 registered/replayed; E for unsafe/occupied/stale source or target, invalid member intent, DVC capability/policy, checksum, subprocess, storage or finalization failure |
| `data materialize` / `data.materialize` | Existing materialization service through onboarding facade; `DataMaterializeRequest` → plan/result | Preview resolves/verifies the exact installed v2 binding without writes. Execution requires actor/key but no plan approval; authority is limited to exact restoration of the selected binding. Occupied equal bytes are verified replay; differing bytes conflict. | 0 materialized/already exact/replayed; E for missing/stale declaration, unavailable owner/DVC, occupied mismatch, corrupt object, invocation, storage or verification failure |
| `study add` / `study.add` | Specification installation service; preview/execution models → plan/result | Preview parses complete source, validates Project ancestry/relationships and pins exact bytes/destination. Execution requires exact approval and absent destination; it copies bytes unchanged and does not create scientific defaults or edit another file. | 0 installed/replayed; 2 invalid TOML/spec; E for source drift, occupied path, ancestry/policy, storage or read-back integrity failure |
| `experiment add` / `experiment.add` | Specification installation service; preview/execution models → plan/result | As `study.add`, additionally requires existing exact Study ancestry and validates the complete Experiment, member bindings, outputs and checks before creation. | 0 installed/replayed; 2 invalid TOML/spec; E for stale Study/source, occupied path, ancestry/policy, storage or read-back integrity failure |

## Ownership matrix

| State | Authoritative owner | Onboarding rule |
|---|---|---|
| `project.toml`, installed Study/Experiment TOML, `pyproject.toml`, `uv.lock`, DVC pipeline/lock/pointer metadata, `.dvcignore`, non-host `.dvc/config` | Git after researcher review/commit | Create only absent reviewed bytes; never auto-commit, reset, migrate or normalize |
| Original local input outside the Project | Researcher/external source | Read and verify only; never move, edit, delete or claim durability |
| Registered input payload and DVC object | Declared file/DVC artifact backend | Copy/import exact bytes; SHA-256 plus size is authoritative framework identity |
| `.dvc/config.local`, Site profile, executable paths, environment directory, package/DVC caches, workspace and object-remote roots | Site/local machine | Never commit; no credentials in v1; verify before each affected operation |
| Delivery descriptors, checkpoints and completed `ProvisioningManifest` | Bootstrap user-state owner for pre-Project init; configured Project generated owner thereafter | Durable recovery/audit state, but not scientific evidence or a retention root |
| `.research/` locks/work areas and execution allocations | Framework transient state | Rebuildable; never sole owner of completed operation provenance or payload identity |
| Run/attempt/evidence records and promoted closure | Existing ADR 0002/0005 owners | Onboarding cannot create scientific evidence except by handing an admitted Project to normal `run submit` |

## Preview, approval and replay invariants

- Preview performs bounded read-only inspection and hashing. It creates no
  directory, file, environment, cache, DVC config/object, descriptor, UUID beyond
  values returned in the plan, or authoritative record.
- A plan digest covers the complete typed plan body, including actor, Project/
  destination, generated Project UID, exact file bytes/digests, tool identities,
  policy projection, ordered effects, before-state requirements and limitations.
- Plan-bound execution accepts no independent semantic options other than actor,
  idempotency key and approved digest. Those must agree with the plan.
- Approval is required for Project, environment, Site, registration and portable
  Spec creation because those effects establish source/trust/tool boundaries.
- Exact data restoration is approval-free only because the installed immutable
  binding fully bounds its payload, target, owner and identity.
- Every effect is revalidated immediately before use. A changed source, tool,
  lock, Site, policy, owner, destination or Project identity makes the plan stale;
  execution does not recompute and continue.
- Same-key matching semantic intent loads the stored request/plan and reconciles
  checkpoints. It never re-resolves current sources into a new operation.
- Same key with different intent is `conflict.idempotency`. Same intent at a new
  key is a new requested operation and still cannot overwrite occupied state.
- Completed replay verifies exact result/manifests and affected authoritative
  bytes before returning success. Missing/corrupt provenance cannot authorize
  repeating external effects.

## Exit and stream semantics

The existing ADR 0007 mapping is unchanged:

| Exit | Onboarding meaning |
|---:|---|
| 0 | Completed read/preview/verification, mutation or exact replay; doctor may contain blocked findings |
| 2 | Malformed CLI/TOML/JSON, unknown field, unsupported schema, or invalid complete source document |
| 3 | Missing, ambiguous or stale selected Project, source, plan, lock, Spec or binding |
| 4 | Occupied destination, idempotency mismatch, concurrent drift or invalid operation precondition |
| 5 | Policy denial, missing required plan approval or disallowed effect |
| 6 | Missing/incompatible/unsupported uv, Python, DVC, backend, environment or Site capability |
| 7 | Checksum, executable, plan, manifest, payload or record integrity failure |
| 8 | Filesystem, package/data materialization, DVC persistence or finalization failure |
| 9 | Admitted uv/DVC subprocess invocation failed, timed out, was cancelled or was lost |
| 10 | Reserved for completed scientific assertions; onboarding does not emit it |
| 70 | Safely translated unexpected outer-boundary exception |

Human results go to stdout and safe diagnostics to stderr. `--json` emits exactly
one schema-valid public plan/result or `FrameworkError` on stdout for every
framework-controlled outcome. Native byte streams are bounded diagnostic
artifacts and cannot contaminate the JSON document. Commands never prompt, page,
open an editor, or require a terminal, so the same contract is usable in CI and
batch provisioning.

## Implementation gate

M4 WP2 implements the [public boundary models and shared recoverable delivery
semantics](onboarding-boundary-models.md). WP3 implements the `project init` and
`project doctor` parser, application, filesystem, bootstrap-state, rendering,
and installed-command paths described above. WP4 implements the
`environment prepare` and `environment verify` application, CLI, uv, receipt,
manifest, inventory, replay, and drift-detection paths. It does not initialize
Git or DVC or register data, install active scientific Specs, or provide a
checkout-to-first-run workflow. Site preparation and verification are implemented
by WP5; exact data operations are implemented by WP6 and reviewed specification
installation plus converged readiness by WP7. Installed whole-workflow
acceptance remains WP8.

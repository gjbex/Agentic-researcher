# ADR, intent, and implementation-plan alignment review

## Remediation follow-up (2026-10-05)

This worktree addresses the four findings below. Planning now records the
framework package version together with an exact installed source-tree digest,
the committed lock digest, the selected base dependency profile, and an exact
installed Python-distribution inventory. Both local and DVC planning freeze
those identities, and DVC submission compares the expanded frozen set again.

The CLI's outer unexpected-error boundary now reports `effect: unknown` for a
parsed mutating request with an idempotency key and includes that key plus the
operation required for reconciliation. Non-mutating and pre-parse failures
continue to report `effect: none`.

The researcher guide now requires review and a clean Git commit of installed
Study and Experiment declarations before DVC planning. Its plan-file examples
also use the required invocation-relative paths. The installed wheel acceptance
starts with absent declarations, installs all reviewed v2 Study/Experiment
files through the public preview/approval contract, and commits them before it
plans or submits the Run. Status summaries now describe M5 WP1–WP8 as locally
implemented while retaining the native-DVC full rerun and independent forward
evaluation as open closure evidence.

Validation for this remediation: focused unit tests (**48 passed**); full base
suite (**1438 passed, 65 skipped**); focused native-DVC repository and
end-to-end slice (**39 passed**); Ruff lint/format, schema freshness, and skill
validation; and isolated wheel skill acceptance with all eight packages. The
focused DVC slice does not substitute for the plan's full native-DVC rerun.

- Reviewed: 2026-10-05
- Checkout: `main` at `9dd76f6` (`Impelment work package 8 of milestone 5`)
- Scope: accepted ADRs 0001–0013, `INTENT.md`, `PLAN.md`, implementation plans M0–M5, representative source, tests, schemas, skills, and acceptance documentation
- Working tree at review start: clean; this review document is the only file added afterward
- Review type: read-only; follow-up repairs have not been applied

## Overall assessment

The project is broadly aligned with its architecture and milestone sequence. The main boundaries are visible in source and tests: domain and application code remain independent of DVC and subprocess execution, interfaces dispatch through application services, DVC uses a bounded CLI adapter, Runs and attempts remain distinct records, and process completion is kept separate from scientific acceptance. The M0–M4 plans report local completion with hosted compatibility limits, and the M5 plan correctly keeps guided skills in progress while later MCP, accepted synthesis, and autonomy work remains deferred.

The review found two implementation gaps against accepted provenance and error-semantics ADRs, one incomplete transition in the researcher walkthrough, and status text that still describes the early M5 planning stage. Run comparison and provenance operations also expose less evidence detail than the intent would ideally support; the skills disclose those limits rather than reconstructing hidden state.

## Findings

### Medium: Run provenance omits required control-plane environment identities

ADR 0008 requires DVC-backed Runs to record the framework version and source revision alongside the DVC toolchain. ADR 0010 additionally requires the control-plane lock digest and actual framework environment, including the selected groups and installed inventory or a reference to that inventory.

The DVC planning path records `agentic-researcher` as the hard-coded version `0.1.0`, along with DVC, Python, and selected runtime identities. The local path records `__version__` and the Python version. Neither planning path binds the control-plane source revision, `uv.lock` digest, selected framework dependency profile, or installed distribution inventory into the Run identities. Runs produced by different framework source or dependency environments can therefore have the same recorded control-plane identity.

Evidence: [DVC planning identity](../../src/agentic_researcher/adapters/dvc/planning.py#L320), [local planning identity](../../src/agentic_researcher/adapters/local/planning.py#L162), [ADR 0008](../adr/0008-python-and-dvc-compatibility.md#L266), and [ADR 0010](../adr/0010-dependency-management-and-locking.md#L449).

**Follow-up:** define a portable control-plane provenance record for installed and editable use, populate it during planning, and test that changing the source revision, lock, selected groups, or installed inventory changes the recorded identity. Preserve the existing explicit limitation for system libraries and other facts the framework cannot observe.

### Medium: unexpected CLI exceptions can report a false `effect: none`

The CLI's outer unexpected-exception handler returns `internal.unexpected` with `effect: "none"` for any uncaught exception. That is only valid when the framework has verified that no requested mutation occurred. ADR 0007 requires uncertain or partial effects after mutation to be represented as such with reconciliation details.

I exercised the CLI with an injected application that recorded a mutation and then raised `RuntimeError`. The process returned exit 70 and a JSON error with `effect: "none"`, no idempotency key, and no reconciliation operation. This confirms that an exception after a mutation can conceal uncertainty from a caller.

Evidence: [CLI exception handler](../../src/agentic_researcher/interfaces/cli/main.py#L93), [ADR 0007 effect semantics](../adr/0007-error-taxonomy-and-interface-semantics.md#L168), and the injected-failure probe described above.

**Follow-up:** make unexpected failures at mutating boundaries preserve operation context and report `unknown` (or `partial` where established) with the delivery key and a safe reconciliation operation. Retain `none` only where the boundary can establish that no effect occurred. Add a focused test for an exception raised after an observable effect.

### Medium: the guided DVC workflow omits the required Git review/commit step

The copyable workflow installs reviewed Study and Experiment files and then proceeds to plan and submit. It never asks the researcher to review and commit those source changes. For DVC-backed work, planning admits a clean baseline unless dirty execution is explicitly supported and enabled by Project policy. The documented sequence can therefore leave a new researcher at a dirty-repository failure immediately before execution.

The current WP8 distribution flow exercises only `project.inspect` for each design skill before planning an already prepared fixture; it does not test the documented Study/Experiment installation-to-DVC-execution transition.

Evidence: [guided workflow](../guided-skills.md#L97), [DVC dirty-state admission](../../src/agentic_researcher/adapters/dvc/planning.py#L200), and [distribution flow read steps](../../scripts/check_distribution.py#L317). The design skills themselves say Git review and commits remain researcher actions.

**Follow-up:** add an explicit Git review and commit checkpoint after source installation, explain that this creates the clean baseline used for DVC-backed Runs, and extend installed acceptance to cover the transition or clearly state the walk-through's preconditions.

### Low: project status summaries still describe M5 as contract-only

Several overview documents have not advanced with the implementation. `INTENT.md` says the first skill is implemented and the remaining seven plus cross-skill/distribution acceptance are pending. `docs/skill-contracts.md` still labels implementation status as WP1 plus the first WP2 package. `CONTRIBUTING.md` says the application API/CLI milestone is active. The current M5 plan records WP1–WP8 implementation and October 5 distribution acceptance evidence.

Evidence: [INTENT.md](../../INTENT.md#L71), [skill-contracts.md](../skill-contracts.md#L3), [CONTRIBUTING.md](../../CONTRIBUTING.md#L3), and [M5 plan](../implementation_plans/M5_PLAN.md#L1).

**Follow-up:** update those summaries to describe all eight implemented skills and keep the remaining M5 closure gates explicit. Record the base-suite result from this review in M5's verification record. Do not mark M5 complete until its native-DVC/full profile and other stated closure evidence are resolved or explicitly accepted as deferred.

## Capability limits to carry into future work

The public comparison result returns exact Comparison and successor-manifest references plus findings, but does not inline the changed-variable or observed-difference records. The provenance status surface likewise does not expose all frozen Run fields such as resolved parameter origins, seeds, environment, resources, outputs, and check bodies. The skills correctly mark these values “not exposed” and do not probe `.research/`, `results/`, caches, or private code. This is safe and honest behavior, but it limits direct scientific comparison and provenance audit. A later public typed query should be considered when those skills need to present these values to researchers.

## Milestone alignment

| Area | Review assessment |
|---|---|
| M0–M1: domain vocabulary, records, schemas, and local execution | Implemented and supported by current base tests and boundary checks |
| M2: DVC adapter | Local implementation and acceptance are recorded; native-DVC suite was not run in this review |
| M3–M4: application/CLI and onboarding | Plans record local acceptance with hosted compatibility limitations; findings above qualify full ADR alignment |
| M5: guided skills | All eight packages and WP1–WP8 are implemented; plan appropriately remains in progress pending closure evidence |
| MCP, accepted synthesis, autonomy | Deferred to later roadmap milestones; no premature capability claim found |

The current milestone sequence and capability boundaries in `PLAN.md` are consistent with the zero-based implementation-plan mapping. Native-DVC, hosted compatibility, remote services, schedulers, MCP parity, accepted synthesis, publication, and autonomy remain unverified, unsupported, or deferred as stated in the governing plans.

## Validation performed for this review

- Full base profile: **1,435 passed, 65 skipped in 278.80 seconds** using `env UV_CACHE_DIR=/tmp/agentic-researcher-alignment-uv-cache uv run --isolated --locked --no-group dvc-test pytest -q`. The skips are optional-DVC tests because the `dvc-test` group was not installed.
- Focused architecture/schema checks: **169 passed** (`tests/unit/test_package_layout.py` and `tests/unit/test_schema_registry.py`).
- Ruff lint passed; Ruff format reported **269 files already formatted**. The first sandboxed traversal encountered a transient missing `.aws` overlay path; the same read-only check passed outside the sandbox.
- Generated schemas were fresh; `scripts/check_skills.py --root skills` checked **8 packages**; offline lock check resolved **105 packages**; the Markdown checker resolved **261 repository-local links**; Actionlint and `git diff --check` passed.
- A read-only injected CLI failure probe reproduced the incorrect `effect: none` report described above.
- Not run: full DVC profile, hosted CI/compatibility matrix, fresh wheel/source-archive acceptance during this review, hosted-model or independent forward evaluation, and scientific integration workloads. M5's plan contains prior WP8 artifact-build and installed-acceptance evidence; this review did not repeat it.

The base suite supplies current full base-profile evidence beyond the earlier WP8 record, but it does not close M5 by itself. The DVC and supplementary evaluation gates remain open.

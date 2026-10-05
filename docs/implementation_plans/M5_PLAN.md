# Milestone 5 Implementation Plan: Guided Skills

- Status: in progress (WP1-WP8 implemented; full native-DVC rerun and supplementary forward evaluation pending)
- Prepared: 2026-09-28
- Updated: 2026-10-05 (WP8 clean-install acceptance and researcher guide)
- Roadmap correspondence: [PLAN.md](../../PLAN.md) Milestone 6,
  "guided skills"
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  [ADR 0013](../adr/0013-guided-skills-bindings-and-distribution.md), the
  [skill package and binding contracts](../skill-contracts.md), the
  [application command contracts](../application-command-contracts.md), and the
  [onboarding command contracts](../onboarding-command-contracts.md)
- Depends on: the locally completed
  [M4 researcher onboarding and provisioning plan](M4_PLAN.md)

## Outcome

Milestone 5 delivers the first eight researcher-facing skills over the proven
installed `agentic-researcher` CLI. The skills guide scientific design,
versioned-input preparation, planning, synchronous execution, comparison,
reproduction, and provenance review without moving schema, lifecycle, path,
policy, execution, or provenance enforcement out of application services.

The scientific workflow in each skill is transport-neutral. Its initial
executable binding invokes documented CLI operations with `--json`, consumes
one typed result or `FrameworkError`, and states the operation's effects,
approval requirements, and capability limits. Roadmap Milestone 7 can add MCP
bindings without rewriting the workflow or its interpretation guidance.

This milestone makes the existing local workflow easier for a researcher or
agent to use. It does not add application operations, infer missing scientific
claims, accept a Study synthesis, create background jobs, or automate approval.

## Numbering note

Implementation plans are zero-based. This `M5_PLAN.md` supplies roadmap
Milestone 6. The MCP interface is implementation M6 / roadmap Milestone 7,
study synthesis and advanced skills are M7 / roadmap Milestone 8, and bounded
autonomy is M8 / roadmap Milestone 9.

## Starting point

At the start of the milestone, the checkout already provided:

- a locally completed installed CLI and public application facade for Project
  inspection/readiness, Study and Experiment onboarding/validation/planning,
  local-data registration/materialization, synchronous Run submission/status,
  comparison, linked reproduction, local promotion, and draft-only Study
  review;
- strict public schemas and one-document JSON results for success, assertion
  outcomes, and stable framework errors;
- exact preview, approval, effect, idempotency, and recovery semantics for
  mutating operations;
- an installed empty-directory-to-first-Run and fresh-clone reproduction path;
- local and DVC tiny-study fixtures with process-failing, scientifically
  unsatisfied, unavailable-capability, and corrupt/missing-evidence cases; and
- an empty `skills/` source boundary whose README already required
  transport-neutral guidance and public-operation bindings.

At that point no researcher-facing skill package or skill
validation/evaluation harness was implemented. The Python wheel is the CLI
distribution; root-level `skills/` is the canonical skill-bundle source.

## Milestone boundaries

### In scope

- A versioned first-party skill-package and binding contract.
- Eight discoverable skill directories, each with a concise `SKILL.md`,
  discriminating metadata, and only the supporting references it needs.
- Transport-neutral scientific workflow text separated from the initial CLI
  invocation binding.
- Exact mappings from executable steps to stable application operations,
  public result/error schemas, effects, policy actions, approvals, and known
  capability limits.
- Structured-JSON CLI examples that match the installed command grammar and do
  not parse human-readable output.
- Repository-owned structural validation, command/binding contract tests, and
  bounded tiny-study scenario fixtures.
- Meaningful forward evaluations against success, failure, scientific
  non-acceptance, missing information, and unavailable capability cases.
- Clean-checkout skill-bundle acceptance against independently installed wheel
  and source-archive CLI environments.
- Researcher documentation for installing, selecting, and safely using the
  skills.

### Deferred

- MCP tools, resources, SDK dependencies, MCP-aware skill bindings, and
  CLI/MCP parity; these belong to implementation M6.
- Accepted `StudySynthesis`, claim dispositions, Study completion, and the
  `synthesize-study-evidence`, `validate-scientific-result`, and
  `package-research-evidence` skills; these belong to implementation M7.
- Background execution, durable job handles, cross-process cancellation,
  public retry commands, schedulers, workflow engines, and remote execution.
- Network/object-store inputs, credentials, arbitrary URL download, or direct
  DVC and shell access from skills.
- Autonomous experiment design, approval, criteria changes, publication,
  retention/deletion, and policy decisions.
- A general plugin marketplace, automatic installation into a user's global
  skill directory, or a second skill runtime owned by this project.
- Bundling duplicate skill sources inside the Python import package. The
  repository `skills/` tree remains canonical unless a later accepted decision
  changes the distribution boundary.

## Governing design rules

1. Skills guide; deterministic application services enforce. A skill never
   treats natural-language instructions as a substitute for schemas, policy,
   lifecycle, path confinement, approval, or provenance capture.
2. Scientific workflow and invocation binding are separate. Replacing a CLI
   binding with an equivalent MCP binding must not change the research
   questions, decision points, evidence requirements, or interpretation rules.
3. Every executable step names a stable dotted application operation and uses
   only documented public inputs and outputs. Private Python imports, adapter
   objects, generated-state probing, direct DVC commands, and arbitrary shell
   construction are forbidden.
4. CLI bindings request `--json` and consume one complete JSON document. They
   branch on typed fields, outcome/exit semantics, and error codes, never on
   human wording or stderr fragments.
5. A skill must distinguish structural validity, process completion,
   scientific acceptance, reproducibility, and accepted scientific conclusion.
   None may be inferred from another.
6. Mutating operations begin with their documented preview where available.
   A skill presents effects and missing approvals, stops for required researcher
   authorization, and never manufactures an actor, approval digest,
   idempotency key, scientific value, or evidence selection.
7. Design skills elicit and organize researcher decisions. They may draft
   human-authored TOML or Markdown for review, but cannot fabricate hypotheses,
   claims, parameter domains, expected outputs, tolerances, exclusions, or
   conclusions.
8. The execution skill is synchronous and local in this milestone. It may
   inspect finalized status after submission, but cannot promise background
   monitoring, cancellation/retry APIs, scheduler state, or a framework job ID.
9. Skill packages use progressive disclosure. `SKILL.md` contains selection,
   workflow, essential constraints, and routing; substantial command details or
   examples live in linked references. Add no empty or speculative resources.
10. Required acceptance is offline and bounded. It uses disposable Projects,
    local fixtures, installed distributions, and declared local DVC state; it
    neither depends on a hosted model API nor presents one model run as proof of
    universal behavior.

## Skill package and binding contract

The canonical source layout is:

```text
skills/
  README.md
  <skill-name>/
    SKILL.md
    agents/
      openai.yaml
    references/          # only when the skill needs supporting detail
      cli-binding.md
```

Every `SKILL.md` has valid YAML frontmatter with the folder name as `name` and a
description that identifies both when to use the skill and its nearest
important exclusion. First-party skills remain eligible for normal automatic
discovery. `agents/openai.yaml` supplies consistent user-facing display metadata
without weakening approval requirements.

For every CLI-bound operation, the skill or its linked binding reference states:

- the stable dotted operation and user-facing command;
- the purpose of the call within the scientific workflow;
- required selectors, reviewed files, exact references, and capabilities;
- an argument-vector pattern with `--json`, never a shell interpolation recipe;
- the public success/preview/result models and relevant `FrameworkError`
  categories;
- whether the call is read-only or mutating, which policy action applies, and
  whether preview, actor, idempotency key, or plan-digest approval is required;
- the meaningful exits, including invalid input, unavailable capability,
  process failure, and scientific non-acceptance; and
- the current limitations plus the stopping condition for missing information
  or authority.

The repository skill bundle and Python distribution remain separate artifacts.
Acceptance copies the canonical skill directories from a clean checkout into a
disposable skill root and runs their CLI scenarios against independent wheel and
source-archive installations. No test writes to a user's real skill directory.

## Initial skill and operation matrix

| Skill | Primary public operations | Milestone-specific boundary |
|---|---|---|
| `design-computational-study` | `project.inspect`, `project.doctor`, `study.add`, `study.validate`, `study.plan` | Elicit claims, assumptions, evidence requirements, stopping rules, and completion criteria; do not infer them or accept conclusions |
| `design-computational-experiment` | `project.inspect`, `experiment.add`, `experiment.validate`, `experiment.plan` | Elicit one test's hypothesis, variables, outputs, checks, and limits; do not convert a suggested draft into an approved design |
| `prepare-versioned-inputs` | `project.doctor`, `data.register`, `data.materialize`, `study.validate`, `experiment.validate` | Admit only the implemented local regular-file/local-filesystem-remote path; require preview and explicit approval for registration; never call DVC directly |
| `plan-experiment-run` | `project.inspect`, `project.doctor`, `study.validate`, `study.plan`, `experiment.validate`, `experiment.plan` | Report resolved values, exact identities, readiness gaps, effects, and approvals; do not freeze or submit during planning |
| `execute-and-monitor-experiment` | `experiment.plan`, `run.submit`, `run.status` | Synchronous submit and read-only status only; preserve process/scientific outcome distinction and stop when execution authority is absent |
| `compare-experiment-runs` | `run.status`, `run.compare` | Require exact evidence selections and comparability review; do not turn observed difference or agreement into causal interpretation |
| `reproduce-result` | `run.status`, `run.reproduce`, `run.compare` | Require an exact eligible source selection and record environmental change; do not call a bounded or failed reproduction exact |
| `audit-experiment-provenance` | `project.inspect`, `project.doctor`, `study.validate`, `experiment.validate`, `study.get`, `run.status` | Inventory mutable/missing inputs, defaults, seeds, environment and artifacts; report gaps without creating accepted synthesis or retention |

The matrix is a binding budget, not authority to invent missing CLI operations.
WP1 must reconcile any spelling or model mismatch against the accepted command
contracts before skill content is written.

## Target researcher flow

The end-to-end guided path is:

```text
design Study
  → validate and review Study plan
  → design one Experiment
  → register and bind one local input
  → validate and review the resolved Run plan
  → preview and synchronously submit
  → inspect the finalized Run and declared scientific checks
  → compare two exact evidence selections
  → reproduce one exact result and compare it with its source
  → audit remaining provenance and evidence limitations
```

At every arrow, the skill either invokes a documented operation, requests a
specific researcher decision, or stops with an explicit unsupported/missing
capability. Ordinary Git review and scientific source editing remain visible
researcher actions.

## Dependency-ordered work plan

### Work package 1: accept skill, binding, and distribution contracts

- Add an ADR defining transport-neutral workflow ownership, public-operation
  bindings, CLI fallback, future MCP substitution, approval boundaries, and the
  separate repository-skill/Python-distribution ownership model.
- Add a reviewed skill contract documenting required package files, metadata,
  progressive disclosure, executable-step declarations, and compatibility
  policy.
- Reconcile the initial operation matrix with both accepted command matrices,
  including exact model names, preview/effect semantics, and exit categories.
- Define skill and binding compatibility/versioning rules. A CLI operation or
  schema incompatibility must fail validation rather than silently fall back to
  human output or an internal API.
- Specify how a later MCP binding is selected when available without making MCP
  a dependency of this milestone.

Exit evidence: an accepted decision and contract assign one authoritative owner
for workflow text, CLI bindings, skill metadata, and distribution; every initial
skill operation resolves to an implemented public command and schema, with no
MCP, private-library, or direct-DVC dependency.

### Work package 2: build the validation harness and one planning vertical slice

- Add a repository-owned skill validator for names, frontmatter, metadata,
  linked-resource confinement, missing resources, scaffold placeholders, and
  prohibited executable bindings.
- Add contract tests that resolve documented operations against CLI help,
  accepted model/exit contracts, and one-document JSON behavior.
- Add disposable skill-root and Project fixtures; never read or write a user's
  installed skills, Site profile, cache, credentials, or generated evidence.
- Implement `plan-experiment-run` first as the walking skeleton. Keep its core
  decision workflow in `SKILL.md` and its concrete CLI examples in a focused
  binding reference.
- Exercise valid, invalid-specification, unavailable-capability, and missing-
  information planning scenarios without mutation.

Exit evidence: the first skill passes repository structural validation, its
documented commands execute against an independently installed CLI, JSON
results validate against public models, planning creates no authoritative
records, and injected unsupported cases stop with truthful guidance.

### Work package 3: implement Study and Experiment design skills

- Implement `design-computational-study` around explicit research questions,
  candidate claims, assumptions, evidence requirements, experiment
  relationships, stopping rules, and completion criteria.
- Implement `design-computational-experiment` around a single hypothesis,
  variables, parameter domains, inputs, outputs, declared checks, resource
  expectations, and interpretation limits.
- Reuse the existing onboarding starter and `study.add` / `experiment.add`
  preview-and-approval paths; do not introduce another template generator or
  lossless TOML editor.
- Test incomplete scientific intent, contradictory requirements, invalid
  references, occupied destinations, and researcher rejection of a draft.

Exit evidence: both skills produce reviewable, explicitly incomplete drafts
when decisions are missing; only researcher-completed strict documents reach
the existing add/validate/plan operations, and no skill presents structural
validity as scientific adequacy.

### Work package 4: implement versioned-input preparation

- Implement `prepare-versioned-inputs` for the admitted local regular-file and
  Site-selected local-filesystem-remote workflow only.
- Guide classification of raw/reference/processed/generated inputs and capture
  origin, license/access, checksum, size, owner, locator, and preprocessing
  limitations without fabricating unavailable metadata.
- Require `data.register` preview and exact plan approval before mutation; use
  `data.materialize` only for an already reviewed binding.
- Cover symlinks, directories, special files, stale source bytes, occupied
  targets, missing DVC, checksum mismatch, and fresh-clone restoration.

Exit evidence: the skill registers or restores the exact local input through
framework commands, never emits a direct DVC invocation, never edits an occupied
Spec, and reports unsupported remote/network/credential requirements before
mutation.

### Work package 5: implement synchronous execution and comparison

- Implement `execute-and-monitor-experiment` with an explicit
  validate/plan/preview/authorize/submit/inspect sequence.
- State before submission that the command blocks to a terminal result and that
  PID observation, CLI-process interruption, or a successful process exit is
  not a durable framework job or scientific acceptance.
- Implement `compare-experiment-runs` using two exact evidence selections,
  preview, comparability findings, and the existing immutable comparison path.
- Test process failure, timeout/observed cancellation, scientific exit 10,
  missing exact evidence, noncomparability, replay, and absent authority.

Exit evidence: the execution skill never promises deferred monitoring or
retry/cancel operations; the comparison skill names every relevant changed
dimension and interpretation limit; both consume typed results and preserve
the existing exit/effect semantics.

### Work package 6: implement reproduction and provenance audit

- Implement `reproduce-result` around an exact source Run/manifest/finalized-
  attempt selection, previewed requirements, explicit environment-change
  handling, a distinct linked Run, and comparison with the source.
- Implement `audit-experiment-provenance` as a read-only inventory of exact
  input identities, Spec references, parameters/default origins, seeds,
  environment/tool identity, artifact availability, declared checks, and
  evidence gaps.
- Keep audit findings distinct from accepted claim dispositions, promotion,
  deletion eligibility, and Study completion.
- Test exact, bounded/changed, scientifically unsatisfied, process-failed, and
  blocked reproduction plus missing/mutable provenance findings.

Exit evidence: reproduction terminology matches the typed result rather than
agent optimism, audit performs no authoritative mutation, and neither skill
creates accepted synthesis, retention, or publication state.

### Work package 7: prove cross-skill behavior and safety boundaries

- Run the complete target flow through the tiny-study fixtures using the
  canonical skills and independently installed CLI.
- Add scenario assertions over observable decisions and operations, not exact
  generated prose: selected operation, preview before mutation, approval stop,
  exact-reference preservation, outcome classification, and limitations.
- Include at least one intentionally invalid Experiment, one process failure,
  one scientifically unsatisfied Run, one unavailable capability, one stale or
  missing evidence reference, and one bounded reproduction.
- Add static checks for undocumented commands, direct `dvc` or arbitrary shell
  snippets, internal imports, human-output parsing, and links escaping the
  installed skill package.
- Perform recorded forward evaluations with an independent evaluator when one
  is available and authorized. Record prompt, skill revision, model/tool
  environment, observed operations, pass/fail invariants, and limitations;
  treat these as behavior evidence, not deterministic CI proof.

Exit evidence: all eight skills complete their supported tiny-study scenarios,
fail or stop safely in every negative scenario, and preserve the same scientific
workflow across binding-independent evaluation fixtures.

### Work package 8: close installation, documentation, and distribution evidence

- Document installation from the repository skill bundle, supported host/tool
  assumptions, automatic discovery, explicit invocation, CLI dependency, and
  removal/update boundaries.
- Provide one copyable guided walkthrough from Study design through provenance
  audit, with review/approval stops and expected JSON result shapes.
- Build wheel and source archive, install each outside the checkout, copy the
  canonical skills into a disposable skill root, and run the same bounded
  scenarios against both CLI installations.
- Verify that the skill bundle contains no generated Project state, secrets,
  host paths, caches, scientific results, or duplicate Python-package copy.
- Record focused and full test counts, skipped profiles/integrations, tool
  versions, distribution hashes, forward-evaluation context, and every
  unsupported capability.

Exit evidence: a clean-checkout researcher or agent can install the skill bundle
and use either Python distribution to complete the documented supported flow;
all copyable commands and links validate; no test helper, private API, direct DVC
command, hidden approval, or user-global mutation occurs after fixture setup.

## Verification strategy

Each work package runs its smallest structural, contract, and scenario tests
first. The repository-owned validator and tests must not require network access
or a hosted model. Expected focused commands, once their destinations exist,
are:

```bash
uv run --isolated --locked --no-group dvc-test \
  python scripts/check_skills.py --root skills
uv run --isolated --locked --no-group dvc-test \
  pytest -q tests/skills tests/contract/test_skill_cli_bindings.py
uv run --isolated --locked --group dvc-test \
  pytest -q tests/skills/test_tiny_study_skill_flow.py
```

The milestone closure gate is:

```bash
uv run --isolated --locked --no-group dvc-test pytest -q
uv run --isolated --locked --group dvc-test pytest -q
uv run --isolated --locked --no-group dvc-test ruff check .
uv run --isolated --locked --no-group dvc-test ruff format --check .
uv run --isolated --locked --no-group dvc-test python scripts/generate_schemas.py --check
uv run --isolated --locked --no-group dvc-test python scripts/check_markdown_links.py
uv lock --check --offline
git diff --check
```

WP8 additionally builds both distributions and runs the skill scenario checker
against clean installations outside the checkout. Extend the existing
distribution checker or add one narrowly scoped companion rather than
duplicating environment construction.

Structural validation proves package integrity and binding conformance; it does
not prove that natural-language guidance makes good scientific decisions.
Recorded forward evaluations supply supplementary behavior evidence, while
human review remains authoritative for scientific adequacy. MCP, schedulers,
network remotes, credentials, hosted-model availability, accepted synthesis,
publication, and autonomy are not part of local closure and must be recorded as
unrun or unsupported.

## Milestone acceptance checklist

- [x] The skill/binding/distribution ADR and package contract are accepted.
- [x] All eight initial skill packages have valid metadata, confined linked
  resources, and discriminating selection descriptions.
- [x] Every executable step maps to an implemented stable application operation
  and typed JSON result/error contract.
- [x] Scientific workflow text is separate from CLI binding details and can
  accept a later MCP binding without semantic rewrite.
- [x] No skill imports private code, invokes DVC directly, parses human output,
  probes generated state, or reimplements policy/lifecycle/provenance rules.
- [x] Design skills preserve researcher authorship and expose missing or
  conflicting scientific decisions.
- [x] Mutating workflows preview effects and stop for every required approval.
- [x] Execution, scientific acceptance, comparison, reproduction, provenance
  audit, and accepted conclusion remain distinct concepts.
- [x] The synchronous/local boundary and every deferred capability are explicit.
- [x] Success, structured failure, scientific non-acceptance, missing evidence,
  and unavailable-capability scenarios pass through installed CLI JSON.
- [x] Clean-checkout skill-bundle scenarios pass against wheel and source-
  archive installations without modifying a user's real skill directory.
- [ ] Base/DVC tests, schema/lock freshness, Ruff, links, distribution, diff,
  and supplementary forward-evaluation evidence are recorded with skips and
  unsupported integrations stated literally.

## Risks and controls

| Risk | Control |
|---|---|
| Skills become a second policy engine | Bind only documented operations; require previews/approvals; test that negative paths stop rather than bypass |
| CLI details contaminate scientific guidance | Separate workflow and binding references; assert operation-level parity fixtures for later MCP substitution |
| A skill fabricates scientific intent | Require explicit researcher decisions and visibly incomplete drafts; never default claims, checks, tolerances, exclusions, or conclusions |
| Human output becomes an accidental API | Require `--json`, one public document, typed field/error branching, and installed-process contract tests |
| “Monitor” implies unavailable async behavior | State synchronous submission before execution; forbid job, retry, cancel, queue, or scheduler claims |
| Direct DVC/shell advice bypasses confinement | Static command allowlist plus scenario tests using framework commands only |
| Skill validation checks wording rather than behavior | Assert observable operations, effects, stops, exact references, and outcome classifications rather than prose snapshots |
| Model-dependent evaluation becomes flaky CI | Keep deterministic structural/CLI scenarios as required CI; record bounded forward evaluations separately with environment and limitations |
| Skill and CLI releases drift | Version the binding contract, validate every operation against installed artifacts, and fail closed on incompatible schemas |
| Repository and wheel carry divergent skill copies | Keep root `skills/` canonical and separate from the Python import package; test clean-checkout bundle plus wheel/sdist CLI combinations |

## WP8 verification record (2026-10-05)

WP8 adds [the guided-skills installation and workflow guide](../guided-skills.md)
and extends `scripts/check_distribution.py` with a `--skills-root` acceptance
path. The guide documents the separate canonical bundle and installed-CLI
artifacts, host discovery and explicit `$skill-name` invocation, update/removal
boundaries, and a copyable Study-design-to-provenance-audit local workflow. It
names every preview/approval stop and the public JSON model expected at that
step; it does not turn a preview, exit code, process completion, comparison, or
reproduction into scientific acceptance.

For each isolated wheel or source-archive environment, the checker copies the
canonical bundle into a disposable root, requires exactly the eight approved
packages and their entrypoint/UI/binding resources, and rejects generated
state, results, caches, host paths, apparent secrets, non-source resources, or
a duplicate Python package. It starts with absent Study and Experiment
declarations, installs every reviewed v2 declaration through public
preview/approval calls, then checks, stages, and commits the resulting Git
source before planning. It next runs one bounded representative JSON operation
for every read-only skill, preview-plus-execution for each Run/comparison/
reproduction mutation, and read-only provenance status. The fixture creates its
own Git Project, Site binding, exact local input, selection files, and output
cleanup under the temporary root; it neither uses a user's skill root nor calls
DVC directly. The normal command still requires both artifact kinds;
`--single-artifact` exists only for focused per-artifact diagnosis.

`uv build` produced `agentic_researcher-0.1.0-py3-none-any.whl`
(`c8225ffe93eaa9a549f9d17fb008a1f80842571b94bb66b4879c7685e202a55d`) and
`agentic_researcher-0.1.0.tar.gz`
(`4916a4fe3ab1fbccc9accce27f706c5478e0a2f631cb9700ab02aaa862e31e6d`). Each
passed focused installed acceptance independently with 8 copied packages, 94
schemas, DVC absent, and bundle digest
`5ed2666173cf97748784210cde018b9d6599886986097202cd5f4bbf8d1e16e2`.
Repository skill validation checked **8** packages; the Markdown checker
resolved **260** links; Ruff lint passed and format verified **269** Python
files; and `git diff --check` was clean. The verification environment used uv
0.12.10, CPython 3.11.16, pytest 9.1.1, and Ruff 0.16.5.

Generated schemas and the offline lock check were fresh. The remediation
follow-up on 2026-10-05 completed the base-profile suite with **1438 passed,
65 skipped** in 291.48 seconds and ran the focused native-DVC
repository/identity slice (**39 passed** in 520.11 seconds). Hosted CI and a
hosted-model forward evaluation were not run. No independent evaluator was
available or authorized. MCP, schedulers, network remotes, credentials,
publication, accepted synthesis, and autonomy remain deferred/unsupported; the
local checker deliberately covers neither them nor user-global host behavior.

## WP1 verification record (2026-10-01)

WP1 adds accepted
[ADR 0013](../adr/0013-guided-skills-bindings-and-distribution.md) and the
normative [skill package and binding contracts](../skill-contracts.md). Together
they assign one canonical owner for transport-neutral workflow text, CLI binding
details, discovery/display metadata, runtime semantics, the repository skill
bundle, and the separate Python CLI distribution. They freeze the
`ar-skill-v1` package and `ar-cli-json-v1` compatibility profiles, exact
preview/approval stopping rules, fail-closed version handling, and the
conditions for later equivalent MCP selection without adding an MCP dependency.

The reconciled initial inventory contains **8** skill names and **15** distinct
stable operations. Every operation maps to an implemented installed
`agentic-researcher` noun/verb and committed public version-one request,
preview/result, and `FrameworkError` schema. The contract records the important
typed outcomes: validation exit 2, synchronous process exit 9, scientific
non-acceptance exit 10, successful blocked/readiness or noncomparability
findings, exact plan-digest approval for plan-bound onboarding, the bounded
`data.materialize` exception, and policy admission without fabricated authority
for Run operations.

The package deliberately adds no skill directory, validator, runtime command,
schema, Python-package copy, MCP tool, private-library binding, direct-DVC path,
or generated state. Those remain dependency-ordered WP2 through WP8 work.
Verification used the installed parser's top-level help plus all **15** admitted
command help paths. Repository Markdown links, diff hygiene, and the locked base
profile then passed with **1388 tests and 64 expected optional-DVC skips in
328.32s (0:05:28)**. The Markdown checker resolved **245** repository-local
links; Ruff lint passed and format verified **243** Python files; generated
schemas, the offline lock, and `git diff --check` were fresh/clean. The
verification environment used uv 0.12.10, CPython 3.11.16, pytest 9.1.1, and
Ruff 0.16.5.

The first isolated installed-help invocation did not reach the CLI because the
new task-specific uv cache lacked `pygments==2.21.0` and sandboxed DNS could not
resolve `files.pythonhosted.org`. Repeating the exact locked base-profile command
with approved dependency download populated the cache; the top-level and all 15
operation help paths then passed. This was environment bootstrap failure, not a
CLI or contract failure.

One final Markdown recheck briefly failed during repository traversal with
`FileNotFoundError` for the sandbox-injected `.aws` directory. The directory was
present on immediate inspection and the unchanged command then resolved all 245
links again; this was a transient sandbox filesystem race, not a broken link.

Native DVC scenarios, skill behavior scenarios, independent wheel/source skill
acceptance, MCP, hosted-model forward evaluation, network remotes, credentials,
schedulers, publication, accepted synthesis, and hosted compatibility are not
part of this contract-only package and were not run.

## WP2 verification record (2026-10-01)

WP2 adds the repository-owned `scripts/check_skills.py` validator and the first
canonical skill package, `plan-experiment-run`. The package keeps its
transport-neutral decision workflow in `SKILL.md`, display metadata in
`agents/openai.yaml`, and six installed-CLI operation declarations in
`references/cli-binding.md`. The validator checks package and frontmatter
names, compatibility metadata, quoted UI metadata, confined and present linked
resources, scaffold markers, declared public models and effects, literal JSON
argument vectors, and the prohibitions on shell/Python execution, direct DVC,
private imports, and generated-state probing.

The disposable acceptance fixtures copy the canonical package, construct and
commit a temporary Project, write only a temporary Site file, and replace the
inherited process environment with an explicit minimal allowlist plus isolated
XDG and Git configuration. This prevents the scenarios from reading a user's
installed skills, Site configuration, caches, credentials, or generated
evidence. All six declared commands resolve through the installed
`agentic-researcher` executable and produce one public-model JSON document.
The valid planning path, typed invalid-specification exit 2, typed unavailable-
capability exit 6, and missing-information preflight all passed without
creating `.research/`, `results/`, a Run, an ExecutionAttempt, or evidence.

The repository validator checked **1** package; the generic skill-package
validator also passed. The focused structural and CLI slice passed **15 tests
in 8.80s**. The complete locked base profile then passed **1403 tests with 64
expected optional-DVC skips in 166.94s (0:02:46)**. The Markdown checker
resolved **246** repository-local links; Ruff lint passed and format verified
**248** Python files; generated schemas, the offline lock, and
`git diff --check` were fresh/clean. The verification environment used uv
0.12.10, CPython 3.11.16, pytest 9.1.1, and Ruff 0.16.5.

The first isolated diagnostic invocation did not reach the CLI because its new
task-specific uv cache lacked `typing-extensions==4.16.0` and sandboxed DNS
could not resolve the package index. Repeating the same locked command with the
approved dependency download populated the cache; the diagnostic then returned
the expected typed `capability.unavailable` result without a Site binding. A
direct convenience invocation of the generic skill validator also met the
repository's unavailable pyenv `3.11` shim; running that validator with the
locked project interpreter passed. The Markdown checker briefly encountered
the sandbox-injected `.aws` directory disappearing during traversal; the
unchanged retry resolved all 246 links. These were environment bootstrap and
sandbox traversal failures, not product or contract failures.

The optional native-DVC profile was not run because WP2 adds only read-only
planning bindings and base-profile fixtures. Independent wheel/source-archive
skill acceptance, the remaining seven skills, hosted-model forward evaluation,
MCP, network remotes, credentials, schedulers, publication, accepted synthesis,
and hosted compatibility remain deferred and unrun.

## WP3 verification record (2026-10-03)

WP3 adds the canonical `design-computational-study` and
`design-computational-experiment` packages. Their transport-neutral workflows
elicit researcher-owned questions, claims, assumptions, evidence rules,
stopping/completion criteria, hypotheses, variables, parameter domains, exact
inputs, determinism, resources, outputs, validation checks, tolerances, and
interpretation limits. Missing, conflicting, or rejected choices remain visibly
incomplete and stop before installation; structural validity is never presented
as scientific adequacy.

The linked CLI bindings cover the accepted `project.inspect`,
`project.doctor`, `study.add`, `study.validate`, `study.plan`,
`experiment.add`, `experiment.validate`, and `experiment.plan` contracts.
Installation always begins with exact-source preview and stops for the
researcher's decision. Execution accepts only the complete preview document,
the same actor, a caller-owned idempotency key, and approval of the exact plan
digest. The skills neither add a template generator nor edit active TOML, and
ordinary Git review/commit remains an explicit researcher action.

Disposable installed-process scenarios prove valid Study and Experiment
preview, rejection/no-effect, missing-approval rejection, exact installation,
post-installation validation/planning, and occupied-destination blocking. They
also prove that an incomplete draft, a cyclic/contradictory Study, and an
Experiment with an unknown claim relationship return typed `input.invalid`
without installing bytes. All declared operation help paths and public
request/result/error schemas are checked against the installed CLI.

Both the repository `ar-skill-v1` validator and the generic Codex skill
validator accept the packages. The focused structural and installed-CLI slice
passed **19 tests in 58.68s**. The complete locked base profile passed **1407
tests with 64 expected optional-DVC skips in 669.50s (0:11:09)**. The Markdown
checker resolved **248** repository-local links;
Ruff lint passed and format verified **253** Python files; generated schemas,
the offline lock, repository skill validation, and `git diff --check` were
fresh/clean. The verification environment used uv 0.12.10, CPython 3.11.16,
pytest 9.1.1, and Ruff 0.16.5.

The first isolated validation did not reach the skill checker because the new
task-specific uv cache lacked `typing-inspection==0.4.4` and sandboxed DNS could
not resolve the package index. Repeating the same locked command with approved
dependency download populated the cache; validation then checked all three
packages. This was environment bootstrap failure, not a skill or test failure.

The optional native-DVC profile was not run because WP3 composes the existing
reviewed-specification paths and its bounded fixtures use exact local-file
bindings. Independent wheel/source-archive skill acceptance, the remaining five
skills, hosted-model forward evaluation, MCP, network remotes, credentials,
schedulers, publication, accepted synthesis, and hosted compatibility remain
deferred and unrun.

## WP4 verification record (2026-10-03)

WP4 adds the canonical `prepare-versioned-inputs` package for external local
regular files, filesystem-owned exact bindings, and the Site-selected local DVC
object-remote workflow. The transport-neutral workflow requires an explicit
raw/reference/processed/generated classification, origin, known license/access
conditions, ownership, and preprocessing limitations while leaving unavailable
metadata visibly unknown. SHA-256 and size come from exact-byte inspection,
never researcher or agent guesswork.

The installed CLI binding covers `project.doctor`, `study.validate`,
`experiment.validate`, `data.register`, and `data.materialize`. Registration
always previews and executes only the preserved plan with the same actor, a
caller-owned idempotency key, and approval of the exact plan digest.
Materialization is limited to an exact binding already installed in a reviewed
version-2 declaration. The skill presents the proposed TOML fragment but does
not edit an active Spec, invoke DVC directly, inspect generated state, use a
network remote, or acquire credentials.

Base-profile installed-process scenarios resolve all declared help paths and
public models/effects/approvals, reject symlinks, directories, and special
files, and report a missing DVC Site capability without creating the target or
generated state. The focused native-DVC scenario proves missing-approval and
stale-source rejection, exact registration with the external source unchanged,
no automatic Spec edit, explicit researcher installation and validation of the
returned fragment, checksum-failure handling, restoration into a fresh clone
with no payload or cache, and preservation of a differing occupied target.
Network and credential requirements are declared unsupported before mutation.

The repository validator checked **4** packages and the generic Codex skill
validator accepted the new package. The focused base slice passed **16 tests in
6.72s**; the focused native-DVC scenario passed **1 test in 95.64s** using DVC
3.67.1. The complete locked base profile passed **1413 tests with 65 expected
optional-DVC skips in 172.69s (0:02:52)**. The Markdown checker resolved **249**
repository-local links; Ruff lint passed and format verified **257** Python
files; generated schemas, the offline lock, and `git diff --check` were
fresh/clean.

The new task-specific uv caches initially lacked locked base and optional-DVC
artifacts; sandboxed DNS prevented their download. Repeating the same locked
commands with approved dependency access populated the caches. The Markdown
checker also encountered the sandbox overlay's transient `.aws` path twice;
the same check outside that overlay passed. These were environment bootstrap
and sandbox traversal failures, not product or contract failures.

Only the WP4 native-DVC scenario was run, not the complete optional-DVC suite.
Independent wheel/source-archive skill acceptance, the remaining four skills,
hosted-model forward evaluation, MCP, network remotes, credentials, schedulers,
publication, accepted synthesis, and hosted compatibility remain deferred and
unrun.

## WP5 verification record (2026-10-03)

WP5 adds the canonical `execute-and-monitor-experiment` and
`compare-experiment-runs` packages. The execution workflow binds the existing
`experiment.plan`, `run.submit`, and `run.status` operations into an explicit
plan/preview/authorize/submit/inspect sequence. It states before authorization
that submission blocks to a terminal result and that no durable background job,
scheduler handle, public retry, or cross-process cancellation operation exists.
It keeps process termination, frozen scientific checks, and accepted scientific
conclusions distinct.

The comparison workflow binds `run.status` and `run.compare` around two exact
Run/manifest/finalized-attempt selections. It preserves left/right order,
previews exact-evidence and compatibility findings before immutable publication,
and stops on noncomparability or missing evidence. Its review names scope,
parameters, seeds, inputs, code, dependencies, environment, determinism,
scientifically relevant resources, process/scientific outcome, observation
direction, and native-query availability while refusing causal or statistical
interpretation. Where the version-one result returns only an exact Comparison
reference rather than inline changed-variable or observed-difference records,
the skill reports the dimension as unexposed instead of probing generated state.

Installed-process scenarios validate all five declared binding uses and public
models/effects/approvals. They prove satisfied synchronous submission and
terminal status, deterministic nonzero process failure, timeout, observed
foreground cancellation, scientific-check exit 10, and policy-denied execution
with no Run mutation. Comparison scenarios prove preview before publication,
same-key replay, all returned compatibility dimensions, successful typed
noncomparability reporting without publication, and missing exact-manifest
rejection without effects. Durable test evidence distinguishes timeout,
cancellation, and exit-status termination; the skill itself truthfully retains
the public `invocation-unsuccessful` classification when the typed result does
not expose a more specific reason.

The repository validator checked **6** packages and the generic Codex skill
validator accepted both new packages. The focused structural and installed-CLI
slice passed **20 tests in 44.30s**. The complete locked base profile passed
**1423 tests with 65 expected optional-DVC skips in 222.99s (0:03:42)**. The
Markdown checker resolved **251** repository-local links; Ruff lint passed and
format verified **262** Python files; generated schemas, the offline lock, and
`git diff --check` were fresh/clean.

The new task-specific uv cache initially lacked locked artifacts and sandboxed
DNS prevented their download. Repeating the same locked command with approved
dependency access populated the cache; this was environment bootstrap failure,
not a product or contract failure. A final sandboxed Ruff format traversal also
saw the overlay's transient `.aws` path disappear after reporting all files
formatted; the unchanged check outside that overlay passed.

The optional native-DVC profile was not run because WP5's new bounded scenarios
exercise the admitted local synchronous executor and filesystem-owned exact
inputs. Independent wheel/source-archive skill acceptance, the remaining two
skills, hosted-model forward evaluation, MCP, schedulers, background jobs,
public retry/cross-process cancellation, publication, accepted synthesis, and
hosted compatibility remain deferred and unrun.

## WP6 verification record (2026-10-03)

WP6 adds the final two initial canonical packages, `reproduce-result` and
`audit-experiment-provenance`. The reproduction workflow binds source status,
previewed linked reproduction, and the separately authorized comparison budget
around one exact Run/finalized-attempt/manifest selection. It starts without an
environment-change override, requires a second preview and explicit researcher
decision for the bounded changed-environment path, and refuses to let that
override waive code, input, parameter, seed, dependency, Site, resource,
output, check, or execution changes. Its result vocabulary follows
`RunReproductionResult`: exact satisfied, bounded changed-environment,
scientifically unsatisfied, invocation-unsuccessful, or blocked. Only a
completed evaluable reproduction carries the service-created source comparison;
the skill does not publish a duplicate comparison automatically.

The provenance audit binds the six admitted read-only operations and separates
current Project/Site readiness from exact historical evidence. It inventories
current Spec references, exact evidence selections, projected Run lifecycle,
artifact and integrity findings, declared Study requirements, and missing or
mutable provenance. The version-one public results do not inline every frozen
Run field, so exact input values, parameter/default origins, seeds,
environment/dependency identities, resources, outputs, and check bodies are
reported as public-surface gaps owned by the exact Run reference. The skill
does not inspect generated records to fill those gaps and creates no accepted
synthesis, promotion, retention, deletion, publication, or completion state.

Installed-process scenarios validate all nine distinct declared binding uses
and their public models, effects, approvals, and help paths. They prove exact
reproduction preview, distinct linked-Run creation, source comparison, same-key
replay, scientific-check exit 10, rejection of a process-failed source, and a
blocked non-environment identity change. The audit scenario reports both
missing Study evidence and a mutated exact-file input while all six operations
leave generated state byte-for-byte unchanged. The focused WP6 slice also runs
the existing injected-runtime test, which proves blocked no-change preview and
explicit bounded environment-change opt-in without weakening other identity
checks.

The repository validator checked **8** packages and the generic Codex skill
validator accepted both new packages. The focused WP6 slice passed **16 tests
in 37.58s**; the complete eight-skill installed-CLI slice passed **40 tests in
99.08s (0:01:39)**. The complete locked base profile passed **1428 tests with
65 expected optional-DVC skips in 249.80s (0:04:09)**. The Markdown checker
resolved **253** repository-local links; Ruff lint passed and format verified
**267** Python files; generated schemas, the offline lock, and
`git diff --check` were fresh/clean.

The new task-specific uv cache initially lacked `packaging==26.3` and sandboxed
DNS prevented its download. Repeating the exact locked command with approved
dependency access populated the cache; this was environment bootstrap failure,
not a product or contract failure. A first offline-lock check also selected the
read-only default uv cache and failed before resolution; rerunning the unchanged
check with the task-specific writable cache resolved all 105 locked packages.

The optional native-DVC profile was not run because WP6 exercises the admitted
local executor and filesystem-owned exact evidence. Independent wheel/source-
archive skill acceptance, cross-skill WP7 evaluation, hosted-model forward
evaluation, MCP, network remotes, credentials, schedulers, background jobs,
publication, accepted synthesis, retention, and hosted compatibility remain
deferred and unrun.

## WP7 verification record (2026-10-05)

WP7 adds one installed-CLI tiny-study flow that invokes all eight canonical
skill packages through their declared literal JSON vectors. It checks observable
decisions and effects rather than generated prose: read-only Study/Experiment
design and planning, input materialization preview, two exact Run submissions,
comparison preview and publication, distinct linked reproduction, and a
read-only provenance audit. The audit leaves the generated-state snapshot
unchanged. Negative scenarios preserve the typed boundary for an invalid
Experiment, unavailable capability, process failure (exit 9), scientific
non-acceptance (exit 10), and missing exact evidence (exit 3 with no comparison
publication). The existing injected-runtime application scenario continues to
cover the bounded changed-environment reproduction case; a separate installed
process cannot safely inject that runtime identity.

`scripts/check_skills.py` now scans every Markdown/YAML resource in a package
for escaping links and validates JSON CLI examples in binding prose against the
skill's declared operations. It rejects executable shell fences, direct DVC,
private imports, human-output parsing, shell/DVC JSON vectors, and undeclared
commands. This makes the static checker cover the WP7 safety boundary without
turning natural-language wording into a behavioral oracle.

Focused verification passed the repository validator for **8** packages and
the structural safety suite (**15 passed**). The two tiny-study flow scenarios
passed separately: the all-eight-skill supported flow and the negative-path
matrix. Ruff lint passed; Ruff format verified **268** Python files; generated
schemas, offline lock freshness (**105** packages), Markdown links (**253**),
and `git diff --check` passed. The optional native-DVC profile, clean wheel and
source-archive acceptance, MCP, hosted-model forward evaluation, network
remotes, credentials, schedulers, publication, accepted synthesis, and hosted
compatibility were not run. The full locked base pytest profile was not
completed in the constrained interactive runner, so no full-suite count is
recorded for WP7.

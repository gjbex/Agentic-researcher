# Milestone 5 Implementation Plan: Guided Skills

- Status: planned
- Prepared: 2026-09-28
- Roadmap correspondence: [PLAN.md](../../PLAN.md) Milestone 6,
  "guided skills"
- Governing documents: [PLAN.md](../../PLAN.md), [INTENT.md](../../INTENT.md),
  the [accepted decisions](../adr/), the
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

The checkout already provides:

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
- an empty `skills/` source boundary whose README already requires
  transport-neutral guidance and public-operation bindings.

No researcher-facing skill package or skill validation/evaluation harness is
implemented yet. The Python wheel is the CLI distribution; root-level
`skills/` is the intended canonical skill-bundle source.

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

- [ ] The skill/binding/distribution ADR and package contract are accepted.
- [ ] All eight initial skill packages have valid metadata, confined linked
  resources, and discriminating selection descriptions.
- [ ] Every executable step maps to an implemented stable application operation
  and typed JSON result/error contract.
- [ ] Scientific workflow text is separate from CLI binding details and can
  accept a later MCP binding without semantic rewrite.
- [ ] No skill imports private code, invokes DVC directly, parses human output,
  probes generated state, or reimplements policy/lifecycle/provenance rules.
- [ ] Design skills preserve researcher authorship and expose missing or
  conflicting scientific decisions.
- [ ] Mutating workflows preview effects and stop for every required approval.
- [ ] Execution, scientific acceptance, comparison, reproduction, provenance
  audit, and accepted conclusion remain distinct concepts.
- [ ] The synchronous/local boundary and every deferred capability are explicit.
- [ ] Success, structured failure, scientific non-acceptance, missing evidence,
  and unavailable-capability scenarios pass through installed CLI JSON.
- [ ] Clean-checkout skill-bundle scenarios pass against wheel and source-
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


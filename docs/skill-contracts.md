# Guided skill package and binding contracts

- Contract status: accepted by
  [ADR 0013](adr/0013-guided-skills-bindings-and-distribution.md)
- Implementation status: M5 WP1 contract; WP2 validator and first
  `plan-experiment-run` package implemented
- Date: 2026-10-01
- Package contract: `ar-skill-v1`
- Initial binding contract: `ar-cli-json-v1`

This document defines the first-party researcher-skill package, binding, and
compatibility contract. The
[application command contracts](application-command-contracts.md) and
[onboarding command contracts](onboarding-command-contracts.md) remain
authoritative for application behavior. A skill binding maps those contracts;
it does not redefine them.

## Ownership and package layout

The canonical source is the repository-level `skills/` tree. For each initial
CLI-bound skill, the required package is:

```text
skills/<skill-name>/
  SKILL.md
  agents/
    openai.yaml
  references/
    cli-binding.md
```

Do not add per-skill README files, copied schemas, generated Project state,
scientific results, caches, credentials, host paths, or empty resource
directories. Add scripts, assets, or another reference only when an implemented
workflow needs them and the entrypoint routes to them.

Authoritative ownership is singular:

| Concern | Authoritative owner | Constraint |
|---|---|---|
| Scientific workflow, selection, decisions, interpretation, stops | `SKILL.md` body | Transport-neutral; names stable operations but contains no CLI/MCP mechanics |
| Discoverable name, description, contract identifiers | `SKILL.md` frontmatter | Folder and `name` agree; description says when to use the skill and its nearest important exclusion |
| Initial executable mapping | `references/cli-binding.md` | `ar-cli-json-v1`; public CLI, request/result schemas, effects, policy, approvals and exits only |
| Product display metadata and invocation policy | `agents/openai.yaml` | UI-only; agrees with frontmatter and does not weaken approvals |
| Runtime operation behavior | Accepted application/onboarding command contracts and public schemas | Skills cannot override or duplicate enforcement |
| Installable skill bundle | Root `skills/` at one Git revision/release | Copied as a separate artifact from a clean checkout |
| Installed command | Python wheel or source archive | Contains `agentic-researcher`; does not contain a duplicate skill tree |

The bundle and Python distribution are separate but compatible artifacts.
Acceptance copies the skill directories into a disposable skill root and runs
them against independent wheel and source-archive installations. No installer,
test, or example writes to a user's real skill directory.

## `SKILL.md` contract

YAML frontmatter must contain only supported skill metadata and, at minimum:

```yaml
---
name: <folder-name>
description: <discriminating selection description with a key exclusion>
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---
```

The body stays concise and owns:

- the outcome and the situations in which the skill applies;
- scientific questions and decisions the researcher must supply;
- the transport-neutral workflow expressed in stable dotted operations;
- distinctions among validity, readiness, process outcome, scientific
  acceptance, reproducibility, and accepted conclusion;
- stopping conditions for missing information, missing authority, incompatible
  binding, and unsupported capability; and
- explicit routing to `references/cli-binding.md` when an executable step is
  needed.

The body must not contain a shell command, direct DVC operation, private Python
import, generated-state inspection recipe, or copied transport schema. It may
show researcher-authored TOML or Markdown when that directly supports the
scientific workflow, but visibly incomplete drafts remain incomplete and
unapproved.

## `agents/openai.yaml` contract

The initial metadata file contains an `interface` mapping with quoted
`display_name`, `short_description`, and `default_prompt` strings. The default
prompt is one sentence that explicitly invokes `$<skill-name>`. The short
description is 25 to 64 characters and does not claim a capability outside the
skill boundary.

Normal automatic discovery remains enabled: `policy.allow_implicit_invocation`
is omitted or `true`. The initial file has no `dependencies.tools` entry because
M5 has no MCP dependency. Icons, brand fields, scripts, and assets are optional
only when real maintained resources exist; no placeholders are admitted.

UI metadata is not an authorization surface. It cannot say that a mutation is
automatic, approved, backgrounded, or exact when the workflow requires review
or the typed result reports another outcome.

## Progressive disclosure and references

`SKILL.md` carries the smallest complete scientific workflow. Concrete CLI
arguments, selectors, models, effects, exit handling, and examples live in
`references/cli-binding.md`. Every reference is linked from the entrypoint at
the point where it is needed.

Links and paths are relative, resolve after the individual skill directory is
copied, and remain within that directory. A skill cannot link to repository
source, another skill's private files, a user-global path, or generated Project
state for required runtime instructions. Links to public project documentation
may provide rationale, but the installed package must remain operational when
that documentation is not locally present.

## Executable-step declaration

Every operation used by a skill has one declaration in its CLI binding
reference. `cli-binding.md` begins with YAML frontmatter containing the binding
contract, matching skill name, preflight behavior, and ordered operation
declarations. The repository validator treats this metadata as the
machine-checkable projection of the reviewed prose; it is not a second runtime
API or permission manifest.

The binding preflight declares nonempty `required-context` plus
`missing-information: stop-before-invocation` and
`missing-authority: stop-before-mutation`. Each operation declaration contains
exactly `operation`, `command`, `purpose`, `required`, `argv`, `request-models`,
`result-models`, `error-model`, `effect`, `policy-action`, `approval`, `exits`,
`limitations`, and `stop-condition`. The declaration includes:

1. stable dotted operation and exact noun/verb command;
2. purpose within the scientific workflow;
3. required Project/Site selection, reviewed source or exact reference files,
   input selectors, and capabilities;
4. a literal argument-vector pattern containing global `--json` before the
   noun and verb;
5. public request, preview, result, and `FrameworkError` schema names;
6. read-only or mutating effect class, applicable policy action, and whether
   actor, idempotency key, exact plan, or plan-digest approval is required;
7. typed handling for success, invalid input, missing reference, conflict,
   policy/approval denial, unavailable capability, integrity/storage/process
   failure, and scientific non-acceptance where applicable; and
8. current limitations plus a concrete stop condition for missing information
   or authority.

Argument patterns are JSON arrays or equivalent literal vectors, for example:

```json
[
  "agentic-researcher",
  "--project",
  "<project-directory>",
  "--json",
  "study",
  "plan",
  "--study",
  "<study-slug>"
]
```

Placeholders denote separately typed arguments. They are not shell variables,
interpolation, quoting advice, or permission to construct a shell string. A
binding invokes the vector without a shell and consumes exactly one complete
JSON document from stdout. Diagnostics on stderr are never parsed as protocol
fields.

The validator rejects undocumented operations, model/effect/policy/approval
drift, direct DVC, executable shell or Python fences, shell syntax inside
vectors, private imports, generated-state probes, human-output bindings, and
missing public schemas. Scenario tests still have to execute the declared
vectors: structural validation alone does not prove runtime compatibility or
useful scientific guidance.

## Reconciled operation inventory

The eight initial skills may use only the following 15 operations. Public
schema filenames are the kebab-case version-one files under `schemas/`; the
class names below are the normative public model names.

| Stable operation / CLI | Public request to result models | Effect, policy and approval | Meaningful successful/nonasserting outcomes |
|---|---|---|---|
| `project.inspect` / `project inspect` | `ProjectInspectRequest` → `ProjectInspection` | Read-only; `inspect`; no actor, key or approval | Exit 0 can report unavailable execution readiness |
| `project.doctor` / `project doctor` | `ProjectDoctorRequest` → `ProjectReadinessReport` | Read-only diagnosis; no policy mutation or approval | Exit 0 can contain blocked or unsupported findings |
| `study.add` / `study add` | `StudyAddPreviewRequest` → `ProvisioningPlanDocument` containing `StudyInstallationPlan`; `StudyAddExecutionRequest` → `StudyInstallationResult` | Preview read-only; execution creates exact absent reviewed bytes; matching actor, caller key, exact plan and `plan_digest` approval required | Exit 0 preview/install/replay; exit 2 may be an invalid complete source report/error as defined by onboarding contracts |
| `study.validate` / `study validate` | `StudyValidateRequest` → `SpecificationValidationReport` | Read-only; `inspect`; no approval | Exit 0 valid; exit 2 is the typed invalid-target report |
| `study.plan` / `study plan` | `StudyPlanRequest` → `StudyPlanPreview` | Read-only; `plan`; no approval or reservation | Exit 0 can include design and readiness gaps |
| `study.get` / `study get` | `StudyGetRequest` → `StudyEvidenceView` | Read-only; `inspect`; no approval | Exit 0 can inventory failed or missing evidence |
| `experiment.add` / `experiment add` | `ExperimentAddPreviewRequest` → `ProvisioningPlanDocument` containing `ExperimentInstallationPlan`; `ExperimentAddExecutionRequest` → `ExperimentInstallationResult` | Preview read-only; execution creates exact absent reviewed bytes; matching actor, caller key, exact plan and `plan_digest` approval required | Exit 0 preview/install/replay; exit 2 for invalid complete source |
| `experiment.validate` / `experiment validate` | `ExperimentValidateRequest` → `SpecificationValidationReport` | Read-only; `inspect`; no approval | Exit 0 valid; exit 2 is the typed invalid-target report |
| `experiment.plan` / `experiment plan` | `ExperimentPlanRequest` → `RunPlanPreview` | Read-only; `plan`; no approval or frozen Run | Exit 0 can include capability/approval gaps |
| `data.register` / `data register` | `DataRegisterPreviewRequest` → `ProvisioningPlanDocument` containing `DataRegistrationPlan`; `DataRegisterExecutionRequest` → `DataRegistrationResult` | Preview hashes and plans only; execution mutates the declared local target/backend; matching actor, caller key, exact plan and `plan_digest` approval required | Exit 0 preview/register/replay |
| `data.materialize` / `data materialize` | `DataMaterializeRequest(preview=true)` → `ProvisioningPlanDocument` containing `DataMaterializationPlan`; `DataMaterializeRequest(preview=false)` → `DataMaterializationResult` | Preview read-only; execution restores one already-declared exact binding; actor and caller key required for execution, but no plan file/digest approval | Exit 0 preview/materialized/already exact/replay |
| `run.submit` / `run submit` | `RunSubmitIntent(preview=true)` → `RunPlanPreview`; `RunSubmitIntent(preview=false)` → `RunSubmissionResult` | Preview read-only under `plan`; execution under `execute` creates a Run, attempt and evidence; actor and caller key required; no plan-digest flag | Exit 0 satisfied; exit 9 process/invocation outcome; exit 10 completed checks unsatisfied |
| `run.status` / `run status` | `RunStatusRequest` → `RunStatusView` | Read-only; `inspect`; no approval or resubmission | Exit 0 includes failed, cancelled or lost states |
| `run.compare` / `run compare` | `RunCompareRequest(preview=true)` → `ComparisonPreview`; `RunCompareRequest(preview=false)` → `RunComparisonResult` | Preview read-only; execution writes comparison records under allowed `inspect` policy and writable-owner admission; actor and caller key required; no plan-digest flag | Exit 0 includes noncomparability findings and observed differences |
| `run.reproduce` / `run reproduce` | `RunReproduceRequest(preview=true)` → `ReproductionPreview`; `RunReproduceRequest(preview=false)` → `RunReproductionResult` | Preview read-only under `plan`; execution under `execute` creates a distinct linked Run and comparison; actor and caller key required; environment change needs explicit opt-in; no plan-digest flag | Exit 0 satisfied; exit 9 process/invocation outcome; exit 10 evaluated checks unsatisfied |

All framework-controlled error paths emit the public `FrameworkError` v1
document. The binding preserves the accepted exit taxonomy:

| Exit | Required interpretation |
|---:|---|
| 0 | Completed retrieval, preview, nonasserting result, replay, or satisfied synchronous execution; inspect typed findings before claiming readiness or comparability |
| 2 | Malformed input or completed structural validation of an invalid target; consume the operation-specific report when supplied |
| 3 | Missing, ambiguous, or stale required reference/source/plan/binding |
| 4 | Conflict, idempotency mismatch, concurrent drift, or invalid precondition |
| 5 | Policy denial, missing approval, or disallowed/over-limit effect |
| 6 | Missing, incompatible, or unsupported tool/backend/workspace/closure capability |
| 7 | Blocking schema, digest, record, executable, or payload integrity failure |
| 8 | Storage, materialization, persistence, or finalization failure |
| 9 | Synchronous invocation/process failure, timeout, observed cancellation, or loss; Run operations can return their typed result at this exit |
| 10 | Completed scientific or verification assertion with failed/unavailable required checks; not a framework crash and never emitted by onboarding |
| 70 | Safely translated unexpected outer-boundary exception |

### Selector and capability boundaries

- Current Study or Experiment selection is always Project-scoped. An
  Experiment slug carries a Study selector; an exact reference file is strict
  JSON and cannot fall back to current source.
- `study.add` and `experiment.add` consume complete researcher-reviewed UTF-8
  TOML from an absolute source path during preview, then execute only the exact
  reviewed plan at an absent conventional destination.
- Registration accepts one absolute no-follow regular file, one portable
  Project-relative target, one declared backend, and one intended Study dataset
  or Experiment input. Initial DVC handling is limited to the Site-selected
  local-filesystem remote path and explicit pointer/lock metadata.
- Materialization selects an already-installed exact binding. It cannot create
  or revise a scientific declaration and cannot overwrite differing bytes.
- Planning and submission use typed parameter, seed, and resource overrides.
  No operation accepts a shell string, raw environment assignment, arbitrary
  DVC/uv flag, or catch-all override mapping.
- `run.submit` is synchronous. A CLI PID, signal, or exit 0 is not a durable
  framework job or scientific acceptance. Background monitoring, public retry,
  cross-process cancellation, schedulers, and job handles are unavailable.
- Status accepts one Project-scoped Run UUID or exact Run reference, plus
  optional exact manifest and finalized-attempt references. Omission reports a
  current projection; it does not mean exact latest evidence.
- Comparison uses two explicit `EvidenceSelection` files with exact Run,
  manifest, and finalized-attempt references. Difference, agreement, and
  noncomparability are observations, not causal conclusions.
- Reproduction uses one exact eligible successful selection. The only initial
  identity-change opt-in is `--allow-environment-change`; a changed, bounded,
  failed, or scientifically unsatisfied result must not be called exact.

## Initial skill budget

| Skill | Admitted operations | Required boundary |
|---|---|---|
| `design-computational-study` | `project.inspect`, `project.doctor`, `study.add`, `study.validate`, `study.plan` | Elicit claims, assumptions, evidence requirements, stopping rules and completion criteria; do not infer them or accept conclusions |
| `design-computational-experiment` | `project.inspect`, `experiment.add`, `experiment.validate`, `experiment.plan` | Elicit one test's hypothesis, variables, outputs, checks and limits; do not present a draft as approved design |
| `prepare-versioned-inputs` | `project.doctor`, `data.register`, `data.materialize`, `study.validate`, `experiment.validate` | Use only admitted local regular files/local filesystem remotes; never call DVC directly |
| `plan-experiment-run` | `project.inspect`, `project.doctor`, `study.validate`, `study.plan`, `experiment.validate`, `experiment.plan` | Report resolved values, identities, gaps, effects and approvals; do not freeze or submit |
| `execute-and-monitor-experiment` | `experiment.plan`, `run.submit`, `run.status` | Synchronous local execution and read-only status only; do not promise a durable background job |
| `compare-experiment-runs` | `run.status`, `run.compare` | Preserve exact selections and comparability limits; do not infer causality |
| `reproduce-result` | `run.status`, `run.reproduce`, `run.compare` | Preserve exact source identity and report environmental change; do not overstate exactness |
| `audit-experiment-provenance` | `project.inspect`, `project.doctor`, `study.validate`, `experiment.validate`, `study.get`, `run.status` | Read-only inventory; no accepted synthesis, retention, publication or completion state |

This table is a maximum binding budget, not a requirement to invoke every
listed operation on every use and not authority to add another operation.

## Approval and stopping rules

- A skill never invents an actor, idempotency key, plan digest, exact reference,
  evidence selection, scientific value, or approval.
- Preview is neither approval nor a reservation. Present exact effects,
  readiness, limitations, and missing authority before asking the researcher to
  approve execution.
- Plan-bound onboarding execution uses the exact preview document, same actor,
  researcher-supplied caller key, and approval of that document's digest. Any
  changed input, tool, policy, destination, Project, or plan requires a new
  preview and review.
- For `data.materialize`, authority is bounded by the installed exact binding;
  the skill still stops for missing actor/key, absent capability, drift, or
  occupied differing bytes.
- Run execution stops on `policy.approval-required` or `policy.denied`; the
  skill cannot treat actor text as authentication or approval.
- A typed failure or nonzero outcome is handled once. Do not automatically
  repeat it through another transport, loosen selectors, choose another
  attempt, or substitute current source for an exact reference.

## Compatibility and versioning

A package declares `ar-skill-v1` and `ar-cli-json-v1` in `SKILL.md` metadata.
The compatible pair is proved, not assumed, by checking:

- folder/frontmatter name and required metadata;
- confined, present linked resources with no scaffold placeholders;
- each declared dotted operation against installed CLI help;
- global-option order and literal `--json` argument vectors;
- named public v1 request, plan, result, and `FrameworkError` schemas;
- effect, policy, approval, JSON-cardinality, and exit semantics against the
  accepted command contracts; and
- bounded scenarios through the independently installed CLI.

The bundle version is the repository release or exact Git revision from which
`skills/` was copied. The Python distribution has its own package version. A
release must record the tested bundle/distribution pair; neither artifact may
silently assume that equal-looking version text proves compatibility.

These changes are binding-contract breaking and require a new version or an
explicit migration: renaming/removing an operation; changing required selectors
or global option order; changing a schema version or field meaning; changing an
effect, policy action, approval rule, stdout cardinality, or exit meaning; or
removing a capability/limitation on which the workflow relies. Adding an unused
operation, optional metadata field, or separate skill can remain compatible.

An absent or incompatible command/schema fails before invocation as unavailable
capability. The skill must not parse human output, call an internal Python API,
drop an unknown field, guess a renamed field, or invoke DVC directly as a
fallback.

## Future MCP binding selection

M5 ships no MCP dependency or binding. A later `references/mcp-binding.md` can
be selected only after validation proves that a tool maps the same stable
operation and public schema versions and preserves selectors, effects, policy,
approvals, exact references, exits, and stopping behavior.

Selection happens before the operation. Prefer a compatible typed MCP binding
when one is installed; otherwise use the compatible CLI binding. Do not switch
transport in response to a framework error or nonzero result. If availability
changes before a plan-bound mutation, revalidate the binding and repeat preview
and approval whenever the exact plan could change. Adding MCP changes the
binding reference and product dependency metadata, not the scientific workflow
in `SKILL.md`.

## M5 WP1 reconciliation evidence

The inventory above resolves every operation in the initial eight-skill matrix
to an implemented installed command, a stable dotted application operation,
and committed public v1 schemas. It deliberately excludes `run.promote`,
`study.synthesize`, environment/Site initialization, Project initialization,
MCP, private library entry points, and direct DVC because none belongs to the
initial skill budget.

WP1 established the contracts. WP2 implements the repository validator, the
first `plan-experiment-run` package, and its deterministic scenario tests. The
remaining seven skills, independent forward evaluations, and clean-install
distribution acceptance remain dependency-ordered work for M5 WP3 through WP8.

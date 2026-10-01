# ADR 0013: Guided skills, public bindings, and distribution ownership

- Status: accepted
- Date: 2026-10-01
- Scope: implementation M5 / roadmap milestone 6, guided skills

## Context

The completed M3 and M4 milestones expose a locally verified installed
`agentic-researcher` CLI for Project inspection and readiness, reviewed Study
and Experiment onboarding, exact local-data handling, planning, synchronous
execution, status, comparison, linked reproduction, promotion, and draft-only
Study review. Those operations already own strict request/result schemas,
policy and approval checks, path confinement, lifecycle transitions, durable
delivery, exact references, and provenance capture.

Roadmap milestone 6 adds researcher-facing skills over that surface. A skill
must help a researcher make and review scientific decisions without becoming a
second implementation of the application. It must also survive the later
addition of MCP without embedding CLI mechanics in the scientific workflow or
creating a second set of operation semantics.

This creates four ownership questions:

- where transport-neutral workflow text and transport-specific bindings live;
- which public operation and schema contracts a binding may use;
- where discovery metadata and the installable skill bundle are versioned; and
- how approval, compatibility, and transport selection fail safely.

The Python wheel and source archive currently distribute the installed CLI.
The repository-level `skills/` tree is intentionally a separate canonical
source boundary. Copying skill content into the Python import package would
create two independently drifting owners without improving the local workflow.

## Decision

### Keep workflow ownership transport-neutral

Each first-party skill is rooted at `skills/<skill-name>/`. Its `SKILL.md` is
the authoritative owner of selection guidance, the scientific workflow,
decision points, interpretation rules, stopping conditions, and capability
limits. It names stable dotted application operations but does not contain
transport selection logic, shell recipes, private imports, DVC commands, or
copies of application validation and policy rules.

Substantial transport detail lives in a linked binding reference. For the
initial milestone, `references/cli-binding.md` is the authoritative owner of
the skill's concrete argument-vector patterns and typed JSON contracts. The
binding may only compose operations accepted by the
[application command contracts](../application-command-contracts.md) and the
[onboarding command contracts](../onboarding-command-contracts.md). It cannot
invent a command, selector, implicit default, error category, effect, or
approval path.

The normative [skill package and binding contract](../skill-contracts.md)
defines required files, metadata, executable-step declarations, compatibility,
and the reconciled initial operation inventory. Application command contracts
remain authoritative for runtime behavior when wording overlaps.

### Keep metadata and distribution ownership singular

`SKILL.md` YAML frontmatter owns the discoverable skill name, selection
description, and skill/binding contract identifiers. The folder name and
frontmatter `name` must agree. `agents/openai.yaml` owns only product-facing
display metadata and invocation policy; it must remain semantically consistent
with the frontmatter and workflow. Initial first-party skills allow normal
implicit discovery and declare no MCP dependency.

The root `skills/` tree is the only canonical skill-bundle source. It is
versioned by the repository revision or release that contains it. The Python
wheel and source archive own the CLI distribution and do not contain a second
copy of the skill directories. Acceptance pairs a skill bundle copied from a
clean checkout with independently installed wheel and source-archive CLIs in
disposable locations. Installation and tests never mutate a user's actual
global skill directory.

### Bind only public typed operations

Every executable step declares one stable dotted operation, its purpose,
required selectors and capabilities, a literal argument-vector pattern with
global `--json`, public request and result schema names, effect class, applicable
policy action, approval inputs, meaningful exits, and stopping conditions.
Bindings consume exactly one complete JSON document from stdout. They branch on
typed fields, schema versions, exit meaning, and `FrameworkError.code`, never
on human wording or stderr fragments.

The initial binding profile is `ar-cli-json-v1`. It admits only the 15
implemented operations reconciled in the skill contract. It permits no private
Python API, adapter object, generated-state probe, direct DVC or shell command,
or human-output fallback.

Structural validity, process completion, scientific acceptance, exact or
bounded reproduction, and an accepted scientific conclusion remain distinct.
In particular, exit 10 is a completed scientific or verification assertion
that was not satisfied, while a blocked or unavailable operation is a typed
framework error. Readiness gaps and noncomparability findings can be successful
read-only results.

### Preserve researcher authority at every effect boundary

Skills may elicit and organize research decisions and may draft TOML or
Markdown for review. They do not fabricate hypotheses, claims, parameter
domains, checks, tolerances, exclusions, actor identities, idempotency keys,
approval digests, evidence selections, or conclusions.

Read-only planning and inspection can proceed under their documented `inspect`
or `plan` action. A mutation must first use its documented preview when one is
available, show the typed effects and missing approvals, and stop for the
researcher's decision. Plan-bound onboarding execution requires the exact
reviewed `ProvisioningPlanDocument`, matching actor, caller-owned idempotency
key, and its `plan_digest`. `data.materialize` retains its bounded exact-binding
exception. Run submission, comparison, and reproduction retain their existing
policy and durable-delivery contracts; the absence of a CLI plan-digest flag is
not permission for a skill to bypass policy admission.

After an invocation returns any typed error or nonzero scientific/process
outcome, a skill reports that result and follows its documented stopping or
recovery condition. It does not retry through another transport, relax an
identity, or manufacture authority.

### Version compatibility and fail closed

The initial package contract is `ar-skill-v1`; its CLI binding contract is
`ar-cli-json-v1`; all named public transport schemas are version 1. A skill is
compatible only when its folder/frontmatter/metadata validate, every declared
operation exists, the installed command grammar accepts the declared selectors,
and the named public request/result/error schemas are available with compatible
versions and semantics.

Adding a new operation or optional skill does not invalidate version 1.
Changing a dotted operation, required selector, schema version or meaning,
effect classification, policy action, approval rule, JSON cardinality, or exit
meaning requires a new binding contract version or an explicitly compatible
migration. Incompatibility, absence, or ambiguity stops before invocation with
an unavailable-capability report. A binding never falls back to human output,
an internal library call, or a guessed older/newer field.

### Allow later MCP substitution without an M5 dependency

Implementation M5 has no MCP runtime, SDK, server, tool dependency, or MCP
binding. A later milestone may add a linked MCP binding for the same stable
operation only when it accepts and returns compatible public models and
preserves the same effects, policy actions, approvals, exact references, exits,
and stopping conditions.

Transport selection occurs before an operation is invoked. A validated typed
MCP binding may then be preferred; otherwise the compatible installed CLI
binding remains available. Once a mutation preview or execution has begun, an
error does not trigger automatic cross-transport retry. A transport change for
a plan-bound mutation requires revalidation and, when the exact plan changes,
a new preview and researcher approval. The scientific workflow in `SKILL.md`
does not change when such a binding is added.

## Consequences

- The first skill milestone can add guided workflows without adding runtime
  application operations or moving enforcement into natural-language text.
- Reviewers have one canonical owner for workflow text, CLI bindings, discovery
  metadata, runtime contracts, and each distributed artifact.
- Skill and CLI releases must be tested as an explicit compatible pair; sharing
  a repository version alone is not sufficient evidence.
- The initial skill bundle remains useful without MCP and cannot advertise MCP
  availability.
- Future MCP parity is constrained by the same operation/schema/effect contract
  rather than by superficially similar tool names.
- Strict failure on incompatible schemas or command grammar may stop a workflow
  that could have been guessed through human output; that is the intended safe
  behavior.
- This decision creates no skill directories, validator, CLI command, public
  schema, runtime effect, or distribution copy. Those are implemented and
  accepted by later M5 work packages.

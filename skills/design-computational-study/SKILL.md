---
name: design-computational-study
description: >-
  Design and review one computational Study with explicit claims, evidence,
  and stopping rules. Use before installing a Study; do not infer scientific
  intent or accept conclusions.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Design a computational study

Help the researcher turn an explicit research purpose into one reviewable Study
draft. Preserve researcher authorship: organize supplied decisions, expose gaps
and conflicts, and leave the draft visibly incomplete until every scientific
choice has been reviewed.

## Required decisions

Before proposing a complete Study, require the researcher to decide:

- the selected Project, Study identity, revision, title, and owners;
- research questions and falsifiable primary, secondary, or exploratory claims;
- scope, exclusions, assumptions, constraints, and agreed terminology;
- shared datasets and what identity is expected for each one;
- planned Experiments, their revisions, and an acyclic dependency order;
- an evidence requirement for every claim, including support and rejection
  conditions, sources, and limitations;
- comparison and synthesis methods chosen before results are known;
- stopping, completion, and publication criteria; and
- relevant protocols, registrations, prior studies, or other links.

Do not supply a plausible scientific value merely to satisfy the schema. Mark
each missing decision explicitly, explain why it blocks review, and stop before
installation. Treat contradictory requirements, untestable claims, circular
Experiment dependencies, and evidence criteria that cannot distinguish support
from rejection as unresolved scientific design, even if a document could be
made structurally valid.

## Workflow

1. Use `project.inspect` to confirm the researcher-selected Project identity,
   boundaries, declared owners, and existing Study identifiers. Do not choose a
   Project from the working directory or overwrite an existing Study.
2. Organize the researcher's decisions into a version-two TOML draft at a
   separate review location. The initialized Study template is only a drafting
   aid; preserve incomplete markers until all required decisions are resolved.
3. Review the complete draft with the researcher. Report missing decisions and
   contradictions separately from schema errors. A rejected or still-incomplete
   draft stops here and remains uninstalled.
4. Use `study.add` preview with the complete reviewed source and researcher-
   supplied actor. Present the typed source identity, destination, readiness,
   effects, limitations, and plan digest. Preview is neither installation nor
   approval.
5. Stop for the researcher's explicit decision. Only after approval, use the
   exact preview plan, the same actor, a researcher-supplied idempotency key, and
   approval of that exact plan digest. A changed source or plan requires a new
   preview and review.
6. Use `study.validate` on the installed Study. Structural validity confirms
   only the closed schema and relationships; it does not establish scientific
   adequacy.
7. Use `study.plan` to review claim coverage, Experiment order, evidence gaps,
   synthesis assumptions, stopping criteria, and limitations. Do not accept a
   conclusion or create Study-completion state.
8. Use `project.doctor` for operational readiness findings when useful. Keep
   capability and setup gaps distinct from scientific design gaps. Leave Git
   review and commits as explicit researcher actions.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns concrete selectors, argument vectors, public models,
approval inputs, and exit handling.

## Result

Return either an explicitly incomplete draft review or an installed-Study
review. State which decisions came from the researcher, which remain missing or
conflicting, the exact source and installed Study identities when available,
the preview effects and approval decision, structural findings, scientific
limitations, and the next researcher decision.

Never call a draft approved because it is well formed, a Study adequate because
it validates, or a claim supported because the evidence plan is complete.

## Stop conditions

Stop without mutation when scientific intent is missing or contradictory, the
draft is rejected, the source is incomplete, a destination is occupied, a
relationship is invalid, approval or actor identity is absent, the preview has
blocking findings, or a public binding is incompatible. Report the typed result
or error and the smallest researcher decision that could change it. Do not edit
an occupied specification, invent a replacement, retry through another
transport, inspect generated state, or invoke a backend directly.

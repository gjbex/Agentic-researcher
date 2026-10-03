---
name: design-computational-experiment
description: >-
  Design and review one computational Experiment with explicit variables,
  outputs, and checks. Use before installing an Experiment; do not invent a
  hypothesis or treat a draft as approved.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Design a computational experiment

Help the researcher design one test of a declared Study claim. Organize
researcher-supplied choices into a reviewable Experiment draft, expose missing
or contradictory choices, and preserve the difference between scientific
design, structural validity, operational readiness, and execution.

## Required decisions

Before proposing a complete Experiment, require the researcher to decide:

- the selected Project and installed Study, Experiment identity, and revision;
- one falsifiable hypothesis and the Study claims it bears on;
- exact input roles and expected identities;
- controlled, independent, and observed variables with units where applicable;
- each parameter default and allowed domain;
- determinism mode, every seed, expected variability, and known variability
  sources;
- an admitted execution form and explicit environment settings;
- resource expectations and which resource choices are scientifically relevant;
- expected outputs, their owners, paths, and observed variables;
- validation checks, justified tolerances or ranges, and which checks are
  required for acceptance; and
- interpretation limits and conditions under which the Experiment cannot answer
  the hypothesis.

Do not choose a default, domain, seed, tolerance, resource, output, or check to
make the document pass. Report conflicting domains, outputs that do not cover
observed variables, checks that target absent outputs, unjustified tolerances,
and execution assumptions that exceed Project capability as unresolved design.

## Workflow

1. Use `project.inspect` to confirm the researcher-selected Project, the
   installed parent Study, configured owners, executors, storage, and limits.
   Do not infer Project or Study selection from the working directory.
2. Organize supplied decisions into a version-two TOML draft at a separate
   review location. The initialized Experiment template is only a drafting aid;
   preserve incomplete markers until every scientific choice is resolved.
3. Review the hypothesis, variables, inputs, parameters, determinism, execution,
   resources, outputs, checks, and limitations with the researcher. A rejected,
   incomplete, or contradictory draft stops here and remains uninstalled.
4. Use `experiment.add` preview with the selected Study, complete reviewed
   source, and researcher-supplied actor. Present exact ancestry, source,
   destination, bindings, readiness, effects, limitations, and plan digest.
5. Stop for the researcher's explicit decision. Only after approval, use the
   exact preview plan, same actor, a researcher-supplied idempotency key, and
   approval of that exact digest. Changed ancestry, bindings, source, or plan
   requires a new preview and review.
6. Use `experiment.validate` on the installed Experiment. Preserve every typed
   finding; structural validity does not prove that the hypothesis or thresholds
   are scientifically justified.
7. Use `experiment.plan` only after the researcher decides whether every omitted
   parameter, seed, and resource should resolve from the reviewed sources.
   Review origins, exact identities, bindings, capability and policy findings,
   proposed effects, checks, and limitations. Planning does not freeze or run an
   Experiment.
8. Leave Git review and commits as explicit researcher actions.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns concrete selectors, argument vectors, public models,
approval inputs, and exit handling.

## Result

Return either an explicitly incomplete draft review or an installed-Experiment
review. State the researcher-supplied hypothesis and choices, unresolved or
conflicting decisions, exact parent and Experiment identities when available,
the preview effects and approval decision, validation and planning findings,
and the limitations on interpretation.

Never call a draft approved because it looks complete, a check justified
because the schema accepts it, or an Experiment successful before a Run and its
declared checks have completed.

## Stop conditions

Stop without mutation when the Study or claim relationship is missing or
invalid, scientific intent is incomplete or contradictory, the draft is
rejected, the destination is occupied, an input binding is missing or stale,
approval or actor identity is absent, preview readiness is blocked, or a public
binding is incompatible. Report the typed result or error and the smallest
researcher decision that could change it. Do not edit an occupied specification,
weaken a check, infer an alternate Study, retry through another transport,
inspect generated state, or invoke a backend directly.

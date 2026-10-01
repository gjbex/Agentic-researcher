---
name: plan-experiment-run
description: >-
  Plan one computational Experiment through read-only inspection, validation,
  and resolution. Use for a reviewable run plan; do not use to submit, execute,
  or mutate a Run.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Plan an experiment run

Produce a reviewable resolved plan for one researcher-selected Experiment. Keep
scientific choices visible and leave Project, Study, Experiment, Run, and
evidence state unchanged.

## Required decisions

Before invoking an operation, require:

- the Project directory;
- one Study selector and one Experiment selector that agree; and
- every intended parameter, seed, resource, or dirty-code override, including
  whether each omitted value should continue to resolve from reviewed sources.

If any selector or intended override is missing or ambiguous, stop and ask for
that information. Do not guess a current Project, choose an Experiment, fill a
scientific value, or reinterpret an unquoted string.

## Workflow

1. Use `project.inspect` to establish the selected Project identity, declared
   capabilities, owners, and visible Studies. Do not treat discovery as
   readiness.
2. Use `project.doctor` scoped to the selected Study and Experiment. Separate
   blocked, unsupported, and merely advisory findings. Missing execution
   capability is a finding to resolve, not permission to substitute a tool.
3. Use `study.validate`. Stop on an invalid Study and report its typed findings;
   structural validity alone is not scientific adequacy.
4. Use `study.plan` to review the research design, Experiment dependency order,
   claim-evidence requirements, gaps, and limitations. Ask the researcher to
   resolve missing scientific intent rather than inventing it.
5. Use `experiment.validate`. Stop on an invalid Experiment and preserve every
   ancestry, input, parameter, output, and check finding.
6. Use `experiment.plan` with only the explicit overrides supplied by the
   researcher. Review resolved values and their origins, exact specification,
   code, input, dependency, environment and Site identities, capability and
   approval findings, proposed effects, and limitations.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns concrete selectors, argument vectors, public models, and
exit handling.

## Result

Return a planning review that states:

- the exact Project, Study, and Experiment identities actually resolved;
- each resolved parameter, seed, resource and input with its recorded origin;
- which code, dependency, environment and Site identities are exact, missing,
  mutable, or unavailable;
- readiness, policy, capability, and approval gaps;
- proposed effects and why planning has not performed them; and
- scientific assumptions, checks, and interpretation limits still requiring
  researcher review.

Call the result ready only when the typed plan reports no blocking requirement.
Never call it a frozen Run, reservation, approval, execution, reproducibility
result, or accepted scientific conclusion.

## Stop conditions

Stop without mutation when a required selector, exact source, scientific value,
or authority is missing; when validation is invalid; when a public schema or
binding is incompatible; or when capability is unavailable. Report the typed
result or error code and the smallest researcher action that could change it.
Do not retry through another transport, inspect generated state, invoke a
backend directly, or fall back to human-readable output.

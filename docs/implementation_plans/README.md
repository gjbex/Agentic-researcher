# Implementation plans

These plans turn the repository roadmap into dependency-ordered, reviewable
work packages. Each plan records its outcome, scope boundaries, design rules,
package-level exit evidence, verification strategy, and milestone acceptance
checklist.

## Plan index

Implementation-plan filenames use a zero-based sequence, while the roadmap in
[PLAN.md](../../PLAN.md) uses one-based milestone numbers. Always pair a number
with its capability name when referring to a plan or roadmap milestone.

| Plan | Roadmap scope | Current plan status |
|---|---|---|
| [M0: Domain model](M0_PLAN.md) | Milestone 1, domain model | Complete |
| [M1: Local walking skeleton](M1_PLAN.md) | Milestone 2, local walking skeleton | Complete |
| [M2: DVC adapter](M2_PLAN.md) | Milestone 3, DVC adapter | Complete locally; hosted compatibility pending |
| [M3: Application API and CLI](M3_PLAN.md) | Milestone 4, application services and CLI | Complete locally; hosted compatibility remains observed-CI evidence only |
| [M4: Researcher onboarding and provisioning](M4_PLAN.md) | Milestone 5, checkout-to-first-run onboarding | Complete locally; hosted compatibility pending |
| [M5: Guided skills](M5_PLAN.md) | Milestone 6, transport-neutral workflows with CLI bindings | In progress; WP1-WP8 implemented; full base/DVC reruns and supplementary forward evaluation pending |

The status shown here mirrors each plan's top-level status. Individual work
packages can be complete while their enclosing milestone remains active or
planned; consult the plan itself for package-level status and evidence.

## Using a plan

Before implementing a work package:

1. Read [INTENT.md](../../INTENT.md), the relevant roadmap section in
   [PLAN.md](../../PLAN.md), and the governing [architecture decisions](../adr/).
2. Confirm the plan's starting point, dependencies, in-scope work, and deferred
   work against the current checkout.
3. Implement work packages in dependency order unless the plan explicitly
   identifies independent work.
4. Run the focused verification named by the package before broader repository
   checks.
5. Mark work complete only when its stated exit evidence exists and has been
   verified. Plan text alone is not implementation evidence.

When a plan changes, keep its status, starting point, work-package boundaries,
completion evidence, and verification commands synchronized with the
repository. Record new cross-cutting architectural decisions in an ADR rather
than hiding them in an implementation plan.

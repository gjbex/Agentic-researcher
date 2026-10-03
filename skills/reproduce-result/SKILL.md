---
name: reproduce-result
description: >-
  Preview, authorize, and classify a linked reproduction from one exact Run
  evidence selection. Use for exact or explicitly bounded reruns; do not call
  changed, failed, or scientifically unsatisfied outcomes exact reproduction.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Reproduce a result

Reproduce one researcher-selected immutable Run snapshot through the framework's
linked-Run path. Keep source eligibility, identity matching, process outcome,
scientific checks, environmental change, and comparison with the source as
separate facts.

## Required decisions

Before invoking an operation, require:

- the Project directory and trusted Site profile;
- one exact `EvidenceSelection` containing the source Run, finalized attempt,
  and evidence manifest references;
- the reason for reproduction and the criteria for interpreting its comparison;
- the researcher actor and a fresh caller-owned idempotency key; and
- explicit authorization after preview, including a separate affirmative choice
  if a runtime-environment change is proposed.

Do not choose a latest Run, construct a source from current status, change the
scientific contract, invent an environment-change opt-in, or treat an actor and
key as authorization by themselves.

## Workflow

1. Use `run.status` for the source Run identifier. Current status supplies
   lifecycle and inventory context only; the exact source selection remains the
   authoritative reproduction input. Stop if the selected attempt is not
   finalized successfully or exact evidence has integrity or availability gaps.
2. Use `run.reproduce` in preview mode without
   `--allow-environment-change`. Confirm the returned source equals the intended
   exact selection. Review the resolved frozen plan, proposed effects, and every
   exact-source, scientific-contract, code, dependency, Site, environment, and
   capability identity finding.
3. If identities match and every requirement is ready, present the blocking
   synchronous execution, distinct linked-Run creation, possible comparison
   creation, and exit semantics, then obtain explicit researcher authorization.
4. If only runtime environment identities differ, stop and report the exact
   typed change. Continue only after the researcher explicitly accepts a bounded
   changed-environment reproduction. Rerun preview with
   `--allow-environment-change`, review all findings again, and obtain execution
   authorization for that changed intent. Any other identity mismatch blocks the
   workflow; the flag cannot waive code, input, parameter, seed, dependency,
   Site, output, check, resource, or execution differences.
5. Execute by removing only `--preview` from the authorized vector. Preserve the
   returned source and reproduced selections, outcome, durable state,
   environment-change findings, comparison result when present, and all
   limitations. Same-key identical intent is a replay, not another rerun.
6. The reproduction service normally compares a completed evaluable target with
   its source and returns that typed comparison. Do not create a duplicate.
   `run.compare` is available only for a separately requested, previewed, and
   authorized comparison of exact selections.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns literal vectors, model and exit handling, bounded-change
semantics, and the optional independent comparison boundary.

## Classify the result

- Call the result an **exact reproduction** only when every preview identity
  finding is ready without an environment-change opt-in, execution returns
  `outcome=satisfied`, `environment_changes` is empty, and the typed source
  comparison is present and supports the stated criteria.
- Call it a **bounded changed-environment reproduction** when the only admitted
  mismatch is an explicitly approved environment identity change. Name the
  change and never shorten this to exact reproduction.
- `checks-unsatisfied` is a completed, evaluable reproduction whose required
  scientific checks were not all satisfied. Preserve its comparison when
  returned; do not call it successful scientific reproduction.
- `invocation-unsuccessful` is process/invocation failure. Its comparison is
  absent. Report only typed termination detail and do not call it a reproduced
  result.
- A blocked preview is no reproduction. Exit 0 from preview means the preview
  was produced, not that every identity finding is ready.

Agreement does not establish equivalence, causality, significance, or an
accepted Study conclusion. A distinct linked Run and comparison are evidence,
not promotion, retention, publication, or completion state.

## Result

Return the exact source selection; the identity findings and environment-change
decision; the authorization boundary; the distinct reproduced selection when
created; `outcome`, `run_state`, environment changes, comparison reference and
findings when present; exact/bounded/unsatisfied/unsuccessful/blocked
classification; and interpretation limits. State any field not exposed by the
typed public result as unavailable.

## Stop conditions

Stop before preview when the exact source, reason, criteria, Project, Site,
actor, or key is missing. Stop before execution on ineligible source evidence,
missing payloads or historical specifications, any non-environment identity
mismatch, unavailable capability, policy denial, or absent explicit
authorization. Do not repair evidence, retry a failed attempt, alter criteria,
invoke a backend, inspect generated records, or opt into environment change on
the researcher's behalf.

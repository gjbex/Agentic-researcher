---
name: execute-and-monitor-experiment
description: >-
  Preview, authorize, synchronously execute, and inspect one computational
  Experiment. Use for the admitted foreground workflow; do not use for
  background jobs, schedulers, public retry, or cross-process cancellation.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Execute and monitor an experiment

Execute one researcher-selected Experiment through the framework's synchronous
foreground path, then inspect its durable final status. Keep planning,
authorization, process completion, scientific acceptance, and durable evidence
as separate decisions.

## Required decisions

Before invoking an operation, require:

- the Project directory and trusted Site profile;
- one Study and Experiment selector;
- every intended parameter, seed, resource, and dirty-code override;
- the researcher actor and a fresh caller-owned idempotency key; and
- explicit authorization after reviewing the submission preview.

Do not invent an override, actor, key, approval, expected outcome, or acceptance
decision. An omitted override continues to resolve from reviewed declarations;
it is not permission to choose a value.

## Synchronous boundary

State before authorization that submission blocks until a terminal result is
returned. This skill has no durable background job, queue, scheduler handle,
detached monitoring session, public retry command, or cross-process cancellation
operation. A CLI process identifier is not a framework job identifier.

The first foreground interruption can request cancellation only while that same
submission process remains active; cancellation is durable only if the returned
typed result and subsequent status show a finalized unsuccessful attempt. A
second interruption can terminate the host process and proves no durable
framework outcome. Never promise that a later invocation can cancel or resume
the work.

## Workflow

1. Use `experiment.plan` with exactly the selected overrides. Review resolved
   values and origins, exact input/code/dependency/environment/Site identities,
   resources, declared outputs and checks, capabilities, policy findings,
   proposed effects, and limitations. Stop on any blocking or unavailable
   requirement.
2. Use `run.submit` in preview mode with the same selector and overrides plus
   the explicit actor and caller key. Preview creates no Run, reservation, or
   approval. Compare the preview with the planning result and stop if resolution
   or readiness changed.
3. Present the terminal blocking behavior, exact proposed effects, policy and
   capability findings, output locations, resource bounds, and scientific
   checks. Obtain explicit researcher authorization for this submission.
4. Invoke the same `run.submit` request without preview. Do not add a plan
   digest: submission authority is the explicit intent, actor, caller key, and
   current policy admission. Wait for its terminal typed result.
5. Preserve the returned exact Run, finalized-attempt, and evidence-manifest
   selection. Use `run.status` on the returned Run identifier to inspect the
   durable lifecycle and available exact evidence. Current status is discovery;
   it does not replace the exact selection returned by submission.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns literal argument vectors, typed models, overrides, and exit
handling.

## Interpret the result

- `satisfied` means the admitted process completed and every frozen required
  check passed. It is not an accepted Study conclusion.
- `checks-unsatisfied` means execution produced a completed evaluable result but
  one or more required scientific checks failed or were unavailable. Preserve
  it as negative evidence; do not call it a framework crash.
- `invocation-unsuccessful` covers process or invocation failure, timeout,
  observed cancellation, or loss. The current public submission/status result
  may not distinguish every termination reason. Report only the reason present
  in typed findings and never infer one from elapsed time, a PID, or exit 9.
- A replay with the same key and exact intent returns the original evidence; it
  is not another execution. Changing intent requires a new caller key and a new
  preview and authorization decision.

An operating-system exit 0 from the CLI is not by itself scientific acceptance;
inspect `outcome`, `run_state`, findings, and the exact evidence selection. A
nonzero CLI exit can still carry a complete typed `RunSubmissionResult`.

## Result

Return:

- the selected Project, Study, Experiment, resolved overrides, and exact input,
  code, dependency, environment, and Site identities;
- the authorization decision and proposed effects that were reviewed;
- the exact returned Run/attempt/manifest selection;
- submission `outcome`, durable `run_state`, status projection, and all typed
  findings;
- the distinction among process termination, scientific checks, and broader
  scientific interpretation; and
- limitations or unavailable facts, including any termination detail not
  exposed by the public result.

## Stop conditions

Stop before submission when information, capability, policy admission, or
explicit authorization is missing; when preview differs from the reviewed plan;
or when a required identity is mutable or unavailable. After a terminal
unsuccessful result, inspect status but do not retry, resubmit under a new key,
alter scientific criteria, invoke a backend, or claim a background job unless
the researcher separately requests and authorizes a new workflow.

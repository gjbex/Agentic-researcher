---
binding-contract: ar-cli-json-v1
skill: execute-and-monitor-experiment
preflight:
  required-context:
    - project
    - site
    - study
    - experiment
    - intended-overrides
    - actor
    - idempotency-key
    - execution-authorization
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: experiment.plan
    command: [experiment, plan]
    purpose: "Resolve the exact scientific values, identities, readiness, effects, and limits before submission."
    required: [project, site, study, experiment, intended-overrides]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - experiment
      - plan
      - --study
      - <study-slug>
      - --experiment
      - <experiment-slug>
      - --source-traces
    request-models: [ExperimentPlanRequest]
    result-models: [RunPlanPreview]
    error-model: FrameworkError
    effect: read-only
    policy-action: plan
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Planning does not freeze, authorize, reserve, or execute a Run; exit 0 can contain blocked readiness findings."
    stop-condition: "Stop when a required value, exact identity, capability, policy admission, or scientific decision is unavailable."
  - operation: run.submit
    command: [run, submit]
    purpose: "Preview and, after explicit authorization, synchronously submit one exact execution intent."
    required: [project, site, study, experiment, intended-overrides, actor, idempotency-key]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - run
      - submit
      - --study
      - <study-slug>
      - --experiment
      - <experiment-slug>
      - --actor
      - <researcher-actor>
      - --idempotency-key
      - <caller-idempotency-key>
      - --source-traces
      - --preview
    request-models: [RunSubmitIntent]
    result-models: [RunPlanPreview, RunSubmissionResult]
    error-model: FrameworkError
    effect: run-and-evidence-mutation
    policy-action: plan/execute
    approval: actor-key-policy-admission
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 70]
    limitations:
      - "Execution is synchronous and local: no background job, scheduler handle, public retry, or cross-process cancellation operation is created."
      - "Exit 9 and exit 10 can carry a complete RunSubmissionResult and are not framework-error envelopes."
    stop-condition: "Stop before execution when preview readiness, policy admission, capability, explicit authorization, or an exact source is missing."
  - operation: run.status
    command: [run, status]
    purpose: "Inspect the durable lifecycle and evidence inventory for the returned Project-scoped Run without resubmission."
    required: [project, site, run]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - run
      - status
      - --run
      - <run-uuid>
    request-models: [RunStatusRequest]
    result-models: [RunStatusView]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Current status is read-only discovery, not a retry, monitor process, exact latest selector, or source of unexposed termination details."
    stop-condition: "Stop when the returned Run cannot be resolved or verified; do not substitute another Run or resubmit."
---

# Installed CLI binding

Use each `argv` entry as a literal argument vector. Substitute only separately
obtained values, keep global options before the noun and verb, and consume one
JSON document from stdout as the declared result model or `FrameworkError`.
Never branch on stderr wording.

## Overrides

Add only researcher-supplied overrides to both planning and submission vectors:

- repeat `--parameter` with one `ID=TOML-SCALAR` value;
- repeat `--seed` with one `ID=INTEGER` value;
- use the typed CPU-core, GPU-count, memory-MiB, and wall-time-second options;
  and
- add `--record-dirty` only when explicitly requested and admitted.

Preserve scalar types and use identical overrides for `experiment.plan`, submit
preview, and authorized submission. Any change requires another plan, preview,
and authorization decision.

## Preview, authorize, submit

Invoke the declared `run.submit` vector first with `--preview`. Preview uses the
provided actor and caller key to describe intent but performs no mutation. State
that the execution call will block to a terminal typed result, present the
preview's readiness and effects, and obtain explicit authorization.

For execution, remove only `--preview`. Keep the same Project, Site, selector,
overrides, actor, and key. There is no plan-file or plan-digest argument. Reusing
the key with the same semantic intent is replay; reusing it with different
intent is a conflict.

After submission returns, preserve the complete `selection`. The declared
status vector uses current discovery by Run UUID. If the caller already has
separate trusted exact Run, attempt, and manifest reference documents, replace
the current selector with `--run-ref <run-reference-file>`,
`--attempt-ref <attempt-reference-file>`, and
`--manifest-ref <manifest-reference-file>` to verify that exact snapshot. Do
not derive references from filesystem paths or probe generated records.

## Typed exits

- Exit 0 from planning or preview means the read completed; inspect readiness.
  Exit 0 from submission requires `outcome=satisfied` before calling the frozen
  checks satisfied.
- Exit 9 from submission returns `RunSubmissionResult` with
  `outcome=invocation-unsuccessful`. It can represent invocation/process
  failure, timeout, observed cancellation, or loss; report only typed details.
- Exit 10 returns `RunSubmissionResult` with
  `outcome=checks-unsatisfied`. The process completed, but required scientific
  checks failed or were unavailable.
- Exits 2 through 8 and 70 otherwise carry `FrameworkError`. Preserve code,
  effect, retry advice, exact related references, and safe details.
- Status exit 0 can report failed, cancelled, or lost lifecycle state. It never
  submits, retries, or cancels work.

Do not translate a native child status into a framework exit, infer acceptance
from the CLI status alone, or retry through another transport or backend.

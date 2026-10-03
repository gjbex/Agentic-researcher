---
binding-contract: ar-cli-json-v1
skill: reproduce-result
preflight:
  required-context:
    - project
    - site
    - exact-source-selection
    - reproduction-reason
    - interpretation-criteria
    - actor
    - idempotency-key
    - reproduction-authorization
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: run.status
    command: [run, status]
    purpose: "Inspect source lifecycle and evidence availability without replacing the exact reproduction selection."
    required: [project, site, source-run]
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
      - <source-run-uuid>
    request-models: [RunStatusRequest]
    result-models: [RunStatusView]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Current status is contextual discovery; the exact Run, finalized attempt, and manifest in the source selection remain authoritative."
    stop-condition: "Stop when source lifecycle or evidence findings do not support the supplied exact selection."
  - operation: run.reproduce
    command: [run, reproduce]
    purpose: "Preview and, after explicit authorization, execute one distinct source-linked reproduction and source comparison."
    required: [project, site, exact-source-selection, actor, idempotency-key]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - run
      - reproduce
      - --source
      - <source-evidence-selection-file>
      - --actor
      - <researcher-actor>
      - --idempotency-key
      - <caller-idempotency-key>
      - --preview
    request-models: [RunReproduceRequest]
    result-models: [ReproductionPreview, RunReproductionResult]
    error-model: FrameworkError
    effect: linked-run-and-comparison-mutation
    policy-action: plan/execute
    approval: actor-key-policy-admission
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 70]
    limitations:
      - "Execution is synchronous; exit 9 and exit 10 can carry a complete reproduction result rather than a FrameworkError."
      - "Environment change can be admitted only by an explicit flag after a blocked no-change preview; it never waives another mismatch."
    stop-condition: "Stop before execution unless every preview identity finding is ready and the exact intent has explicit authorization."
  - operation: run.compare
    command: [run, compare]
    purpose: "Optionally preview a separately requested comparison of two exact evidence selections; do not duplicate the comparison returned by reproduction."
    required: [project, site, left-exact-selection, right-exact-selection, actor, idempotency-key]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - run
      - compare
      - --left
      - <left-evidence-selection-file>
      - --right
      - <right-evidence-selection-file>
      - --actor
      - <researcher-actor>
      - --idempotency-key
      - <comparison-idempotency-key>
      - --preview
    request-models: [RunCompareRequest]
    result-models: [ComparisonPreview, RunComparisonResult]
    error-model: FrameworkError
    effect: comparison-mutation
    policy-action: inspect
    approval: actor-key-owner-admission
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "This optional operation needs its own preview and authorization and is unnecessary when reproduction already returned a comparison."
    stop-condition: "Stop on missing exact operands, noncomparability, absent owner admission, or missing separate authorization."
---

# Installed CLI binding

Use each `argv` as a literal argument vector. Substitute only separately
obtained typed values, keep global options before the noun and verb, and consume
one JSON document from stdout as a declared result model or `FrameworkError`.
Never parse human output or stderr wording.

## Source and preview

The source file must be one complete public `EvidenceSelection`. It must name a
Run, one finalized succeeded attempt, and the manifest that snapshots that
attempt. Do not manufacture it from status or filesystem paths.

Invoke status with the source Run UUID for context, then invoke the reproduction
vector with `--preview`. The first preview must omit
`--allow-environment-change`. Confirm `source`, inspect the full `plan`, and
require every `identity_findings` item to be ready before exact execution.

If and only if the no-change preview reports the environment identity as the
sole blocked difference, obtain a separate explicit choice. For the bounded
path, insert `--allow-environment-change` immediately before `--preview`, rerun
preview, and present the changed classification. Any other blocked identity is
not waivable.

## Authorize and execute

For execution remove only `--preview`. Preserve the environment-change flag if
it was explicitly authorized, and keep Project, Site, source file, actor, and
caller key unchanged. There is no plan digest. Reusing the key with identical
semantic intent returns the durable original result; changing the source, actor,
or change flag under that key is a conflict.

The result must name a distinct linked Run. A completed evaluable target can
include `comparison`; an invocation-unsuccessful target has no source
comparison. Do not invoke `run.compare` merely because the returned comparison
record body is not inlined. Use the optional comparison vector only for a new,
explicitly requested comparison, with its own key and authorization.

## Typed exits and terminology

- Exit 0 preview still requires inspection of all identity findings. Exit 0
  execution means `reproduced.outcome=satisfied`; exact terminology additionally
  requires no approved or returned environment change and a present comparison.
- Exit 10 returns `RunReproductionResult` with
  `reproduced.outcome=checks-unsatisfied`. The process completed but required
  scientific checks were not all satisfied.
- Exit 9 returns `RunReproductionResult` with
  `reproduced.outcome=invocation-unsuccessful`; its comparison is absent.
- Exits 2 through 8 and 70 otherwise carry `FrameworkError` for invalid input,
  missing/stale evidence, conflict, denial, incompatibility, integrity,
  persistence, or outer-boundary failure.

Preserve `environment_changes` and every comparison finding. Never infer exact
reproducibility from a CLI exit, numerical agreement, or agent confidence.

---
binding-contract: ar-cli-json-v1
skill: compare-experiment-runs
preflight:
  required-context:
    - project
    - site
    - left-exact-selection
    - right-exact-selection
    - research-question
    - interpretation-criteria
    - actor
    - idempotency-key
    - comparison-authorization
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: run.status
    command: [run, status]
    purpose: "Inspect one selected Run's durable lifecycle and evidence inventory without changing the exact comparison selection."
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
      - "Current status provides lifecycle context; it never replaces the exact Run/attempt/manifest selection supplied to comparison."
    stop-condition: "Stop when the selected Run cannot be resolved or its evidence inventory has blocking integrity findings."
  - operation: run.compare
    command: [run, compare]
    purpose: "Preview and, after explicit authorization, publish one immutable comparison of two exact evidence selections."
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
      - <caller-idempotency-key>
      - --preview
    request-models: [RunCompareRequest]
    result-models: [ComparisonPreview, RunComparisonResult]
    error-model: FrameworkError
    effect: comparison-mutation
    policy-action: inspect
    approval: actor-key-owner-admission
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Exit 0 preview can contain invalid or unavailable comparability findings; difference and agreement are nonasserting observations."
      - "The version-one result exposes compatibility findings and an exact Comparison reference, not the full changed-variable and observed-difference record bodies."
    stop-condition: "Stop before publication on any invalid, blocked, missing, or required-but-unavailable finding, or when explicit authorization is absent."
---

# Installed CLI binding

Use each `argv` entry as a literal argument vector. Substitute only separately
obtained typed values, keep global options before the noun and verb, and consume
one JSON document from stdout as the declared result model or `FrameworkError`.
Do not parse human output or stderr.

## Exact selections and status

Each comparison operand file must validate as one complete public
`EvidenceSelection` with exact Run, evidence-manifest, and finalized-attempt
references. Do not construct it from current status. Use the status vector once
for each Run UUID only to inspect lifecycle and inventory context.

When separate trusted exact reference documents are already available, status
may replace `--run <run-uuid>` with `--run-ref <run-reference-file>`,
`--attempt-ref <attempt-reference-file>`, and
`--manifest-ref <manifest-reference-file>`. Never obtain those paths by probing
generated records.

## Preview, authorize, compare

Invoke the declared comparison vector with `--preview`. Confirm the returned
left and right selections equal the intended operands and inspect every finding
and proposed effect. Exit 0 can still mean incompatible or unavailable; do not
execute unless all required findings are ready and the researcher explicitly
authorizes the immutable comparison writes.

For execution, remove only `--preview`. Keep Project, Site, operand order,
selection files, actor, and caller key unchanged. There is no plan file or plan
digest. Reusing the key with identical semantic intent returns the original
result; changing or reversing intent under the key is a conflict.

## Typed exits

- Exit 0 means preview or nonasserting comparison completed. Inspect typed
  findings before claiming compatibility, agreement, or meaningful difference.
- Exits 2 through 8 and 70 carry `FrameworkError`: invalid input, missing or
  stale exact evidence, conflict, policy/authority denial, incompatible or
  unsupported comparison scope, integrity failure, persistence failure, or an
  outer-boundary failure.
- Comparison does not execute science and has no exit 9 process outcome or exit
  10 scientific-assertion outcome.

The public result's `findings` identify frozen compatibility dimensions such as
code, dependencies, inputs, environment, determinism, scientifically relevant
resources, scientific acceptance, and native-query availability. Preserve
every status and limitation. Do not read the Comparison record from generated
state to fill fields not exposed by this binding, and do not turn a finding into
causal interpretation.

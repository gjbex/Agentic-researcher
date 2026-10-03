---
binding-contract: ar-cli-json-v1
skill: design-computational-experiment
preflight:
  required-context:
    - project
    - installed-study
    - researcher-scientific-decisions
    - reviewed-experiment-source
    - actor
    - installation-decision
    - intended-overrides
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: project.inspect
    command: [project, inspect]
    purpose: "Confirm the selected Project, parent Study, owners, execution and storage declarations, and resource limits."
    required: [project, study]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - project
      - inspect
    request-models: [ProjectInspectRequest]
    result-models: [ProjectInspection]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 5, 6, 7, 8, 70]
    limitations:
      - "Inspection reports declarations and limits; it neither approves the Experiment nor admits execution."
    stop-condition: "Stop when the selected Project or parent Study is absent, ambiguous, inaccessible, or incompatible."
  - operation: experiment.add
    command: [experiment, add]
    purpose: "Preview installation of one complete researcher-reviewed Experiment under an exact installed Study."
    required: [project, study, reviewed-experiment-source, actor]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - experiment
      - add
      - --study
      - <study-slug>
      - --source
      - <absolute-reviewed-experiment-file>
      - --actor
      - <researcher-actor>
      - --preview
    request-models: [ExperimentAddPreviewRequest, ExperimentAddExecutionRequest]
    result-models: [ProvisioningPlanDocument, ExperimentInstallationResult]
    error-model: FrameworkError
    effect: plan-bound-mutation
    policy-action: none
    approval: actor-key-plan-digest
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Preview copies nothing; execution installs exact reviewed bytes only at an absent conventional destination."
      - "Installation neither commits Git state nor establishes scientific adequacy or execution success."
    stop-condition: "Stop on invalid ancestry or relationships, incomplete source, occupied destination, blocked readiness, changed plan, or absent approval."
  - operation: experiment.validate
    command: [experiment, validate]
    purpose: "Validate the installed Experiment schema and relationships without judging the scientific choices."
    required: [project, study, installed-experiment]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - experiment
      - validate
      - --study
      - <study-slug>
      - --experiment
      - <experiment-slug>
    request-models: [ExperimentValidateRequest]
    result-models: [SpecificationValidationReport]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 7, 8, 70]
    limitations:
      - "Structural validity does not justify the hypothesis, parameter domain, tolerance, resources, or interpretation."
    stop-condition: "Stop on exit 2 or valid=false and preserve every typed finding for researcher revision."
  - operation: experiment.plan
    command: [experiment, plan]
    purpose: "Resolve reviewed defaults and explicit overrides into identities, origins, readiness, effects, checks, and limits without creating a Run."
    required: [project, site, study, installed-experiment, intended-overrides]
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
      - "The preview is not a frozen Run, execution, scientific result, or approval."
      - "Omitted overrides remain omitted and resolve only from reviewed sources."
    stop-condition: "Stop when a required source, binding, identity, capability, scientific value, or authority is unavailable."
---

# Installed CLI binding

Invoke each declared `argv` as a literal argument vector after substituting only
separately obtained typed values. Global options precede the noun and verb. An
explicit Site file is an absolute trusted local path. Consume exactly one JSON
document from stdout and validate it against a declared result model or
`FrameworkError`; stderr is diagnostic only.

## Draft and preview boundary

Drafting is not an application operation. Keep version-two TOML at a separate
review path until the researcher has supplied every required field, resolved
contradictions, and approved the document for preview. Never pass an initialized
incomplete template to `experiment.add` as a complete design.

The declared `experiment.add` vector is preview-only. It pins the exact parent
Study, source bytes, bindings, destination, effects, readiness, limitations, and
`plan_digest`. Save its complete `ProvisioningPlanDocument` only in a location
chosen by the researcher. Do not extract or rebuild private plan members.

## Approval and execution

If the researcher rejects the draft or preview, stop without another
invocation. If the researcher approves the exact plan, invoke this literal
execution vector without a shell:

```json
[
  "agentic-researcher",
  "--project",
  "<project-directory>",
  "--json",
  "experiment",
  "add",
  "--plan",
  "<reviewed-plan-file>",
  "--approve-plan",
  "<exact-plan-digest>",
  "--actor",
  "<same-researcher-actor>",
  "--idempotency-key",
  "<researcher-supplied-key>"
]
```

The plan file is the complete preview document. Never invent the actor, key, or
digest. Any source, Study, binding, destination, actor, or plan change requires a
new preview. Matching-key replay verifies the exact installation; it is not a
new approval.

## Planning overrides

Before `experiment.plan`, ask whether each omitted parameter, seed, or resource
should continue to resolve from its reviewed source. Add only explicit
researcher-supplied overrides: repeat typed parameter or seed arguments and use
the dedicated resource options. Preserve TOML scalar types. Reject duplicate or
unknown identifiers, out-of-domain values, non-finite numbers, and ambiguous
strings before invocation. Never translate an override into a backend
expression or environment assignment.

## Typed output handling

- Exit 0 can mean previewed, installed, replayed, validated, or planned. Inspect
  the operation-specific status, readiness, and findings.
- Exit 2 can contain an invalid complete source or installed-target report.
  Preserve its findings and return to researcher review.
- Exits 3 through 8 and 70 carry `FrameworkError`; preserve `error.code`,
  `effect`, `retry`, exact references, and safe details.
- Planning can return exit 0 with blocked capability or approval findings. It
  creates no Run, attempt, evidence, reservation, or execution.
- No design operation establishes that a hypothesis is true or a validation
  threshold is scientifically justified.

Do not automatically retry a rejection or failure, switch transport, parse
human output, inspect generated state, or invoke DVC directly.

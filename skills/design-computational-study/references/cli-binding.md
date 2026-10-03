---
binding-contract: ar-cli-json-v1
skill: design-computational-study
preflight:
  required-context:
    - project
    - researcher-scientific-decisions
    - reviewed-study-source
    - actor
    - installation-decision
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: project.inspect
    command: [project, inspect]
    purpose: "Confirm the selected Project identity, boundaries, owners, existing Studies, and capability limits before drafting."
    required: [project]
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
      - "Inspection identifies current declarations and destinations; it does not approve a Study design."
    stop-condition: "Stop when the selected Project is absent, ambiguous, inaccessible, or incompatible."
  - operation: study.add
    command: [study, add]
    purpose: "Preview installation of one complete researcher-reviewed Study before requesting exact approval."
    required: [project, reviewed-study-source, actor]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - study
      - add
      - --source
      - <absolute-reviewed-study-file>
      - --actor
      - <researcher-actor>
      - --preview
    request-models: [StudyAddPreviewRequest, StudyAddExecutionRequest]
    result-models: [ProvisioningPlanDocument, StudyInstallationResult]
    error-model: FrameworkError
    effect: plan-bound-mutation
    policy-action: none
    approval: actor-key-plan-digest
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Preview copies nothing; execution installs exact reviewed bytes only at an absent conventional destination."
      - "Installation neither commits Git state nor establishes scientific adequacy."
    stop-condition: "Stop on an incomplete or invalid source, occupied destination, blocked readiness, changed plan, or absent researcher approval."
  - operation: study.validate
    command: [study, validate]
    purpose: "Validate the installed Study schema and relationships without interpreting scientific adequacy."
    required: [project, installed-study]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - study
      - validate
      - --study
      - <study-slug>
    request-models: [StudyValidateRequest]
    result-models: [SpecificationValidationReport]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 7, 8, 70]
    limitations:
      - "A structurally valid Study can still contain weak questions, assumptions, criteria, or evidence design."
    stop-condition: "Stop on exit 2 or valid=false and preserve every typed finding for researcher revision."
  - operation: study.plan
    command: [study, plan]
    purpose: "Review claim coverage, Experiment dependencies, evidence requirements, synthesis choices, gaps, and limits."
    required: [project, installed-study]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - study
      - plan
      - --study
      - <study-slug>
      - --source-traces
    request-models: [StudyPlanRequest]
    result-models: [StudyPlanPreview]
    error-model: FrameworkError
    effect: read-only
    policy-action: plan
    approval: none
    exits: [0, 2, 3, 5, 6, 7, 8, 70]
    limitations:
      - "Planning expands no sweep, reserves no work, and accepts no scientific conclusion."
    stop-condition: "Stop when required scientific intent, ancestry, or exact source information remains unresolved."
  - operation: project.doctor
    command: [project, doctor]
    purpose: "Report operational readiness for the installed Study without repairing the Project or changing the design."
    required: [project, installed-study]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --json
      - project
      - doctor
      - --study
      - <study-slug>
    request-models: [ProjectDoctorRequest]
    result-models: [ProjectReadinessReport]
    error-model: FrameworkError
    effect: read-only
    policy-action: none
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 70]
    limitations:
      - "Exit 0 can contain blocked or unsupported findings and performs no repair."
    stop-condition: "Report blocked or unsupported prerequisites without substituting tools or changing scientific decisions."
---

# Installed CLI binding

Invoke each declared `argv` as a literal argument vector after substituting only
separately obtained typed values. Global options precede the noun and verb.
Consume exactly one JSON document from stdout and validate it against a declared
result model or `FrameworkError`; stderr is diagnostic only.

## Draft and preview boundary

Drafting is not an application operation. Keep the version-two TOML at a
separate review path until the researcher has supplied every required field,
resolved contradictions, and approved the document for preview. Never pass an
initialized incomplete template to `study.add` as if it were complete.

The declared `study.add` vector is preview-only. It pins the exact source bytes,
Project ancestry, destination, effects, readiness, limitations, and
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
  "study",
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
digest. Any source, Project, destination, actor, or plan change requires a new
preview. Matching-key replay verifies the exact installation; it is not a new
approval.

## Typed output handling

- Exit 0 can mean previewed, installed, replayed, validated, planned, or
  diagnosed. Inspect the operation-specific status and findings.
- Exit 2 can contain an invalid complete source or installed-target report.
  Preserve its findings and return to researcher review.
- Exits 3 through 8 and 70 carry `FrameworkError`; preserve `error.code`,
  `effect`, `retry`, exact references, and safe details.
- Doctor exit 0 may still contain blocked or unsupported readiness. Exit 9 is
  an operational diagnostic outcome, not scientific evidence.
- No design operation accepts a claim, completes a Study, commits Git state,
  edits an occupied document, or creates a Run.

Do not automatically retry a rejection or failure, switch transport, parse
human output, inspect generated state, or invoke DVC directly.

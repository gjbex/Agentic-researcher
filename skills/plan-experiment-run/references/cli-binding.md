---
binding-contract: ar-cli-json-v1
skill: plan-experiment-run
preflight:
  required-context:
    - project
    - study
    - experiment
    - intended-overrides
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: project.inspect
    command: [project, inspect]
    purpose: "Confirm the selected Project identity, declarations, capabilities, owners, Studies, readiness findings, and limits."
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
      - "Inspection reports current declarations and readiness; it does not prove execution readiness or scientific adequacy."
    stop-condition: "Stop when required Project discovery, configuration, access, or integrity fails."
  - operation: project.doctor
    command: [project, doctor]
    purpose: "Diagnose the selected Study and Experiment prerequisites without repair or reservation."
    required: [project, study, experiment]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - project
      - doctor
      - --study
      - <study-slug>
      - --experiment
      - <experiment-slug>
    request-models: [ProjectDoctorRequest]
    result-models: [ProjectReadinessReport]
    error-model: FrameworkError
    effect: read-only
    policy-action: none
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 70]
    limitations:
      - "Exit 0 can contain blocked or unsupported findings and performs no repair."
    stop-condition: "Stop before planning when a required prerequisite remains blocked or unsupported."
  - operation: study.validate
    command: [study, validate]
    purpose: "Validate the selected Study structure, relationships, and evidence plan before resolving its design."
    required: [project, study]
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
      - "A valid structural report is not evidence that the Study design is scientifically adequate."
    stop-condition: "Stop on exit 2 or a report with valid=false and preserve every typed finding."
  - operation: study.plan
    command: [study, plan]
    purpose: "Resolve the Study design, Experiment dependency order, claim requirements, readiness gaps, and source traces."
    required: [project, study]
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
      - "Exit 0 can contain design and readiness gaps; no sweep is expanded and no execution is reserved."
    stop-condition: "Stop when required scientific intent or an exact source needed for resolution is missing."
  - operation: experiment.validate
    command: [experiment, validate]
    purpose: "Validate the selected Experiment ancestry, parameters, inputs, outputs, execution request, and declared checks."
    required: [project, study, experiment]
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
      - "Structural validation does not admit an executor and does not establish scientific adequacy."
    stop-condition: "Stop on exit 2 or a report with valid=false and preserve every typed finding."
  - operation: experiment.plan
    command: [experiment, plan]
    purpose: "Resolve one Experiment into scientific values, origins, exact identities, readiness, effects, and limitations without freezing a Run."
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
      - "The preview is not a frozen Run, reservation, approval, execution, or reproducibility claim."
      - "Parameter strings use TOML scalar syntax after argument processing; omitted overrides remain omitted."
    stop-condition: "Stop when a required source, identity, capability, scientific value, or authority is unavailable."
---

# Installed CLI binding

Use each `argv` value above as a literal argument vector. Substitute only the
separately obtained typed placeholder values. Do not join the vector into a
shell command, add pass-through flags, or infer a selector from the working
directory.

Global options precede the noun and verb. An explicitly selected Site file
takes precedence and must be an absolute trusted local path. If the researcher
chooses conventional Site discovery instead, remove the option and its value as
a pair; do not replace it with an ambient path guess.

## Typed output handling

Consume exactly one JSON document from stdout and validate it against the
declared result model or `FrameworkError`. Treat stderr as diagnostics only.

- Exit 0 means the read or preview completed. Inspect typed findings before
  calling anything valid or ready.
- Exit 2 from validation can be a completed invalid
  `SpecificationValidationReport`; report its findings and stop.
- Exits 3 through 8 and 70 carry `FrameworkError`. Preserve `error.code`,
  `effect`, `retry`, related exact references, and safe details.
- These planning operations do not use exits 9 or 10 as scientific/process
  outcomes and must not create `.research/`, `results/`, a Run, an attempt, an
  evidence manifest, a delivery descriptor, or a reservation.

Do not retry an unavailable capability through another transport or backend.
Do not invoke DVC directly. Ask for the missing Site/tool/input decision or
report the unsupported requirement.

## Overrides

Add an override only after the researcher supplies it explicitly:

- repeat `--parameter` with one `ID=TOML-SCALAR` argument;
- repeat `--seed` with one `ID=INTEGER` argument;
- use the typed resource options for CPU cores, GPU count, memory MiB, and wall
  time seconds; and
- use dirty-code intent only when the researcher explicitly requests it and the
  selected execution strategy supports it.

Preserve Boolean, integer, float, and quoted-string distinctions. Reject
duplicate IDs, arrays, tables, non-finite numbers, unquoted strings, unknown
members, and invalid combinations before invocation. Never translate an
override into a raw backend expression or environment assignment.

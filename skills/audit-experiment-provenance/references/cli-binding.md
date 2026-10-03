---
binding-contract: ar-cli-json-v1
skill: audit-experiment-provenance
preflight:
  required-context:
    - project
    - site
    - study
    - experiment
    - audit-purpose
    - audit-time-boundary
    - exact-evidence-selections-or-explicit-none
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: project.inspect
    command: [project, inspect]
    purpose: "Inventory current exact specification references, owners, capabilities, and readiness without mutation."
    required: [project, site]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - project
      - inspect
    request-models: [ProjectInspectRequest]
    result-models: [ProjectInspection]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Inspection describes current declarations and capabilities, not a historical Run contract or scientific adequacy."
    stop-condition: "Record configuration failure as an audit gap; do not repair it."
  - operation: project.doctor
    command: [project, doctor]
    purpose: "Inventory current scoped input and tool identities plus mutable, missing, stale, blocked, or unsupported readiness."
    required: [project, site, study, experiment]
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
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Doctor reports current mutable workspace and Site readiness; it is not exact historical evidence and performs no repair."
    stop-condition: "Preserve blocked or unsupported findings as gaps; do not invoke a provisioning operation."
  - operation: study.validate
    command: [study, validate]
    purpose: "Validate the selected current Study and return its exact specification reference when structurally valid."
    required: [project, site, study]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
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
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Structural validity is neither scientific adequacy nor accepted evidence."
    stop-condition: "Record invalid or unresolved Study configuration as a provenance gap."
  - operation: experiment.validate
    command: [experiment, validate]
    purpose: "Validate the selected current Experiment and return its exact specification reference when structurally valid."
    required: [project, site, study, experiment]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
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
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Validation does not plan, freeze, execute, or establish scientific sufficiency."
    stop-condition: "Record invalid or unresolved Experiment configuration as a provenance gap."
  - operation: study.get
    command: [study, get]
    purpose: "Relate supplied exact evidence selections to declared requirements and report projected states and missing evidence."
    required: [project, site, study, exact-evidence-selections-or-explicit-none]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - study
      - get
      - --study
      - <study-slug>
      - --evidence
      - <exact-evidence-selection-file>
    request-models: [StudyGetRequest]
    result-models: [StudyEvidenceView]
    error-model: FrameworkError
    effect: read-only
    policy-action: inspect
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 70]
    limitations:
      - "Repeat the evidence pair for each supplied selection; when explicitly none are supplied, omit the pair and report missing requirements."
      - "The evidence view does not accept claims or complete the Study."
    stop-condition: "Do not replace missing, stale, or invalid evidence with a current or latest Run."
  - operation: run.status
    command: [run, status]
    purpose: "Inspect lifecycle, exact snapshot selection, record inventory, payload availability, and integrity findings for one supplied Run."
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
      - "Current Run discovery does not replace the supplied exact selection and does not inline frozen Run contract values."
    stop-condition: "Record unavailable or corrupt lifecycle evidence as a gap; do not repair, retry, or substitute another Run."
---

# Installed CLI binding

Use each `argv` entry as a literal argument vector. Substitute only separately
obtained typed values, keep global options before the noun and verb, and consume
one JSON document from stdout as the declared result model or `FrameworkError`.
Never parse human output or stderr.

## Selection handling

Current Study and Experiment selectors identify the declarations being audited.
Record their exact references from validation. They must not be described as the
historical specifications of a supplied Run unless a typed public result proves
the match.

For each researcher-supplied exact `EvidenceSelection`, repeat the `--evidence`
pair on `study.get` and invoke `run.status` with its Run UUID. If the researcher
explicitly supplies none, omit `--evidence` and do not invoke status. Do not
construct a selection from status or discover a latest Run.

When separately supplied trusted exact Run, attempt, and manifest reference
documents exist, status may replace `--run <run-uuid>` with
`--run-ref <run-reference-file>`, `--attempt-ref <attempt-reference-file>`, and
`--manifest-ref <manifest-reference-file>`. Never obtain those files by probing
generated state.

## Evidence inventory

`project.doctor` exposes current `inputs`, `tools`, aggregate status, and
findings. `study.get` exposes declarations, exact accepted selections, projected
Run states, and missing findings. `run.status` exposes exact record references,
selected snapshot when resolvable, and artifact or integrity findings.

The version-one outputs do not inline the Run's frozen parameter values and
origins, input bindings, seeds, environment/dependency identities, resources,
expected outputs, or validation-check bodies. Record their exact Run owner and
mark the values `not exposed`. Do not substitute current doctor/validation facts
or read generated record files.

## Typed exits and immutability

- Exit 0 means the read-only operation returned a typed document; inspect every
  validity, readiness, missing, lifecycle, and integrity field.
- Exits 2 through 8 and 70 carry `FrameworkError`. Preserve code, retry advice,
  effect, related references, and safe details as audit findings.
- These vectors have no actor, idempotency key, preview, approval, or mutation.
  Snapshot Project state before and after only in a disposable test environment;
  ordinary audits rely on the declared read-only effects.

Never translate a clean audit into accepted synthesis, promotion, retention,
deletion eligibility, publication, or Study completion.

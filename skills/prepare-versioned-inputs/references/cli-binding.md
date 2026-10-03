---
binding-contract: ar-cli-json-v1
skill: prepare-versioned-inputs
preflight:
  required-context:
    - project
    - member-selector
    - input-classification
    - origin
    - ownership
    - preprocessing-limitations
    - intended-action
  missing-information: stop-before-invocation
  missing-authority: stop-before-mutation
operations:
  - operation: project.doctor
    command: [project, doctor]
    purpose: "Diagnose Site, declaration, backend, and exact-input readiness for the selected member without repair."
    required: [project, site, study]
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
    request-models: [ProjectDoctorRequest]
    result-models: [ProjectReadinessReport]
    error-model: FrameworkError
    effect: read-only
    policy-action: none
    approval: none
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 70]
    limitations:
      - "Exit 0 can contain blocked or unsupported findings and performs no repair or materialization."
    stop-condition: "Stop when a required Site, declaration, backend, or exact input remains blocked or unsupported."
  - operation: study.validate
    command: [study, validate]
    purpose: "Validate the selected Study before registering or materializing one of its datasets."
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
      - "Structural validity does not establish provenance, access rights, preprocessing adequacy, or scientific fitness."
    stop-condition: "Stop on exit 2 or a report with valid=false and preserve every typed finding."
  - operation: experiment.validate
    command: [experiment, validate]
    purpose: "Validate the selected Experiment before registering or materializing one of its inputs."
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
      - "Structural validity does not establish provenance, access rights, preprocessing adequacy, or scientific fitness."
    stop-condition: "Stop on exit 2 or a report with valid=false and preserve every typed finding."
  - operation: data.register
    command: [data, register]
    purpose: "Preview registration of one exact local regular-file dataset and propose its reviewed portable binding."
    required: [project, site, source, target, backend, study, dataset, origin, actor]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - data
      - register
      - --source
      - <absolute-source-file>
      - --target
      - <portable-target>
      - --backend
      - <backend-id>
      - --study
      - <study-slug>
      - --dataset
      - <dataset-id>
      - --dvc-metadata
      - <portable-target-dvc-metadata>
      - --origin
      - <source-origin>
      - --license-access
      - <known-license-or-access>
      - --actor
      - <researcher-actor>
      - --preview
    request-models: [DataRegisterPreviewRequest, DataRegisterExecutionRequest]
    result-models: [ProvisioningPlanDocument, DataRegistrationResult]
    error-model: FrameworkError
    effect: plan-bound-mutation
    policy-action: none
    approval: actor-key-plan-digest
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 70]
    limitations:
      - "Only absolute non-linked local regular files are accepted; source bytes remain researcher-owned and unchanged."
      - "The declared vector shows a DVC-backed Study dataset; filesystem-backed registration removes the metadata option, while an Experiment input uses the input selector variant below."
      - "The result proposes a declaration fragment but never installs it in a Study or Experiment."
    stop-condition: "Stop on an unsafe source or target, changed source identity, unavailable Site tool, non-local remote, unsupported access requirement, or any unready finding."
  - operation: data.materialize
    command: [data, materialize]
    purpose: "Preview restoration or verification of one already reviewed exact Study dataset binding."
    required: [project, site, study, dataset, actor]
    argv:
      - agentic-researcher
      - --project
      - <project-directory>
      - --site-config
      - <site-config-file>
      - --json
      - data
      - materialize
      - --study
      - <study-slug>
      - --dataset
      - <dataset-id>
      - --actor
      - <researcher-actor>
      - --preview
    request-models: [DataMaterializeRequest]
    result-models: [ProvisioningPlanDocument, DataMaterializationResult]
    error-model: FrameworkError
    effect: exact-binding-mutation
    policy-action: none
    approval: actor-key
    exits: [0, 2, 3, 4, 5, 6, 7, 8, 9, 70]
    limitations:
      - "Materialization requires an exact binding already installed in a version-2 declaration and never overwrites differing or unsafe target content."
      - "Filesystem-owned bindings can only verify already-present exact bytes; restoration is limited to the Site-selected local DVC remote."
    stop-condition: "Stop when the reviewed binding, exact bytes, local remote, tool identity, target state, or integrity check is unavailable or inconsistent."
---

# Installed CLI binding

Use each `argv` value as a literal argument vector. Substitute only separately
obtained values and never join the vector into a shell command. Global options
precede the noun and verb. Consume exactly one JSON document from stdout and
validate it against the declared result model or `FrameworkError`; stderr is
diagnostic only.

## Select exactly one member

The declared mutation vectors show a Study dataset. For an Experiment input,
replace the dataset option and value with the experiment selector followed by
the input selector and value. Never supply both member forms, omit their owning
Study, or infer a member from the working directory.

The registration vector shows a local DVC-backed binding. For a declared
filesystem backend, remove the metadata option and value as a pair. Never add a
metadata path for a filesystem binding. For DVC, the metadata path must be the
portable target with the required `.dvc` suffix; it is not a remote locator.

If license or access conditions are genuinely unknown, remove that optional
pair and record the unresolved fact in the preparation result. Never replace an
unknown with an invented permissive value. Origin is mandatory.

## Preview and execution

Registration execution does not repeat semantic arguments. Persist the exact
`ProvisioningPlanDocument`, then invoke the same global Project and Site
selection followed by `data register`, `--plan <preview-document>`,
`--approve-plan <plan-digest>`, `--actor <same-actor>`, and
`--idempotency-key <caller-key>`. A changed source, plan, actor, Project, or Site
must be previewed again. Do not approve a digest extracted from explanatory
prose.

Materialization execution repeats the exact owning member selector and actor,
replaces `--preview` with `--idempotency-key <caller-key>`, and relies on the
installed binding as its authority boundary. It does not accept a plan file or
plan digest.

## Typed outcomes

- Exit 0 means the operation completed; inspect typed readiness and status
  before claiming ready, registered, restored, verified, or replayed.
- Exit 2 reports invalid arguments or an invalid declaration; a validation
  report can also complete with `valid=false`.
- Exit 3 reports a missing or stale exact reference, including source bytes
  changed after preview.
- Exit 4 reports an occupied or otherwise not-ready target. Do not overwrite,
  remove, rename, or repair it automatically.
- Exit 5 reports missing authority or approval.
- Exit 6 reports an unavailable or unsupported capability, including a missing
  admitted executable, incompatible Site binding, or unsupported backend.
- Exit 7 reports integrity failure such as a checksum mismatch.
- Exit 8 reports storage or materialization failure, and exit 9 reports an
  admitted subprocess failure. Preserve the typed error and partial-effect
  account rather than retrying through a backend tool.
- Exit 70 is an internal framework failure. Preserve its operation identifier
  and do not guess whether mutation occurred.

No operation in this binding authorizes a network remote, credential lookup,
URL fetch, arbitrary shell, direct backend invocation, automatic Spec edit, or
version-control commit. Report such requirements before mutation and ask the
researcher to choose a supported local workflow or stop.

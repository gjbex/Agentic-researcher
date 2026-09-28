# Reviewed specification onboarding

Milestone M4 work package 7 installs complete researcher-authored version-two
Study and Experiment TOML without inferring or rewriting scientific content.
The installed bytes, conventional destination, Project ancestry, selected Study,
exact input bindings, and source file identity are all covered by the approved
provisioning plan.

## Command flow

Preview and review a Study installation:

```bash
agentic-researcher --project /absolute/project --json study add \
  --source /absolute/reviewed-study.toml \
  --actor researcher:name --preview > study-plan.json

agentic-researcher --project /absolute/project --json study add \
  --plan study-plan.json --approve-plan sha256:<digest> \
  --actor researcher:name --idempotency-key add-study-v1
```

Install an Experiment only after its exact Study exists:

```bash
agentic-researcher --project /absolute/project --json experiment add \
  --study study-id --source /absolute/reviewed-experiment.toml \
  --actor researcher:name --preview > experiment-plan.json

agentic-researcher --project /absolute/project --json experiment add \
  --plan experiment-plan.json --approve-plan sha256:<digest> \
  --actor researcher:name --idempotency-key add-experiment-v1
```

The plan file is a complete public `ProvisioningPlanDocument`; no private JSON
member needs to be extracted. Execution accepts no semantic flags alongside the
plan. Same-key replay verifies the exact installed bytes, while a changed source,
Study, Project, binding, approval, or occupied destination fails without
overwriting anything.

## Validation and readiness

Preview uses the same discriminated version-two Study/Experiment models and the
same exact input-verification service used by Run planning. It reports a stable
machine-readable checklist for source, version, relationships, bindings, and
destination. Missing bindings and stale payloads block execution. The
deterministic files under `research/templates/` remain drafting aids: their
explicit placeholder field is rejected by strict model validation and they
cannot be installed or executed.

After installation, run:

```bash
agentic-researcher --project /absolute/project \
  --site-config /absolute/site.toml --json project doctor \
  --study study-id --experiment experiment-id
```

Doctor retains its stable schema, Git, DVC, input, environment, Site, owner, and
execution checklist. When the independent prerequisites are ready, the final
execution finding is produced by the production `experiment plan` admission
path. Git review and commit remain explicit researcher actions; installation
does not commit, reset, normalize, or edit an occupied TOML file.

## Boundaries

- Only complete strict version-two Study and Experiment documents are admitted.
- Source bytes are copied unchanged to the conventional absent path.
- Every declared Study dataset and selected Experiment input must have a current
  exact SHA-256/size binding owned by a declared backend.
- Scientific correctness is not inferred from schema or setup readiness.
- Network inputs, lossless editing, schema migration, automatic Git operations,
  accepted synthesis, and publication remain outside this operation.

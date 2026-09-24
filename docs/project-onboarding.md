# Project initialization and readiness diagnosis

Milestone M4 work package 3 implements the first two onboarding operations:
exact initialization of a new Project and read-only diagnosis of an existing
checkout. It does not initialize Git/DVC or prepare the environment, Site,
inputs, or active scientific specifications.

## Initialize from an empty destination

Run preview from the directory that will hold the plan file. Global options
must precede `project init`:

```bash
agentic-researcher --json project init \
  --destination /absolute/path/to/new-project \
  --template local-dvc-v1 \
  --project-id my-project \
  --title "My research project" \
  --owner "Researcher Name" \
  --actor researcher:me \
  --preview > project-init-plan.json
```

Preview creates no destination, bootstrap descriptor, cache, or other state.
Review the complete proposed document bytes, ordered effects, readiness
findings, Project UID, and `plan_digest` in `project-init-plan.json`. Execute
only that exact plan, using the same actor:

```bash
agentic-researcher --json project init \
  --plan project-init-plan.json \
  --approve-plan sha256:<plan_digest> \
  --actor researcher:me \
  --idempotency-key initialize-my-project
```

Plan files are confined relative inputs, so invoke execution from the directory
containing the plan. The destination must still be absent or empty. A path that
became occupied after preview is a conflict and is never overwritten. Repeating
the exact execution with the same key verifies each created path and returns
`replayed`; changing the plan under that key is an idempotency conflict.

The `local-dvc-v1` starter creates a complete strict `project.toml`, ignore
rules, documentation, conventional `data/` and `research/studies/` directories,
and versioned Study/Experiment drafting aids under `research/templates/`.
Those aids are visibly incomplete, remain outside the discoverable active tree,
and deliberately fail strict Study/Experiment validation until a researcher
supplies the scientific claims, assumptions, inputs, parameters, expected
outputs, and checks.

Initialization does not run or commit Git, initialize DVC, invoke an ambient
executable, or infer scientific content. Before the Project owner exists,
delivery state is destination-scoped below
`${XDG_STATE_HOME:-$HOME/.local/state}/agentic-researcher/bootstrap/`. Completion
publishes the immutable provisioning manifest below the new Project's generated
records owner.

## Diagnose a checkout without repair

```bash
agentic-researcher --project /absolute/path/to/project project doctor
agentic-researcher --json --project /absolute/path/to/project \
  --site-config /absolute/path/to/site.toml \
  project doctor --study my-study --experiment my-experiment
```

Doctor reports stable, independent findings for Project/schema, Git, DVC,
selected inputs, locked environment declarations, Site binding, generated owner,
and aggregate execution readiness. Missing prerequisites are blocked findings
with remedies and still return exit 0 when inspection itself completed. Doctor
does not acquire a delivery reservation, create a lock, repair metadata, invoke
Git/DVC, or write any Project/Site file.

The initial Project is expected to remain blocked: Git/DVC, a locked environment,
a Site profile, exact input bindings, and complete active Study/Experiment Specs
belong to later onboarding work packages and explicit researcher review.

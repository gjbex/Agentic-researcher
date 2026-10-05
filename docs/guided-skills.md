# Guided skills: installation and supported local workflow

The eight first-party skills are a **separate repository artifact**. The
canonical bundle is [`skills/`](../skills/); Python wheels and source archives
provide the `agentic-researcher` command but intentionally do not embed a
second copy of the skills. Keep the two artifacts at compatible repository or
release revisions.

## Install or update the two artifacts

A supported skill host can discover a directory containing `SKILL.md` files and
can invoke a command available on its `PATH`. The host is responsible for its
own skill-root location, refresh/restart behavior, and permission model; this
project does not install into a user-global directory automatically. A host
that does not support normal discovery can invoke a selected skill explicitly,
for example `$plan-experiment-run`.

Copy the entire canonical bundle from one reviewed checkout or release into the
host's configured skill root. For a local host whose configured root is
`$HOME/.codex/skills`, a copy is:

```bash
checkout=/absolute/path/to/agentic-researcher
skill_root="$HOME/.codex/skills"
mkdir -p "$skill_root"
cp -a "$checkout/skills/." "$skill_root/"
```

Install the matching CLI separately. A wheel is the usual choice; replace the
path with the reviewed source archive when that is the selected distribution.

```bash
uv tool install --force /absolute/path/to/agentic_researcher-0.1.0-py3-none-any.whl
agentic-researcher --help
```

The skills require this installed public CLI and use its documented `--json`
operations. They do not need, install, or invoke DVC directly. A host should
make no claim that a copied skill is usable until `agentic-researcher` is on the
host's `PATH` and the selected Project/Site supplies the required capability.

To update, replace the copied directories as one reviewed bundle and update the
CLI to the compatible release before starting a new workflow. Removing a skill
means deleting only its named directory from the configured skill root; removing
the CLI is a separate `uv tool uninstall agentic-researcher` action. Neither
operation removes Project `.research/` state, results, source data, or a Site
configuration. Do not copy the bundle into the Python package, a Project's
generated state, or an unreviewed cache.

## Copyable, bounded workflow

This is the supported synchronous/local workflow. It assumes a Project with a
reviewed `project.toml`, a trusted explicit Site configuration, and complete
researcher-authored Study and Experiment TOML held outside their final
destinations. It deliberately does not make scientific choices, approve a
preview, or create a background job.

```bash
project=/absolute/path/to/project
site=/absolute/path/to/site.toml
study=research-question
experiment=controlled-experiment
actor=researcher:alice
study_source=/absolute/path/to/reviewed-study.toml
experiment_source=/absolute/path/to/reviewed-experiment.toml
```

First inspect the Project and draft the Study with the researcher. The design
skill must stop if the question, claims, assumptions, criteria, or source TOML
is incomplete.

```bash
agentic-researcher --project "$project" --json project inspect
agentic-researcher --project "$project" --json study add \
  --source "$study_source" --actor "$actor" --preview > study-plan.json
```

`study-plan.json` is one `ProvisioningPlanDocument`: it includes an exact
`plan_digest`, source identity, destination, effects, readiness, and findings.
Review the complete document. If the researcher declines it, stop. If they
approve that exact document, use their supplied idempotency key and copy the
returned digest exactly; never derive either value from a summary. The saved
plan filename must be relative to the invocation directory:

```bash
agentic-researcher --project "$project" --json study add \
  --plan study-plan.json --approve-plan '<exact-plan-digest>' \
  --actor "$actor" --idempotency-key '<researcher-supplied-key>'
agentic-researcher --project "$project" --json study validate --study "$study"
agentic-researcher --project "$project" --json study plan --study "$study" --source-traces
```

The install result is a `StudyInstallationResult`; validation is a
`SpecificationValidationReport`; planning is a `StudyPlanPreview`. Exit zero
from any read operation is not scientific approval: preserve its typed
findings.

Repeat the same preview/review/approval boundary for the Experiment. It cannot
be installed until its parent Study and all researcher-owned choices are valid.

```bash
agentic-researcher --project "$project" --json experiment add \
  --study "$study" --source "$experiment_source" --actor "$actor" \
  --preview > experiment-plan.json
agentic-researcher --project "$project" --json experiment add \
  --plan experiment-plan.json --approve-plan '<exact-plan-digest>' \
  --actor "$actor" --idempotency-key '<researcher-supplied-key>'
agentic-researcher --project "$project" --json experiment validate \
  --study "$study" --experiment "$experiment"
agentic-researcher --project "$project" --site-config "$site" --json experiment plan \
  --study "$study" --experiment "$experiment" --source-traces
```

The last command returns a `RunPlanPreview`. Its `readiness` entries must be
inspected; an exit-zero preview can still be blocked. If a declared exact input
is missing, use `$prepare-versioned-inputs` to preview materialization and stop
unless its typed result reports an admitted source and target:

Before DVC-backed planning or submission, review the installed Study and
Experiment declarations as researcher-owned source changes and commit the
approved versions. DVC planning admits a clean Git baseline unless the Project
explicitly permits a separately recorded dirty state. The commit records the
reviewed scientific contract that the following Run will freeze:

```bash
git diff --check
git diff -- research/studies/"$study"
git add research/studies/"$study"
git commit -m "Install reviewed $study study and $experiment experiment"
git status --short
```

Stop and resolve any remaining status output before proceeding. Do not use this
commit to imply scientific acceptance: it records reviewed source, while Run
validation and later Study review evaluate the resulting evidence.

```bash
agentic-researcher --project "$project" --site-config "$site" --json data materialize \
  --study "$study" --dataset '<reviewed-dataset-id>' --actor "$actor" --preview
```

The result is a `ProvisioningPlanDocument`; execution uses the same vector
without `--preview`, plus a researcher-supplied idempotency key. Do not
substitute an arbitrary file, remote, credential, or DVC command.

When the plan is ready, preview execution first. Submission is synchronous and
creates neither a background job nor a retry handle.

```bash
run_key='<researcher-supplied-key>'
agentic-researcher --project "$project" --site-config "$site" --json run submit \
  --study "$study" --experiment "$experiment" --actor "$actor" \
  --idempotency-key "$run_key" --source-traces --preview
```

Present the returned `RunPlanPreview` (readiness, effects, identities, and
limits) and stop without execution if authorization or policy admission is
absent. After explicit authorization, remove only `--preview` and save the
complete resulting JSON as an exact selection source:

```bash
agentic-researcher --project "$project" --site-config "$site" --json run submit \
  --study "$study" --experiment "$experiment" --actor "$actor" \
  --idempotency-key "$run_key" --source-traces > submitted-run.json
```

This returns `RunSubmissionResult`. Call the Run scientifically satisfied only
when `outcome` is `satisfied`; exit 9 means invocation/process failure and exit
10 means completed checks were unsatisfied. Retain the returned exact
`selection` rather than reconstructing it from Project state. For example, this
copies the public `EvidenceSelection` object without reading generated state:

```bash
python -c 'import json,sys; json.dump(json.load(open(sys.argv[1]))["selection"], open(sys.argv[2], "w"))' \
  submitted-run.json source-selection.json
```

For a separately requested comparison, supply two complete public
`EvidenceSelection` JSON documents. Preview it, inspect comparability, then
repeat the same vector without `--preview` only after authorization:

```bash
agentic-researcher --project "$project" --site-config "$site" --json run compare \
  --left /absolute/path/to/left-selection.json \
  --right /absolute/path/to/right-selection.json --actor "$actor" \
  --idempotency-key '<researcher-supplied-key>' --preview
```

The preview is `ComparisonPreview`; the authorized result is
`RunComparisonResult`. They report observations and compatibility, not causal
or accepted-scientific conclusions.

For exact reproduction, start without an environment-change opt-in, review all
identity findings, and execute only when they are ready and the researcher has
authorized the identical intent:

```bash
agentic-researcher --project "$project" --site-config "$site" --json run reproduce \
  --source "$PWD/source-selection.json" --actor "$actor" \
  --idempotency-key '<researcher-supplied-key>' --preview
```

The preview is `ReproductionPreview`; the execution result is
`RunReproductionResult`. The only bounded opt-in is
`--allow-environment-change`, and only when a fresh no-change preview shows
that environment identity is the sole blocked difference. It never waives
source, code, input, or other identity changes.

Finally use `$audit-experiment-provenance` for read-only review. It can call
`project inspect`, `project doctor`, Study/Experiment validation, `study get`,
and `run status`; its `RunStatusView` inventories lifecycle and evidence but
does not synthesize, publish, retain, delete, retry, or accept a conclusion.
All commands consume one JSON document from stdout. A `FrameworkError` on exits
2 through 8 or 70 is typed protocol data; preserve its code and details instead
of parsing stderr or retrying through another transport.

For the complete operation vectors, public models, effects, approvals, exits,
and limitations, consult the selected skill's
[`references/cli-binding.md`](../skills/plan-experiment-run/references/cli-binding.md).
The [skill contract](skill-contracts.md) defines the supported bundle boundary.

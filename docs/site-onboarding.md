# Local Site and tool bindings

Milestone M4 work package 5 implements exact creation and read-only verification
of one local `SiteProfile` v1. The Site file binds an existing Project UID to
explicit executable paths and, when requested, private roots for isolated DVC
workspaces and local DVC objects. It is trusted machine-local state and must not
be committed to the Project.

## Preview the complete Site profile

Create the locked environment first. Then select every executable by identifier
and absolute path. The identifier must match the first `argv` member used by a
local Experiment; DVC execution uses the reserved identifier `dvc`.

```bash
PROJECT=/absolute/path/to/project
SITE_FILE=/absolute/path/to/local/site.toml
PYTHON_FILE="$PROJECT/.venv/bin/python"

agentic-researcher --project "$PROJECT" --json site init \
  --output "$SITE_FILE" \
  --profile-id local-research \
  --executable "python=$PYTHON_FILE" \
  --allocation-root /absolute/private/path/dvc-workspaces \
  --object-remote-root /absolute/private/path/dvc-objects \
  --remote-name local-objects \
  --actor researcher:me \
  --preview > site-plan.json
```

Preview is read-only. It hashes the resolved bytes of each explicitly selected
executable, pins `project.toml` and the Project UID, renders the complete strict
TOML document, and checks that the output and optional roots are absent,
symlink-free, and mutually non-overlapping. The Site output and DVC roots must
be outside the Project. When DVC roots are supplied, all three DVC options are
required together.

Review the document, effects, executable identities, readiness findings,
limitations, and `plan_digest`. Execution never searches `PATH`, adds another
Project to an existing Site file, or accepts credentials and unsupported v1
fields.

## Create the approved bindings

Run execution from the directory containing the relative plan file:

```bash
agentic-researcher --project "$PROJECT" --json site init \
  --plan site-plan.json \
  --approve-plan sha256:<plan-digest> \
  --actor researcher:me \
  --idempotency-key create-local-site
```

The command rechecks every executable and Project identity before mutation. It
creates only the approved absent paths: DVC roots use mode `0700` and the Site
file uses mode `0600`, all owned by the invoking user. A path that became
occupied is a conflict. A same-key restart or replay verifies exact bytes,
ownership, permissions, and roots instead of overwriting anything.

The immutable provisioning manifest is stored under the Project's generated
records owner. It records local binding paths and exact executable/effect
identities but is operational provenance, not scientific Run evidence.

## Verify without repair

Select the Site file explicitly or through the normal Site discovery order:

```bash
agentic-researcher --project "$PROJECT" \
  --site-config "$SITE_FILE" --json site verify
```

Verification loads the Site through the production configuration parser and
checks its latest durable initialization manifest, exact bytes, single matching
Project section, non-secret provenance projection, executable bytes and
executability, root separation, ownership, and permissions. It never creates a
missing path, changes permissions, edits TOML, or probes an ambient executable.

Site initialization establishes local trust bindings. It does not install
packages, configure credentials, validate DVC plugins or remotes, create data
bindings, or prove that a scientific Experiment is complete. Data registration
and restoration use these bindings through the separate
[data onboarding commands](data-onboarding.md); environment, backend, and Run
planning checks remain operation-specific.

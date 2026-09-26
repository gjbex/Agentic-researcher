# Registering and restoring one local dataset

Milestone M4 work package 6 implements one bounded regular-file input path. It
registers bytes already owned by a researcher, stores a DVC-owned copy in one
Site-bound local filesystem remote, returns an exact binding fragment for
researcher review, and restores that reviewed binding in a fresh checkout. It
does not infer or edit scientific declarations.

## Register explicit bytes

The Project must be a Git repository. Select a strict Site profile containing
the exact `dvc` executable plus an existing private object-remote root. The
source must be an absolute, symlink-free regular file; the target and standalone
pointer are portable Project-relative paths.

```bash
PROJECT=/absolute/path/to/project
SITE_FILE=/absolute/path/to/local/site.toml

agentic-researcher --project "$PROJECT" --site-config "$SITE_FILE" --json \
  data register \
  --source /absolute/path/to/researcher-input.csv \
  --target data/researcher-input.csv \
  --backend dvc \
  --study my-study --dataset observations \
  --dvc-metadata data/researcher-input.csv.dvc \
  --origin "Instrument export 2026-09-25" \
  --license-access "Internal research use" \
  --actor researcher:me --preview > data-registration-plan.json
```

Preview reads and pins the source SHA-256, size, local file token, Project,
backend, Site executable, and local remote without changing them. Review the
five ordered effects, binding, TOML fragment, limitations, and plan digest.
The initial DVC profile supports a standalone `TARGET.dvc` pointer; pipeline
lock mutation, directories, URLs, globs, stdin, special files, and network
remotes are unsupported.

Execute the exact reviewed plan from the directory containing its relative plan
file:

```bash
agentic-researcher --project "$PROJECT" --site-config "$SITE_FILE" --json \
  data register --plan data-registration-plan.json \
  --approve-plan sha256:<plan-digest> \
  --actor researcher:me --idempotency-key register-observations
```

Execution rechecks the source before and after its no-follow, create-once copy.
It initializes DVC when needed, writes the host path only to
`.dvc/config.local`, creates the pointer and ignore rule through documented DVC
CLI operations, pushes the exact object, and verifies SHA-256, size, DVC object
identity, and the local replica. The source is never moved, edited, or deleted.
A differing occupied target, pointer, or remote binding is a conflict.

The JSON result contains an `InputContentContract` and proposed TOML fragment,
not a fabricated exact Spec reference. Insert the fragment beneath the selected
member of a complete researcher-reviewed v2 Study or Experiment document. Then
review and commit the portable `.dvc`/ignore and Spec changes with ordinary Git.
Never commit `.dvc/config.local`, cache contents, the materialized payload, Site
configuration, or provisioning records.

## Restore a reviewed binding

After cloning the committed Project and creating/selecting a compatible Site
profile, preview the exact installed declaration:

```bash
agentic-researcher --project "$PROJECT" --site-config "$SITE_FILE" --json \
  data materialize --study my-study --dataset observations \
  --actor researcher:me --preview
```

For an Experiment-owned input, use `--study`, `--experiment`, and `--input`.
Materialization does not accept a caller-supplied checksum, pointer, remote, or
raw DVC option. It resolves the exact v2 member binding, verifies the owning
backend and Git-owned pointer, binds only the Site-selected local remote, and
then restores or verifies the declared target:

```bash
agentic-researcher --project "$PROJECT" --site-config "$SITE_FILE" --json \
  data materialize --study my-study --dataset observations \
  --actor researcher:me --idempotency-key restore-observations
```

The existing materialization adapter checks the local replica before invoking
DVC, admits the complete destination closure, and verifies final framework
SHA-256 and size independently of DVC's supporting object hash. Same-key replay
re-verifies the payload and metadata. A different occupied target is never
overwritten. A plain-file binding can only verify bytes already present; it has
no portable restoration owner.


# Locked reference-environment preparation

Milestone M4 work package 4 implements the bounded `python-uv-v1` profile. It
prepares Python dependencies from an exact `pyproject.toml` and `uv.lock` into
one declared Project-relative directory. It does not install the Project package,
run Project build hooks, prepare system libraries, or create a Site profile.

## Preview and approve the exact synchronization

The Project must contain valid `project.toml`, `pyproject.toml`, and `uv.lock`
files. Select physical executable files rather than symlink or `PATH` aliases:

```bash
UV_FILE=$(realpath "$(command -v uv)")
PYTHON_FILE=$(realpath "$(command -v python3)")

agentic-researcher --project /absolute/path/to/project --json \
  environment prepare \
  --profile python-uv-v1 \
  --uv "$UV_FILE" \
  --python "$PYTHON_FILE" \
  --environment .venv \
  --actor researcher:me \
  --preview > environment-plan.json
```

Preview is read-only. It hashes the three Project documents and both executable
files, probes exact uv and CPython versions, checks lock freshness offline,
checks interpreter compatibility, and reports destination and network-policy
readiness. Review the pinned identities, `network_mode`, complete
`sync_arguments`, effects, limitations, and `plan_digest`.

Execute only the reviewed plan, from the directory containing its relative plan
file:

```bash
agentic-researcher --project /absolute/path/to/project --json \
  environment prepare \
  --plan environment-plan.json \
  --approve-plan sha256:<plan-digest> \
  --actor researcher:me \
  --idempotency-key prepare-reference-environment
```

The only admitted mutation command is an exact `uv sync --locked` projection.
It disables default dependency groups, Project installation, managed-Python
downloads, ambient uv configuration, progress output, and shell evaluation.
The explicitly selected Python file is used only to create the environment.

If Project policy denies `network-access`, the approved command also contains
`--offline`; every required artifact must already exist in the configured uv
cache. Otherwise normal locked index access is permitted, but this profile does
not configure indexes or credentials. Cache availability is operational state,
not environment identity or proof that another host can recreate the lock.

An occupied destination is never replaced or adopted by a new delivery. An
interrupted same-key delivery may reconcile an environment only when uv's
read-only synchronization check, the exact interpreter, installed inventory,
and preparation receipt all agree. The environment remains local generated
state and must not be committed.

## Verify without repair

```bash
agentic-researcher --project /absolute/path/to/project --json \
  environment verify --environment .venv
```

Verification performs no synchronization or repair. It checks the latest
durable preparation manifest, exact Project/lock/uv/bootstrap-Python identities,
the prepared interpreter, the normalized installed-distribution inventory, the
local preparation receipt, and `uv sync --check`. Missing packages, stale
sources or tools, an incompatible interpreter, receipt corruption, and
post-install inventory drift are typed failures.

The recorded identity proves this specific lock-backed Python environment was
prepared and checked on this host. It does not capture operating-system
libraries, compilers, MPI, GPU drivers, containers, alternate package managers,
or the scientific adequacy of any dependency.

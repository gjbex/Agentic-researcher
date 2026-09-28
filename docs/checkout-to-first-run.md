# Checkout to first Run

Milestone M4 work package 8 closes the local onboarding path through installed
`agentic-researcher` processes. The workflow starts with an absent Project,
finishes one scientifically satisfied Run, clones only committed portable
sources, restores the declared input, and creates a distinct linked reproduction
plus its exact comparison.

## Local prerequisites

The supported profile requires Git, CPython 3.11 through 3.14, uv 0.12.10, DVC
3.67.1, a populated uv cache when Project policy denies network access, one
researcher-owned regular-file input, and local filesystem space for DVC objects
and isolated workspaces. Resolve uv, Python and DVC to physical executable files
before preview. Site files, executable paths, caches and object roots are
host-local and must not be committed.

## Copyable reference workflow

From the repository root, the following command runs the complete public-command
journey against the versioned tiny study. It starts with an absent Project and
finishes with a satisfied first Run plus a satisfied linked reproduction and
comparison in a fresh clone:

```bash
uv sync --locked --group dvc-test

REFERENCE_WORKSPACE=$(mktemp -d)
env \
  UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}" \
  DVC_SITE_CACHE_DIR="$REFERENCE_WORKSPACE/dvc-site-cache" \
  uv run --isolated --locked --group dvc-test \
  python scripts/check_onboarding.py \
  --command "$(realpath .venv/bin/agentic-researcher)" \
  --workspace "$REFERENCE_WORKSPACE/checkout-to-first-run" \
  --fixture "$(realpath examples/tiny-study)" \
  --pyproject "$(realpath pyproject.toml)" \
  --lock "$(realpath uv.lock)" \
  --uv "$(realpath "$(command -v uv)")" \
  --python "$(realpath .venv/bin/python)" \
  --dvc "$(realpath .venv/bin/dvc)"
```

The final JSON reports `"first_run_outcome": "satisfied"`,
`"reproduction_outcome": "satisfied"`, and
`"reproduction_compared": true`. The workspace is intentionally retained for
inspection. It contains the initial Project, fresh clone, plan documents, local
Site files, and private DVC roots; remove it only after reviewing those effects.

`scripts/check_onboarding.py` is a standard-library command ledger, not an
alternate implementation or a package-internal helper. It imports no framework
code and invokes independent installed `agentic-researcher` processes. In exact
order it performs:

1. `project init --preview`, followed by exact plan-approved `project init`;
2. explicit Project-policy/scientific-source review, `git init`, `git add`, and
   `git commit`;
3. `environment prepare --preview`, exact plan-approved preparation, and
   `environment verify`;
4. `site init --preview`, exact plan-approved creation, and `site verify`;
5. `data register --preview` and exact plan-approved registration;
6. researcher review of the returned binding, then preview and exact
   plan-approved `study add` and `experiment add`;
7. explicit `git add` and `git commit` of portable sources;
8. `experiment plan`, selected `project doctor`, and `run submit`;
9. `git clone --no-hardlinks` of only the committed portable state;
10. fresh-clone environment and Site preview, creation, and verification, plus
    explicit transfer of the supplied offline local object store;
11. `data materialize`, selected `project doctor`, and a fresh-clone
    `run submit`; and
12. extraction of that exact evidence selection, followed by
    `run reproduce --preview` and `run reproduce`.

The fixture supplies a small known scientific program and researcher-reviewed
source documents so that this reference is executable. It does not authorize
copying those scientific claims into another Project. For a real study, replace
the fixture sources and explicit review steps with the researcher's own complete
program, Study, Experiment, input, and validation criteria; use the linked
operation guides below for the same exact command forms.

## Distribution acceptance

The repository's literal two-distribution acceptance is separately copyable as:

```bash
uv sync --locked --group dvc-test
uv build --out-dir dist
uv run --isolated --locked --no-group dvc-test \
  python scripts/check_distribution.py \
  --project examples/tiny-study \
  --onboarding-fixture examples/tiny-study \
  --dvc "$(realpath .venv/bin/dvc)" \
  dist/*.whl dist/*.tar.gz
```

Each artifact is installed into a fresh environment outside the checkout. Its
base dependency set is checked to exclude DVC, while the explicitly supplied
DVC executable is bound through `site init`. The reusable command ledger is
[`scripts/check_onboarding.py`](../scripts/check_onboarding.py); it imports no
package code and invokes the installed CLI in independent subprocesses.

## Researcher sequence

Every mutating onboarding operation uses the same two steps: emit a JSON preview
to a relative plan file, review its `plan_digest`, then execute that exact file
with `--approve-plan`, an actor and an idempotency key. The detailed command
forms are in the [Project](project-onboarding.md),
[environment](environment-onboarding.md), [Site](site-onboarding.md),
[data](data-onboarding.md), and [specification](specification-onboarding.md)
guides. The dependency order is:

1. Preview and execute `project init`. Expect `project.toml`, `.gitignore`,
   `.dvcignore`, research documentation, and inactive drafting aids. No Git or
   DVC repository exists yet.
2. Review `project.toml`. The starter deliberately requires execution approval;
   the accepted fixture explicitly changes only the `execute` decision to
   `allow`. Add the reviewed `pyproject.toml`, `uv.lock`, scientific programs,
   `dvc.yaml`, and parameter file, then initialize Git and commit this portable
   baseline.
3. Preview/execute `environment prepare`, then run `environment verify`. Expect
   an ignored `.venv/` and its local preparation receipt.
4. Preview/execute `site init` with both `python=<prepared interpreter>` and
   `dvc=<physical DVC executable>`, then run `site verify`. The Site TOML,
   workspace root and object root remain outside the Project.
5. Preview/execute `data register`. Review the returned
   `proposed_toml_fragment`; it is the source of the exact binding rather than a
   hand-written checksum. Expect `.dvc/`, `data/TARGET.dvc`, the ignored payload,
   and a host path only in `.dvc/config.local`.
6. Insert that fragment into a complete researcher-reviewed version-two Study.
   Preview/execute `study add`, then `experiment add`. Review and commit the
   Study, Experiment, DVC pointer/ignore metadata and other portable sources.
7. Require selected `project doctor` and `experiment plan` to be ready. Submit
   the first Run with `run submit`; its JSON `outcome` must be `satisfied`.
   Immutable records and artifacts appear beneath ignored `results/`.
8. Clone the committed Project. Before provisioning, verify that the clone has
   no payload, `.venv`, `.research`, `results`, DVC cache, local DVC config or
   Site profile. Repeat environment and Site preparation, supply the offline
   object store to the Site-selected local object root, and invoke only
   `data materialize` to restore the payload.
9. After doctor/planning readiness, submit a source Run in the clone and write
   only its returned `selection` object to a relative JSON file. Preview and
   execute `run reproduce --source source-selection.json`. The result must
   contain a distinct satisfied Run and a non-null exact comparison.

Ordinary Git commands are visible researcher actions. No researcher step calls
DVC directly, writes a Site document by hand, or supplies a checksum to
materialization. `results/` remains ignored by Git but is intentionally not in
`.dvcignore`, because declared DVC experiments may own outputs below it.

## Ownership and expected state

| State | Expected location and treatment |
|---|---|
| Project, Study, Experiment, programs, lock, DVC pipeline/pointer metadata | Portable Git-owned source; review and commit |
| Registered input payload | DVC-owned and Git-ignored; exact SHA-256 and size remain in the reviewed v2 declaration |
| `.dvc/config.local`, DVC cache, `.venv`, Site file, executable paths | Local-only; never commit |
| Site workspace and object roots | Outside the Project; private local state |
| `.research/` | Ignored transient coordination state |
| `results/` records and artifacts | Ignored generated/durable local evidence; not portable source |

At both completion points `git status --porcelain=v1 --untracked-files=all` is
empty. The accepted fixture contains 19 tracked portable paths, while Site,
environment, caches, workspaces, materialized data and results stay ignored or
external.

## Unsupported capability

This local closure does not cover URLs, network/object-store remotes,
credentials, conda/Spack/Nix/containers, system packages, MPI/GPU runtimes,
schedulers, arbitrary installer hooks, lossless editing of occupied TOML, MCP,
publication, hosted compatibility, or automatic Git operations. Supplying or
synchronizing the offline uv/DVC stores remains an explicit local prerequisite.

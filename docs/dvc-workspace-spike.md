# M3 WP1 native-DVC workspace capability spike

- Date: 2026-09-18
- Scope: independent local checkouts, exact native revision/object transfer
- Governing decision: [ADR 0011](adr/0011-application-cli-and-local-workspaces.md)
- Executable evidence: [test_dvc_workspace_spike.py](../tests/integration/test_dvc_workspace_spike.py)

This is a disposable capability experiment for the
[M3 WP1 gate](implementation_plans/M3_PLAN.md). It does not implement production
workspace allocation, trusted composition, path confinement, promotion, or CLI
commands. Fixture setup reuses the existing offline tiny-study repository
builder; no execution/comparison test helper restores baseline files.

## Reproduce the experiment

From the framework repository root:

```bash
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  python scripts/check_dvc_profile.py
env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache \
  uv run --isolated --locked --group dvc-test \
  pytest tests/integration/test_dvc_workspace_spike.py -q
```

The profile check consults PyPI for the newest admitted patch; execution tests
are offline with isolated writable DVC/XDG state and a local filesystem remote.
The base profile deliberately skips both tests when the reference DVC executable
is absent. The native profile must run them without skips; a base skip is not
workspace compatibility evidence.

Observed references: uv 0.12.10, CPython 3.11.16, Git 2.34.1, DVC 3.67.1.
The profile check confirmed 3.67.1 as both locked reference and newest admitted
patch. Its initial sandbox DNS failure was resolved by rerunning the same check
with network access. No remote scientific storage was contacted.

## Command sequence and ownership

The test creates three distinct roles under its own temporary root:

- `repository`: the original Project replica and declared native Git owner;
- `execution-0` / `execution-1`: fresh disposable execution checkouts;
- `remote`: bound local filesystem DVC object storage; the original repository's
  `.dvc/cache` is shared only as a rebuildable cache/materialization.

The native owner has the same Project UID and exact committed baseline as the
execution replicas. The test appends an unrelated uncommitted edit to its
original `README.md` and snapshots every tracked file and Git status. Each
execution comes from the explicitly pinned committed baseline, excludes that
researcher edit, and never restores the original checkout's files. Production
must report which admitted baseline it will execute and reject requested source
mismatch; this experiment is not authorization to ignore uncommitted requested
code/Spec changes.

The following lists the actual argument templates exercised. `<owner>`,
`<workspace>`, `<cache>`, `<remote>`, `<baseline>`, `<revision>` and `<out>` are
test-created absolute paths or full Git object IDs, not public CLI selectors.
Commands run with exact argument vectors, `shell=False`, isolated Git config,
and the active locked environment's DVC executable.

| Working directory | Exact command arguments | Verification |
|---|---|---|
| Native owner | `dvc config --local cache.type copy`; `git clone --quiet --no-hardlinks <owner> <workspace>` | Owner cache uses copy materialization; independent allocation `.git` directory and no borrowed object alternates; researcher bytes preserved |
| Fresh workspace | `git checkout --quiet --detach <baseline>` | Exact clean baseline in a new allocation, not a reset/restore of the researcher checkout |
| Fresh workspace | `git config user.name "WP1 workspace spike"`; `git config user.email spike@example.invalid`; `git config commit.gpgsign false` | Fixture-only deterministic commit author configuration |
| Fresh workspace | `dvc config --local cache.dir <cache>`; `dvc config --local cache.type copy` | Only local config changes; no symlink materialization or workspace-owned cache |
| Fresh workspace | `dvc checkout data/analytic-reference.json.dvc` | Exact admitted input in a clean execution replica |
| First workspace | `dvc exp run --name wp1-0 --no-hydra --set-param params.toml:simulation.step_size=0.1 simulate` | Successful parameterized execution; exact native revision and output bytes |
| Second workspace | `dvc exp run --name wp1-1 --no-hydra --set-param params.toml:simulation.step_size=0.05 simulate` | Separate revision and distinct metric bytes; starts at original baseline |
| Each workspace | `dvc remote add --local fixture <remote>`; `dvc push --remote fixture simulate data/analytic-reference.json.dvc` | Required input/metric/plot objects transferred to bound local backend |
| Each workspace | `dvc exp show --json --sha --rev <baseline>` | Select the unique `wp1-0`/`wp1-1` group and full revision, not human stdout |
| Each workspace | `git rev-parse <native-ref>` | Ref agrees with the selected structured revision |
| Native owner | `git fetch --no-tags <workspace> <native-ref>:<native-ref>` | Transfer only selected ref and reachable objects, no forced update or wildcard |
| Native owner | `git rev-parse <revision>^1` | Parent equals pinned baseline |
| Native owner | `dvc exp branch <revision> ar-wp1-0` / `ar-wp1-1`; `git rev-parse refs/heads/ar-wp1-0` / `ar-wp1-1` | Create-once native protection primitive works in the owner; it is not framework promotion |
| Native owner after workspace loss | `dvc exp show --json --sha --rev <baseline>`; `git show <revision>:dvc.lock` | Both exact native experiments, parameter values, and lock metadata remain readable |
| Native owner after workspace loss | `dvc get <owner> <path> --rev <revision> --out <out>` | Exact input, metric, plot bytes restored for both Runs via admitted cache |
| Native owner after workspace loss | `dvc exp diff --json --all --param-deps <left-revision> <right-revision>` | Recorded parameter transition 0.1 → 0.05 through owner, without source restoration |
| Native owner after cache loss | `dvc get <owner> <path> --rev <revision> --out <out> --config <owner>/.dvc/config.local --remote fixture` | Restore all three exact file payloads for both revisions from declared local backend |

`<native-ref>` is the observed DVC 3.67.1 locator
`refs/exps/<first-two-baseline-hex>/<remaining-baseline-hex>/wp1-<index>`.
The experiment cross-checks it with Git before transfer. Production must admit
and validate this version-scoped locator surface, and reject an occupied
differing target even if Git could fast-forward it. Scientific identity remains
Project UID + object format + full experiment OID, never the ref/name.

Only disposable test-created execution directories and the test-created owner
cache are removed, using Python `shutil.rmtree`. Every native operation is a new
process. After workspace removal, byte-for-byte restoration and native query/
comparison work from the owner. After cache removal, explicitly bound remote
recovery proves the cache is not the sole copy. Final tracked-file comparison
proves preservation of all source, parameter, lock, and unrelated edit bytes.

## Observed limits and selected strategy

The linked-worktree probe runs `git worktree add --quiet --detach <workspace>
<baseline>` and `dvc root` there. The `.git` entry is a file and the root probe
successfully resolves the linked allocation. This proves only root discovery;
it does not prove experiment execution, ownership, cache behavior, or transfer
after worktree loss. Linked worktrees are therefore not selected or admitted.

With the cache deleted, unbound `dvc get <owner> ... --rev <revision>` fails:
the fixture declares its local remote only in untracked local config and has no
tracked default remote. Do not parse that failure's human text as a public code.
The verified repair is explicit `--config <owner>/.dvc/config.local --remote
fixture`. Trusted production composition must provide a checked non-secret local
backend binding; public scientific requests cannot redirect it. Missing storage
bindings/objects must block verification/finalization rather than claim durability.

Select independent clean-baseline checkouts, copy materialization, an admitted
owner cache, explicit local backend object transfer, and exact-ref import into
the durable native Git owner. This supports successive parameterized Runs without
changing user source files and without tying evidence to a disposable execution
directory. Owner read-back, explicit storage binding, and durable checkpoints
are prerequisites for production finalization, not optional optimizations.

Production must refuse before the affected effect when isolation/transfer is
unavailable, roots are unsafe/overlapping/symlinked, requested source differs from
the selected baseline, Project UID or exact Specs mismatch, dirty isolation is
requested, or the declared durable owner/backend cannot verify the exact objects.
Partial transfer is reconciled under the same delivery; no cleanup or fresh
launch may conceal unresolved native effects. Failures use ADR 0007 semantics.

Native documentation supports the exercised surfaces:
[Git clone independent local copies](https://git-scm.com/docs/git-clone),
[DVC local/cache configuration](https://doc.dvc.org/command-reference/config),
[exact-revision get with explicit config/remote](https://doc.dvc.org/command-reference/get),
and [native experiment branches](https://doc.dvc.org/command-reference/exp/branch).
The test result, not current documentation alone, establishes local 3.67.1
capability. Cross-platform/hosted compatibility, crash/race recovery, directory
objects, untrusted child confinement, complete framework promotion, and installed
CLI acceptance remain unproved and belong to subsequent packages.

## Verification record

The completed WP1 counts and commands are recorded in
[M3_PLAN.md](implementation_plans/M3_PLAN.md). This spike neither changes the
source fixture nor claims the isolated strategy is already wired into runtime.

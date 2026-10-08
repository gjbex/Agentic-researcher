# Clean-checkout DVC library acceptance

Implementation milestone 2 corresponds to roadmap milestone 3, not the earlier
local walking skeleton. WP10 proves the narrow adapter through the installed
package. These are developer acceptance commands, not researcher-facing CLI or
MCP commands. Use uv 0.12.23 and the committed lock.

```bash
uv run --locked --group dvc-test python --version
uv run --locked --group dvc-test dvc --version
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -v
```

Each case seeds its own disposable local remote, makes a genuine Git clone
with `--no-local`, and asserts that no input, DVC cache, results, or framework
state exists in that clone. Only ignored local remote configuration is added.
`DvcInputMaterializer.materialize_input` restores and verifies the declared
input before planning. Exact TOML specifications drive Run freezing and
`RunApplication.execute_run`. Closing the path resolver and discarding the
application precedes typed record reload and complete manifest validation.
Fresh services redeliver the original request without another native launch;
changing its payload under the same key raises `conflict.idempotency`.

The end-to-end family shares the existing comparison, retention, and recovery
acceptance assertions, not mutable repositories. Controlled slow/failing stages
are committed only in a test-owned clone. The source fixture is byte-compared
before and after every case. No remote scientific execution or network storage
is involved.

Focused commands for materialization, execution, and read-only inspection:

```bash
uv run --locked --group dvc-test pytest tests/integration/test_dvc_materialization.py -v
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -k execution_cold -v
uv run --locked --group dvc-test pytest tests/integration/test_dvc_repository.py -v
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -k comparison -v
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -k protected_root -v
```

Complete acceptance commands (omit DVC explicitly in the independent base):

```bash
uv lock --check
uv run --locked --no-group dvc-test python scripts/generate_schemas.py --check
uv run --locked --no-group dvc-test pytest
uv run --locked --group dvc-test pytest
uv run --locked --no-group dvc-test ruff check .
uv run --locked --no-group dvc-test ruff format --check .
git diff --exit-code -- schemas uv.lock examples/tiny-study
```

In restricted environments prefix these commands with
`env UV_CACHE_DIR=/tmp/agentic-researcher-m2wp4-uv-cache` and use
`uv run --isolated --locked` to avoid an ambient environment. Fixture processes
receive per-case writable DVC site-cache and XDG directories, disabled analytics,
and isolated Git configuration. Base tests skip native cases when the optional
executable is absent; the explicit native profile must run them.

## Ownership and interpretation

Git owns source, conventional specification TOML, `params.toml`, `dvc.yaml`,
`dvc.lock`, `.dvc/config`, ignore declarations, and input pointer metadata.
DVC owns the materialized analytic input and declared metric/plot payloads.
Generated `.research/` journals/workspaces, DVC caches/tmp/config.local, and
`results/` are ignored. Immutable framework records, logs, and filesystem-owned
artifacts retain their configured owners; DVC payloads are referenced rather
than duplicated into the filesystem store.

The frozen Run pins Git baseline and input/tool/pipeline/parameter identities.
Dirty execution requires both Project `allow_dirty_dvc_execution = true` and
explicit `record_dirty=True`; neither alone suffices. Post-freeze drift rejects
submission as `reference.stale`. DVC changes to the selected parameters and lock
are expected execution effects, not permission to replan a redelivery.

A full namespaced DVC experiment commit identifies one finalized
ExecutionAttempt, never the framework Run or Experiment. `VERIFIED` means all
checks were evaluated, not scientific acceptance. A zero process exit and a
scientific failure remain separate facts. Owner verification detects corrupt
cache/output bytes without rewriting the immutable evidence graph.

Two parameter selections produce distinct Runs and native commits, one exact
Comparison, and append-only successor manifests. Artifact bytes remain
authoritative where native reports omit sequences. Recovery uses persisted
checkpoints and exact inventory: ambiguous/live effects block, missing outcome
facts can become LOST, and automatic native resubmission/retries are disabled.

Retention is a caller-authorized create-once local branch plus verified receipt
for an exact execution selection and its input/output closure. WP11 composes
that backend root into the complete framework Promotion record and protected
local closure. Neither layer is remote durability, comparison-peer retention,
publication, or a garbage-collection/deletion workflow. See
[the adapter contract](dvc-artifacts.md) for runtime wiring and detailed limits.

## Compatibility boundary

The GitHub Actions workflow pins action revisions and uv 0.12.23. Base jobs
cover CPython 3.11–3.14; native jobs cover reference DVC on 3.11 and the newest
admitted stable 3.67 patch on 3.14. Both currently use locked DVC 3.67.1. The
upper job checks [official PyPI metadata](https://pypi.org/pypi/dvc/json)
with `scripts/check_dvc_profile.py` and
fails closed if a newer admitted patch requires a reviewed lock/profile update.
This network check is dependency planning, not part of offline scientific tests.
Hosted CI results must be inspected before a release-wide compatibility claim;
local CPython 3.11 evidence does not establish upper-end compatibility.

Local final acceptance on 2026-09-18: uv 0.12.10, CPython 3.11.16, DVC 3.67.1;
926 base tests passed with 57 expected native skips, and all 983 DVC-profile
tests passed without skips. Schema/lock freshness, Ruff lint/format, and tracked
fixture metadata checks passed. The 12 clean-clone cases passed in both focused
and full-profile runs. The fixture README was intentionally updated; its source,
specifications, pointer, pipeline, lock, and payload declarations were unchanged.

MCP, queues, schedulers, network remotes/plugins, publication, garbage
collection, deletion, process sandboxing, and broad scientific workloads remain
untested and outside this milestone. WP11 separately exercises complete local
promotion orchestration through the installed CLI and production composition.
Timeout
and cancellation are bounded local process controls, not CPU/memory/GPU limits
or child-filesystem confinement.

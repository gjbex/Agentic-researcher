# Production bootstrap and composition

M3 WP3 provides the first production composition root in
`agentic_researcher.bootstrap`. It is a library API; no CLI is installed yet.
`ProductionBootstrap` discovers and pins one Project, loads one explicitly
selected Site profile without fallback, validates owner roots, and composes the
existing application services through public ports.

Execution requires an absolute Site executable binding with an exact
`raw-file-sha256` identity. Direct-`argv` composition selects the binding named
by `argv[0]`; DVC composition requires the binding named `dvc`. DVC is never
selected from ambient `PATH`, and local composition does not import or probe an
installed DVC command. Executable identity is checked at composition, planning,
executor preparation, and immediately before local launch.

The composition exposes only backend IDs and capability limitations as its
public effective-binding projection. Host paths and live handles remain inside
the composition. Read-only DVC command diagnostics use framework-owned,
one-MiB bounded in-memory streams so planning does not create diagnostic files
or contaminate a future JSON transport.

## Bound owners and state

The configured durable generated-record backend must currently be a `file:`
owner. Production records and exact historical Spec snapshots are scoped by
Project UID below `results/records/<project-uid>/`. Operation descriptors,
lifecycle journals, finalization state, and locks are scoped below
`results/operations/<project-uid>/`; they do not rely on `.research/` as their
sole copy. Attempt work areas remain recoverable generated state below the
Project's configured generated-state root.

Every existing prefix of a trusted owner root is checked before composition.
Symlinks and non-directory components fail before repository or process
effects. Subsequent filesystem operations retain the existing anchored and
directory-relative no-follow checks.

## Input and planning identity

Production execution composition requires the v2 regular-file input contract
implemented by WP2. Missing bindings fail explicitly; v1 descriptive identity
text is not promoted to a checksum. File bindings use the configured file
owner verifier. DVC bindings must carry an explicit `DvcInputLocator`; the
composition derives `DvcPlanningInput` from its payload and pointer/lock paths
rather than guessing metadata names.

Local planning records a full Git commit, a content-aware dirty-tree projection
when present, the pinned Git executable, the exact program executable, verified
input SHA-256 values, the framework version, Python runtime, and effective
executor capabilities. It rechecks Git state and executable/input identities
during planning and freeze.

## Current execution boundary

Direct-`argv` Runs can execute through `ProductionComposition.runs`. DVC
composition admits the exact executable, repository, stage, bindings, stores,
validator, and comparison service, but `runs.execute_run(...)` fails with
`capability.unavailable` before any application write. WP4 owns the independent
execution-checkout workflow required before production DVC mutation is safe.
This prevents the WP3 API from silently modifying a researcher's source
checkout.

The following is the library shape; callers must supply a validated Site file
and a canonical `RunRequest`:

```python
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.ports import OperationContext

context = OperationContext(
    correlation_id=request.id,
    operation="runtime.bootstrap",
)
with ProductionBootstrap(
    project_selection=project_root,
    site_selection=site_file,
    context=context,
) as bootstrap:
    composition = bootstrap.compose(
        study_id=request.experiment_spec.study_id,
        experiment_id=request.experiment_spec.experiment_id,
    )
    result = composition.runs.execute_run(
        request,
        project_selection=project_root,
        site_selection=site_file,
    )
```

Preview/query facade methods, isolated DVC execution workspaces, durable CLI
delivery, and the installed command remain later M3 work packages.

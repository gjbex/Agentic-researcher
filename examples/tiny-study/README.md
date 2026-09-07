# Tiny study fixture

This directory contains the small deterministic study used by contract,
integration, and end-to-end tests throughout the implementation plan.

The fixture follows the portable layout selected by ADR 0009:

```text
project.toml
research/studies/finite-difference-convergence/
  study.toml
  experiments/
    mesh-convergence.toml
    failing-validation.toml
```

These files conform to the currently implemented `ProjectSpec`, `StudySpec`,
and `ExperimentSpec` schemas. They are versioned declarations, not generated
evidence. Milestone 2 will add the minimal scientific executable and locally
generated evidence. Milestone 3 will add the DVC repository metadata, tracked
input, parameter file, and named DVC stages that exercise the independently
known behavior, scalar metrics, and passing and intentionally failing validation
cases declared here.

When synthesis is implemented, optional `synthesis.toml` and `synthesis.md`
files beside `study.toml` will be editable Git-owned drafts. Accepting a draft
will create an immutable generated `StudySynthesis`; it will not turn either
source file into durable evidence.

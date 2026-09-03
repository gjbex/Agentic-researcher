# Tiny study fixture

This directory contains the small deterministic study used by contract,
integration, and end-to-end tests throughout the implementation plan.

The versioned `project.toml`, `study.toml`, and two files under `experiments/`
conform to the implemented `ProjectSpec`, `StudySpec`, and `ExperimentSpec`
schemas. Later implementation milestones will add the DVC-tracked input and
executable stages that produce the independently known behavior, scalar
metrics, and passing and intentionally failing validation cases declared here.

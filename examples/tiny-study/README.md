# Tiny study fixture

This directory contains the small deterministic study used by contract,
integration, and end-to-end tests throughout the implementation plan.

The versioned `study.toml` conforms to the implemented `StudySpec`. Later domain
model slices will add its two `ExperimentSpec` files, DVC-tracked input,
independently known expected behavior, scalar metrics, and passing and
intentionally failing validation cases.

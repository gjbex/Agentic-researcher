"""Short DVC stage entry points for the shared finite-difference program."""

from __future__ import annotations

import sys

from finite_difference import main

_SHARED_ARGUMENTS = (
    "--params",
    "params.toml",
    "--reference-input",
    "data/analytic-reference.json",
)
_STAGES = {
    "simulate": (
        "--mode",
        "convergent",
        *_SHARED_ARGUMENTS,
        "--output",
        "results/metrics.json",
        "--plot-output",
        "results/convergence.png",
    ),
    "simulate-invalid": (
        "--mode",
        "inconsistent",
        *_SHARED_ARGUMENTS,
        "--output",
        "results/invalid-metrics.json",
    ),
    "simulate-process-failure": (
        "--mode",
        "process-failure",
        "--output",
        "results/process-failure.json",
    ),
}


def _arguments(argv: tuple[str, ...]) -> tuple[str, ...]:
    if len(argv) != 1 or argv[0] not in _STAGES:
        choices = ", ".join(sorted(_STAGES))
        raise SystemExit(f"usage: dvc_stage.py {{{choices}}}")
    return _STAGES[argv[0]]


if __name__ == "__main__":
    raise SystemExit(main(_arguments(tuple(sys.argv[1:]))))

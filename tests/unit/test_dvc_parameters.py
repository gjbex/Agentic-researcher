"""Closed targets and scalar/projection semantics without installing DVC."""

import math

import pytest
import yaml

from agentic_researcher.adapters.dvc.parameters import (
    DvcProjectionError,
    encode_dvc_scalar,
    parse_stage_target,
    project_parameter_dependencies,
)
from agentic_researcher.ports.dvc import DvcParameterDependency


@pytest.mark.parametrize(
    "target", ["solve", "dvc.yaml:solve", "pipelines/dvc.yaml:solve"]
)
def test_closed_stage_targets(target):
    parsed = parse_stage_target(target)
    assert parsed.stage == "solve"
    assert parsed.pipeline.endswith("dvc.yaml")


@pytest.mark.parametrize(
    "target",
    [
        "",
        "--all",
        "/dvc.yaml:s",
        "../dvc.yaml:s",
        "a//dvc.yaml:s",
        "./dvc.yaml:s",
        "a/dvc.yaml:",
        "a.yaml:s",
        "s*",
        "s?",
        "s[0]",
        "a",
        "s other",
        "s\n",
        "a:dvc.yaml:s",
        "a\\dvc.yaml:s",
        "a/../dvc.yaml:s",
    ],
)
def test_target_injection_and_ambiguous_spellings(target):
    if target == "a":
        assert parse_stage_target(target).stage == "a"
        return
    with pytest.raises(ValueError):
        parse_stage_target(target)


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        42,
        -42,
        0.125,
        -0.0,
        1e-100,
        "true",
        "a,b",
        "range(1,3)",
        "[1,2]",
        "a=b:c",
        'quote" and \\ slash',
        "λ",
        "",
    ],
)
def test_scalar_encoder_preserves_type_and_value(value):
    encoded = encode_dvc_scalar(value)
    if isinstance(value, str) and "\\" in value:
        assert encoded == r'"quote\" and \ slash"'
        return
    decoded = yaml.safe_load(encoded)
    assert type(decoded) is type(value)
    assert decoded == value
    assert "\n" not in encoded
    if type(value) is float and value == 0:
        assert math.copysign(1, decoded) == math.copysign(1, value)


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        {},
        float("nan"),
        float("inf"),
        2**53,
        "\x00",
        "\ud800",
        "line\nnext",
        "${oc.env:SECRET}",
        "???",
    ],
)
def test_unsupported_scalar_values(value):
    with pytest.raises((ValueError, UnicodeError)):
        encode_dvc_scalar(value)


def test_ordered_parameter_projection_keeps_commands_opaque():
    payload = b"stages:\n  solve:\n    cmd: 'arbitrary --flags $SHELL'\n    params:\n      - seed\n      - params.toml: [solver.step, solver.mode]\n"
    assert project_parameter_dependencies(payload, "solve") == (
        DvcParameterDependency("params.yaml", "seed"),
        DvcParameterDependency("params.toml", "solver.step"),
        DvcParameterDependency("params.toml", "solver.mode"),
    )


@pytest.mark.parametrize(
    "payload",
    [
        b"stages: {}\nstages: {}\n",
        b"stages: {solve: &s {params: [seed]}}\n",
        b"stages: {solve: {params: [!!str seed]}}\n",
        b"stages: {solve: {params: [seed, seed]}}\n",
        b"stages: {solve: {params: [{params.toml: []}]}}\n",
        b"stages: {solve: {params: [{params.toml: [a], other.toml: [b]}]}}\n",
        b"stages: {solve: {params: [{../params.toml: [a]}]}}\n",
        b"stages: {solve: {params: [{params.toml: [[a]]}]}}\n",
        b"stages: {solve: {params: [a..b]}}\n",
        b"stages: {solve: {foreach: [a], do: {params: [seed]}}}\n",
        b"stages: {solve: {wdir: other, params: [seed]}}\n",
        b"stages: {solve: {params: [seed]}}\n---\nstages: {}\n",
        b"stages: {solve: {<<: {params: [seed]}}}\n",
        b"stages: {solve: []}\n",
        b"stages: {solve: {params: [seed]}}\nother: {duplicate: a, duplicate: b}\n",
        b"\xff",
        b" " * 1_048_577,
    ],
)
def test_unsupported_parameter_projection(payload):
    with pytest.raises(DvcProjectionError):
        project_parameter_dependencies(payload, "solve")

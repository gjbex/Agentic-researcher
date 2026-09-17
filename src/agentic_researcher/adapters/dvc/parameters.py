"""Closed targets, bounded YAML projection, and scalar parameter encoding."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass

import yaml

from agentic_researcher.application.paths import portable_path_parts
from agentic_researcher.ports.dvc import DvcParameterDependency, DvcScalar

_STAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_KEY = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\Z")
MAX_PIPELINE_BYTES = 1_048_576


class DvcProjectionError(ValueError):
    """The selected-stage projection cannot be interpreted unambiguously."""


@dataclass(frozen=True, slots=True)
class DvcTarget:
    pipeline: str
    stage: str


def parameter_path(value: str) -> str:
    """Require an unambiguous portable file operand in an override."""
    if (
        not portable_path_parts(value)
        or value.startswith("-")
        or any(c in value for c in ":=\n\r")
        or any(c.isspace() for c in value)
    ):
        raise ValueError("parameter file must be a portable relative file path")
    return value


def parameter_key(value: str) -> str:
    if _KEY.fullmatch(value) is None:
        raise ValueError("parameter key must be a scalar dotted key")
    return value


def parse_stage_target(value: str) -> DvcTarget:
    """Accept a stage name or exactly one canonical dvc.yaml:stage target."""
    if ":" not in value:
        pipeline, stage = "dvc.yaml", value
    elif value.count(":") == 1:
        pipeline, stage = value.split(":")
        parameter_path(pipeline)
        if pipeline.split("/")[-1] != "dvc.yaml":
            raise ValueError("qualified targets must name dvc.yaml")
    else:
        raise ValueError("one stage target is required")
    if _STAGE.fullmatch(stage) is None:
        raise ValueError("unsupported stage name")
    return DvcTarget(pipeline, stage)


def _node_value(node: yaml.Node, *, depth: int = 0) -> object:
    if depth > 64:
        raise DvcProjectionError("YAML nesting exceeds the projection limit")
    if isinstance(node, yaml.ScalarNode):
        return node.value
    if isinstance(node, yaml.SequenceNode):
        return [_node_value(member, depth=depth + 1) for member in node.value]
    if isinstance(node, yaml.MappingNode):
        result = {}
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode):
                raise DvcProjectionError("YAML mapping keys must be scalar")
            key = key_node.value
            if key == "<<" or key in result:
                raise DvcProjectionError("duplicate or merged YAML mapping key")
            result[key] = _node_value(value_node, depth=depth + 1)
        return result
    raise DvcProjectionError("unsupported YAML node")


def decode_yaml_projection(payload: bytes) -> object:
    """Read bounded YAML with one document and no ambiguous mapping features."""
    if len(payload) > MAX_PIPELINE_BYTES:
        raise DvcProjectionError("pipeline exceeds 1 MiB")
    try:
        text = payload.decode("utf-8")
        for token in yaml.scan(text, Loader=yaml.BaseLoader):
            if isinstance(token, (yaml.AliasToken, yaml.AnchorToken, yaml.TagToken)):
                raise DvcProjectionError(
                    "YAML aliases, anchors, and tags are unsupported"
                )
        node = yaml.compose(text, Loader=yaml.BaseLoader)
        if node is None:
            raise DvcProjectionError("empty pipeline")
        return _node_value(node)
    except (yaml.YAMLError, UnicodeError, RecursionError) as error:
        raise DvcProjectionError("malformed or unsupported YAML document") from error


def project_parameter_dependencies(
    payload: bytes, stage: str
) -> tuple[DvcParameterDependency, ...]:
    """Interpret only selected-stage params under ADR 0003's v1 contract."""
    document = decode_yaml_projection(payload)
    if not isinstance(document, dict) or not isinstance(document.get("stages"), dict):
        raise DvcProjectionError("pipeline stages must be a mapping")
    selected = document["stages"].get(stage)
    if not isinstance(selected, dict):
        raise DvcProjectionError("selected concrete stage must be a mapping")
    if any(key in selected for key in ("foreach", "matrix", "do", "wdir")):
        raise DvcProjectionError(
            "expanded stages or stage-specific wdir are unsupported"
        )
    params = selected.get("params", [])
    if not isinstance(params, list):
        raise DvcProjectionError("stage params must be a sequence")
    dependencies: list[DvcParameterDependency] = []
    try:
        for entry in params:
            if isinstance(entry, str):
                file, keys = "params.yaml", [entry]
            elif isinstance(entry, dict) and len(entry) == 1:
                file, keys = next(iter(entry.items()))
                parameter_path(file)
                if not isinstance(keys, list) or not keys:
                    raise DvcProjectionError(
                        "whole-file parameter dependencies unsupported"
                    )
            else:
                raise DvcProjectionError("unsupported parameter dependency shape")
            for key in keys:
                if not isinstance(key, str) or "${" in key or "${" in file:
                    raise DvcProjectionError(
                        "parameter dependencies must be concrete keys"
                    )
                dependency = DvcParameterDependency(file, parameter_key(key))
                if dependency in dependencies:
                    raise DvcProjectionError("duplicate parameter dependency")
                dependencies.append(dependency)
    except ValueError as error:
        raise DvcProjectionError(str(error)) from error
    return tuple(dependencies)


def encode_dvc_scalar(value: DvcScalar) -> str:
    """Encode one scalar under DVC's documented basic override grammar.

    Quoted strings use Hydra escaping, which differs from JSON escaping:
    backslashes are doubled only immediately before a quote. Interpolation and
    missing-value expressions and process-unsafe strings are unsupported.
    """
    if type(value) not in (bool, int, float, str):
        raise ValueError("only Boolean, integer, finite binary64, and string supported")
    if type(value) is int and abs(value) > 9_007_199_254_740_991:
        raise ValueError("integer exceeds ar-jcs-v1 safe range")
    if type(value) is float and not math.isfinite(value):
        raise ValueError("parameter must be finite binary64")
    if isinstance(value, str):
        value.encode("utf-8")
        if any(c in value for c in "\x00\n\r") or "${" in value or value == "???":
            raise ValueError(
                "process control, interpolation, or missing-value expression unsupported"
            )
        result = '"'
        backslashes = 0
        for character in value:
            if character == "\\":
                backslashes += 1
                continue
            if character == '"':
                result += "\\" * (2 * backslashes + 1) + '"'
            else:
                result += "\\" * backslashes + character
            backslashes = 0
        return result + "\\" * (2 * backslashes) + '"'
    encoded = json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    if type(value) is float and "e" in encoded:
        mantissa, exponent = encoded.split("e")
        if "." not in mantissa:
            mantissa += ".0"
        encoded = f"{mantissa}e{exponent}"
    return encoded

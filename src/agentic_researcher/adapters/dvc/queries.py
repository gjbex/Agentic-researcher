"""Strict DVC 3.67 scalar metric and diff projections."""

from agentic_researcher.adapters.dvc.inventory import members
from agentic_researcher.adapters.dvc.output import (
    DvcJsonArray,
    DvcJsonObject,
    DvcOutputError,
)
from agentic_researcher.adapters.dvc.parameters import parameter_key, parameter_path
from agentic_researcher.domain import canonical_bytes
from agentic_researcher.ports.dvc import DvcComparisonValue, DvcMetricValue


def scalar_metrics(document):
    """DVC omits sequences; verified scientific sequences stay artifact-owned.

    The first release supports flat JSON objects of scalars/numeric sequences.
    Dotted/nested metric names are rejected rather than ambiguously flattened.
    """
    result = {}
    for key, value in document.items():
        parameter_key(key)
        if "." in key:
            raise ValueError("dotted metric names are unsupported")
        if isinstance(value, list):
            if not value or any(type(item) not in (int, float) for item in value):
                raise ValueError("only nonempty numeric metric sequences supported")
        elif isinstance(value, dict):
            raise ValueError("nested metric objects are unsupported")
        else:
            # The strict metric decoder already checked safe finite scalars.
            result[key] = value
    return result


def parameter_projection(revision, expected):
    wrappers = members(members(revision.data).get("params"))
    if set(wrappers) != {path for path, _key in expected}:
        raise DvcOutputError("parameter-paths-missing-or-unknown")
    actual = {}

    def flatten(path, value, prefix=""):
        for component, child in members(value).items():
            parameter_key(component)
            if "." in component:
                raise DvcOutputError("ambiguous-parameter-component")
            key = f"{prefix}.{component}" if prefix else component
            if isinstance(child, DvcJsonObject):
                flatten(path, child, key)
            elif isinstance(child, DvcJsonArray):
                raise DvcOutputError("parameter-not-scalar")
            else:
                actual[path, key] = child

    for path, raw in wrappers.items():
        parameter_path(path)
        wrapper = members(raw)
        if set(wrapper) - {"data", "error"} or wrapper.get("error") is not None:
            raise DvcOutputError("selected-parameter-unavailable")
        flatten(path, wrapper.get("data"))
    if set(actual) != set(expected) or any(
        canonical_bytes(value) != canonical_bytes(expected[key])
        for key, value in actual.items()
    ):
        raise DvcOutputError("parameter-members-missing-unknown-or-contradictory")


def metric_projection(revision, expected, known_paths):
    wrappers = members(members(revision.data).get("metrics"))
    for path in wrappers:
        parameter_path(path)
    if set(wrappers) - set(known_paths) or not set(expected).issubset(wrappers):
        raise DvcOutputError("metric-paths-missing-or-unknown")
    result = []
    for path, expected_data in expected.items():
        wrapper = members(wrappers[path])
        if set(wrapper) - {"data", "error"} or wrapper.get("error") is not None:
            raise DvcOutputError("selected-metric-unavailable")
        data = members(wrapper.get("data"))
        if set(data) != set(expected_data):
            raise DvcOutputError("metric-members-missing-or-unknown")
        for key, value in data.items():
            if canonical_bytes(value) != canonical_bytes(expected_data[key]):
                raise DvcOutputError("metric-contradicts-authoritative-bytes")
            result.append(DvcMetricValue(path, key, expected_data[key]))
    return tuple(sorted(result, key=lambda item: (item.path, item.key)))


def diff_projection(value, left_metrics, right_metrics, left_params, right_params):
    root = members(value)
    if set(root) != {"metrics", "params"}:
        raise DvcOutputError("diff-categories-missing-or-unknown")
    result = []
    for category, name, left, right in (
        ("metric", "metrics", left_metrics, right_metrics),
        ("parameter", "params", left_params, right_params),
    ):
        if set(left) != set(right):
            raise DvcOutputError("diff-member-semantics-incompatible")
        paths = members(root[name])
        expected_paths = {path for path, _key in left}
        if set(paths) != expected_paths:
            raise DvcOutputError("diff-paths-missing-or-unknown")
        for path, raw in paths.items():
            parameter_path(path)
            values = members(raw)
            if set(values) != {key for member_path, key in left if member_path == path}:
                raise DvcOutputError("diff-keys-missing-or-unknown")
            for key, raw_change in values.items():
                parameter_key(key)
                change = members(raw_change)
                before, after = left[path, key], right[path, key]
                numeric = type(before) in (int, float) and type(after) in (int, float)
                required = {"old", "new", "diff"} if numeric else {"old", "new"}
                if set(change) != required:
                    raise DvcOutputError("diff-change-fields-invalid")
                if canonical_bytes(change["old"]) != canonical_bytes(before) or (
                    canonical_bytes(change["new"]) != canonical_bytes(after)
                ):
                    raise DvcOutputError("diff-values-contradict-exact-revisions")
                if numeric and canonical_bytes(change["diff"]) != canonical_bytes(
                    after - before
                ):
                    raise DvcOutputError("diff-magnitude-invalid")
                result.append(DvcComparisonValue(category, path, key, before, after))
    return tuple(sorted(result, key=lambda item: (item.category, item.path, item.key)))

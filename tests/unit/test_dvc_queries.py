"""Strict scalar query contracts, independent of the optional DVC executable."""

import json

import pytest

from agentic_researcher.adapters.dvc.inventory import revisions
from agentic_researcher.adapters.dvc.output import (
    DvcOutputError,
    decode_json_array,
    decode_json_object,
)
from agentic_researcher.adapters.dvc.queries import (
    diff_projection,
    metric_projection,
    parameter_projection,
    scalar_metrics,
)
from tests.unit.test_dvc_executor import BASELINE, _inventory_payload


def _diff():
    return {
        "metrics": {
            "results/metrics.json": {
                "value": {"old": 1, "new": 2, "diff": 1},
                "mode": {"old": "test", "new": "test"},
            }
        },
        "params": {
            "params.toml": {
                "simulation.step_size": {"old": 0.1, "new": 0.05, "diff": -0.05}
            }
        },
    }


def _parse(payload):
    return diff_projection(
        decode_json_object(json.dumps(payload).encode()),
        {
            ("results/metrics.json", "value"): 1,
            ("results/metrics.json", "mode"): "test",
        },
        {
            ("results/metrics.json", "value"): 2,
            ("results/metrics.json", "mode"): "test",
        },
        {("params.toml", "simulation.step_size"): 0.1},
        {("params.toml", "simulation.step_size"): 0.05},
    )


def test_diff_preserves_changed_and_unchanged_discrete_and_numeric_values():
    result = _parse(_diff())
    assert len(result) == 3
    assert next(item for item in result if item.key == "mode").before == "test"
    assert next(item for item in result if item.category == "parameter").after == 0.05


@pytest.mark.parametrize(
    "mutation",
    [
        "category",
        "missing-category",
        "path",
        "renamed-path",
        "key",
        "missing-key",
        "old",
        "new",
        "bool",
        "diff",
        "missing-diff",
        "extra-field",
        "null",
    ],
)
def test_diff_rejects_unknown_missing_renamed_or_contradictory_facts(mutation):
    payload = _diff()
    metrics = payload["metrics"]
    change = metrics["results/metrics.json"]["value"]
    if mutation == "category":
        payload["plots"] = {}
    elif mutation == "missing-category":
        del payload["params"]
    elif mutation == "path":
        metrics["../outside"] = {}
    elif mutation == "renamed-path":
        metrics["results/renamed.json"] = metrics.pop("results/metrics.json")
    elif mutation == "key":
        metrics["results/metrics.json"]["unknown"] = change
    elif mutation == "missing-key":
        del metrics["results/metrics.json"]["mode"]
    elif mutation == "old":
        change["old"] = 3
    elif mutation == "new":
        change["new"] = 3
    elif mutation == "bool":
        change["old"] = True
    elif mutation == "diff":
        change["diff"] = 2
    elif mutation == "missing-diff":
        del change["diff"]
    elif mutation == "extra-field":
        change["extra"] = 1
    elif mutation == "null":
        change["old"] = None
    with pytest.raises(ValueError):
        _parse(payload)


@pytest.mark.parametrize(
    "payload",
    [
        b'{"metrics":{},"metrics":{},"params":{}}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b'{"value":9007199254740992}',
        b'{"value":1} trailing',
        b'{"value":1e999}',
        b'{"value":"\\ud800"}',
    ],
)
def test_native_query_json_rejects_duplicate_unsafe_nonfinite_and_trailing_values(
    payload,
):
    with pytest.raises(DvcOutputError):
        decode_json_object(payload)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-path",
        "unknown-path",
        "renamed-path",
        "error",
        "missing-key",
        "unknown-key",
        "value",
        "bool",
    ],
)
def test_metric_projection_requires_exact_verified_members(mutation):
    payload = _inventory_payload()
    metrics = {"results/metrics.json": {"data": {"value": 1}}}
    payload[1]["experiments"][0]["revs"][0]["data"]["metrics"] = metrics
    if mutation == "missing-path":
        metrics.clear()
    elif mutation == "unknown-path":
        metrics["../outside"] = {"data": {}}
    elif mutation == "renamed-path":
        metrics["results/renamed.json"] = metrics.pop("results/metrics.json")
    elif mutation == "error":
        metrics["results/metrics.json"]["error"] = {"type": "Missing"}
    elif mutation == "missing-key":
        metrics["results/metrics.json"]["data"].clear()
    elif mutation == "unknown-key":
        metrics["results/metrics.json"]["data"]["other"] = 1
    elif mutation == "value":
        metrics["results/metrics.json"]["data"]["value"] = 2
    elif mutation == "bool":
        metrics["results/metrics.json"]["data"]["value"] = True
    revision = revisions(decode_json_array(json.dumps(payload).encode()), BASELINE)[0]
    with pytest.raises(ValueError):
        metric_projection(
            revision, {"results/metrics.json": {"value": 1}}, {"results/metrics.json"}
        )


def test_scalar_projection_excludes_scientific_sequences_without_inventing_native_values():
    assert scalar_metrics({"schema_version": 1, "errors": [0.1, 0.025]}) == {
        "schema_version": 1
    }
    with pytest.raises(ValueError):
        scalar_metrics({"nested": {"value": 1}})
    with pytest.raises(ValueError):
        scalar_metrics({"errors": []})


@pytest.mark.parametrize(
    "mutation", ["file", "key", "missing", "error", "value", "bool", "array", "dotted"]
)
def test_parameters_are_exact_declared_scalar_members(mutation):
    payload = _inventory_payload()
    data = {"simulation": {"step_size": 0.1}}
    wrappers = {"params.toml": {"data": data}}
    payload[1]["experiments"][0]["revs"][0]["data"]["params"] = wrappers
    if mutation == "file":
        wrappers["other.toml"] = {"data": {}}
    elif mutation == "key":
        data["simulation"]["other"] = 1
    elif mutation == "missing":
        data["simulation"].clear()
    elif mutation == "error":
        wrappers["params.toml"]["error"] = {"type": "Missing"}
    elif mutation == "value":
        data["simulation"]["step_size"] = 0.05
    elif mutation == "bool":
        data["simulation"]["step_size"] = True
    elif mutation == "array":
        data["simulation"]["step_size"] = [0.1]
    elif mutation == "dotted":
        data["simulation.step_size"] = data.pop("simulation")["step_size"]
    revision = revisions(decode_json_array(json.dumps(payload).encode()), BASELINE)[0]
    with pytest.raises(ValueError):
        parameter_projection(revision, {("params.toml", "simulation.step_size"): 0.1})


def test_numeric_projection_uses_domain_number_categories_not_python_representation():
    payload = _inventory_payload()
    payload[1]["experiments"][0]["revs"][0]["data"].update(
        {
            "params": {"params.toml": {"data": {"value": 1}}},
            "metrics": {"results/metrics.json": {"data": {"value": 1}}},
        }
    )
    revision = revisions(decode_json_array(json.dumps(payload).encode()), BASELINE)[0]
    parameter_projection(revision, {("params.toml", "value"): 1.0})
    assert (
        metric_projection(
            revision, {"results/metrics.json": {"value": 1.0}}, {"results/metrics.json"}
        )[0].value
        == 1.0
    )

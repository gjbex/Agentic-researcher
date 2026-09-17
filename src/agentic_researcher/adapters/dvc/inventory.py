"""The narrow DVC 3.67 experiment identity projection (not metric retrieval)."""

import re
from dataclasses import dataclass

from agentic_researcher.adapters.dvc.output import (
    DvcJsonArray,
    DvcJsonObject,
    DvcJsonValue,
    DvcOutputError,
)
from agentic_researcher.domain import canonical_bytes


@dataclass(frozen=True, slots=True)
class ExperimentRevision:
    oid: str
    name: str | None
    active: bool
    data: DvcJsonObject


def members(value: DvcJsonValue) -> dict[str, DvcJsonValue]:
    if not isinstance(value, DvcJsonObject):
        raise DvcOutputError("inventory-member-not-object")
    return dict(value.members)


def revisions(value: DvcJsonValue, baseline: str) -> tuple[ExperimentRevision, ...]:
    """Require the requested baseline and full, unambiguous experiment rows.

    Unrelated missing metrics are deliberately not interpreted here. Required
    row/revision errors fail even when the CLI exits zero.
    """
    if not isinstance(value, DvcJsonArray):
        raise DvcOutputError("inventory-root-not-array")
    rows = [members(row) for row in value.values]
    selected = [row for row in rows if row.get("rev") == baseline]
    if len(selected) != 1 or any(
        row.get("rev") not in {baseline, "workspace"} for row in rows
    ):
        raise DvcOutputError("inventory-baseline-missing-or-ambiguous")
    row = selected[0]
    if row.get("error") is not None or members(row.get("data")).get("rev") != baseline:
        raise DvcOutputError("inventory-baseline-unavailable")
    groups = row.get("experiments")
    if groups is None:
        return ()
    if not isinstance(groups, DvcJsonArray):
        raise DvcOutputError("inventory-experiments-not-array")
    result = []
    for item in groups.values:
        group = members(item)
        revs = group.get("revs")
        if not isinstance(revs, DvcJsonArray) or len(revs.values) != 1:
            raise DvcOutputError("inventory-checkpoints-unsupported")
        experiment = members(revs.values[0])
        oid, name = experiment.get("rev"), experiment.get("name")
        if (
            not isinstance(oid, str)
            or re.fullmatch(f"[0-9a-f]{{{len(baseline)}}}", oid) is None
        ):
            raise DvcOutputError("inventory-revision-not-full-commit")
        if name is not None and (not isinstance(name, str) or not name):
            raise DvcOutputError("inventory-name-invalid")
        if group.get("name") != name or experiment.get("error") is not None:
            raise DvcOutputError("inventory-revision-unavailable-or-ambiguous")
        data = experiment.get("data")
        if members(data).get("rev") != oid or experiment.get("experiments") is not None:
            raise DvcOutputError("inventory-revision-data-invalid")
        # No PID/liveness contract is admitted for the executor object. Any
        # non-null executor is conservatively an unresolved active effect.
        result.append(
            ExperimentRevision(oid, name, group.get("executor") is not None, data)
        )
    if len({item.oid for item in result}) != len(result):
        raise DvcOutputError("inventory-duplicate-revision")
    return tuple(result)


def verify_parameters(revision: ExperimentRevision, parameters) -> None:
    params = members(members(revision.data).get("params"))
    for path, key, expected in parameters:
        wrapper = members(params.get(path))
        if wrapper.get("error") is not None:
            raise DvcOutputError("inventory-selected-parameter-unavailable")
        actual = wrapper.get("data")
        for part in key.split("."):
            actual = members(actual).get(part)
        if isinstance(actual, (DvcJsonObject, DvcJsonArray)) or canonical_bytes(
            actual
        ) != canonical_bytes(expected):
            raise DvcOutputError("inventory-selected-parameter-mismatch")

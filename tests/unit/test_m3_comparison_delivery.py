"""Public WP9 comparison preview, delivery, replay, and integrity semantics."""

from __future__ import annotations

import pytest

from agentic_researcher.adapters.filesystem import FileDeliveryRepository
from agentic_researcher.application import (
    RunCompareRequest,
    RunComparisonService,
)
from agentic_researcher.domain import EvidenceSelection, Run
from agentic_researcher.ports import (
    FrameworkFailure,
    framework_failure,
)
from tests.unit.test_run_comparison import _context, _setup


def _request(selections, **changes) -> RunCompareRequest:
    left, right = (
        EvidenceSelection(
            schema_version=1,
            run=item.run,
            manifest=item.manifest,
            attempt=item.attempt,
        )
        for item in selections
    )
    values = {
        "schema_version": 1,
        "left": left,
        "right": right,
        "actor": "researcher:test",
        "idempotency_key": "comparison-1",
    }
    values.update(changes)
    return RunCompareRequest.model_validate(values)


def _public_service(tmp_path, records, comparison, selection):
    run = records.read(selection.run, Run, context=_context())
    return RunComparisonService(
        comparison=comparison,
        records=records,
        deliveries=FileDeliveryRepository(tmp_path / "results/operations"),
        project_uid=run.project_spec.project_uid,
        generated_records_owner="local-artifacts",
    )


def test_preview_verifies_exact_evidence_and_discloses_no_persisted_effects(
    tmp_path,
):
    records, selections, _queries, _operations, comparison = _setup(tmp_path)
    request = _request(selections, preview=True)

    preview = _public_service(tmp_path, records, comparison(), selections[0]).preview(
        request, context=_context()
    )

    assert preview.left == request.left
    assert preview.right == request.right
    assert {item.kind for item in preview.proposed_effects} == {
        "delivery-create",
        "record-create",
    }
    assert all(item.status == "ready" for item in preview.findings)
    assert not (tmp_path / "results/records/comparison").exists()
    assert not (tmp_path / "results/operations/deliveries").exists()


def test_public_comparison_returns_both_manifests_and_replays_exact_result(tmp_path):
    records, selections, queries, _operations, comparison = _setup(tmp_path)
    request = _request(selections)
    service = _public_service(tmp_path, records, comparison(), selections[0])

    first = service.compare(request, context=_context())
    comparison_count = len(
        list((tmp_path / "results/records/comparison").glob("*.json"))
    )
    manifest_count = len(
        list((tmp_path / "results/records/run-evidence-manifest").glob("*.json"))
    )
    replay = _public_service(tmp_path, records, comparison(), selections[0]).compare(
        request, context=_context()
    )

    assert replay == first
    assert len(first.manifests) == 2
    assert all(item.status == "ready" for item in first.findings)
    assert (
        len(list((tmp_path / "results/records/comparison").glob("*.json")))
        == comparison_count
        == 1
    )
    assert (
        len(list((tmp_path / "results/records/run-evidence-manifest").glob("*.json")))
        == manifest_count
        == 4
    )
    assert queries.count > 0


def test_same_delivery_key_with_changed_intent_conflicts_before_another_query(
    tmp_path,
):
    records, selections, queries, _operations, comparison = _setup(tmp_path)
    request = _request(selections)
    service = _public_service(tmp_path, records, comparison(), selections[0])
    service.compare(request, context=_context())
    query_count = queries.count

    with pytest.raises(FrameworkFailure) as failure:
        service.compare(
            request.model_copy(update={"actor": "researcher:other"}),
            context=_context(),
        )

    assert failure.value.code == "conflict.idempotency"
    assert queries.count == query_count


class _RejectedComparison:
    def __init__(self, code: str) -> None:
        self.code = code

    def verify_runs(self, _left, _right, *, context):
        raise framework_failure(
            self.code,
            "Injected exact comparison rejection.",
            context=context,
            retry="after-change",
            effect="none",
        )

    def compare_runs(self, _left, _right, *, context):
        raise AssertionError("publication must not start after rejected verification")


def test_preview_reports_incompatible_scope_without_persisting(tmp_path):
    records, selections, _queries, _operations, _comparison = _setup(tmp_path)
    preview = _public_service(
        tmp_path,
        records,
        _RejectedComparison("capability.incompatible"),
        selections[0],
    ).preview(_request(selections, preview=True), context=_context())

    assert tuple(item.status for item in preview.findings) == ("invalid",)
    assert not (tmp_path / "results/operations/deliveries").exists()


def test_exact_payload_integrity_failure_precedes_delivery_creation(tmp_path):
    records, selections, _queries, _operations, _comparison = _setup(tmp_path)
    service = _public_service(
        tmp_path,
        records,
        _RejectedComparison("integrity.digest-mismatch"),
        selections[0],
    )

    with pytest.raises(FrameworkFailure) as failure:
        service.compare(_request(selections), context=_context())

    assert failure.value.code == "integrity.digest-mismatch"
    assert not (tmp_path / "results/operations/deliveries").exists()

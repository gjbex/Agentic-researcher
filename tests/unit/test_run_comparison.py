"""Backend-neutral comparison and restart-safe immutable publication."""

import json
from dataclasses import replace

import pytest

from agentic_researcher.adapters.filesystem import (
    FileIdempotencyRepository,
    FileRecordRepository,
)
from agentic_researcher.application import ComparisonSelection, RunComparisonApplication
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    Run,
    RunEvidenceManifest,
    raw_octets_digest,
)
from agentic_researcher.ports.comparisons import (
    NativeComparisonEvidence,
    NativeQueryEvidence,
    RunMetricEvidence,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.validation import ValidationEngine
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.unit.test_artifact_finalization import (
    _local_project,
    _local_run,
    _terminal_attempt,
)
from tests.unit.test_dvc_executor import _FaultJournal
from tests.unit.test_evidence_records import _uuid


def _context(key="comparison-1"):
    return OperationContext(_uuid(990), "run.compare", key, "run.compare")


class _Store:
    owner_id = "local-artifacts"

    def __init__(self, values):
        self.values = values

    def read_bytes(self, artifact, *, context):
        return self.values[artifact.uri]


class _Queries:
    def __init__(self):
        self.count = 0

    def retrieve(self, run, attempt, *, context):
        self.count += 1
        query = NativeQueryEvidence(
            ("query", run.id),
            "test-v1",
            "sha256:" + "1" * 64,
            f"diagnostic:{self.count}",
            "diagnostic:stderr",
        )
        return RunMetricEvidence(
            run, attempt, (("result", attempt.artifacts[0]),), (query,)
        )

    def compare_evidence(self, left, right, *, context):
        self.count += 1
        return NativeComparisonEvidence(
            (
                NativeQueryEvidence(
                    ("diff", left.run.id, right.run.id),
                    "test-v1",
                    "sha256:" + "2" * 64,
                    f"diagnostic:{self.count}",
                    "diagnostic:stderr",
                ),
            ),
            ("No uncertainty model was supplied.",),
        )


class _UnreadableJournal:
    """Keep working steps usable but fail the secondary error-handler read."""

    def __init__(self, journal):
        self._journal = journal

    def __getattr__(self, name):
        return getattr(self._journal, name)

    def read(self, *, context):
        raise framework_failure(
            "storage.unavailable",
            "Injected error-handler journal read failure.",
            context=context,
            retry="after-change",
            effect="none",
        )


def _setup(tmp_path, *, right_value=0.5, parameter=0.05, parameter_id="step-size"):
    active = tmp_path / ".research"
    records = FileRecordRepository(tmp_path / "results/records", active)
    base = _local_run(_local_project())
    selections, payloads = [], {}
    for index, value in enumerate((1, right_value)):
        data = base.model_dump(mode="python")
        data.update(id=_uuid(900 + index), plan_id=_uuid(910 + index))
        data["parameters"] = (
            {"id": parameter_id, "value": 0.1 if index == 0 else parameter},
        )
        for origin in data["value_origins"]:
            if origin["category"] == "parameter" and origin["name"] == "step-size":
                origin["name"] = parameter_id
                origin["field_path"] = origin["field_path"].replace(
                    "step-size", parameter_id
                )
        run = Run.model_validate(data)
        payload = json.dumps({"value": value}).encode()
        uri = f"memory:output-{index}"
        payloads[uri] = payload
        artifact = ArtifactRef(
            schema_version=1,
            id=_uuid(920 + index),
            uri=uri,
            content_digest=raw_octets_digest(payload),
            size_bytes=len(payload),
            media_type="application/json",
            role="output",
            owning_backend="local-artifacts",
        )
        attempt = _terminal_attempt(run, _uuid(930 + index), (artifact,))
        manifest = RunEvidenceManifest(
            schema_version=1,
            id=_uuid(940 + index),
            run=run.exact_ref(),
            attempts=(attempt.exact_ref(),),
            artifacts=(artifact.exact_ref(),),
            created_at=attempt.events[-1].occurred_at,
        )
        for record in (run, artifact, attempt, manifest):
            records.create(record, context=_context())
        selections.append(
            ComparisonSelection(
                run.exact_ref(), manifest.exact_ref(), attempt.exact_ref()
            )
        )
    queries = _Queries()
    validator = ValidationEngine({"local-artifacts": _Store(payloads)})
    operations = FileIdempotencyRepository(active)

    def service(*, record_store=None, journal=None):
        return RunComparisonApplication(
            records=record_store or records,
            operations=journal or operations,
            queries=queries,
            validator=validator,
            clock=lambda: DOMAIN_TEST_VALUES.utc_timestamp,
        )

    return records, tuple(selections), queries, operations, service


def test_comparison_links_exact_graphs_and_redelivery_does_not_query_or_republish(
    tmp_path,
):
    for parameter_id in ("step-size", "a" * 63):
        _assert_comparison_graph_and_redelivery(tmp_path / parameter_id, parameter_id)


def _assert_comparison_graph_and_redelivery(tmp_path, parameter_id):
    records, selections, queries, operations, service = _setup(
        tmp_path, parameter_id=parameter_id
    )
    result = service().compare_runs(*selections, context=_context())
    comparison = records.read(result.comparison, Comparison, context=_context())
    changed = comparison.changed_variables[0]
    assert len(changed.id) <= 63
    assert all(value.member.member_id == parameter_id for value in changed.values)
    if parameter_id == "step-size":
        assert changed.id == "parameter-step-size"
    assert comparison.observed_differences[0].magnitude == -0.5
    assert all(item.status == "passed" for item in comparison.compatibility_findings)
    count = queries.count
    assert (
        service(journal=FileIdempotencyRepository(tmp_path / ".research")).compare_runs(
            *selections, context=_context()
        )
        == result
    )
    assert queries.count == count
    for ref, selected in zip(result.manifests, selections, strict=True):
        manifest = records.read(ref, RunEvidenceManifest, context=_context())
        assert manifest.predecessor == selected.manifest
        assert manifest.comparisons == (result.comparison,)
        assert len(manifest.observations) == 1
        assert len(manifest.validation_results) == 1
    assert operations.read(context=_context()).state == "completed"


@pytest.mark.parametrize("stage", ["after-temp-sync", "after-publish"])
@pytest.mark.parametrize(
    "kind",
    [
        "observation",
        "validation-result",
        "comparison",
        "left-manifest",
        "right-manifest",
    ],
)
def test_restart_after_every_immutable_publication_is_idempotent(tmp_path, stage, kind):
    records, selections, _queries, _operations, service = _setup(tmp_path)
    injected, manifests = False, 0

    def fault(point, path):
        nonlocal injected, manifests
        if point != stage:
            return
        if path.parent.name == "run-evidence-manifest":
            manifests += 1
        target = "run-evidence-manifest" if kind.endswith("manifest") else kind
        selected_manifest = 2 if kind == "right-manifest" else 1
        if (
            not injected
            and path.parent.name == target
            and (not kind.endswith("manifest") or manifests == selected_manifest)
        ):
            injected = True
            raise OSError(5, "Injected immutable publication interruption.")

    interrupted = FileRecordRepository(
        tmp_path / "results/records", tmp_path / ".research", fault_injector=fault
    )
    with pytest.raises(FrameworkFailure) as failure:
        service(
            record_store=interrupted, journal=_UnreadableJournal(_operations)
        ).compare_runs(*selections, context=_context())
    assert injected
    assert failure.value.error.error.effect == "partial"
    fresh = service(
        record_store=FileRecordRepository(
            tmp_path / "results/records", tmp_path / ".research"
        ),
        journal=FileIdempotencyRepository(tmp_path / ".research"),
    )
    result = fresh.compare_runs(*selections, context=_context())
    assert fresh.compare_runs(*selections, context=_context()) == result
    assert len(list((tmp_path / "results/records/comparison").glob("*.json"))) == 1
    assert (
        len(list((tmp_path / "results/records/run-evidence-manifest").glob("*.json")))
        == 4
    )


@pytest.mark.parametrize(
    "boundary", ["native.verified", "publication.started", "manifest.0", "manifest.1"]
)
@pytest.mark.parametrize("after", [False, True])
def test_restart_across_query_and_manifest_checkpoints(tmp_path, boundary, after):
    records, selections, _queries, operations, service = _setup(tmp_path)
    with pytest.raises(FrameworkFailure):
        service(journal=_FaultJournal(operations, boundary, after=after)).compare_runs(
            *selections, context=_context()
        )
    result = service(
        journal=FileIdempotencyRepository(tmp_path / ".research")
    ).compare_runs(*selections, context=_context())
    assert service().compare_runs(*selections, context=_context()) == result
    assert len(list((tmp_path / "results/records/comparison").glob("*.json"))) == 1
    assert (
        records.read(result.comparison, Comparison, context=_context())
        .inputs[0]
        .evidence_manifest
        == selections[0].manifest
    )


def test_unchanged_parameters_are_not_invented_as_changed_variables(tmp_path):
    records, selections, _queries, _operations, service = _setup(
        tmp_path, parameter=0.1
    )
    result = service().compare_runs(*selections, context=_context())
    assert (
        records.read(
            result.comparison, Comparison, context=_context()
        ).changed_variables
        == ()
    )


def test_failed_scientific_acceptance_is_reported_without_process_failure(tmp_path):
    records, selections, _queries, _operations, service = _setup(
        tmp_path, right_value=3
    )
    result = service().compare_runs(*selections, context=_context())
    comparison = records.read(result.comparison, Comparison, context=_context())
    finding = next(
        item
        for item in comparison.compatibility_findings
        if item.id == "scientific-acceptance"
    )
    assert finding.status == "failed"
    assert any("failed required" in item for item in comparison.limitations)


def test_keys_scope_request_conflicts_and_independent_publications(tmp_path):
    records, selections, _queries, _operations, service = _setup(tmp_path)
    original = service().compare_runs(*selections, context=_context())
    with pytest.raises(FrameworkFailure) as failure:
        service().compare_runs(*reversed(selections), context=_context())
    assert failure.value.code == "conflict.idempotency"
    assert len(list((tmp_path / "results/records/comparison").glob("*.json"))) == 1
    independent = service().compare_runs(*selections, context=_context("comparison-2"))
    assert independent.comparison != original.comparison
    assert set(independent.manifests).isdisjoint(original.manifests)
    assert (
        service().compare_runs(*selections, context=_context("comparison-2"))
        == independent
    )
    assert (
        records.read(independent.comparison, Comparison, context=_context()).inputs
        == records.read(original.comparison, Comparison, context=_context()).inputs
    )


def test_different_experiment_revision_is_rejected_before_native_query(tmp_path):
    records, selections, queries, _operations, service = _setup(tmp_path)
    graph = service()._load(selections[1], _context())
    data = graph.run.model_dump(mode="python")
    data["id"] = _uuid(972)
    data["experiment_spec"] = {**data["experiment_spec"], "revision": 2}
    # Record ancestry in ValueOrigins names the same changed specification.
    for item in data["value_origins"]:
        if (item.get("source_reference") or {}).get("kind") == "experiment":
            item["source_reference"]["revision"] = 2
    run = Run.model_validate(data)
    attempt = _terminal_attempt(run, _uuid(970), graph.attempt.artifacts)
    manifest = RunEvidenceManifest(
        schema_version=1,
        id=_uuid(971),
        run=run.exact_ref(),
        attempts=(attempt.exact_ref(),),
        artifacts=graph.manifest.artifacts,
        created_at=graph.manifest.created_at,
    )
    for record in (run, attempt, manifest):
        records.create(record, context=_context())
    right = ComparisonSelection(
        run.exact_ref(), manifest.exact_ref(), attempt.exact_ref()
    )
    with pytest.raises(FrameworkFailure) as failure:
        service().compare_runs(selections[0], right, context=_context())
    assert failure.value.code == "capability.incompatible"
    assert queries.count == 0


def test_attempt_outside_selected_manifest_and_duplicate_runs_are_rejected(tmp_path):
    _records, selections, _queries, _operations, service = _setup(tmp_path)
    with pytest.raises(FrameworkFailure) as failure:
        service().compare_runs(
            selections[0],
            replace(selections[1], attempt=selections[0].attempt),
            context=_context(),
        )
    assert failure.value.code == "state.not-ready"
    with pytest.raises(FrameworkFailure):
        service().compare_runs(
            selections[0], selections[0], context=_context("duplicate")
        )


def test_native_query_failure_does_not_publish_scientific_records(tmp_path):
    _records, selections, queries, _operations, service = _setup(tmp_path)

    def unavailable(*args, **kwargs):
        raise framework_failure(
            "reference.not-found",
            "Exact backend revision missing.",
            context=kwargs["context"],
            retry="after-change",
            effect="none",
        )

    queries.retrieve = unavailable
    with pytest.raises(FrameworkFailure) as failure:
        service().compare_runs(*selections, context=_context())
    assert failure.value.error.error.effect == "none"
    assert not (tmp_path / "results/records/comparison").exists()

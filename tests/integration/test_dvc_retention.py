"""Offline exact-evidence retention acceptance in disposable repositories."""

from dataclasses import replace

import pytest

from agentic_researcher.adapters.dvc import (
    DvcArtifactStore,
    DvcRetentionRoots,
    retention_request_digest,
)
from agentic_researcher.adapters.dvc.retention_names import retention_ref
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileIdempotencyRepository,
    FileSpecificationRepository,
)
from agentic_researcher.domain import (
    ExecutionAttempt,
    PolicyDecision,
    Run,
    RunEvidenceManifest,
)
from agentic_researcher.ports.artifacts import ArtifactCaptureRequest
from agentic_researcher.ports.dvc import (
    DvcRepositoryLocation,
    DvcRetentionRootRequest,
    DvcRetentionSelection,
)
from agentic_researcher.ports.errors import FrameworkFailure, OperationContext
from tests.contract.test_dvc_commands import _context, _Logs
from tests.integration.test_dvc_execution import _application
from tests.integration.test_dvc_repository import prepare_repository
from tests.unit.test_dvc_executor import _FaultJournal
from tests.unit.test_evidence_records import _uuid


def _authorize(request, records, run, *, id=1203, outcome="allow"):
    policy = PolicyDecision(
        schema_version=1,
        id=_uuid(id),
        project=run.project_spec,
        action="artifact-promotion",
        subject=run.exact_ref(),
        request={
            "id": request.selection.promotion_id,
            "schema_version": 1,
            "canonicalization": "ar-jcs-v1",
            "digest": retention_request_digest(request),
        },
        outcome=outcome,
        reasons=(
            {
                "code": "caller-approval",
                "detail": "Test caller explicitly authorizes this exact local selection.",
            },
        ),
        constraints=(),
        capabilities=(),
        actor="researcher:test",
        decided_at=run.frozen_at,
    )
    ref = records.create(policy, context=_context())
    return replace(request, selection=replace(request.selection, authorization=ref))


def _setup(fixture, resolver, prepared, planning, *, failed_science=False):
    app, runtime, request = _application(fixture, resolver, prepared, planning)
    executed = app.execute_run(request, project_selection=fixture.root)
    assert executed.attempt_state == "succeeded"
    assert executed.validation.all_required_passed is not failed_science
    run = runtime.records.read(executed.run, Run, context=_context())
    attempt = runtime.records.read(
        executed.attempts[0], ExecutionAttempt, context=_context()
    )
    manifest = runtime.records.read(
        executed.evidence_manifest, RunEvidenceManifest, context=_context()
    )
    oid = next(
        value.identity.value.rsplit(":", 1)[1]
        for value in attempt.identities
        if value.id == "dvc-experiment-revision"
    )
    backend = next(
        value
        for value in prepared.context.project.storage.backends
        if value.id == "dvc"
    )
    inputs = DvcArtifactStore(
        backend,
        resolver,
        revision_oid=oid,
        bindings={
            "data/analytic-reference.json": ("data/analytic-reference.json.dvc", None)
        },
    )
    digest = next(
        value.identity.value
        for value in run.dependency_identities
        if value.id == "dvc-input-0"
    )
    input_artifact = inputs.capture(
        ArtifactCaptureRequest(
            resolver.authorize(
                "data/analytic-reference.json",
                "read",
                expected_kind="file",
                context=_context(),
            ),
            _uuid(1201),
            "application/json",
            "input",
            digest,
            (fixture.root / "data/analytic-reference.json").stat().st_size,
        ),
        context=_context(),
    )
    runtime.records.create(input_artifact, context=_context())
    objects = tuple(
        artifact for artifact in attempt.artifacts if artifact.owning_backend == "dvc"
    ) + (input_artifact,)
    capability = resolver.authorize(
        ".", "read", expected_kind="directory", context=_context()
    )
    selected = DvcRetentionSelection(
        _uuid(1202), run.exact_ref(), manifest.exact_ref(), attempt.exact_ref()
    )
    request = DvcRetentionRootRequest(
        DvcRepositoryLocation(capability, capability),
        oid,
        retention_ref(run.project_spec.project_uid, selected.promotion_id).removeprefix(
            "refs/heads/"
        ),
        objects,
        selected,
    )
    return runtime, run, _authorize(request, runtime.records, run)


def _roots(fixture, resolver, planning, runtime, *, journal=None):
    calls = []
    runner = planning._runner

    class RecordingRunner:
        def run(self, command, **kwargs):
            calls.append(command)
            return runner.run(command, **kwargs)

    roots = DvcRetentionRoots(
        records=runtime.records,
        specifications=FileSpecificationRepository(fixture.root),
        lifecycle=runtime.run_lifecycle,
        journal=journal
        or FileIdempotencyRepository(
            fixture.root / ".research", state_directory="dvc-retention"
        ),
        resolver=resolver,
        admission=planning._admission,
        stores=runtime.validator._stores,
        logs=lambda _command: _Logs(),
        runner=RecordingRunner(),
    )
    return roots, calls


@pytest.mark.parametrize("failed_science", [False, True])
def test_exact_root_receipt_restart_conflicts_and_readback_integrity(
    dvc_repository, failed_science
):
    fixture = dvc_repository
    if failed_science:
        experiment = (
            fixture.root
            / "research/studies/finite-difference-convergence/experiments/mesh-convergence.toml"
        )
        experiment.write_text(
            experiment.read_text()
            .replace("revision = 2", "revision = 3", 1)
            .replace("minimum = 1.8", "minimum = 0.0")
            .replace("maximum = 2.2", "maximum = 1.0")
        )
        study = experiment.parent.parent / "study.toml"
        study.write_text(
            study.read_text()
            .replace("revision = 3", "revision = 4", 1)
            .replace(
                'id = "mesh-convergence"\nrevision = 2',
                'id = "mesh-convergence"\nrevision = 3',
            )
        )
        fixture.git(
            "add",
            str(experiment.relative_to(fixture.root)),
            str(study.relative_to(fixture.root)),
        )
        fixture.git("commit", "--quiet", "-m", "Select failing scientific criteria")
        fixture = replace(
            fixture,
            baseline_revision=fixture.git("rev-parse", "HEAD").stdout.decode().strip(),
        )
    prepared, planning = prepare_repository(fixture)
    context = OperationContext(_uuid(1210), "dvc.retain", "retain-1", "dvc.retain")
    with AnchoredPathResolver(
        fixture.root, prepared.context.project, context=_context()
    ) as resolver:
        runtime, run, request = _setup(
            fixture, resolver, prepared, planning, failed_science=failed_science
        )
        roots, calls = _roots(fixture, resolver, planning, runtime)
        before = {
            path: path.read_bytes()
            for path in (fixture.root / "results/records").rglob("*.json")
        }
        result = roots.create_retention_root(request, context=context)
        assert result.verified and result.receipt.creation == "created"
        assert result.receipt.full_ref == "refs/heads/" + request.branch_name
        assert len(result.receipt.protected_objects) == 3
        assert {item.identity.path for item in result.receipt.protected_objects} == {
            "data/analytic-reference.json",
            "results/metrics.json",
            "results/convergence.png",
        }
        assert (
            fixture.git("rev-parse", "--verify", result.receipt.full_ref)
            .stdout.decode()
            .strip()
            == request.experiment_oid
        )
        assert calls[0].arguments == (
            "exp",
            "branch",
            request.experiment_oid,
            request.branch_name,
        )
        assert len(calls) == 1
        assert {
            path: path.read_bytes()
            for path in (fixture.root / "results/records").rglob("*.json")
        } == before
        fresh, fresh_calls = _roots(fixture, resolver, planning, runtime)
        assert fresh.create_retention_root(request, context=context) == result
        assert fresh.verify_retention_root(request, context=context) == result
        assert (
            fresh.create_retention_root(
                request, context=replace(context, idempotency_key="another-key")
            )
            == result
        )
        assert not fresh_calls
        # Guarded, test-only corruption of the protected ref. Production code
        # has no update/remove operation and must never repair by force.
        fixture.git(
            "update-ref",
            result.receipt.full_ref,
            fixture.baseline_revision,
            request.experiment_oid,
        )
        for operation in (fresh.create_retention_root, fresh.verify_retention_root):
            with pytest.raises(FrameworkFailure) as failure:
                operation(request, context=context)
            assert failure.value.code == "integrity.digest-mismatch"
        assert not fresh_calls

        fixture.git(
            "update-ref", "-d", result.receipt.full_ref, fixture.baseline_revision
        )
        for operation in (fresh.create_retention_root, fresh.verify_retention_root):
            with pytest.raises(FrameworkFailure) as failure:
                operation(request, context=context)
            assert failure.value.code == "integrity.digest-mismatch"
        assert not fresh_calls

        if not failed_science:
            interrupted = replace(
                request, selection=replace(request.selection, promotion_id=_uuid(1250))
            )
            interrupted = replace(
                interrupted,
                branch_name=retention_ref(
                    run.project_spec.project_uid, interrupted.selection.promotion_id
                ).removeprefix("refs/heads/"),
            )
            interrupted = _authorize(interrupted, runtime.records, run, id=1251)
            delegate = FileIdempotencyRepository(
                fixture.root / ".research", state_directory="dvc-retention"
            )
            faulty, faulty_calls = _roots(
                fixture,
                resolver,
                planning,
                runtime,
                journal=_FaultJournal(delegate, "retention.command", after=True),
            )
            interrupted_context = OperationContext(
                _uuid(1252), "dvc.retain", "interrupted-root", "dvc.retain"
            )
            with pytest.raises(FrameworkFailure) as failure:
                faulty.create_retention_root(interrupted, context=interrupted_context)
            assert failure.value.error.error.effect == "partial"
            assert len(faulty_calls) == 1
            restarted, restarted_calls = _roots(fixture, resolver, planning, runtime)
            recovered = restarted.create_retention_root(
                interrupted, context=interrupted_context
            )
            assert recovered.receipt.creation == "reconciled"
            assert (
                restarted.verify_retention_root(
                    interrupted, context=interrupted_context
                )
                == recovered
            )
            assert not restarted_calls


def test_incomplete_wrong_and_unauthorized_selections_never_create_ref(dvc_repository):
    fixture = dvc_repository
    prepared, planning = prepare_repository(fixture)
    with AnchoredPathResolver(
        fixture.root, prepared.context.project, context=_context()
    ) as resolver:
        runtime, run, original = _setup(fixture, resolver, prepared, planning)
        roots, calls = _roots(fixture, resolver, planning, runtime)
        manifest = runtime.records.read(
            original.selection.manifest, RunEvidenceManifest, context=_context()
        )
        missing_log = next(
            artifact.exact_ref()
            for artifact in runtime.records.read(
                original.selection.attempt, ExecutionAttempt, context=_context()
            ).artifacts
            if artifact.role == "stderr"
        )
        incomplete = manifest.model_copy(
            update={
                "id": _uuid(1230),
                "artifacts": tuple(
                    ref for ref in manifest.artifacts if ref != missing_log
                ),
            }
        )
        incomplete_ref = runtime.records.create(incomplete, context=_context())
        mutations = [
            (
                replace(
                    original,
                    selection=replace(original.selection, manifest=incomplete_ref),
                ),
                "integrity.incomplete-inventory",
            ),
            (
                replace(
                    original, protected_artifacts=original.protected_artifacts[:-1]
                ),
                "integrity.incomplete-inventory",
            ),
            (
                replace(original, protected_artifacts=original.protected_artifacts[1:]),
                "integrity.incomplete-inventory",
            ),
            (
                replace(original, protected_artifacts=original.protected_artifacts * 2),
                "integrity.incomplete-inventory",
            ),
            (
                replace(original, experiment_oid=fixture.baseline_revision),
                "reference.stale",
            ),
            (
                replace(
                    original,
                    selection=replace(
                        original.selection,
                        attempt=original.selection.attempt.model_copy(
                            update={"id": _uuid(1299)}
                        ),
                    ),
                ),
                "state.not-ready",
            ),
            (
                replace(
                    original, selection=replace(original.selection, authorization=None)
                ),
                "input.invalid",
            ),
        ]
        for index, (request, expected) in enumerate(mutations):
            if request.selection.authorization is not None:
                request = _authorize(request, runtime.records, run, id=1220 + index)
            context = OperationContext(
                _uuid(1211), "dvc.retain", f"invalid-{index}", "dvc.retain"
            )
            with pytest.raises(FrameworkFailure) as failure:
                roots.create_retention_root(request, context=context)
            assert failure.value.code == expected
            assert failure.value.error.error.effect == "none"
        denied = _authorize(original, runtime.records, run, id=1229, outcome="deny")
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(
                denied,
                context=OperationContext(
                    _uuid(1212), "dvc.retain", "denied", "dvc.retain"
                ),
            )
        assert failure.value.code == "policy.denied"
        assert not calls
        assert not fixture.git(
            "for-each-ref",
            "--format=%(refname)",
            "refs/heads/agentic-researcher/retained",
        ).stdout
        fixture.git("branch", original.branch_name, fixture.baseline_revision)
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(
                original,
                context=OperationContext(
                    _uuid(1213), "dvc.retain", "conflicting-ref", "dvc.retain"
                ),
            )
        assert failure.value.code == "conflict.already-exists"
        assert failure.value.error.error.effect == "none" and not calls

        # A matching preexisting native root needs no second DVC invocation.
        matching = replace(
            original, selection=replace(original.selection, promotion_id=_uuid(1240))
        )
        matching = replace(
            matching,
            branch_name=retention_ref(
                run.project_spec.project_uid, matching.selection.promotion_id
            ).removeprefix("refs/heads/"),
        )
        matching = _authorize(matching, runtime.records, run, id=1241)
        fixture.dvc("exp", "branch", matching.experiment_oid, matching.branch_name)
        matched = roots.create_retention_root(
            matching,
            context=OperationContext(
                _uuid(1242), "dvc.retain", "matching-ref", "dvc.retain"
            ),
        )
        assert matched.receipt.creation == "existing" and not calls

        # Exact generated-cache corruption must fail before native creation.
        store = runtime.validator._stores["dvc"]
        path, metadata, stage, revision = store._locator(
            original.protected_artifacts[0], _context()
        )
        obj = store._object(path, metadata, stage, revision, _context())
        cache_file = fixture.root / obj.cache_path
        cache_file.chmod(0o600)
        cache_file.write_bytes(b"x" * obj.size_bytes)
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(
                original,
                context=OperationContext(
                    _uuid(1243), "dvc.retain", "corrupt-object", "dvc.retain"
                ),
            )
        assert failure.value.code == "integrity.digest-mismatch"
        assert failure.value.error.error.effect == "none" and not calls
        cache_file.unlink()
        with pytest.raises(FrameworkFailure) as failure:
            roots.create_retention_root(
                original,
                context=OperationContext(
                    _uuid(1244), "dvc.retain", "missing-object", "dvc.retain"
                ),
            )
        assert failure.value.code == "reference.not-found"
        assert failure.value.error.error.effect == "none" and not calls

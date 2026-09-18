"""Library-level clean-clone acceptance; no public CLI or MCP is implied."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.dvc import DvcCommandRunner
from agentic_researcher.adapters.dvc.data import file_objects
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FilesystemConfigurationLoader,
)
from agentic_researcher.application import RunApplication, RunConfigurationService
from agentic_researcher.application.configuration import PlanningContext
from agentic_researcher.ports import FrameworkFailure
from tests.contract.test_dvc_commands import _context, _Logs
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.e2e.test_tiny_study_local import _reload_graph
from tests.integration.test_dvc_comparison import (
    test_two_frozen_runs_compare_exact_evidence_and_redeliver as compare_acceptance,
)
from tests.integration.test_dvc_execution import _application, _CountingLauncher
from tests.integration.test_dvc_execution import (
    test_real_submission_and_publication_boundaries_are_restart_safe as recovery_acceptance,
)
from tests.integration.test_dvc_materialization import adapter, input_request, project
from tests.integration.test_dvc_repository import prepare_repository
from tests.integration.test_dvc_retention import (
    test_exact_root_receipt_restart_conflicts_and_readback_integrity as retention_acceptance,
)


def _cold_context(fixture, experiment_id):
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id=experiment_id,
    )
    return SimpleNamespace(
        context=PlanningContext(
            str(fixture.root),
            loaded.project.value,
            loaded.study.value,
            loaded.experiment.value,
            None,
        )
    )


@pytest.mark.parametrize(
    "experiment_id, state, passed, corrupt_output",
    [
        ("mesh-convergence", "succeeded", True, False),
        ("failing-validation", "succeeded", False, False),
        ("process-failure", "failed", False, False),
        ("mesh-convergence", "succeeded", True, True),
    ],
)
def test_execution_cold_reload_redelivery_and_conflict(
    dvc_materialized_checkout, experiment_id, state, passed, corrupt_output
):
    fixture = dvc_materialized_checkout
    if experiment_id == "process-failure":
        pipeline = fixture.root / "dvc.yaml"
        pipeline.write_text(
            pipeline.read_text().replace(
                "dvc_stage.py simulate\n", "dvc_stage.py simulate-process-failure\n", 1
            )
        )
        fixture.git("add", "dvc.yaml")
        fixture.git("commit", "--quiet", "-m", "Select controlled process failure")
        fixture = replace(
            fixture,
            baseline_revision=fixture.git("rev-parse", "HEAD").stdout.decode().strip(),
        )
        experiment_id = "mesh-convergence"
    prepared, planning = prepare_repository(fixture, experiment_id=experiment_id)
    launcher = _CountingLauncher()
    runner = DvcCommandRunner(
        launcher=launcher, operational_environment=fixture.environment
    )
    with AnchoredPathResolver(
        fixture.root, prepared.context.project, context=_context()
    ) as resolver:
        app, runtime, request = _application(
            fixture, resolver, prepared, planning, runner=runner
        )
        result = app.execute_run(request, project_selection=fixture.root)
        assert result.attempt_state == state
        assert result.validation.all_required_passed is passed
    del app, runtime, prepared, planning
    graph = _reload_graph(fixture.root, result, request)
    assert graph.run.code_identity.revision == fixture.baseline_revision
    assert len(graph.attempts) == 1
    assert len(graph.results) == len(graph.run.validation_checks)
    cold = _cold_context(fixture, experiment_id)
    # Construct a new planning adapter without preparing another Run against
    # DVC's now-modified working lock. Recovery reads the frozen contract.
    from agentic_researcher.adapters.dvc import inspect_dvc_executable
    from agentic_researcher.adapters.dvc.planning import (
        DvcPlanningIdentityResolver,
        DvcPlanningInput,
    )

    planning = DvcPlanningIdentityResolver(
        admission=inspect_dvc_executable(
            explicit_executable=fixture.dvc_executable, context=_context()
        ),
        inputs={
            "analytic-reference": DvcPlanningInput(
                "data/analytic-reference.json", "data/analytic-reference.json.dvc"
            )
        },
        logs=lambda _command: _Logs(),
        operation_context=_context(),
        runner=runner,
    )
    with AnchoredPathResolver(
        fixture.root, cold.context.project, context=_context()
    ) as resolver:
        fresh, runtime, _ = _application(
            fixture, resolver, cold, planning, runner=runner
        )
        assert fresh.execute_run(request, project_selection=fixture.root) == result
        with pytest.raises(FrameworkFailure) as caught:
            fresh.execute_run(
                request.model_copy(update={"actor": "researcher:other"}),
                project_selection=fixture.root,
            )
        assert caught.value.code == "conflict.idempotency"
        for artifact in graph.artifacts:
            runtime.validator._stores[artifact.owning_backend].verify(
                artifact, context=_context()
            )
        if corrupt_output:
            obj = next(
                item
                for item in file_objects(
                    (fixture.root / "dvc.lock").read_bytes(), "dvc.lock", "simulate"
                )
                if item.path == "results/metrics.json"
            )
            cache = (
                fixture.root
                / ".dvc/cache/files/md5"
                / obj.object_id[:2]
                / obj.object_id[2:]
            )
            cache.chmod(0o644)
            cache.write_bytes(b"corrupt output")
            artifact = next(
                item
                for item in graph.artifacts
                if item.role == "output" and item.media_type == "application/json"
            )
            with pytest.raises(FrameworkFailure) as caught:
                runtime.validator._stores["dvc"].verify(artifact, context=_context())
            assert caught.value.code == "integrity.digest-mismatch"
            assert _reload_graph(fixture.root, result, request) == graph
    assert launcher.count == 1
    tracked = set(fixture.git("ls-files").stdout.decode().splitlines())
    assert {
        "project.toml",
        "params.toml",
        "dvc.yaml",
        "dvc.lock",
        "data/analytic-reference.json.dvc",
        "programs/dvc_stage.py",
    } <= tracked
    assert "data/analytic-reference.json" not in tracked
    for path in ("data/analytic-reference.json", ".dvc/cache", ".research", "results"):
        assert fixture.git("check-ignore", path).stdout


@pytest.mark.parametrize("mode", ["timeout", "cancelled"])
def test_inflight_stage_control_reloads_evidence(dvc_materialized_checkout, mode):
    fixture = dvc_materialized_checkout
    stage = fixture.root / "programs/dvc_stage.py"
    stage.write_text(
        "from pathlib import Path\nimport time\nPath('.research/stage-ready').touch()\ntime.sleep(60)\n"
    )
    fixture.git("add", "programs/dvc_stage.py")
    fixture.git("commit", "--quiet", "-m", "Install controlled slow stage")
    fixture = replace(
        fixture,
        baseline_revision=fixture.git("rev-parse", "HEAD").stdout.decode().strip(),
    )
    prepared, planning = prepare_repository(fixture)

    class StageCancelled:
        def is_cancelled(self):
            return (
                mode == "cancelled"
                and (fixture.root / ".research/stage-ready").exists()
            )

    with AnchoredPathResolver(
        fixture.root, prepared.context.project, context=_context()
    ) as resolver:
        app, runtime, request = _application(fixture, resolver, prepared, planning)
        request = request.model_copy(
            update={
                "resources": prepared.context.experiment.resources.model_copy(
                    update={"wall_time_seconds": 15}
                )
            }
        )
        runtime = replace(runtime, cancellation=StageCancelled())
        app = RunApplication(
            RunConfigurationService(FilesystemConfigurationLoader(), planning), runtime
        )
        result = app.execute_run(request, project_selection=fixture.root)
        assert result.attempt_state == ("failed" if mode == "timeout" else "cancelled")
    assert (fixture.root / ".research/stage-ready").exists()
    del app, runtime, prepared, planning
    graph = _reload_graph(fixture.root, result, request)
    assert graph.attempts[0].termination.kind == mode
    assert not result.validation.all_required_passed


@pytest.mark.parametrize("mode", ["dirty", "stale"])
def test_repository_admission_prevents_execution(dvc_materialized_checkout, mode):
    fixture = dvc_materialized_checkout
    if mode == "stale":
        prepared, planning = prepare_repository(fixture)
        run = prepared.freeze(
            run_id=DOMAIN_TEST_VALUES.run_ids[0],
            frozen_at=DOMAIN_TEST_VALUES.utc_timestamp,
        )
    source = fixture.root / "programs/finite_difference.py"
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(FrameworkFailure) as caught:
        if mode == "dirty":
            prepare_repository(fixture)
        else:
            planning.verify_run(run, prepared.context)
    assert caught.value.code == (
        "state.dirty-repository" if mode == "dirty" else "reference.stale"
    )
    assert not (fixture.root / "results").exists()


def test_corrupt_remote_input_is_not_materialized(dvc_clean_checkout):
    fixture = dvc_clean_checkout
    from tests.dvc_fixture import ANALYTIC_REFERENCE_MD5

    obj = (
        fixture.remote
        / "files/md5"
        / ANALYTIC_REFERENCE_MD5[:2]
        / ANALYTIC_REFERENCE_MD5[2:]
    )
    obj.chmod(0o644)
    obj.write_bytes(b"corrupt scientific input")
    with AnchoredPathResolver(
        fixture.root, project(fixture), context=_context()
    ) as resolver:
        with pytest.raises(FrameworkFailure) as caught:
            adapter(fixture, resolver).materialize_input(
                input_request(resolver, remote="fixture"), context=_context()
            )
        assert caught.value.code == "integrity.digest-mismatch"
    assert not (fixture.root / "data/analytic-reference.json").exists()
    assert not (fixture.root / "results").exists()


def test_comparison_from_clean_checkout(dvc_materialized_checkout):
    compare_acceptance(dvc_materialized_checkout, False)


def test_protected_root_from_clean_checkout(dvc_materialized_checkout):
    retention_acceptance(dvc_materialized_checkout, False)


def test_publication_restart_from_clean_checkout(dvc_materialized_checkout):
    recovery_acceptance(dvc_materialized_checkout, "run-evidence-manifest")

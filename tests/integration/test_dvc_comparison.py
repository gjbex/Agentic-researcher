"""Offline exact-revision metric and comparison acceptance."""

import json
from dataclasses import replace

import pytest

from agentic_researcher.adapters.dvc import DvcEvidenceQueries
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileIdempotencyRepository,
)
from agentic_researcher.application import ComparisonSelection, RunComparisonApplication
from agentic_researcher.domain import (
    Comparison,
    Run,
    RunEvidenceManifest,
    validate_comparison,
)
from agentic_researcher.ports.dvc import DvcMetricRetrievalRequest
from agentic_researcher.ports.errors import FrameworkFailure, OperationContext
from tests.contract.test_dvc_commands import _context, _Logs
from tests.integration.test_dvc_execution import _application
from tests.integration.test_dvc_repository import prepare_repository


def test_reference_comparison_shape(dvc_repository):
    fixture = dvc_repository
    fixture.dvc("exp", "run", "--name", "query-left", "--no-hydra", "simulate")
    fixture.dvc(
        "exp",
        "run",
        "--name",
        "query-right",
        "--no-hydra",
        "--set-param",
        "params.toml:simulation.step_size=0.05",
        "simulate",
    )
    inventory = json.loads(
        fixture.dvc(
            "exp",
            "show",
            "--json",
            "--sha",
            "--rev",
            fixture.baseline_revision,
        ).stdout
    )
    rows = {group["name"]: group["revs"][0] for group in inventory[1]["experiments"]}
    diff = json.loads(
        fixture.dvc(
            "exp",
            "diff",
            "--json",
            "--all",
            "--param-deps",
            rows["query-left"]["rev"],
            rows["query-right"]["rev"],
        ).stdout
    )
    assert set(diff) == {"metrics", "params"}
    assert diff["params"]["params.toml"]["simulation.step_size"]["new"] == 0.05
    # DVC omits sequences from both projections, not from the artifact.
    assert (
        "absolute_errors"
        not in rows["query-left"]["data"]["metrics"]["results/metrics.json"]["data"]
    )


@pytest.mark.parametrize("failed_science", [False, True])
def test_two_frozen_runs_compare_exact_evidence_and_redeliver(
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
    baseline_files = {
        path: (fixture.root / path).read_bytes() for path in ("params.toml", "dvc.lock")
    }
    with AnchoredPathResolver(
        fixture.root, prepared.context.project, context=_context()
    ) as resolver:
        outcomes = []
        for index, step in enumerate((0.1, 0.05)):
            if index:
                # Test-only restoration to the frozen clean baseline; no
                # framework reset/checkout workflow is introduced by WP8.
                for path, payload in baseline_files.items():
                    (fixture.root / path).write_bytes(payload)
            app, runtime, request = _application(fixture, resolver, prepared, planning)
            request = type(request).model_validate(
                {
                    **request.model_dump(mode="python"),
                    "id": f"00000000-0000-4000-8000-00000000079{index + 2}",
                    "idempotency_key": f"comparison-run-{index}",
                    "parameters": ({"id": "step-size", "value": step},),
                }
            )
            result = app.execute_run(request, project_selection=fixture.root)
            assert result.attempt_state == "succeeded"
            assert result.validation.all_required_passed is not failed_science
            outcomes.append(result)
        records = runtime.records
        queries = DvcEvidenceQueries(
            resolver=resolver,
            admission=planning._admission,
            stores=runtime.validator._stores,
            logs=lambda _command: _Logs(),
            runner=planning._runner,
        )
        selections = tuple(
            ComparisonSelection(item.run, item.evidence_manifest, item.attempts[0])
            for item in outcomes
        )
        context = OperationContext(
            "00000000-0000-4000-8000-000000000799",
            "run.compare",
            "comparison-1",
            "run.compare",
        )
        service = RunComparisonApplication(
            records=records,
            operations=FileIdempotencyRepository(fixture.root / ".research"),
            queries=queries,
            validator=runtime.validator,
        )
        result = service.compare_runs(*selections, context=context)
        comparison = records.read(result.comparison, Comparison, context=context)
        runs = tuple(
            records.read(item.run, Run, context=context) for item in selections
        )
        assert runs[0].id != runs[1].id
        assert runs[0].experiment_spec == runs[1].experiment_spec
        attempt_oids = [
            queries._selection(graph.run, graph.attempt, context)[0]
            for graph in (service._load(selection, context) for selection in selections)
        ]
        assert attempt_oids[0] != attempt_oids[1]
        assert len(comparison.changed_variables) == 1
        assert comparison.changed_variables[0].id == "parameter-step-size"
        assert any(item.magnitude != 0 for item in comparison.observed_differences)
        scientific = next(
            item
            for item in comparison.compatibility_findings
            if item.dimension == "scientific-acceptance"
        )
        assert scientific.status == ("failed" if failed_science else "passed")
        observations = []
        resolved_graphs = []
        for ref, selection in zip(result.manifests, selections, strict=True):
            manifest = records.read(ref, RunEvidenceManifest, context=context)
            assert manifest.predecessor == selection.manifest
            assert comparison.exact_ref() in manifest.comparisons
            graph = service._load(
                ComparisonSelection(selection.run, ref, selection.attempt), context
            )
            observations.extend(graph.observations)
            resolved_graphs.append(graph)
        validate_comparison(
            comparison,
            runs=runs,
            observations=observations,
            evidence_records=tuple(
                item
                for graph in resolved_graphs
                for item in (*graph.attempts, *graph.results, *graph.artifacts)
            ),
        )
        fresh = RunComparisonApplication(
            records=records,
            operations=FileIdempotencyRepository(fixture.root / ".research"),
            queries=queries,
            validator=runtime.validator,
        )
        assert fresh.compare_runs(*selections, context=context) == result
        assert (
            len(list((fixture.root / "results/records/comparison").glob("*.json"))) == 1
        )
        if not failed_science:
            graph = service._load(selections[0], context)
            oid, location = queries._selection(graph.run, graph.attempt, context)
            for selector in ("latest", oid[:7], "HEAD"):
                with pytest.raises(FrameworkFailure) as failure:
                    queries.retrieve_metrics(
                        DvcMetricRetrievalRequest(
                            location,
                            graph.run.code_identity.revision,
                            selector,
                            ("results/metrics.json",),
                            graph.run,
                            graph.attempt,
                        ),
                        context=context,
                    )
                assert failure.value.code == "reference.stale"
            # Delete only the exact test-owned experiment ref, with an old-OID
            # guard. The immutable commit/cache may still exist, but a native
            # inventory must not silently substitute workspace/HEAD facts.
            refs = (
                fixture.git(
                    "for-each-ref", "--format=%(refname) %(objectname)", "refs/exps"
                )
                .stdout.decode()
                .splitlines()
            )
            selected_refs = [line.split()[0] for line in refs if line.split()[1] == oid]
            assert len(selected_refs) == 1
            fixture.git("update-ref", "-d", selected_refs[0], oid)
            with pytest.raises(FrameworkFailure) as failure:
                queries.retrieve(graph.run, graph.attempt, context=context)
            assert failure.value.code == "integrity.incomplete-inventory"
            assert failure.value.error.error.details["stdout_ref"]
            assert failure.value.error.error.details["stderr_ref"]
            assert fresh.compare_runs(*selections, context=context) == result

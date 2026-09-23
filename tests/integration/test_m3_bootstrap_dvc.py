"""Native-DVC acceptance for WP4's isolated production composition path."""

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.application import (
    ComparisonPreview,
    ComparisonSelection,
    ReproductionPreview,
    RunComparisonResult,
    RunReproductionResult,
    RunStatusView,
    RunSubmissionResult,
)
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import (
    EvidenceSelection,
    FrameworkError,
    RunParameterSelection,
    RunRequest,
    RunV2,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports import OperationContext


def test_production_dvc_runs_use_isolated_workspaces_and_durable_owners(
    dvc_repository, tmp_path: Path
) -> None:
    fixture = dvc_repository
    payload = fixture.root / "data" / "analytic-reference.json"
    digest = raw_octets_digest(payload.read_bytes())
    study = fixture.root / "research/studies/finite-difference-convergence/study.toml"
    study.write_text(
        study.read_text()
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            "\n".join(
                (
                    'identity = "generated deterministically from cos(x) at the declared evaluation points"',
                    "",
                    "[datasets.binding]",
                    "schema_version = 1",
                    'kind = "regular-file"',
                    'logical_path = "data/analytic-reference.json"',
                    'backend_id = "dvc"',
                    f'sha256 = "{digest}"',
                    f"size_bytes = {payload.stat().st_size}",
                    "",
                    "[datasets.binding.locator]",
                    'kind = "dvc"',
                    'metadata_path = "data/analytic-reference.json.dvc"',
                    'member_path = "data/analytic-reference.json"',
                )
            ),
            1,
        )
        .replace(
            'id = "mesh-convergence"\nrevision = 2',
            'id = "mesh-convergence"\nrevision = 3',
            1,
        ),
        encoding="utf-8",
    )
    experiment = study.parent / "experiments" / "mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text()
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 2", "revision = 3", 1),
        encoding="utf-8",
    )
    fixture.git("add", str(study.relative_to(fixture.root)))
    fixture.git("add", str(experiment.relative_to(fixture.root)))
    fixture.git("commit", "--quiet", "-m", "Add exact WP3 input binding")

    executable = Path(fixture.dvc_executable).resolve(strict=True)
    allocations = tmp_path / "allocations"
    allocations.mkdir()
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp3-dvc"',
                "",
                "[[projects]]",
                'project_uid = "00000000-0000-4000-8000-000000000001"',
                "approval_rules = []",
                "",
                "[projects.dvc_workspace]",
                f'allocation_root = "{allocations}"',
                f'object_remote_root = "{fixture.remote}"',
                'remote_name = "fixture"',
                "",
                "[[projects.executables]]",
                'id = "dvc"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{raw_octets_digest(executable.read_bytes())}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id="mesh-convergence",
    )
    experiment_ref = specification_ref(
        loaded.experiment.value,
        project_uid=loaded.project.value.project_uid,
    )
    requests = tuple(
        RunRequest(
            schema_version=1,
            id=f"00000000-0000-4000-8000-00000000084{index}",
            experiment_spec=experiment_ref,
            idempotency_key=f"wp4-dvc-run-{index}",
            actor="researcher:test",
            parameters=(RunParameterSelection(id="step-size", value=step),),
            seeds=(),
            created_at=datetime(2026, 9, 21, 0, index, tzinfo=UTC),
        )
        for index, step in enumerate((0.1, 0.05), start=1)
    )
    request = requests[0]
    context = OperationContext(correlation_id=request.id, operation="runtime.bootstrap")
    before_generated = {
        path: path.exists()
        for path in (fixture.root / ".research", fixture.root / "results")
    }
    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id="finite-difference-convergence",
            experiment_id="mesh-convergence",
        )
        prepared = composition.configuration.prepare(
            request,
            project_selection=fixture.root,
            site_selection=site,
            plan_id="00000000-0000-4000-8000-000000000842",
            created_at=datetime(2026, 9, 21, tzinfo=UTC),
        )
        before = {
            path: path.read_bytes()
            for path in (
                fixture.root / "params.toml",
                fixture.root / "dvc.lock",
                fixture.root / "programs/dvc_stage.py",
            )
        }
        first = composition.runs.execute_run(
            requests[0],
            project_selection=fixture.root,
            site_selection=site,
        )
        command = Path(sys.executable).with_name("agentic-researcher")
        cli = subprocess.run(
            (
                str(command),
                "--project",
                str(fixture.root),
                "--site-config",
                str(site),
                "--json",
                "run",
                "submit",
                "--study",
                "finite-difference-convergence",
                "--experiment",
                "mesh-convergence",
                "--parameter",
                "step-size=0.025",
                "--actor",
                "researcher:test",
                "--idempotency-key",
                "wp8-dvc-cli",
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        assert cli.returncode == 0, cli.stdout
        cli_submission = RunSubmissionResult.model_validate_json(cli.stdout)
        cli_status_process = subprocess.run(
            (
                str(command),
                "--project",
                str(fixture.root),
                "--site-config",
                str(site),
                "--json",
                "run",
                "status",
                "--run",
                cli_submission.selection.run.id,
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        cli_status = RunStatusView.model_validate_json(cli_status_process.stdout)
        assert cli.stderr == ""
        assert cli_submission.outcome == "satisfied"
        assert cli_status_process.returncode == 0
        assert cli_status_process.stderr == ""
        assert cli_status.projected_state.state == "verified"
        assert cli_submission.selection.attempt in cli_status.finalized_attempts
        source_readme = fixture.root / "README.md"
        original_readme = source_readme.read_bytes()
        edited_readme = original_readme + b"\nConcurrent researcher note.\n"
        allocator = composition.runs._runtime.executor.allocator
        original_allocate = allocator.allocate

        def allocate_and_edit_source(run, *, context):
            workspace = original_allocate(run, context=context)
            source_readme.write_bytes(edited_readme)
            return workspace

        allocator.allocate = allocate_and_edit_source
        second = composition.runs.execute_run(
            requests[1],
            project_selection=fixture.root,
            site_selection=site,
        )
        outcomes = (first, second)

        assert all(item.attempt_state == "succeeded" for item in outcomes)
        assert before == {path: path.read_bytes() for path in before}
        assert source_readme.read_bytes() == edited_readme
        assert not any(allocations.rglob("repository"))
        assert composition.comparison is not None
        selections = tuple(
            ComparisonSelection(item.run, item.evidence_manifest, item.attempts[0])
            for item in outcomes
        )
        comparison = composition.comparison.compare_runs(
            *selections,
            context=OperationContext(
                correlation_id="00000000-0000-4000-8000-000000000849",
                operation="run.compare",
                idempotency_key="wp4-comparison",
                reconciliation_operation="run.compare",
            ),
        )
        assert comparison.comparison.kind == "comparison"

        exact_selections = tuple(
            EvidenceSelection(
                schema_version=1,
                run=item.run,
                manifest=item.manifest,
                attempt=item.attempt,
            )
            for item in selections
        )
        selection_paths = []
        for name, selection in zip(("left", "right"), exact_selections, strict=True):
            path = tmp_path / f"{name}-comparison-selection.json"
            path.write_text(selection.model_dump_json(), encoding="utf-8")
            selection_paths.append(path)
        # Exact revision comparison must not depend on mutable workspace values.
        params = fixture.root / "params.toml"
        params.write_text(
            params.read_text(encoding="utf-8").replace(
                "step_size = 0.1", "step_size = 0.0125"
            ),
            encoding="utf-8",
        )
        compare_command = (
            str(command),
            "--project",
            str(fixture.root),
            "--site-config",
            str(site),
            "--json",
            "run",
            "compare",
            "--left",
            selection_paths[0].name,
            "--right",
            selection_paths[1].name,
            "--actor",
            "researcher:test",
            "--idempotency-key",
            "wp9-dvc-cli",
        )
        comparison_records = (
            fixture.root
            / "results/records"
            / loaded.project.value.project_uid
            / "comparison"
        )
        before_preview = len(list(comparison_records.glob("*.json")))
        preview_process = subprocess.run(
            (*compare_command, "--preview"),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        assert preview_process.returncode == 0, preview_process.stdout
        preview = ComparisonPreview.model_validate_json(preview_process.stdout)
        assert preview_process.stderr == ""
        assert all(item.status == "ready" for item in preview.findings)
        assert len(list(comparison_records.glob("*.json"))) == before_preview

        compare_process = subprocess.run(
            compare_command,
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        public_comparison = RunComparisonResult.model_validate_json(
            compare_process.stdout
        )
        replay_process = subprocess.run(
            compare_command,
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        replay = RunComparisonResult.model_validate_json(replay_process.stdout)
        conflicting_process = subprocess.run(
            tuple(
                "researcher:other" if item == "researcher:test" else item
                for item in compare_command
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        conflict = FrameworkError.model_validate_json(conflicting_process.stdout)

        assert compare_process.returncode == replay_process.returncode == 0
        assert compare_process.stderr == replay_process.stderr == ""
        assert replay == public_comparison
        assert len(public_comparison.manifests) == 2
        assert any(
            item.code == "comparison.native-query" and item.status == "ready"
            for item in public_comparison.findings
        )
        assert len(list(comparison_records.glob("*.json"))) == before_preview + 1
        assert conflicting_process.returncode == 4
        assert conflict.error.code == "conflict.idempotency"
        assert conflicting_process.stderr == ""

        # Reproduction requires a prepared baseline matching the source Run;
        # restore only the researcher-controlled files changed by this test.
        params.write_bytes(before[params])
        source_readme.write_bytes(original_readme)
        source_run_path = next(
            fixture.root.rglob(f"run/{exact_selections[0].run.id}.json")
        )
        source_run_payload = source_run_path.read_bytes()
        reproduce_command = (
            str(command),
            "--project",
            str(fixture.root),
            "--site-config",
            str(site),
            "--json",
            "run",
            "reproduce",
            "--source",
            selection_paths[0].name,
            "--actor",
            "researcher:test",
            "--idempotency-key",
            "wp10-dvc-cli",
        )
        run_records = tuple(fixture.root.rglob("run/*.json"))
        reproduction_preview_process = subprocess.run(
            (*reproduce_command, "--preview"),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        reproduction_preview = ReproductionPreview.model_validate_json(
            reproduction_preview_process.stdout
        )
        assert reproduction_preview_process.returncode == 0
        assert reproduction_preview_process.stderr == ""
        assert all(
            item.status == "ready" for item in reproduction_preview.identity_findings
        )
        assert tuple(fixture.root.rglob("run/*.json")) == run_records

        reproduction_process = subprocess.run(
            reproduce_command,
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        reproduction = RunReproductionResult.model_validate_json(
            reproduction_process.stdout
        )
        reproduction_replay_process = subprocess.run(
            reproduce_command,
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        reproduction_replay = RunReproductionResult.model_validate_json(
            reproduction_replay_process.stdout
        )
        reproduced_run_path = next(
            fixture.root.rglob(f"run/{reproduction.reproduced.selection.run.id}.json")
        )
        reproduced_run = RunV2.model_validate_json(reproduced_run_path.read_bytes())

        assert reproduction_process.returncode == 0
        assert reproduction_replay_process.returncode == 0
        assert reproduction_process.stderr == reproduction_replay_process.stderr == ""
        assert reproduction_replay == reproduction
        assert reproduction.reproduced.outcome == "satisfied"
        assert reproduction.comparison is not None
        assert reproduction.environment_changes == ()
        assert reproduced_run.reproduction_source == exact_selections[0]
        assert (
            reproduced_run.parameters
            == RunV2.model_validate_json(source_run_payload).parameters
        )
        assert source_run_path.read_bytes() == source_run_payload
        assert len(tuple(fixture.root.rglob("run/*.json"))) == len(run_records) + 1
        assert not any(allocations.rglob("repository"))

    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        fresh = bootstrap.compose(
            study_id="finite-difference-convergence",
            experiment_id="mesh-convergence",
            record_dirty=True,
        )
        assert fresh.comparison is not None
        assert (
            fresh.comparison.compare_runs(
                *selections,
                context=OperationContext(
                    correlation_id="00000000-0000-4000-8000-000000000849",
                    operation="run.compare",
                    idempotency_key="wp4-comparison",
                    reconciliation_operation="run.compare",
                ),
            )
            == comparison
        )

    assert prepared.plan.inputs[0].resolved_identity.value == digest
    assert prepared.plan.inputs[0].binding.content.locator.metadata_path.endswith(
        ".dvc"
    )
    assert composition.executable_id == "dvc"
    assert before_generated != {
        path: path.exists()
        for path in (fixture.root / ".research", fixture.root / "results")
    }

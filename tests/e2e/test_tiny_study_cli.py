"""M3 WP13 clean-checkout researcher workflow through installed CLI processes."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import (
    ComparisonPreview,
    EvidenceExclusion,
    ProjectInspection,
    PromotionPreview,
    ReproductionPreview,
    RunComparisonResult,
    RunPlanPreview,
    RunPromotionResult,
    RunReproductionResult,
    RunStatusView,
    RunSubmissionResult,
    SpecificationValidationReport,
    StudyEvidenceView,
    StudyPlanPreview,
    StudyReviewDraft,
)
from agentic_researcher.domain import EvidenceSelection, FrameworkError, RunV2
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES, ANALYTIC_REFERENCE_SHA256

STUDY_ID = "finite-difference-convergence"
EXPERIMENT_ID = "mesh-convergence"


def _configure_checkout(fixture, tmp_path: Path) -> tuple[Path, Path]:
    study = fixture.root / "research/studies" / STUDY_ID / "study.toml"
    study.write_text(
        study.read_text(encoding="utf-8")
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
                    f'sha256 = "sha256:{ANALYTIC_REFERENCE_SHA256}"',
                    f"size_bytes = {len(ANALYTIC_REFERENCE_BYTES)}",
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
    experiment = study.parent / "experiments/mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text(encoding="utf-8")
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 2", "revision = 3", 1),
        encoding="utf-8",
    )
    fixture.git("add", str(study.relative_to(fixture.root)))
    fixture.git("add", str(experiment.relative_to(fixture.root)))
    fixture.git("commit", "--quiet", "-m", "Prepare installed CLI acceptance")

    allocations = tmp_path / "allocations"
    allocations.mkdir()
    executable = fixture.dvc_executable.resolve(strict=True)
    digest = "sha256:" + hashlib.sha256(executable.read_bytes()).hexdigest()
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp13-installed-cli"',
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
                f'value = "{digest}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    fixture.assert_git_clean()
    return site, allocations


def _write(path: Path, value) -> str:
    path.write_text(value.model_dump_json(), encoding="utf-8")
    return path.name


def test_installed_cli_completes_clean_dvc_researcher_workflow(
    dvc_materialized_checkout, tmp_path: Path
) -> None:
    fixture = dvc_materialized_checkout
    site, allocations = _configure_checkout(fixture, tmp_path)
    work = tmp_path / "researcher"
    work.mkdir()
    command = Path(sys.executable).with_name("agentic-researcher")
    invoked: list[tuple[str, ...]] = []

    def invoke(*arguments: str) -> subprocess.CompletedProcess[str]:
        argv = (str(command), *arguments)
        invoked.append(argv)
        return subprocess.run(
            argv,
            cwd=work,
            check=False,
            shell=False,
            stdin=subprocess.DEVNULL,
            text=True,
            capture_output=True,
        )

    common = (
        "--project",
        str(fixture.root),
        "--site-config",
        str(site),
    )
    json_common = (*common, "--json")

    inspection_process = invoke(*json_common, "project", "inspect")
    inspection = ProjectInspection.model_validate_json(inspection_process.stdout)
    human_inspection = invoke(*common, "project", "inspect")
    study_validation_process = invoke(
        *json_common, "study", "validate", "--study", STUDY_ID
    )
    study_validation = SpecificationValidationReport.model_validate_json(
        study_validation_process.stdout
    )
    experiment_validation_process = invoke(
        *json_common,
        "experiment",
        "validate",
        "--study",
        STUDY_ID,
        "--experiment",
        EXPERIMENT_ID,
    )
    experiment_validation = SpecificationValidationReport.model_validate_json(
        experiment_validation_process.stdout
    )
    study_plan_process = invoke(
        *json_common,
        "study",
        "plan",
        "--study",
        STUDY_ID,
        "--source-traces",
    )
    study_plan = StudyPlanPreview.model_validate_json(study_plan_process.stdout)

    before_invalid = tuple(fixture.root.rglob("results/records/**/*.json"))
    invalid_process = invoke(
        *json_common,
        "experiment",
        "plan",
        "--study",
        STUDY_ID,
        "--experiment",
        EXPERIMENT_ID,
        "--parameter",
        "step-size=[1]",
    )
    invalid = FrameworkError.model_validate_json(invalid_process.stdout)
    assert invalid_process.returncode == 2
    assert invalid.error.code == "input.invalid"
    assert tuple(fixture.root.rglob("results/records/**/*.json")) == before_invalid

    experiment_plan_process = invoke(
        *json_common,
        "experiment",
        "plan",
        "--study",
        STUDY_ID,
        "--experiment",
        EXPERIMENT_ID,
        "--parameter",
        "step-size=0.1",
        "--source-traces",
    )
    experiment_plan = RunPlanPreview.model_validate_json(experiment_plan_process.stdout)
    assert experiment_plan.parameters[0].value == 0.1
    assert experiment_plan.source_traces

    def submit(step: str, key: str, *, preview: bool = False):
        arguments = (
            *json_common,
            "run",
            "submit",
            "--study",
            STUDY_ID,
            "--experiment",
            EXPERIMENT_ID,
            "--parameter",
            f"step-size={step}",
            "--actor",
            "researcher:wp13",
            "--idempotency-key",
            key,
        )
        if preview:
            arguments = (*arguments, "--preview")
        return invoke(*arguments)

    run_records_before = tuple(fixture.root.rglob("run/*.json"))
    submission_preview_process = submit("0.1", "wp13-run-left", preview=True)
    submission_preview = RunPlanPreview.model_validate_json(
        submission_preview_process.stdout
    )
    assert submission_preview_process.returncode == 0
    assert submission_preview.parameters == experiment_plan.parameters
    assert tuple(fixture.root.rglob("run/*.json")) == run_records_before

    submissions = []
    for step, key in (("0.1", "wp13-run-left"), ("0.05", "wp13-run-right")):
        process = submit(step, key)
        assert process.returncode == 0, process.stdout
        assert process.stderr == ""
        submissions.append(RunSubmissionResult.model_validate_json(process.stdout))
    replay_process = submit("0.1", "wp13-run-left")
    replay = RunSubmissionResult.model_validate_json(replay_process.stdout)
    assert replay_process.returncode == 0
    assert replay == submissions[0]
    assert len(tuple(fixture.root.rglob("execution-attempt/*.json"))) == 2

    runs = []
    for submission, expected in zip(submissions, (0.1, 0.05), strict=True):
        run_path = next(fixture.root.rglob(f"run/{submission.selection.run.id}.json"))
        run = RunV2.model_validate_json(run_path.read_bytes())
        runs.append(run)
        assert run.parameters[0].value == expected
        assert any(
            origin.category == "parameter"
            and origin.name == "step-size"
            and origin.source == "run-override"
            and origin.explicit
            for origin in run.value_origins
        )

    current_status_process = invoke(
        *common, "run", "status", "--run", submissions[0].selection.run.id
    )
    assert current_status_process.returncode == 0
    assert "State: verified" in current_status_process.stdout
    exact_files = {}
    for name, reference in (
        ("run", submissions[0].selection.run),
        ("attempt", submissions[0].selection.attempt),
        ("manifest", submissions[0].selection.manifest),
    ):
        exact_files[name] = _write(work / f"{name}.json", reference)
    exact_status_process = invoke(
        *json_common,
        "run",
        "status",
        "--run-ref",
        exact_files["run"],
        "--attempt-ref",
        exact_files["attempt"],
        "--manifest-ref",
        exact_files["manifest"],
    )
    exact_status = RunStatusView.model_validate_json(exact_status_process.stdout)
    assert exact_status.selected_snapshot == submissions[0].selection

    selection_files = tuple(
        _write(work / f"selection-{index}.json", item.selection)
        for index, item in enumerate(submissions, start=1)
    )
    compare = (
        *json_common,
        "run",
        "compare",
        "--left",
        selection_files[0],
        "--right",
        selection_files[1],
        "--actor",
        "researcher:wp13",
        "--idempotency-key",
        "wp13-comparison",
    )
    comparison_records_before = tuple(fixture.root.rglob("comparison/*.json"))
    compare_preview_process = invoke(*compare, "--preview")
    comparison_preview = ComparisonPreview.model_validate_json(
        compare_preview_process.stdout
    )
    assert compare_preview_process.returncode == 0
    assert tuple(fixture.root.rglob("comparison/*.json")) == comparison_records_before
    assert all(item.status == "ready" for item in comparison_preview.findings)
    compare_process = invoke(*compare)
    comparison = RunComparisonResult.model_validate_json(compare_process.stdout)
    compare_replay_process = invoke(*compare)
    assert RunComparisonResult.model_validate_json(compare_replay_process.stdout) == (
        comparison
    )
    assert len(comparison.manifests) == 2

    reproduce = (
        *json_common,
        "run",
        "reproduce",
        "--source",
        selection_files[0],
        "--actor",
        "researcher:wp13",
        "--idempotency-key",
        "wp13-reproduction",
    )
    reproduction_runs_before = tuple(fixture.root.rglob("run/*.json"))
    reproduce_preview_process = invoke(*reproduce, "--preview")
    reproduction_preview = ReproductionPreview.model_validate_json(
        reproduce_preview_process.stdout
    )
    assert reproduce_preview_process.returncode == 0
    assert all(
        finding.status == "ready" for finding in reproduction_preview.identity_findings
    )
    assert tuple(fixture.root.rglob("run/*.json")) == reproduction_runs_before
    reproduce_process = invoke(*reproduce)
    reproduction = RunReproductionResult.model_validate_json(reproduce_process.stdout)
    reproduce_replay_process = invoke(*reproduce)
    assert (
        RunReproductionResult.model_validate_json(reproduce_replay_process.stdout)
        == reproduction
    )
    assert reproduction.source == submissions[0].selection
    assert reproduction.reproduced.selection.run != submissions[0].selection.run
    assert reproduction.comparison is not None

    promote = (
        *json_common,
        "run",
        "promote",
        "--selection",
        selection_files[0],
        "--actor",
        "researcher:wp13",
        "--idempotency-key",
        "wp13-promotion",
        "--rationale",
        "Retain the exact accepted workflow evidence.",
        "--intended-use",
        "Milestone acceptance and later researcher review.",
    )
    promotion_records_before = tuple(fixture.root.rglob("promotion/*.json"))
    promote_preview_process = invoke(*promote, "--preview")
    promotion_preview = PromotionPreview.model_validate_json(
        promote_preview_process.stdout
    )
    assert promote_preview_process.returncode == 0
    assert tuple(fixture.root.rglob("promotion/*.json")) == promotion_records_before
    assert all(item.status == "ready" for item in promotion_preview.readiness)
    promote_process = invoke(*promote, "--approve-plan", promotion_preview.plan_digest)
    promotion = RunPromotionResult.model_validate_json(promote_process.stdout)
    promotion_replay_process = invoke(
        *promote, "--approve-plan", promotion_preview.plan_digest
    )
    assert (
        RunPromotionResult.model_validate_json(promotion_replay_process.stdout)
        == promotion
    )
    assert promotion.selection == submissions[0].selection
    assert promotion.native_evidence

    comparison_selections = tuple(
        EvidenceSelection(
            schema_version=1,
            run=submission.selection.run,
            attempt=submission.selection.attempt,
            manifest=manifest,
        )
        for submission, manifest in zip(submissions, comparison.manifests, strict=True)
    )
    included = _write(work / "review-included.json", comparison_selections[0])
    excluded = _write(
        work / "review-excluded.json",
        EvidenceExclusion(
            selection=comparison_selections[1],
            reason="Keep the second parameter point visible but outside this draft.",
        ),
    )
    study_ref = _write(work / "study-ref.json", runs[0].study_spec)
    evidence_process = invoke(
        *json_common,
        "study",
        "get",
        "--study-ref",
        study_ref,
        "--evidence",
        included,
    )
    evidence = StudyEvidenceView.model_validate_json(evidence_process.stdout)
    assert evidence.evidence == (comparison_selections[0],)
    synthesize = (
        *common,
        "study",
        "synthesize",
        "--study-ref",
        study_ref,
        "--evidence",
        included,
        "--exclude",
        excluded,
    )
    review_json_process = invoke(*common, "--json", *synthesize[len(common) :])
    review = StudyReviewDraft.model_validate_json(review_json_process.stdout)
    review_human_process = invoke(*synthesize)
    assert review_json_process.returncode == review_human_process.returncode == 0
    assert review.included == (comparison_selections[0],)
    assert review.excluded[0].selection == comparison_selections[1]
    assert review.candidates[0].disposition == "positive"
    assert "exact comparison record" in review.candidates[0].reason
    assert "Draft only: no claims were accepted" in review_human_process.stdout
    assert not tuple(fixture.root.rglob("study-synthesis/*.json"))

    assert inspection.project.project_id == "tiny-study"
    assert human_inspection.returncode == 0
    assert "Project tiny-study" in human_inspection.stdout
    assert study_validation.valid and experiment_validation.valid
    assert EXPERIMENT_ID in study_plan.dependency_order
    assert all(
        process.returncode == 0 for process in (inspection_process, study_plan_process)
    )
    assert all(argv[0] == str(command) for argv in invoked)
    assert not any(" dvc " in " ".join(argv) for argv in invoked)
    assert not any(allocations.rglob("repository"))
    fixture.assert_git_clean()

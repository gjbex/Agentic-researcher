"""M3 WP3 acceptance for trusted production bootstrap and composition."""

from __future__ import annotations

import ast
import shutil
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.application import (
    ComparisonPreview,
    EvidenceExclusion,
    PromotionPreview,
    ReproductionPreview,
    RunComparisonResult,
    RunPlanPreview,
    RunPromoteRequest,
    RunPromotionResult,
    RunReproduceRequest,
    RunReproductionResult,
    RunStatusView,
    RunSubmissionResult,
    RunSubmitIntent,
    StudyReviewDraft,
)
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import (
    EvidenceSelection,
    ExecutionAttempt,
    FrameworkError,
    Promotion,
    RunEvidenceManifest,
    RunRequest,
    RunV2,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
LOCAL_EXPERIMENT = "local-process-failure"
CORRELATION_ID = "00000000-0000-4000-8000-000000000831"


def _run_git(root: Path, *arguments: str) -> None:
    subprocess.run(
        ("git", *arguments),
        cwd=root,
        check=True,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    shutil.copytree(TINY_STUDY_ROOT, root)
    _run_git(root, "init", "--quiet")
    _run_git(root, "config", "user.name", "WP3 test")
    _run_git(root, "config", "user.email", "wp3@example.invalid")
    _run_git(root, "config", "commit.gpgsign", "false")
    _run_git(root, "add", ".")
    _run_git(root, "commit", "--quiet", "-m", "Fixture baseline")
    return root


def _context(operation: str = "runtime.bootstrap") -> OperationContext:
    return OperationContext(correlation_id=CORRELATION_ID, operation=operation)


def _site(tmp_path: Path, *, digest: str | None = None, project_uid: str | None = None):
    executable = Path(sys.executable).resolve(strict=True)
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp3-test"',
                "",
                "[[projects]]",
                'project_uid = "'
                + (project_uid or "00000000-0000-4000-8000-000000000001")
                + '"',
                "approval_rules = []",
                "",
                "[[projects.executables]]",
                'id = "python"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{digest or raw_octets_digest(executable.read_bytes())}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    return site


def _request(root: Path, experiment_id: str = LOCAL_EXPERIMENT) -> RunRequest:
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(root),
        study_id=STUDY_ID,
        experiment_id=experiment_id,
    )
    return RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000832",
        experiment_spec=specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        idempotency_key="wp3-production-local",
        actor="researcher:test",
        parameters=(),
        seeds=(),
        created_at=datetime(2026, 9, 21, tzinfo=UTC),
    )


def _intent(**changes) -> RunSubmitIntent:
    return RunSubmitIntent.model_validate(
        {
            "schema_version": 1,
            "actor": "researcher:test",
            "idempotency_key": "wp6-production-local",
            "experiment": {
                "kind": "current",
                "study_id": STUDY_ID,
                "experiment_id": LOCAL_EXPERIMENT,
            },
            **changes,
        }
    )


def _installed_command(
    project_root: Path,
    site: Path,
    experiment_id: str,
    idempotency_key: str,
) -> tuple[str, ...]:
    return (
        str(Path(sys.executable).with_name("agentic-researcher")),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
        "--json",
        "run",
        "submit",
        "--study",
        STUDY_ID,
        "--experiment",
        experiment_id,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        idempotency_key,
    )


def _reproduce_command(
    project_root: Path,
    site: Path,
    source: str,
    idempotency_key: str,
) -> tuple[str, ...]:
    return (
        str(Path(sys.executable).with_name("agentic-researcher")),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
        "--json",
        "run",
        "reproduce",
        "--source",
        source,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        idempotency_key,
    )


def _promote_command(
    project_root: Path,
    site: Path,
    selection: str,
    idempotency_key: str,
) -> tuple[str, ...]:
    return (
        str(Path(sys.executable).with_name("agentic-researcher")),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
        "--json",
        "run",
        "promote",
        "--selection",
        selection,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        idempotency_key,
        "--rationale",
        "Retain the exact validation evidence for review.",
        "--intended-use",
        "Local scientific review and later synthesis.",
    )


def _synthesize_command(
    project_root: Path,
    site: Path,
    study_ref: str,
    evidence: tuple[str, ...],
    excluded: tuple[str, ...],
    *,
    json_output: bool,
) -> tuple[str, ...]:
    arguments = [
        str(Path(sys.executable).with_name("agentic-researcher")),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
    ]
    if json_output:
        arguments.append("--json")
    arguments.extend(("study", "synthesize", "--study-ref", study_ref))
    for path in evidence:
        arguments.extend(("--evidence", path))
    for path in excluded:
        arguments.extend(("--exclude", path))
    return tuple(arguments)


def _promotion_request(
    selection: EvidenceSelection,
    idempotency_key: str,
    *,
    preview: bool = False,
    approve_plan: str | None = None,
) -> RunPromoteRequest:
    return RunPromoteRequest(
        schema_version=1,
        selection=selection,
        actor="researcher:test",
        idempotency_key=idempotency_key,
        preview=preview,
        rationale="Retain the exact validation evidence for review.",
        intended_use="Local scientific review and later synthesis.",
        approve_plan=approve_plan,
    )


def _add_local_file_binding(project_root: Path) -> None:
    payload = project_root / "data" / "analytic-reference.json"
    payload.write_bytes(ANALYTIC_REFERENCE_BYTES)
    study = project_root / "research" / "studies" / STUDY_ID / "study.toml"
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
                    'backend_id = "local-results"',
                    f'sha256 = "{raw_octets_digest(payload.read_bytes())}"',
                    f"size_bytes = {payload.stat().st_size}",
                    "",
                    "[datasets.binding.locator]",
                    'kind = "file"',
                    'path = "data/analytic-reference.json"',
                )
            ),
            1,
        )
        .replace(
            'id = "local-mesh-convergence"\nrevision = 1',
            'id = "local-mesh-convergence"\nrevision = 2',
            1,
        )
        .replace(
            'id = "local-failing-validation"\nrevision = 1',
            'id = "local-failing-validation"\nrevision = 2',
            1,
        ),
        encoding="utf-8",
    )
    for experiment_id in ("local-mesh-convergence", "local-failing-validation"):
        experiment = study.parent / "experiments" / f"{experiment_id}.toml"
        experiment.write_text(
            experiment.read_text(encoding="utf-8")
            .replace("schema_version = 1", "schema_version = 2", 1)
            .replace("revision = 1", "revision = 2", 1),
            encoding="utf-8",
        )
    _run_git(project_root, "add", ".")
    _run_git(project_root, "commit", "--quiet", "-m", "Add exact local input binding")


def _attempt(project_root: Path, result: RunSubmissionResult) -> ExecutionAttempt:
    matches = tuple(
        project_root.rglob(f"execution-attempt/{result.selection.attempt.id}.json")
    )
    assert len(matches) == 1
    return ExecutionAttempt.model_validate_json(matches[0].read_text(encoding="utf-8"))


def test_production_composition_executes_without_test_helpers(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    request = _request(project_root)
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id=LOCAL_EXPERIMENT,
        )
        result = composition.runs.execute_run(
            request,
            project_selection=project_root,
            site_selection=site,
        )

    assert result.attempt_state == "failed"
    assert result.run_state == "failed"
    assert composition.executable_id == "python"
    assert all("/" not in item.backend_id for item in composition.owners)
    durable = project_root / "results" / "records" / composition.project.project_uid
    assert (durable / "run" / f"{result.run.id}.json").is_file()
    assert len(list((durable / "specifications").rglob("*.json"))) == 3


def test_installed_cli_experiment_plan_uses_production_facade(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    command = Path(sys.executable).with_name("agentic-researcher")
    common = (
        str(command),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
    )
    json_result = subprocess.run(
        (
            *common,
            "--json",
            "experiment",
            "plan",
            "--study",
            STUDY_ID,
            "--experiment",
            LOCAL_EXPERIMENT,
            "--source-traces",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    human_result = subprocess.run(
        (
            *common,
            "experiment",
            "plan",
            "--study",
            STUDY_ID,
            "--experiment",
            LOCAL_EXPERIMENT,
            "--source-traces",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )

    plan = RunPlanPreview.model_validate_json(json_result.stdout)
    assert json_result.returncode == 0
    assert json_result.stderr == ""
    assert plan.experiment.experiment_id == LOCAL_EXPERIMENT
    assert plan.source_traces
    assert human_result.returncode == 0
    assert "Source traces:" in human_result.stdout
    assert human_result.stderr == ""
    assert not (project_root / ".research").exists()
    assert not (project_root / "results").exists()


def test_installed_cli_submit_preview_replay_and_status(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    command = Path(sys.executable).with_name("agentic-researcher")
    common = (
        str(command),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
        "--json",
    )
    submit = (
        "run",
        "submit",
        "--study",
        STUDY_ID,
        "--experiment",
        LOCAL_EXPERIMENT,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        "wp8-cli-process-failure",
    )

    preview_process = subprocess.run(
        (*common, *submit, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert preview_process.returncode == 0
    assert preview_process.stderr == ""
    assert RunPlanPreview.model_validate_json(preview_process.stdout)
    assert not (project_root / "results").exists()

    first_process = subprocess.run(
        (*common, *submit),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    first = RunSubmissionResult.model_validate_json(first_process.stdout)
    attempts = project_root / "results" / "records"
    first_attempt_count = len(list(attempts.rglob("execution-attempt/*.json")))

    replay_process = subprocess.run(
        (*common, *submit),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    replay = RunSubmissionResult.model_validate_json(replay_process.stdout)
    status_process = subprocess.run(
        (*common, "run", "status", "--run", first.selection.run.id),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    status = RunStatusView.model_validate_json(status_process.stdout)
    references = {}
    for name, reference in (
        ("run", first.selection.run),
        ("attempt", first.selection.attempt),
        ("manifest", first.selection.manifest),
    ):
        path = tmp_path / f"{name}-ref.json"
        path.write_text(reference.model_dump_json(), encoding="utf-8")
        references[name] = path.name
    exact_status_process = subprocess.run(
        (
            *common,
            "run",
            "status",
            "--run-ref",
            references["run"],
            "--attempt-ref",
            references["attempt"],
            "--manifest-ref",
            references["manifest"],
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    exact_status = RunStatusView.model_validate_json(exact_status_process.stdout)

    assert first_process.returncode == 9
    assert first_process.stderr == ""
    assert first.outcome == "invocation-unsuccessful"
    assert replay_process.returncode == 9
    assert replay_process.stderr == ""
    assert replay == first
    assert len(list(attempts.rglob("execution-attempt/*.json"))) == first_attempt_count
    assert status_process.returncode == 0
    assert status_process.stderr == ""
    assert status.projected_state.state == "failed"
    assert first.selection.attempt in status.finalized_attempts
    assert first.selection.manifest in status.manifests
    assert exact_status_process.returncode == 0
    assert exact_status_process.stderr == ""
    assert exact_status.selected_snapshot == first.selection


def test_installed_cli_distinguishes_success_from_scientific_failure(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    succeeded_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            "wp8-cli-satisfied",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    failed_check_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-failing-validation",
            "wp8-cli-scientific-failure",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert succeeded_process.returncode == 0, succeeded_process.stdout
    assert failed_check_process.returncode == 10, failed_check_process.stdout
    succeeded = RunSubmissionResult.model_validate_json(succeeded_process.stdout)
    failed_check = RunSubmissionResult.model_validate_json(failed_check_process.stdout)

    assert succeeded_process.stderr == ""
    assert succeeded.outcome == "satisfied"
    assert succeeded.run_state == "verified"
    assert failed_check_process.stderr == ""
    assert failed_check.outcome == "checks-unsatisfied"
    assert failed_check.run_state == "verified"


def test_installed_cli_compares_two_exact_local_runs(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    submissions = []
    for key in ("wp9-local-left", "wp9-local-right"):
        process = subprocess.run(
            _installed_command(
                project_root,
                site,
                "local-mesh-convergence",
                key,
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        assert process.returncode == 0, process.stdout
        submissions.append(RunSubmissionResult.model_validate_json(process.stdout))
        # The immutable artifact is already in its owner; remove only the
        # disposable materialized output before the next independent Run.
        materialized = project_root / "results/local-metrics.json"
        if materialized.exists():
            materialized.unlink()

    selection_paths = []
    for name, submission in zip(("left", "right"), submissions, strict=True):
        path = tmp_path / f"{name}-selection.json"
        path.write_text(submission.selection.model_dump_json(), encoding="utf-8")
        selection_paths.append(path.name)
    compare = (
        str(Path(sys.executable).with_name("agentic-researcher")),
        "--project",
        str(project_root),
        "--site-config",
        str(site),
        "--json",
        "run",
        "compare",
        "--left",
        selection_paths[0],
        "--right",
        selection_paths[1],
        "--actor",
        "researcher:test",
        "--idempotency-key",
        "wp9-local-comparison",
    )
    preview_process = subprocess.run(
        (*compare, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    preview = ComparisonPreview.model_validate_json(preview_process.stdout)
    compare_process = subprocess.run(
        compare,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    result = RunComparisonResult.model_validate_json(compare_process.stdout)

    assert preview_process.returncode == compare_process.returncode == 0
    assert preview_process.stderr == compare_process.stderr == ""
    assert {item.kind for item in preview.proposed_effects} == {
        "delivery-create",
        "record-create",
    }
    native_preview = next(
        item for item in preview.findings if item.code == "comparison.native-query"
    )
    native_result = next(
        item for item in result.findings if item.code == "comparison.native-query"
    )
    assert native_preview.status == native_result.status == "unavailable"
    assert len(result.manifests) == 2


def test_installed_cli_reproduces_one_exact_linked_local_run(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            "wp10-local-source",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source_result = RunSubmissionResult.model_validate_json(source_process.stdout)
    source_paths = tuple(
        next(project_root.rglob(f"{reference.kind}/{reference.id}.json"))
        for reference in (
            source_result.selection.run,
            source_result.selection.manifest,
            source_result.selection.attempt,
        )
    )
    source_payloads = tuple(path.read_bytes() for path in source_paths)
    source_run = RunV2.model_validate_json(source_payloads[0])
    materialized = project_root / "results/local-metrics.json"
    materialized.unlink()

    selection = tmp_path / "reproduction-source.json"
    selection.write_text(source_result.selection.model_dump_json(), encoding="utf-8")
    command = _reproduce_command(
        project_root,
        site,
        selection.name,
        "wp10-local-reproduction",
    )
    run_records = tuple(project_root.rglob("run/*.json"))
    preview_process = subprocess.run(
        (*command, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    preview = ReproductionPreview.model_validate_json(preview_process.stdout)
    assert tuple(project_root.rglob("run/*.json")) == run_records

    first_process = subprocess.run(
        command,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    first = RunReproductionResult.model_validate_json(first_process.stdout)
    replay_process = subprocess.run(
        command,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    replay = RunReproductionResult.model_validate_json(replay_process.stdout)
    conflict_process = subprocess.run(
        tuple(
            "researcher:other" if item == "researcher:test" else item
            for item in command
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    conflict = FrameworkError.model_validate_json(conflict_process.stdout)

    reproduced_path = next(
        project_root.rglob(f"run/{first.reproduced.selection.run.id}.json")
    )
    reproduced_run = RunV2.model_validate_json(reproduced_path.read_bytes())
    assert preview_process.returncode == first_process.returncode == 0
    assert replay_process.returncode == 0
    assert preview_process.stderr == first_process.stderr == replay_process.stderr == ""
    assert all(item.status == "ready" for item in preview.identity_findings)
    assert {item.kind for item in preview.plan.proposed_effects} == {
        "delivery-create",
        "spec-snapshot",
        "record-create",
        "execute",
    }
    assert first == replay
    assert first.reproduced.selection.run != source_result.selection.run
    assert first.comparison is not None
    assert first.environment_changes == ()
    assert reproduced_run.reproduction_source == source_result.selection
    assert reproduced_run.parameters == source_run.parameters
    assert reproduced_run.inputs == source_run.inputs
    assert reproduced_run.validation_checks == source_run.validation_checks
    assert tuple(path.read_bytes() for path in source_paths) == source_payloads
    assert len(tuple(project_root.rglob("run/*.json"))) == len(run_records) + 1
    assert conflict_process.returncode == 4
    assert conflict.error.code == "conflict.idempotency"
    assert conflict_process.stderr == ""


@pytest.mark.parametrize(
    ("experiment_id", "source_status"),
    (("local-mesh-convergence", 0), ("local-failing-validation", 10)),
)
def test_installed_cli_promotes_positive_and_negative_local_evidence(
    project_root: Path,
    tmp_path: Path,
    experiment_id: str,
    source_status: int,
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root, site, experiment_id, f"wp11-source-{experiment_id}"
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == source_status, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    selection = tmp_path / f"promotion-{experiment_id}.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")
    command = _promote_command(
        project_root,
        site,
        selection.name,
        f"wp11-promotion-{experiment_id}",
    )
    before = tuple(project_root.rglob("promotion/*.json"))
    preview_process = subprocess.run(
        (*command, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert preview_process.returncode == 0, preview_process.stdout
    preview = PromotionPreview.model_validate_json(preview_process.stdout)
    assert tuple(project_root.rglob("promotion/*.json")) == before
    assert all(item.status == "ready" for item in preview.readiness)

    rejected_process = subprocess.run(
        (*command, "--approve-plan", "sha256:" + "0" * 64),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    rejected = FrameworkError.model_validate_json(rejected_process.stdout)
    assert rejected_process.returncode == 5
    assert rejected.error.code == "policy.denied"
    assert tuple(project_root.rglob("promotion/*.json")) == before

    approved = (*command, "--approve-plan", preview.plan_digest)
    first_process = subprocess.run(
        approved,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert first_process.returncode == 0, first_process.stdout
    first = RunPromotionResult.model_validate_json(first_process.stdout)
    replay_process = subprocess.run(
        approved,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert replay_process.returncode == 0, replay_process.stdout
    replay = RunPromotionResult.model_validate_json(replay_process.stdout)
    assert first == replay
    assert first.approved_plan == preview.plan_digest
    path = next(project_root.rglob(f"promotion/{first.promotion.id}.json"))
    promotion = Promotion.model_validate_json(path.read_bytes())
    assert promotion.selection == source.selection
    if source_status == 10:
        assert promotion.validation.failed > 0
    else:
        assert promotion.validation.failed == 0
    assert any(
        reference.kind == "artifact-ref" for reference in promotion.closure.records
    )
    conflict_process = subprocess.run(
        tuple(
            "wp11-conflicting-promotion"
            if item == f"wp11-promotion-{experiment_id}"
            else item
            for item in approved
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    conflict = FrameworkError.model_validate_json(conflict_process.stdout)
    assert conflict_process.returncode == 4
    assert conflict.error.code == "conflict.already-exists"


def test_promotion_policy_denial_cannot_be_overridden(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    site.write_text(
        site.read_text(encoding="utf-8").replace(
            "approval_rules = []",
            "\n".join(
                (
                    "[[projects.approval_rules]]",
                    'action = "artifact-promotion"',
                    'decision = "deny"',
                    'reason = "This site forbids local promotion."',
                )
            ),
        ),
        encoding="utf-8",
    )
    source_process = subprocess.run(
        _installed_command(
            project_root, site, "local-mesh-convergence", "wp11-denied-source"
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    policy_records = tuple(project_root.rglob("policy-decision/*.json"))
    selection = tmp_path / "denied-promotion.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")
    command = _promote_command(
        project_root, site, selection.name, "wp11-denied-promotion"
    )
    preview_process = subprocess.run(
        (*command, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    preview = PromotionPreview.model_validate_json(preview_process.stdout)
    assert preview_process.returncode == 0
    assert any(item.status == "blocked" for item in preview.readiness)
    execution_process = subprocess.run(
        (*command, "--approve-plan", preview.plan_digest),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    error = FrameworkError.model_validate_json(execution_process.stdout)
    assert execution_process.returncode == 5
    assert error.error.code == "policy.denied"
    assert not tuple(project_root.rglob("promotion/*.json"))
    assert tuple(project_root.rglob("policy-decision/*.json")) == policy_records


@pytest.mark.parametrize(
    ("unavailable", "expected_code"),
    (
        ("snapshot", "reference.not-found"),
        ("input", "reference.not-found"),
        ("artifact", "integrity.digest-mismatch"),
        ("check", "reference.not-found"),
    ),
)
def test_promotion_requires_complete_historical_and_payload_closure_before_effects(
    project_root: Path,
    tmp_path: Path,
    unavailable: str,
    expected_code: str,
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            f"wp11-incomplete-source-{unavailable}",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    selection = tmp_path / f"incomplete-promotion-{unavailable}.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")

    if unavailable == "snapshot":
        run_path = next(project_root.rglob(f"run/{source.selection.run.id}.json"))
        run = RunV2.model_validate_json(run_path.read_bytes())
        snapshot = (
            project_root
            / "results/records"
            / run.project_spec.project_uid
            / "specifications"
            / run.project_spec.project_uid
            / "experiment"
            / run.study_spec.study_id
            / run.experiment_spec.experiment_id
            / f"{run.experiment_spec.revision}.json"
        )
        snapshot.unlink()
    elif unavailable == "input":
        (project_root / "data/analytic-reference.json").unlink()
    elif unavailable == "artifact":
        artifact = next(
            item
            for item in _attempt(project_root, source).artifacts
            if item.role == "output"
        )
        assert artifact.uri.startswith("file:")
        (project_root / artifact.uri.removeprefix("file:")).write_bytes(b"corrupt")
    else:
        manifest_path = next(
            project_root.rglob(
                f"run-evidence-manifest/{source.selection.manifest.id}.json"
            )
        )
        manifest = RunEvidenceManifest.model_validate_json(manifest_path.read_bytes())
        result = manifest.validation_results[0]
        next(project_root.rglob(f"validation-result/{result.id}.json")).unlink()

    promotions = tuple(project_root.rglob("promotion/*.json"))
    decisions = tuple(project_root.rglob("policy-decision/*.json"))
    process = subprocess.run(
        (
            *_promote_command(
                project_root,
                site,
                selection.name,
                f"wp11-incomplete-promotion-{unavailable}",
            ),
            "--preview",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    error = FrameworkError.model_validate_json(process.stdout)
    assert process.returncode != 0
    assert error.error.code == expected_code
    assert tuple(project_root.rglob("promotion/*.json")) == promotions
    assert tuple(project_root.rglob("policy-decision/*.json")) == decisions


def test_promotion_rejects_failed_attempt_before_effects(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root, site, LOCAL_EXPERIMENT, "wp11-failed-attempt-source"
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 9, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    decisions = tuple(project_root.rglob("policy-decision/*.json"))
    selection = tmp_path / "failed-attempt-promotion.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")
    process = subprocess.run(
        (
            *_promote_command(
                project_root, site, selection.name, "wp11-failed-attempt-promotion"
            ),
            "--preview",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    error = FrameworkError.model_validate_json(process.stdout)
    assert process.returncode != 0
    assert error.error.code == "integrity.incomplete-inventory"
    assert not tuple(project_root.rglob("promotion/*.json"))
    assert tuple(project_root.rglob("policy-decision/*.json")) == decisions


def test_promotion_rejects_comparison_manifest_before_effects(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    submissions = []
    for side in ("left", "right"):
        process = subprocess.run(
            _installed_command(
                project_root,
                site,
                "local-mesh-convergence",
                f"wp11-comparison-{side}",
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        assert process.returncode == 0, process.stdout
        submissions.append(RunSubmissionResult.model_validate_json(process.stdout))
        materialized = project_root / "results/local-metrics.json"
        if materialized.exists():
            materialized.unlink()
    source_paths = []
    for side, source in zip(("left", "right"), submissions, strict=True):
        path = tmp_path / f"comparison-{side}.json"
        path.write_text(source.selection.model_dump_json(), encoding="utf-8")
        source_paths.append(path.name)
    compare_process = subprocess.run(
        (
            str(Path(sys.executable).with_name("agentic-researcher")),
            "--project",
            str(project_root),
            "--site-config",
            str(site),
            "--json",
            "run",
            "compare",
            "--left",
            source_paths[0],
            "--right",
            source_paths[1],
            "--actor",
            "researcher:test",
            "--idempotency-key",
            "wp11-comparison",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert compare_process.returncode == 0, compare_process.stdout
    comparison = RunComparisonResult.model_validate_json(compare_process.stdout)
    decisions = tuple(project_root.rglob("policy-decision/*.json"))
    selection = submissions[0].selection.model_copy(
        update={"manifest": comparison.manifests[0]}
    )
    selection_path = tmp_path / "comparison-promotion.json"
    selection_path.write_text(selection.model_dump_json(), encoding="utf-8")
    process = subprocess.run(
        (
            *_promote_command(
                project_root,
                site,
                selection_path.name,
                "wp11-comparison-promotion",
            ),
            "--preview",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    error = FrameworkError.model_validate_json(process.stdout)
    assert process.returncode != 0
    assert error.error.code == "capability.unsupported"
    assert not tuple(project_root.rglob("promotion/*.json"))
    assert tuple(project_root.rglob("policy-decision/*.json")) == decisions


@pytest.mark.parametrize(
    ("fault_stage", "expected_effect"),
    (("after-temp-sync", "none"), ("after-publish", "complete")),
)
def test_promotion_recovers_before_and_after_durable_record_publication(
    project_root: Path,
    tmp_path: Path,
    fault_stage: str,
    expected_effect: str,
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            f"wp11-record-fault-source-{fault_stage}",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    key = f"wp11-record-fault-promotion-{fault_stage}"
    preview_request = _promotion_request(source.selection, key, preview=True)
    context = _context("run.promote")
    injected = False

    def fail_promotion_record(stage: str, path: Path) -> None:
        nonlocal injected
        if not injected and stage == fault_stage and path.parent.name == "promotion":
            injected = True
            raise OSError(5, "injected promotion record interruption")

    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID, experiment_id="local-mesh-convergence"
        )
        preview = composition.promotion.preview(preview_request, context=context)
        request = _promotion_request(
            source.selection, key, approve_plan=preview.plan_digest
        )
        composition.promotion._records._fault_injector = fail_promotion_record
        with pytest.raises(FrameworkFailure) as failure:
            composition.promotion.promote(request, context=context)
    assert injected
    assert failure.value.code == "storage.write-failed"
    assert failure.value.error.error.effect == expected_effect

    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        recovered = bootstrap.promotion_application(
            request, context=context
        ).run_promote(request, context=context)
    stored = next(project_root.rglob(f"promotion/{recovered.promotion.id}.json"))
    assert (
        Promotion.model_validate_json(stored.read_bytes()).selection == source.selection
    )
    assert len(tuple(project_root.rglob("promotion/*.json"))) == 1


def test_installed_cli_assembles_read_only_mixed_study_review_draft(
    project_root: Path, tmp_path: Path
) -> None:
    help_process = subprocess.run(
        (
            str(Path(sys.executable).with_name("agentic-researcher")),
            "study",
            "synthesize",
            "--help",
        ),
        check=False,
        text=True,
        capture_output=True,
    )
    assert help_process.returncode == 0
    assert "roadmap milestone 6" in help_process.stdout
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    sources = []
    for experiment_id, expected_status in (
        ("local-mesh-convergence", 0),
        ("local-failing-validation", 10),
        (LOCAL_EXPERIMENT, 9),
    ):
        process = subprocess.run(
            _installed_command(
                project_root,
                site,
                experiment_id,
                f"wp12-source-{experiment_id}",
            ),
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        assert process.returncode == expected_status, process.stdout
        sources.append(RunSubmissionResult.model_validate_json(process.stdout))
        for materialized in (
            project_root / "results/local-metrics.json",
            project_root / "results/local-invalid-metrics.json",
        ):
            if materialized.exists():
                materialized.unlink()

    run_path = next(project_root.rglob(f"run/{sources[0].selection.run.id}.json"))
    run = RunV2.model_validate_json(run_path.read_bytes())
    study_ref = tmp_path / "wp12-study-ref.json"
    study_ref.write_text(run.study_spec.model_dump_json(), encoding="utf-8")
    included_paths = []
    for name, source in zip(("positive", "negative"), sources[:2], strict=True):
        path = tmp_path / f"wp12-{name}.json"
        path.write_text(source.selection.model_dump_json(), encoding="utf-8")
        included_paths.append(path.name)
    exclusion_path = tmp_path / "wp12-excluded.json"
    exclusion_path.write_text(
        EvidenceExclusion(
            selection=sources[2].selection,
            reason="Operational failure retained separately from scientific findings.",
        ).model_dump_json(),
        encoding="utf-8",
    )

    def generated_bytes():
        return {
            path.relative_to(project_root): path.read_bytes()
            for root in (project_root / ".research", project_root / "results")
            if root.exists()
            for path in root.rglob("*")
            if path.is_file()
        }

    before = generated_bytes()
    before_git = subprocess.run(
        ("git", "status", "--porcelain=v1"),
        cwd=project_root,
        check=True,
        text=True,
        capture_output=True,
    ).stdout
    command = _synthesize_command(
        project_root,
        site,
        study_ref.name,
        tuple(included_paths),
        (exclusion_path.name,),
        json_output=True,
    )
    json_process = subprocess.run(
        command,
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert json_process.returncode == 0, json_process.stdout
    draft = StudyReviewDraft.model_validate_json(json_process.stdout)
    human_process = subprocess.run(
        _synthesize_command(
            project_root,
            site,
            study_ref.name,
            tuple(included_paths),
            (exclusion_path.name,),
            json_output=False,
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )

    assert human_process.returncode == 0
    assert json_process.stderr == human_process.stderr == ""
    assert draft.study == run.study_spec
    assert draft.included == tuple(source.selection for source in sources[:2])
    assert draft.excluded[0].selection == sources[2].selection
    assert {item.disposition for item in draft.candidates} == {
        "positive",
        "negative",
    }
    assert {item.requirement.member_id for item in draft.candidates} == {
        "convergence-order-evidence",
        "failure-discrimination-evidence",
    }
    assert {item.code for item in draft.gaps} >= {
        "evidence.excluded",
        "evidence.missing",
    }
    assert "Draft only: no claims were accepted" in human_process.stdout
    assert "[positive] convergence-order-evidence" in human_process.stdout
    assert "[negative] failure-discrimination-evidence" in human_process.stdout
    assert "[excluded]" in human_process.stdout
    assert generated_bytes() == before
    assert (
        subprocess.run(
            ("git", "status", "--porcelain=v1"),
            cwd=project_root,
            check=True,
            text=True,
            capture_output=True,
        ).stdout
        == before_git
    )
    assert not tuple(project_root.rglob("study-synthesis/*.json"))


def test_reproduction_preserves_scientific_failure_and_exit_status(
    project_root: Path, tmp_path: Path
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-failing-validation",
            "wp10-scientific-failure-source",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 10, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    (project_root / "results/local-invalid-metrics.json").unlink()
    selection = tmp_path / "scientific-failure-source.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")

    process = subprocess.run(
        _reproduce_command(
            project_root,
            site,
            selection.name,
            "wp10-scientific-failure-reproduction",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    result = RunReproductionResult.model_validate_json(process.stdout)

    assert process.returncode == 10
    assert process.stderr == ""
    assert result.reproduced.outcome == "checks-unsatisfied"
    assert result.reproduced.run_state == "verified"
    assert result.comparison is not None


@pytest.mark.parametrize("unavailable", ("snapshot", "input", "code", "site"))
def test_reproduction_requires_exact_prepared_source_before_launch(
    project_root: Path, tmp_path: Path, unavailable: str
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            f"wp10-source-{unavailable}",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    materialized = project_root / "results/local-metrics.json"
    materialized.unlink()
    selection = tmp_path / f"{unavailable}-source.json"
    selection.write_text(source.selection.model_dump_json(), encoding="utf-8")

    if unavailable == "snapshot":
        run_path = next(project_root.rglob(f"run/{source.selection.run.id}.json"))
        run = RunV2.model_validate_json(run_path.read_bytes())
        snapshot = (
            project_root
            / "results/records"
            / run.project_spec.project_uid
            / "specifications"
            / run.project_spec.project_uid
            / "experiment"
            / run.study_spec.study_id
            / run.experiment_spec.experiment_id
            / f"{run.experiment_spec.revision}.json"
        )
        snapshot.unlink()
    elif unavailable == "input":
        (project_root / "data/analytic-reference.json").unlink()
    elif unavailable == "code":
        readme = project_root / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8") + "\nChanged prepared code.\n",
            encoding="utf-8",
        )
    else:
        site.write_text(
            site.read_text(encoding="utf-8").replace(
                'profile_id = "wp3-test"',
                'profile_id = "wp10-changed-site"',
            ),
            encoding="utf-8",
        )

    command = _reproduce_command(
        project_root,
        site,
        selection.name,
        f"wp10-unavailable-{unavailable}",
    )
    run_count = len(tuple(project_root.rglob("run/*.json")))
    preview_process = subprocess.run(
        (*command, "--preview"),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    if unavailable in {"code", "site"}:
        preview = ReproductionPreview.model_validate_json(preview_process.stdout)
        finding = next(
            item
            for item in preview.identity_findings
            if item.code
            == (
                "reproduction.code"
                if unavailable == "code"
                else "reproduction.site-profile"
            )
        )
        assert preview_process.returncode == 0
        assert finding.status == "blocked"
        execution = subprocess.run(
            command,
            cwd=tmp_path,
            check=False,
            text=True,
            capture_output=True,
        )
        error = FrameworkError.model_validate_json(execution.stdout)
        assert execution.returncode == 6
        assert error.error.code == "capability.incompatible"
    else:
        error = FrameworkError.model_validate_json(preview_process.stdout)
        assert preview_process.returncode == 3
        assert error.error.code == "reference.not-found"
    assert len(tuple(project_root.rglob("run/*.json"))) == run_count
    assert not materialized.exists()


def test_reproduction_requires_explicit_environment_change_opt_in(
    project_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_local_file_binding(project_root)
    site = _site(tmp_path)
    source_process = subprocess.run(
        _installed_command(
            project_root,
            site,
            "local-mesh-convergence",
            "wp10-environment-source",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    assert source_process.returncode == 0, source_process.stdout
    source = RunSubmissionResult.model_validate_json(source_process.stdout)
    (project_root / "results/local-metrics.json").unlink()
    monkeypatch.setattr(
        "agentic_researcher.adapters.local.planning.platform.python_version",
        lambda: "changed-for-wp10-test",
    )
    context = OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000833",
        operation="run.reproduce",
        idempotency_key="wp10-environment-change",
        reconciliation_operation="run.reproduce",
    )
    blocked_request = RunReproduceRequest(
        schema_version=1,
        source=source.selection,
        actor="researcher:test",
        idempotency_key="wp10-environment-blocked",
    )
    approved_request = blocked_request.model_copy(
        update={
            "idempotency_key": "wp10-environment-change",
            "allow_environment_change": True,
        }
    )
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id="local-mesh-convergence",
            context=context,
        )
        blocked = composition.reproduction.preview(blocked_request, context=context)
        environment = next(
            item
            for item in blocked.identity_findings
            if item.code == "reproduction.environment-change"
        )
        assert environment.status == "blocked"
        with pytest.raises(FrameworkFailure) as caught:
            composition.reproduction.reproduce(blocked_request, context=context)
        assert caught.value.error.error.code == "capability.incompatible"

        approved = composition.reproduction.preview(approved_request, context=context)
        result = composition.reproduction.reproduce(approved_request, context=context)

    assert all(item.status == "ready" for item in approved.identity_findings)
    assert any(
        item.code == "reproduction.environment-change-approved"
        for item in approved.identity_findings
    )
    assert result.reproduced.outcome == "satisfied"
    assert result.comparison is not None
    assert tuple(item.code for item in result.environment_changes) == (
        "reproduction.environment-changed",
    )


def test_installed_cli_timeout_is_finalized_and_not_a_native_exit(
    project_root: Path, tmp_path: Path
) -> None:
    process = subprocess.run(
        _installed_command(
            project_root,
            _site(tmp_path),
            "local-slow-execution",
            "wp8-cli-timeout",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    result = RunSubmissionResult.model_validate_json(process.stdout)
    attempt = _attempt(project_root, result)

    assert process.returncode == 9
    assert process.stderr == ""
    assert result.outcome == "invocation-unsuccessful"
    assert attempt.state == "failed"
    assert attempt.termination is not None
    assert attempt.termination.kind == "timeout"


def test_installed_cli_first_sigint_records_observed_cancellation(
    project_root: Path, tmp_path: Path
) -> None:
    process = subprocess.Popen(
        _installed_command(
            project_root,
            _site(tmp_path),
            "local-slow-execution",
            "wp8-cli-cancelled",
        ),
        cwd=tmp_path,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deliveries = (
        project_root
        / "results"
        / "operations"
        / "00000000-0000-4000-8000-000000000001"
        / "deliveries"
    )
    deadline = time.monotonic() + 10
    while not tuple(deliveries.glob("*.json")):
        if process.poll() is not None:
            raise AssertionError("submission exited before cancellation was requested")
        if time.monotonic() >= deadline:
            process.kill()
            raise AssertionError("submission did not persist its delivery in time")
        time.sleep(0.01)
    process.send_signal(signal.SIGINT)
    stdout, stderr = process.communicate(timeout=10)
    result = RunSubmissionResult.model_validate_json(stdout)
    attempt = _attempt(project_root, result)

    assert process.returncode == 9
    assert stderr == ""
    assert result.outcome == "invocation-unsuccessful"
    assert attempt.state == "cancelled"
    assert attempt.termination is not None
    assert attempt.termination.kind == "cancelled"


def test_installed_cli_blocks_unavailable_required_sandbox_before_launch(
    project_root: Path, tmp_path: Path
) -> None:
    project = project_root / "project.toml"
    project.write_text(
        project.read_text(encoding="utf-8").replace(
            '  "atomic-output-registration",\n]\n\n[storage]',
            '  "atomic-output-registration",\n'
            '  "process-filesystem-sandbox",\n]\n\n[storage]',
            1,
        ),
        encoding="utf-8",
    )
    _run_git(project_root, "add", "project.toml")
    _run_git(project_root, "commit", "--quiet", "-m", "Require child sandbox")
    process = subprocess.run(
        _installed_command(
            project_root,
            _site(tmp_path),
            LOCAL_EXPERIMENT,
            "wp8-cli-sandbox-required",
        ),
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
    )
    error = FrameworkError.model_validate_json(process.stdout)

    assert process.returncode == 6
    assert process.stderr == ""
    assert error.error.code == "capability.unavailable"
    assert not list(project_root.rglob("run/*.json"))
    assert not list(project_root.rglob("execution-attempt/*.json"))


def test_submission_replays_original_request_after_scratch_and_source_loss(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    intent = _intent()
    context = _context("run.submit")
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id=LOCAL_EXPERIMENT,
        )
        before_preview = tuple(project_root.rglob("results"))
        preview = composition.submission.preview(intent, context=context)
        assert preview.proposed_effects[0].kind == "delivery-create"
        assert tuple(project_root.rglob("results")) == before_preview
        first = composition.submission.submit(intent, context=context)
        records = project_root / "results" / "records"
        first_counts = tuple(
            len(list(records.rglob(f"{kind}/*.json")))
            for kind in ("run", "execution-attempt", "run-evidence-manifest")
        )

    scratch = project_root / ".research"
    if scratch.exists():
        shutil.rmtree(scratch)
    experiment = (
        project_root
        / "research"
        / "studies"
        / STUDY_ID
        / "experiments"
        / f"{LOCAL_EXPERIMENT}.toml"
    )
    experiment.write_text(
        experiment.read_text(encoding="utf-8").replace(
            'description = "Preserve a controlled nonzero process exit without fabricating scientific evidence"',
            'description = "Changed after completed delivery"',
        ),
        encoding="utf-8",
    )

    replay_process = subprocess.run(
        (
            sys.executable,
            "-c",
            (
                "import sys; "
                "from agentic_researcher.application import RunSubmitIntent; "
                "from agentic_researcher.bootstrap import ProductionBootstrap; "
                "from agentic_researcher.ports import OperationContext; "
                f"context=OperationContext(correlation_id='{CORRELATION_ID}', operation='run.submit'); "
                f"intent=RunSubmitIntent.model_validate_json({intent.model_dump_json()!r}); "
                "bootstrap=ProductionBootstrap(project_selection=sys.argv[1], site_selection=sys.argv[2], context=context); "
                f"composition=bootstrap.compose(study_id='{STUDY_ID}', experiment_id='{LOCAL_EXPERIMENT}'); "
                "print(composition.submission.submit(intent, context=context).model_dump_json()); "
                "bootstrap.close()"
            ),
            str(project_root),
            str(site),
        ),
        cwd=REPOSITORY_ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    replay = RunSubmissionResult.model_validate_json(replay_process.stdout)

    assert replay == first
    replay_counts = tuple(
        len(list(records.rglob(f"{kind}/*.json")))
        for kind in ("run", "execution-attempt", "run-evidence-manifest")
    )
    assert replay_counts == first_counts


def test_submission_rejects_changed_intent_and_pre_execution_source_drift(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    context = _context("run.submit")
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id=LOCAL_EXPERIMENT,
        )
        composition.submission.submit(_intent(), context=context)
        conflicting_intents = (
            _intent(actor="researcher:other"),
            _intent(
                experiment={
                    "kind": "current",
                    "study_id": STUDY_ID,
                    "experiment_id": "local-slow-execution",
                }
            ),
            _intent(parameters=({"id": "changed", "value": 1},)),
            _intent(seeds=({"id": "changed", "value": 1},)),
            _intent(resources={"cpu_cores": 2}),
        )
        for changed in conflicting_intents:
            with pytest.raises(FrameworkFailure) as conflict:
                composition.submission.submit(changed, context=context)
            assert conflict.value.code == "conflict.idempotency"

    drift_root = tmp_path / "drift-project"
    shutil.copytree(TINY_STUDY_ROOT, drift_root)
    _run_git(drift_root, "init", "--quiet")
    _run_git(drift_root, "config", "user.name", "WP6 test")
    _run_git(drift_root, "config", "user.email", "wp6@example.invalid")
    _run_git(drift_root, "config", "commit.gpgsign", "false")
    _run_git(drift_root, "add", ".")
    _run_git(drift_root, "commit", "--quiet", "-m", "Fixture baseline")
    with ProductionBootstrap(
        project_selection=drift_root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID,
            experiment_id=LOCAL_EXPERIMENT,
        )
        composition.submission.preview(_intent(), context=context)
        experiment = (
            drift_root
            / "research"
            / "studies"
            / STUDY_ID
            / "experiments"
            / f"{LOCAL_EXPERIMENT}.toml"
        )
        experiment.write_text(
            experiment.read_text(encoding="utf-8").replace(
                'description = "Preserve a controlled nonzero process exit without fabricating scientific evidence"',
                'description = "Drift before submit"',
            ),
            encoding="utf-8",
        )
        with pytest.raises(FrameworkFailure) as stale:
            composition.submission.submit(_intent(), context=context)
    assert stale.value.code == "reference.stale"
    assert not list(drift_root.rglob("deliveries/*.json"))
    assert not list(drift_root.rglob("run/*.json"))


def test_explicit_invalid_site_has_no_fallback(project_root: Path, tmp_path: Path):
    missing = tmp_path / "missing-site.toml"
    with pytest.raises(FrameworkFailure) as caught:
        ProductionBootstrap(
            project_selection=project_root,
            site_selection=missing,
            context=_context(),
        )
    assert caught.value.code == "reference.not-found"


def test_bootstrap_discovers_environment_and_default_site_profiles(
    project_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    environment_site = _site(tmp_path)
    monkeypatch.setenv("AGENTIC_RESEARCHER_SITE_CONFIG", str(environment_site))
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=None,
        context=_context(),
    ) as bootstrap:
        assert bootstrap.site_selection == environment_site
        assert bootstrap.site_configuration is not None
        assert bootstrap.site_configuration.profile.value.profile_id == "wp3-test"

    monkeypatch.delenv("AGENTIC_RESEARCHER_SITE_CONFIG")
    config_home = tmp_path / "config"
    default_site = config_home / "agentic-researcher" / "site.toml"
    default_site.parent.mkdir(parents=True)
    shutil.copy2(environment_site, default_site)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=None,
        context=_context(),
    ) as bootstrap:
        assert bootstrap.site_selection == default_site
        assert bootstrap.site_configuration is not None
        assert bootstrap.site_configuration.profile.value.profile_id == "wp3-test"


def test_local_composition_does_not_admit_dvc_from_path(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    with ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT
        )
    assert composition.executable_id == "python"
    assert all(item.capability != "dvc" for item in composition.capabilities)

    clean = tmp_path / "dvc-project"
    shutil.copytree(TINY_STUDY_ROOT, clean)
    _run_git(clean, "init", "--quiet")
    _run_git(clean, "config", "user.name", "WP3 test")
    _run_git(clean, "config", "user.email", "wp3@example.invalid")
    _run_git(clean, "config", "commit.gpgsign", "false")
    _run_git(clean, "add", ".")
    _run_git(clean, "commit", "--quiet", "-m", "Fixture baseline")
    with ProductionBootstrap(
        project_selection=clean, site_selection=None, context=_context()
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as caught:
            bootstrap.compose(study_id=STUDY_ID, experiment_id="mesh-convergence")
    assert caught.value.code == "capability.unavailable"
    assert not (clean / ".research").exists()
    assert not (clean / "results").exists()


def test_project_drift_stale_executable_and_missing_binding_fail_pre_effect(
    project_root: Path, tmp_path: Path
) -> None:
    site = _site(tmp_path)
    bootstrap = ProductionBootstrap(
        project_selection=project_root,
        site_selection=site,
        context=_context(),
    )
    marker = project_root / "project.toml"
    marker.write_text(
        marker.read_text().replace(
            "00000000-0000-4000-8000-000000000001",
            "00000000-0000-4000-8000-000000000099",
            1,
        )
    )
    with pytest.raises(FrameworkFailure) as changed:
        bootstrap.compose(study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT)
    bootstrap.close()
    assert changed.value.code == "reference.stale"
    assert not (project_root / ".research").exists()
    assert not (project_root / "results").exists()

    stale_root = tmp_path / "stale-project"
    shutil.copytree(TINY_STUDY_ROOT, stale_root)
    stale_site = _site(tmp_path, digest="sha256:" + "0" * 64)
    with ProductionBootstrap(
        project_selection=stale_root,
        site_selection=stale_site,
        context=_context(),
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as stale:
            bootstrap.compose(study_id=STUDY_ID, experiment_id=LOCAL_EXPERIMENT)
    assert stale.value.code == "integrity.digest-mismatch"
    assert not (stale_root / ".research").exists()
    assert not (stale_root / "results").exists()

    unbound_root = tmp_path / "unbound-project"
    shutil.copytree(TINY_STUDY_ROOT, unbound_root)
    with ProductionBootstrap(
        project_selection=unbound_root,
        site_selection=_site(tmp_path),
        context=_context(),
    ) as bootstrap:
        with pytest.raises(FrameworkFailure) as unbound:
            bootstrap.compose(study_id=STUDY_ID, experiment_id="local-mesh-convergence")
    assert unbound.value.code == "capability.unsupported"
    assert not (unbound_root / ".research").exists()
    assert not (unbound_root / "results").exists()


def test_unsafe_owner_root_fails_without_touching_target(
    project_root: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (project_root / "results").symlink_to(outside, target_is_directory=True)
    with pytest.raises(FrameworkFailure) as caught:
        ProductionBootstrap(
            project_selection=project_root,
            site_selection=_site(tmp_path),
            context=_context(),
        )
    assert caught.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []


def test_composition_source_has_no_test_or_private_adapter_dependency() -> None:
    source = REPOSITORY_ROOT / "src" / "agentic_researcher" / "bootstrap.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    imports = []
    private = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imports.append(node.module)
            private.extend(
                alias.name for alias in node.names if alias.name.startswith("_")
            )
    assert not any(
        module == "tests" or module.startswith("tests.") for module in imports
    )
    assert private == []

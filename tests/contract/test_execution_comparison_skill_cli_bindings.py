"""M5 WP5 synchronous execution and exact-comparison skill contracts."""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agentic_researcher.application import (
    ComparisonPreview,
    RunComparisonResult,
    RunPlanPreview,
    RunStatusView,
    RunSubmissionResult,
)
from agentic_researcher.domain import ExecutionAttempt, FrameworkError
from agentic_researcher.schema_registry import PUBLIC_SCHEMAS
from scripts.check_skills import OPERATION_CONTRACTS, SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
SATISFIED = "local-mesh-convergence"
ACTOR = "researcher:skill-test"
SKILL_OPERATIONS = {
    "execute-and-monitor-experiment": {
        "experiment.plan",
        "run.submit",
        "run.status",
    },
    "compare-experiment-runs": {"run.status", "run.compare"},
}


def _packages(disposable_skill_root: Path) -> dict[str, SkillPackage]:
    result = validate_skill_root(disposable_skill_root)
    assert result.failures == ()
    return {package.name: package for package in result.packages}


def _operations(package: SkillPackage) -> dict[str, dict[str, object]]:
    operations = package.binding["operations"]
    assert isinstance(operations, list)
    return {entry["operation"]: entry for entry in operations}


def _invoke(
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (str(COMMAND), *arguments),
        cwd=cwd,
        env=environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
    )


def _argv(entry: dict[str, object], **substitutions: str) -> tuple[str, ...]:
    raw = entry["argv"]
    assert isinstance(raw, list)
    values = {"agentic-researcher": str(COMMAND), **substitutions}
    result = tuple(values.get(str(item), str(item)) for item in raw)
    assert not any(item.startswith("<") and item.endswith(">") for item in result)
    return result


def _document(completed: subprocess.CompletedProcess[str], model):
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    return model.model_validate_json(completed.stdout)


def _plan_arguments(
    entry: dict[str, object], *, project: Path, site: Path, experiment: str
) -> tuple[str, ...]:
    return _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<study-slug>": STUDY,
            "<experiment-slug>": experiment,
        },
    )


def _submit_arguments(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    experiment: str,
    key: str,
    preview: bool,
) -> tuple[str, ...]:
    arguments = _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<study-slug>": STUDY,
            "<experiment-slug>": experiment,
            "<researcher-actor>": ACTOR,
            "<caller-idempotency-key>": key,
        },
    )
    assert arguments[-1] == "--preview"
    return arguments if preview else arguments[:-1]


def _status_arguments(
    entry: dict[str, object], *, project: Path, site: Path, run_id: str
) -> tuple[str, ...]:
    return _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<run-uuid>": run_id,
        },
    )


def _compare_arguments(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    left: Path,
    right: Path,
    key: str,
    preview: bool,
) -> tuple[str, ...]:
    arguments = _argv(
        entry,
        **{
            "<project-directory>": str(project),
            "<site-config-file>": str(site),
            "<left-evidence-selection-file>": left.name,
            "<right-evidence-selection-file>": right.name,
            "<researcher-actor>": ACTOR,
            "<caller-idempotency-key>": key,
        },
    )
    assert arguments[-1] == "--preview"
    return arguments if preview else arguments[:-1]


def _submit(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    experiment: str,
    key: str,
    cwd: Path,
    environment: dict[str, str],
) -> tuple[subprocess.CompletedProcess[str], RunSubmissionResult]:
    preview = _invoke(
        _submit_arguments(
            entry,
            project=project,
            site=site,
            experiment=experiment,
            key=key,
            preview=True,
        )[1:],
        cwd=cwd,
        environment=environment,
    )
    assert preview.returncode == 0, (preview.stdout, preview.stderr)
    _document(preview, RunPlanPreview)
    completed = _invoke(
        _submit_arguments(
            entry,
            project=project,
            site=site,
            experiment=experiment,
            key=key,
            preview=False,
        )[1:],
        cwd=cwd,
        environment=environment,
    )
    return completed, _document(completed, RunSubmissionResult)


def _selection(result: RunSubmissionResult, path: Path) -> Path:
    path.write_text(result.selection.model_dump_json(), encoding="utf-8")
    return path


def _attempt(project: Path, result: RunSubmissionResult) -> ExecutionAttempt:
    reference = result.selection.attempt
    path = next(project.rglob(f"execution-attempt/{reference.id}.json"))
    attempt = ExecutionAttempt.model_validate_json(path.read_bytes())
    assert attempt.exact_ref() == reference
    return attempt


def _remove_materialized_output(project: Path, name: str) -> None:
    path = project / "results" / name
    if path.exists():
        path.unlink()


def test_wp5_skill_operations_match_public_installed_contracts(
    disposable_skill_root: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    schema_titles = {item.root_type.__name__ for item in PUBLIC_SCHEMAS}

    for skill_name, expected in SKILL_OPERATIONS.items():
        package = packages[skill_name]
        operations = _operations(package)
        assert set(operations) == expected
        assert package.binding["preflight"]["missing-information"] == (
            "stop-before-invocation"
        )
        assert package.binding["preflight"]["missing-authority"] == (
            "stop-before-mutation"
        )
        for operation, entry in operations.items():
            contract = OPERATION_CONTRACTS[operation]
            completed = _invoke(
                (*contract.command, "--help"),
                cwd=tmp_path,
                environment=isolated_cli_environment,
            )
            assert completed.returncode == 0
            assert completed.stdout.startswith(
                f"usage: agentic-researcher {' '.join(contract.command)}"
            )
            assert completed.stderr == ""
            assert tuple(entry["request-models"]) == contract.request_models
            assert tuple(entry["result-models"]) == contract.result_models
            assert (
                set(contract.request_models + contract.result_models) <= schema_titles
            )
            assert entry["effect"] == contract.effect
            assert entry["policy-action"] == contract.policy_action
            assert entry["approval"] == contract.approval
            assert entry["error-model"] == "FrameworkError"
            assert 0 in entry["exits"]

    execute = _operations(packages["execute-and-monitor-experiment"])
    compare = _operations(packages["compare-experiment-runs"])
    assert execute["run.submit"]["argv"][-1] == "--preview"
    assert execute["run.submit"]["approval"] == "actor-key-policy-admission"
    assert compare["run.compare"]["argv"][-1] == "--preview"
    assert compare["run.compare"]["approval"] == "actor-key-owner-admission"
    assert 9 in execute["run.submit"]["exits"]
    assert 10 in execute["run.submit"]["exits"]
    assert 9 not in compare["run.compare"]["exits"]
    assert 10 not in compare["run.compare"]["exits"]


def test_execution_skill_plans_previews_submits_and_inspects_terminal_evidence(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(
        _packages(disposable_skill_root)["execute-and-monitor-experiment"]
    )
    planned = _invoke(
        _plan_arguments(
            operations["experiment.plan"],
            project=skill_project,
            site=skill_site_config,
            experiment=SATISFIED,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert planned.returncode == 0
    plan = _document(planned, RunPlanPreview)
    assert all(item.status == "ready" for item in plan.readiness)
    assert not (skill_project / "results").exists()

    completed, result = _submit(
        operations["run.submit"],
        project=skill_project,
        site=skill_site_config,
        experiment=SATISFIED,
        key="m5-wp5-satisfied",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert completed.returncode == 0
    assert result.outcome == "satisfied"
    assert result.run_state == "verified"

    status_process = _invoke(
        _status_arguments(
            operations["run.status"],
            project=skill_project,
            site=skill_site_config,
            run_id=result.selection.run.id,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert status_process.returncode == 0
    status = _document(status_process, RunStatusView)
    assert status.projected_state.state == "verified"
    assert result.selection.attempt in status.finalized_attempts
    assert result.selection.manifest in status.manifests
    assert status.active_attempt is None


@pytest.mark.parametrize(
    ("experiment", "expected_exit", "outcome", "run_state", "termination"),
    (
        (
            "local-process-failure",
            9,
            "invocation-unsuccessful",
            "failed",
            "exit-status",
        ),
        ("local-slow-execution", 9, "invocation-unsuccessful", "failed", "timeout"),
        (
            "local-failing-validation",
            10,
            "checks-unsatisfied",
            "verified",
            None,
        ),
    ),
)
def test_execution_skill_preserves_process_timeout_and_scientific_outcomes(
    experiment: str,
    expected_exit: int,
    outcome: str,
    run_state: str,
    termination: str | None,
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(
        _packages(disposable_skill_root)["execute-and-monitor-experiment"]
    )
    completed, result = _submit(
        operations["run.submit"],
        project=skill_project,
        site=skill_site_config,
        experiment=experiment,
        key=f"m5-wp5-{experiment}",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert completed.returncode == expected_exit
    assert result.outcome == outcome
    assert result.run_state == run_state
    attempt = _attempt(skill_project, result)
    if termination is None:
        assert attempt.termination is None
        assert attempt.state == "succeeded"
    else:
        assert attempt.termination is not None
        assert attempt.termination.kind == termination
    status_process = _invoke(
        _status_arguments(
            operations["run.status"],
            project=skill_project,
            site=skill_site_config,
            run_id=result.selection.run.id,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert status_process.returncode == 0
    status = _document(status_process, RunStatusView)
    assert status.projected_state.state == run_state


def test_execution_skill_observes_foreground_cancellation_as_terminal_evidence(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = _operations(
        _packages(disposable_skill_root)["execute-and-monitor-experiment"]
    )
    preview = _invoke(
        _submit_arguments(
            operations["run.submit"],
            project=skill_project,
            site=skill_site_config,
            experiment="local-slow-execution",
            key="m5-wp5-cancelled",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert preview.returncode == 0
    _document(preview, RunPlanPreview)

    process = subprocess.Popen(
        _submit_arguments(
            operations["run.submit"],
            project=skill_project,
            site=skill_site_config,
            experiment="local-slow-execution",
            key="m5-wp5-cancelled",
            preview=False,
        ),
        cwd=tmp_path,
        env=isolated_cli_environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deliveries = (
        skill_project
        / "results/operations/00000000-0000-4000-8000-000000000001/deliveries"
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
    completed = subprocess.CompletedProcess(
        process.args, process.returncode, stdout, stderr
    )
    assert completed.returncode == 9
    result = _document(completed, RunSubmissionResult)
    assert result.outcome == "invocation-unsuccessful"
    attempt = _attempt(skill_project, result)
    assert attempt.state == "cancelled"
    assert attempt.termination is not None
    assert attempt.termination.kind == "cancelled"


def test_execution_skill_stops_on_absent_policy_authority_after_preview(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    skill_site_config.write_text(
        skill_site_config.read_text(encoding="utf-8").replace(
            "approval_rules = []",
            "\n".join(
                (
                    "[[projects.approval_rules]]",
                    'action = "execute"',
                    'decision = "deny"',
                    'reason = "Execution authority is absent for this scenario."',
                )
            ),
        ),
        encoding="utf-8",
    )
    operations = _operations(
        _packages(disposable_skill_root)["execute-and-monitor-experiment"]
    )
    preview = _invoke(
        _submit_arguments(
            operations["run.submit"],
            project=skill_project,
            site=skill_site_config,
            experiment=SATISFIED,
            key="m5-wp5-no-authority",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert preview.returncode == 0
    plan = _document(preview, RunPlanPreview)
    assert any(item.status == "blocked" for item in plan.readiness)
    assert not tuple(skill_project.rglob("run/*.json"))
    assert not (skill_project / "results/local-metrics.json").exists()


def test_comparison_skill_previews_publishes_and_replays_exact_selections(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit_entry = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    compare_operations = _operations(packages["compare-experiment-runs"])
    selections = []
    for index in (1, 2):
        completed, result = _submit(
            submit_entry,
            project=skill_project,
            site=skill_site_config,
            experiment=SATISFIED,
            key=f"m5-wp5-compare-source-{index}",
            cwd=tmp_path,
            environment=isolated_cli_environment,
        )
        assert completed.returncode == 0
        selections.append(_selection(result, tmp_path / f"selection-{index}.json"))
        _remove_materialized_output(skill_project, "local-metrics.json")

    arguments = _compare_arguments(
        compare_operations["run.compare"],
        project=skill_project,
        site=skill_site_config,
        left=selections[0],
        right=selections[1],
        key="m5-wp5-comparison",
        preview=True,
    )
    before = tuple(skill_project.rglob("comparison/*.json"))
    preview_process = _invoke(
        arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert preview_process.returncode == 0
    preview = _document(preview_process, ComparisonPreview)
    assert preview.left != preview.right
    assert tuple(skill_project.rglob("comparison/*.json")) == before
    assert any(item.code == "comparison.exact-evidence" for item in preview.findings)

    execution_arguments = arguments[:-1]
    first_process = _invoke(
        execution_arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert first_process.returncode == 0
    first = _document(first_process, RunComparisonResult)
    replay_process = _invoke(
        execution_arguments[1:], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert replay_process.returncode == 0
    replay = _document(replay_process, RunComparisonResult)
    assert replay == first
    assert len(tuple(skill_project.rglob("comparison/*.json"))) == len(before) + 1
    assert {item.code for item in first.findings} >= {
        "comparison.code",
        "comparison.dependencies",
        "comparison.inputs",
        "comparison.environment",
        "comparison.determinism",
        "comparison.resources",
        "comparison.scientific-acceptance",
        "comparison.native-query",
    }


def test_comparison_skill_reports_noncomparability_without_publication(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit_entry = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    compare_entry = _operations(packages["compare-experiment-runs"])["run.compare"]
    left_process, left = _submit(
        submit_entry,
        project=skill_project,
        site=skill_site_config,
        experiment=SATISFIED,
        key="m5-wp5-comparable-left",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert left_process.returncode == 0
    _remove_materialized_output(skill_project, "local-metrics.json")
    right_process, right = _submit(
        submit_entry,
        project=skill_project,
        site=skill_site_config,
        experiment="local-failing-validation",
        key="m5-wp5-incompatible-right",
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert right_process.returncode == 10
    assert right.outcome == "checks-unsatisfied"
    left_path = _selection(left, tmp_path / "left-selection.json")
    right_path = _selection(right, tmp_path / "right-selection.json")
    before = tuple(skill_project.rglob("comparison/*.json"))

    preview_process = _invoke(
        _compare_arguments(
            compare_entry,
            project=skill_project,
            site=skill_site_config,
            left=left_path,
            right=right_path,
            key="m5-wp5-noncomparable",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert preview_process.returncode == 0
    preview = _document(preview_process, ComparisonPreview)
    assert any(
        item.code == "capability.incompatible" and item.status == "invalid"
        for item in preview.findings
    )
    assert tuple(skill_project.rglob("comparison/*.json")) == before


def test_comparison_skill_rejects_missing_exact_evidence_without_effect(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    submit_entry = _operations(packages["execute-and-monitor-experiment"])["run.submit"]
    compare_entry = _operations(packages["compare-experiment-runs"])["run.compare"]
    results = []
    for index in (1, 2):
        process, result = _submit(
            submit_entry,
            project=skill_project,
            site=skill_site_config,
            experiment=SATISFIED,
            key=f"m5-wp5-missing-source-{index}",
            cwd=tmp_path,
            environment=isolated_cli_environment,
        )
        assert process.returncode == 0
        results.append(result)
        _remove_materialized_output(skill_project, "local-metrics.json")
    left = _selection(results[0], tmp_path / "missing-left.json")
    right = _selection(results[1], tmp_path / "missing-right.json")
    missing_manifest = next(
        skill_project.rglob(
            f"run-evidence-manifest/{results[1].selection.manifest.id}.json"
        )
    )
    missing_manifest.unlink()
    before = tuple(skill_project.rglob("comparison/*.json"))

    preview_process = _invoke(
        _compare_arguments(
            compare_entry,
            project=skill_project,
            site=skill_site_config,
            left=left,
            right=right,
            key="m5-wp5-missing-exact-evidence",
            preview=True,
        )[1:],
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )

    assert preview_process.returncode == 3
    error = _document(preview_process, FrameworkError)
    assert error.error.code == "reference.not-found"
    assert error.error.effect == "none"
    assert tuple(skill_project.rglob("comparison/*.json")) == before

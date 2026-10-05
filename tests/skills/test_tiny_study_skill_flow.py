"""M5 WP7 cross-skill scenarios through the installed JSON CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import RunSubmissionResult
from agentic_researcher.domain import FrameworkError
from scripts.check_skills import SkillPackage, validate_skill_root

COMMAND = Path(sys.executable).with_name("agentic-researcher")
STUDY = "finite-difference-convergence"
EXPERIMENT = "local-mesh-convergence"
ACTOR = "researcher:skill-flow"


def _packages(root: Path) -> dict[str, SkillPackage]:
    result = validate_skill_root(root)
    assert result.failures == ()
    return {package.name: package for package in result.packages}


def _operations(package: SkillPackage) -> dict[str, dict[str, object]]:
    operations = package.binding["operations"]
    assert isinstance(operations, list)
    return {entry["operation"]: entry for entry in operations}


def _argv(entry: dict[str, object], **values: str) -> tuple[str, ...]:
    raw = entry["argv"]
    assert isinstance(raw, list)
    substitutions = {"agentic-researcher": str(COMMAND), **values}
    arguments = tuple(substitutions.get(str(item), str(item)) for item in raw)
    assert not any(item.startswith("<") and item.endswith(">") for item in arguments)
    return arguments


def _invoke(
    arguments: tuple[str, ...], *, cwd: Path, environment: dict[str, str]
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


def _document(completed: subprocess.CompletedProcess[str]) -> dict[str, object]:
    assert completed.stdout.endswith("\n")
    assert completed.stdout.count("\n") == 1
    assert completed.stderr == ""
    value = json.loads(completed.stdout)
    assert isinstance(value, dict)
    return value


def _snapshot(project: Path) -> tuple[tuple[str, str], ...]:
    return tuple(
        (
            path.relative_to(project).as_posix(),
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for root in (project / ".research", project / "results")
        if root.exists()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    )


def _remove_output(project: Path, name: str) -> None:
    output = project / "results" / name
    if output.exists():
        output.unlink()


def _values(
    *,
    project: Path,
    site: Path,
    key: str = "m5-wp7-default",
    source: Path | None = None,
    left: Path | None = None,
    right: Path | None = None,
    run_id: str = "00000000-0000-4000-8000-000000000001",
) -> dict[str, str]:
    return {
        "<project-directory>": str(project),
        "<site-config-file>": str(site),
        "<study-slug>": STUDY,
        "<experiment-slug>": EXPERIMENT,
        "<dataset-id>": "analytic-reference",
        "<researcher-actor>": ACTOR,
        "<caller-idempotency-key>": key,
        "<comparison-idempotency-key>": key,
        "<source-evidence-selection-file>": source.name if source else "source.json",
        "<left-evidence-selection-file>": left.name if left else "left.json",
        "<right-evidence-selection-file>": right.name if right else "right.json",
        "<exact-evidence-selection-file>": source.name if source else "source.json",
        "<source-run-uuid>": run_id,
        "<run-uuid>": run_id,
    }


def _run_entry(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    cwd: Path,
    environment: dict[str, str],
    key: str,
    source: Path | None = None,
    left: Path | None = None,
    right: Path | None = None,
    run_id: str = "00000000-0000-4000-8000-000000000001",
) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
    completed = _invoke(
        _argv(
            entry,
            **_values(
                project=project,
                site=site,
                key=key,
                source=source,
                left=left,
                right=right,
                run_id=run_id,
            ),
        )[1:],
        cwd=cwd,
        environment=environment,
    )
    return completed, _document(completed)


def _submit(
    entry: dict[str, object],
    *,
    project: Path,
    site: Path,
    cwd: Path,
    environment: dict[str, str],
    key: str,
    experiment: str = EXPERIMENT,
) -> tuple[subprocess.CompletedProcess[str], RunSubmissionResult]:
    values = _values(project=project, site=site, key=key)
    values["<experiment-slug>"] = experiment
    arguments = _argv(entry, **values)
    assert arguments[-1] == "--preview"
    preview = _invoke(arguments[1:], cwd=cwd, environment=environment)
    assert preview.returncode == 0, (preview.stdout, preview.stderr)
    _document(preview)
    completed = _invoke(arguments[1:-1], cwd=cwd, environment=environment)
    return completed, RunSubmissionResult.model_validate_json(completed.stdout)


def _selection(result: RunSubmissionResult, path: Path) -> Path:
    path.write_text(result.selection.model_dump_json(), encoding="utf-8")
    return path


def test_all_skills_complete_a_supported_tiny_study_flow(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    packages = _packages(disposable_skill_root)
    operations = {name: _operations(package) for name, package in packages.items()}
    seen: set[str] = set()
    before = _snapshot(skill_project)

    read_steps = (
        ("design-computational-study", "project.inspect"),
        ("design-computational-study", "study.validate"),
        ("design-computational-study", "study.plan"),
        ("design-computational-experiment", "project.inspect"),
        ("design-computational-experiment", "experiment.validate"),
        ("design-computational-experiment", "experiment.plan"),
        ("prepare-versioned-inputs", "project.doctor"),
        ("prepare-versioned-inputs", "study.validate"),
        ("prepare-versioned-inputs", "experiment.validate"),
        ("plan-experiment-run", "project.inspect"),
        ("plan-experiment-run", "project.doctor"),
        ("plan-experiment-run", "study.validate"),
        ("plan-experiment-run", "study.plan"),
        ("plan-experiment-run", "experiment.validate"),
        ("plan-experiment-run", "experiment.plan"),
    )
    for skill, operation in read_steps:
        completed, _ = _run_entry(
            operations[skill][operation],
            project=skill_project,
            site=skill_site_config,
            cwd=tmp_path,
            environment=isolated_cli_environment,
            key=f"m5-wp7-{skill}-{operation}",
        )
        assert completed.returncode == 0, (skill, operation, completed.stdout)
        seen.add(skill)

    materialize, _ = _run_entry(
        operations["prepare-versioned-inputs"]["data.materialize"],
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-materialize-preview",
    )
    assert materialize.returncode == 0
    assert _snapshot(skill_project) == before

    submit = operations["execute-and-monitor-experiment"]["run.submit"]
    source_process, source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-source-left",
    )
    assert source_process.returncode == 0
    assert source.outcome == "satisfied"
    left = _selection(source, tmp_path / "left.json")
    _remove_output(skill_project, "local-metrics.json")
    right_process, right_result = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-source-right",
    )
    assert right_process.returncode == 0
    right = _selection(right_result, tmp_path / "right.json")
    _remove_output(skill_project, "local-metrics.json")
    seen.add("execute-and-monitor-experiment")

    compare = operations["compare-experiment-runs"]["run.compare"]
    compared_preview, _ = _run_entry(
        compare,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-comparison",
        left=left,
        right=right,
    )
    assert compared_preview.returncode == 0
    comparison_before = _snapshot(skill_project)
    preview_arguments = _argv(
        compare,
        **_values(
            project=skill_project,
            site=skill_site_config,
            key="m5-wp7-comparison",
            left=left,
            right=right,
        ),
    )
    comparison = _invoke(
        preview_arguments[1:-1], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert comparison.returncode == 0
    assert _document(comparison)["comparison"]
    assert len(tuple(skill_project.rglob("comparison/*.json"))) == 1
    assert comparison_before != _snapshot(skill_project)
    seen.add("compare-experiment-runs")

    reproduce = operations["reproduce-result"]["run.reproduce"]
    reproduced_preview, _ = _run_entry(
        reproduce,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-reproduction",
        source=left,
        run_id=source.selection.run.id,
    )
    assert reproduced_preview.returncode == 0
    reproduce_arguments = _argv(
        reproduce,
        **_values(
            project=skill_project,
            site=skill_site_config,
            key="m5-wp7-reproduction",
            source=left,
            run_id=source.selection.run.id,
        ),
    )
    reproduced = _invoke(
        reproduce_arguments[1:-1], cwd=tmp_path, environment=isolated_cli_environment
    )
    assert reproduced.returncode == 0
    reproduced_document = _document(reproduced)
    assert reproduced_document["reproduced"]["outcome"] == "satisfied"
    assert reproduced_document["comparison"] is not None
    seen.add("reproduce-result")

    audit_before = _snapshot(skill_project)
    for operation in (
        "project.inspect",
        "project.doctor",
        "study.validate",
        "experiment.validate",
        "study.get",
        "run.status",
    ):
        completed, _ = _run_entry(
            operations["audit-experiment-provenance"][operation],
            project=skill_project,
            site=skill_site_config,
            cwd=tmp_path,
            environment=isolated_cli_environment,
            key=f"m5-wp7-audit-{operation}",
            source=left,
            run_id=source.selection.run.id,
        )
        assert completed.returncode == 0, (operation, completed.stdout)
    assert _snapshot(skill_project) == audit_before
    seen.add("audit-experiment-provenance")
    assert seen == set(packages)


def test_cross_skill_negative_scenarios_stop_before_unsafe_effects(
    disposable_skill_root: Path,
    skill_project: Path,
    skill_site_config: Path,
    isolated_cli_environment: dict[str, str],
    tmp_path: Path,
) -> None:
    operations = {
        package.name: _operations(package)
        for package in _packages(disposable_skill_root).values()
    }
    invalid = (
        skill_project
        / "research/studies"
        / STUDY
        / "experiments"
        / f"{EXPERIMENT}.toml"
    )
    original = invalid.read_text(encoding="utf-8")
    invalid.write_text(
        original.replace(
            'hypothesis = "Centered differences converge at second order over the declared step sizes"\n',
            "",
            1,
        ),
        encoding="utf-8",
    )
    before = _snapshot(skill_project)
    invalid_process, invalid_document = _run_entry(
        operations["plan-experiment-run"]["experiment.validate"],
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-invalid-experiment",
    )
    assert invalid_process.returncode == 2
    assert invalid_document["valid"] is False
    assert _snapshot(skill_project) == before
    invalid.write_text(original, encoding="utf-8")

    unavailable_process = _invoke(
        (
            "--project",
            str(skill_project),
            "--json",
            "experiment",
            "plan",
            "--study",
            STUDY,
            "--experiment",
            EXPERIMENT,
        ),
        cwd=tmp_path,
        environment=isolated_cli_environment,
    )
    assert unavailable_process.returncode == 6
    unavailable = FrameworkError.model_validate_json(unavailable_process.stdout)
    assert unavailable.error.code == "capability.unavailable"
    assert unavailable.error.effect == "none"
    assert _snapshot(skill_project) == before

    submit = operations["execute-and-monitor-experiment"]["run.submit"]
    process_failure, failed = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-process-failure",
        experiment="local-process-failure",
    )
    assert process_failure.returncode == 9
    assert failed.outcome == "invocation-unsuccessful"
    assert failed.run_state == "failed"

    unsatisfied_process, unsatisfied = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-unsatisfied",
        experiment="local-failing-validation",
    )
    assert unsatisfied_process.returncode == 10
    assert unsatisfied.outcome == "checks-unsatisfied"
    assert unsatisfied.run_state == "verified"
    _remove_output(skill_project, "local-invalid-metrics.json")

    source_process, source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-missing-evidence-source",
    )
    assert source_process.returncode == 0
    left = _selection(source, tmp_path / "missing-evidence-left.json")
    _remove_output(skill_project, "local-metrics.json")
    right_process, right_source = _submit(
        submit,
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-missing-evidence-right",
    )
    assert right_process.returncode == 0
    right = _selection(right_source, tmp_path / "missing-evidence-right.json")
    _remove_output(skill_project, "local-metrics.json")
    manifest = next(
        skill_project.rglob(
            f"run-evidence-manifest/{right_source.selection.manifest.id}.json"
        )
    )
    manifest.unlink()
    missing_before = _snapshot(skill_project)
    missing_process, missing_document = _run_entry(
        operations["compare-experiment-runs"]["run.compare"],
        project=skill_project,
        site=skill_site_config,
        cwd=tmp_path,
        environment=isolated_cli_environment,
        key="m5-wp7-missing-evidence",
        left=left,
        right=right,
    )
    assert missing_process.returncode == 3
    missing = FrameworkError.model_validate(missing_document)
    assert missing.error.code == "reference.not-found"
    assert missing.error.effect == "none"
    assert _snapshot(skill_project) == missing_before

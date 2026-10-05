"""Install built distributions into fresh environments and smoke their public API."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from check_onboarding import run_acceptance
from check_skills import SkillPackage, validate_skill_root

ANALYTIC_REFERENCE_BYTES = (
    b'{"analytic_derivative":0.8775825618903728,'
    b'"evaluation_point":0.5,"schema_version":1}\n'
)
STUDY = "finite-difference-convergence"
EXPERIMENT = "local-mesh-convergence"
SKILL_ACTOR = "researcher:distribution-skill-flow"


def _run(
    argv: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        argv,
        cwd=cwd,
        env=environment,
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        text=True,
        capture_output=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"{argv!r} exited {completed.returncode}:\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return completed


def _environment_python(root: Path) -> Path:
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _environment_command(root: Path) -> Path:
    return root / (
        "Scripts/agentic-researcher.exe"
        if os.name == "nt"
        else "bin/agentic-researcher"
    )


def _schema_hashes(schema_root: Path) -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(schema_root.glob("*.schema.json"))
    }


def _skill_packages(root: Path) -> dict[str, SkillPackage]:
    result = validate_skill_root(root)
    if result.failures:
        raise RuntimeError(
            "invalid copied skill bundle:\n" + "\n".join(result.failures)
        )
    if len(result.packages) != 8:
        raise RuntimeError("copied skill bundle did not contain eight packages")
    return {package.name: package for package in result.packages}


def _validate_skill_bundle(root: Path, *, repository: Path) -> dict[str, SkillPackage]:
    disallowed_components = frozenset(
        {".git", ".research", "results", "__pycache__", ".pytest_cache", "cache"}
    )
    expected_files = frozenset(
        {"SKILL.md", "agents/openai.yaml", "references/cli-binding.md"}
    )
    files = tuple(path for path in root.rglob("*") if path.is_file())
    relative_files = frozenset(path.relative_to(root).as_posix() for path in files)
    expected = {"README.md"}
    for name in (
        "audit-experiment-provenance",
        "compare-experiment-runs",
        "design-computational-experiment",
        "design-computational-study",
        "execute-and-monitor-experiment",
        "plan-experiment-run",
        "prepare-versioned-inputs",
        "reproduce-result",
    ):
        expected.update(f"{name}/{path}" for path in expected_files)
    if relative_files != expected:
        raise RuntimeError("copied skill bundle contains unexpected or missing files")
    for path in files:
        relative = path.relative_to(root)
        if any(part in disallowed_components for part in relative.parts):
            raise RuntimeError(
                "copied skill bundle contains generated state or a cache"
            )
        if path.suffix.lower() not in {".md", ".yaml"}:
            raise RuntimeError("copied skill bundle contains a non-source resource")
        text = path.read_text(encoding="utf-8")
        if str(repository) in text or "/home/" in text or "C:\\Users\\" in text:
            raise RuntimeError("copied skill bundle contains a host path")
        if "-----BEGIN " in text or "AKIA" in text or "sk-" in text:
            raise RuntimeError("copied skill bundle appears to contain a secret")
    return _skill_packages(root)


def _skill_operations(package: SkillPackage) -> dict[str, dict[str, object]]:
    operations = package.binding["operations"]
    if not isinstance(operations, list):
        raise RuntimeError(f"skill {package.name} has invalid operation metadata")
    return {entry["operation"]: entry for entry in operations}


def _skill_argv(entry: dict[str, object], **values: str) -> tuple[str, ...]:
    raw = entry["argv"]
    if not isinstance(raw, list):
        raise RuntimeError("skill binding has no literal argument vector")
    arguments = tuple(values.get(str(item), str(item)) for item in raw)
    if any(item.startswith("<") and item.endswith(">") for item in arguments):
        raise RuntimeError("skill binding left an unresolved placeholder")
    return arguments


def _json_document(completed: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    if not completed.stdout.endswith("\n") or completed.stdout.count("\n") != 1:
        raise RuntimeError("installed skill command did not return one JSON document")
    if completed.stderr:
        raise RuntimeError("installed skill command wrote diagnostics on a JSON path")
    value = json.loads(completed.stdout)
    if not isinstance(value, dict):
        raise RuntimeError("installed skill command did not return a JSON object")
    return value


def _skill_values(
    *,
    command: Path,
    project: Path,
    site: Path,
    key: str,
    source: Path | None = None,
    left: Path | None = None,
    right: Path | None = None,
    run_id: str = "00000000-0000-4000-8000-000000000001",
) -> dict[str, str]:
    return {
        "agentic-researcher": str(command),
        "<project-directory>": str(project),
        "<site-config-file>": str(site),
        "<study-slug>": STUDY,
        "<experiment-slug>": EXPERIMENT,
        "<dataset-id>": "analytic-reference",
        "<researcher-actor>": SKILL_ACTOR,
        "<caller-idempotency-key>": key,
        "<comparison-idempotency-key>": key,
        "<source-evidence-selection-file>": source.name if source else "source.json",
        "<left-evidence-selection-file>": left.name if left else "left.json",
        "<right-evidence-selection-file>": right.name if right else "right.json",
        "<exact-evidence-selection-file>": source.name if source else "source.json",
        "<source-run-uuid>": run_id,
        "<run-uuid>": run_id,
    }


def _skill_call(
    entry: dict[str, object],
    *,
    command: Path,
    project: Path,
    site: Path,
    cwd: Path,
    environment: dict[str, str],
    key: str,
    source: Path | None = None,
    left: Path | None = None,
    right: Path | None = None,
    run_id: str = "00000000-0000-4000-8000-000000000001",
) -> dict[str, Any]:
    arguments = _skill_argv(
        entry,
        **_skill_values(
            command=command,
            project=project,
            site=site,
            key=key,
            source=source,
            left=left,
            right=right,
            run_id=run_id,
        ),
    )
    return _json_document(_run(arguments, cwd=cwd, environment=environment))


def _prepare_skill_project(
    source: Path, *, root: Path, environment: dict[str, str]
) -> Path:
    project = root / "skill-project"
    shutil.copytree(source, project)
    payload = project / "data" / "analytic-reference.json"
    payload.write_bytes(ANALYTIC_REFERENCE_BYTES)
    digest = "sha256:" + hashlib.sha256(ANALYTIC_REFERENCE_BYTES).hexdigest()
    study_root = project / "research" / "studies" / STUDY
    study = study_root / "study.toml"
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
                    f'sha256 = "{digest}"',
                    f"size_bytes = {len(ANALYTIC_REFERENCE_BYTES)}",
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
        ),
        encoding="utf-8",
    )
    experiment = study_root / "experiments" / "local-mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text(encoding="utf-8")
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 1", "revision = 2", 1),
        encoding="utf-8",
    )
    for arguments in (
        ("init", "--quiet"),
        ("config", "user.name", "M5 skill distribution acceptance"),
        ("config", "user.email", "skills-distribution@example.invalid"),
        ("config", "commit.gpgsign", "false"),
        ("add", "."),
        ("commit", "--quiet", "-m", "Skill distribution baseline"),
    ):
        _run(("git", *arguments), cwd=project, environment=environment)
    return project


def _write_skill_site(root: Path, python: Path) -> Path:
    digest = "sha256:" + hashlib.sha256(python.read_bytes()).hexdigest()
    site = root / "skill-site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "m5-skill-distribution"',
                "",
                "[[projects]]",
                'project_uid = "00000000-0000-4000-8000-000000000001"',
                "approval_rules = []",
                "",
                "[[projects.executables]]",
                'id = "python"',
                f'path = "{python}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{digest}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    return site


def _remove_output(project: Path, name: str) -> None:
    path = project / "results" / name
    if path.exists():
        path.unlink()


def _install_reviewed_specifications(
    *,
    command: Path,
    project: Path,
    cwd: Path,
    environment: dict[str, str],
) -> None:
    """Exercise the documented review-and-commit boundary before DVC planning."""
    source_root = project / "reviewed-specifications"
    source_root.mkdir()
    study_root = project / "research" / "studies" / STUDY
    study_source = source_root / "study.toml"
    shutil.copyfile(study_root / "study.toml", study_source)
    experiment_sources = []
    for source in sorted((study_root / "experiments").glob("*.toml")):
        destination = source_root / source.name
        destination.write_text(
            source.read_text(encoding="utf-8").replace(
                "schema_version = 1", "schema_version = 2", 1
            ),
            encoding="utf-8",
        )
        experiment_sources.append(destination)
    shutil.rmtree(study_root)
    _run(("git", "add", "-A"), cwd=project, environment=environment)
    _run(
        ("git", "commit", "--quiet", "-m", "Prepare reviewed specification install"),
        cwd=project,
        environment=environment,
    )

    study_preview = _json_document(
        _run(
            (
                str(command),
                "--project",
                str(project),
                "--json",
                "study",
                "add",
                "--source",
                str(study_source),
                "--actor",
                SKILL_ACTOR,
                "--preview",
            ),
            cwd=cwd,
            environment=environment,
        )
    )
    study_plan = cwd / "study-install-plan.json"
    study_plan.write_text(json.dumps(study_preview), encoding="utf-8")
    _run(
        (
            str(command),
            "--project",
            str(project),
            "--json",
            "study",
            "add",
            "--plan",
            study_plan.name,
            "--approve-plan",
            str(study_preview["plan_digest"]),
            "--actor",
            SKILL_ACTOR,
            "--idempotency-key",
            "m5-wp8-study-install",
        ),
        cwd=cwd,
        environment=environment,
    )
    _commit_reviewed_specifications(project, environment, "Install reviewed Study")

    for index, experiment_source in enumerate(experiment_sources, start=1):
        experiment_preview = _json_document(
            _run(
                (
                    str(command),
                    "--project",
                    str(project),
                    "--json",
                    "experiment",
                    "add",
                    "--study",
                    STUDY,
                    "--source",
                    str(experiment_source),
                    "--actor",
                    SKILL_ACTOR,
                    "--preview",
                ),
                cwd=cwd,
                environment=environment,
            )
        )
        experiment_plan = cwd / f"experiment-install-plan-{index}.json"
        experiment_plan.write_text(json.dumps(experiment_preview), encoding="utf-8")
        _run(
            (
                str(command),
                "--project",
                str(project),
                "--json",
                "experiment",
                "add",
                "--plan",
                experiment_plan.name,
                "--approve-plan",
                str(experiment_preview["plan_digest"]),
                "--actor",
                SKILL_ACTOR,
                "--idempotency-key",
                f"m5-wp8-experiment-install-{index}",
            ),
            cwd=cwd,
            environment=environment,
        )
    _commit_reviewed_specifications(
        project, environment, "Install reviewed Experiments"
    )


def _commit_reviewed_specifications(
    project: Path, environment: dict[str, str], message: str
) -> None:
    _run(("git", "diff", "--check"), cwd=project, environment=environment)
    _run(("git", "add", "research/studies"), cwd=project, environment=environment)
    _run(
        ("git", "commit", "--quiet", "-m", message),
        cwd=project,
        environment=environment,
    )
    status = _run(
        ("git", "status", "--porcelain"), cwd=project, environment=environment
    )
    if status.stdout:
        raise RuntimeError("reviewed specification install left the Project dirty")


def _run_skill_flow(
    packages: dict[str, SkillPackage],
    *,
    command: Path,
    project: Path,
    site: Path,
    cwd: Path,
    environment: dict[str, str],
) -> None:
    _install_reviewed_specifications(
        command=command,
        project=project,
        cwd=cwd,
        environment=environment,
    )
    operations = {
        name: _skill_operations(package) for name, package in packages.items()
    }
    seen: set[str] = set()
    read_steps = (
        ("design-computational-study", "project.inspect"),
        ("design-computational-experiment", "project.inspect"),
        ("plan-experiment-run", "experiment.plan"),
    )
    for skill, operation in read_steps:
        _skill_call(
            operations[skill][operation],
            command=command,
            project=project,
            site=site,
            cwd=cwd,
            environment=environment,
            key=f"m5-wp8-{skill}-{operation}",
        )
        seen.add(skill)
    _skill_call(
        operations["prepare-versioned-inputs"]["data.materialize"],
        command=command,
        project=project,
        site=site,
        cwd=cwd,
        environment=environment,
        key="m5-wp8-materialize-preview",
    )
    seen.add("prepare-versioned-inputs")

    submit = operations["execute-and-monitor-experiment"]["run.submit"]
    submissions: list[dict[str, Any]] = []
    for key in ("m5-wp8-left", "m5-wp8-right"):
        preview = _skill_call(
            submit,
            command=command,
            project=project,
            site=site,
            cwd=cwd,
            environment=environment,
            key=key,
        )
        readiness = preview.get("readiness")
        if (
            not isinstance(readiness, list)
            or not readiness
            or not all(
                isinstance(item, dict) and item.get("status") == "ready"
                for item in readiness
            )
        ):
            raise RuntimeError("skill submission preview was not fully ready")
        execution = _skill_argv(
            submit,
            **_skill_values(command=command, project=project, site=site, key=key),
        )
        result = _json_document(_run(execution[:-1], cwd=cwd, environment=environment))
        if (
            result.get("outcome") != "satisfied"
            or result.get("run_state") != "verified"
        ):
            raise RuntimeError("skill submission did not produce a satisfied Run")
        submissions.append(result)
        _remove_output(project, "local-metrics.json")
    seen.add("execute-and-monitor-experiment")
    selections = []
    for index, result in enumerate(submissions, start=1):
        selection = result.get("selection")
        if not isinstance(selection, dict):
            raise RuntimeError("skill submission did not return an exact selection")
        path = cwd / f"selection-{index}.json"
        path.write_text(json.dumps(selection), encoding="utf-8")
        selections.append(path)

    compare = operations["compare-experiment-runs"]["run.compare"]
    _skill_call(
        compare,
        command=command,
        project=project,
        site=site,
        cwd=cwd,
        environment=environment,
        key="m5-wp8-comparison",
        left=selections[0],
        right=selections[1],
    )
    comparison_argv = _skill_argv(
        compare,
        **_skill_values(
            command=command,
            project=project,
            site=site,
            key="m5-wp8-comparison",
            left=selections[0],
            right=selections[1],
        ),
    )
    comparison = _json_document(
        _run(comparison_argv[:-1], cwd=cwd, environment=environment)
    )
    if not isinstance(comparison.get("comparison"), dict):
        raise RuntimeError("skill comparison did not publish a comparison reference")
    seen.add("compare-experiment-runs")

    source = submissions[0]["selection"]
    if not isinstance(source, dict) or not isinstance(source.get("run"), dict):
        raise RuntimeError("skill source selection is malformed")
    reproduce = operations["reproduce-result"]["run.reproduce"]
    _skill_call(
        reproduce,
        command=command,
        project=project,
        site=site,
        cwd=cwd,
        environment=environment,
        key="m5-wp8-reproduction",
        source=selections[0],
        run_id=str(source["run"]["id"]),
    )
    reproduction_argv = _skill_argv(
        reproduce,
        **_skill_values(
            command=command,
            project=project,
            site=site,
            key="m5-wp8-reproduction",
            source=selections[0],
            run_id=str(source["run"]["id"]),
        ),
    )
    reproduction = _json_document(
        _run(reproduction_argv[:-1], cwd=cwd, environment=environment)
    )
    reproduced = reproduction.get("reproduced")
    if not isinstance(reproduced, dict) or reproduced.get("outcome") != "satisfied":
        raise RuntimeError("skill reproduction did not produce a satisfied linked Run")
    seen.add("reproduce-result")

    audit = operations["audit-experiment-provenance"]
    _skill_call(
        audit["run.status"],
        command=command,
        project=project,
        site=site,
        cwd=cwd,
        environment=environment,
        key="m5-wp8-audit-run-status",
        source=selections[0],
        run_id=str(source["run"]["id"]),
    )
    seen.add("audit-experiment-provenance")
    if seen != set(packages):
        raise RuntimeError("installed acceptance did not exercise every skill package")


def _check_artifact(
    artifact: Path,
    *,
    project: Path,
    expected_schemas: dict[str, str],
    reference_pyproject: Path,
    reference_lock: Path,
    uv: str,
    onboarding_fixture: Path | None = None,
    dvc: Path | None = None,
    skills_root: Path | None = None,
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="agentic-researcher-dist-") as temporary:
        root = Path(temporary)
        environment_root = root / "environment"
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment["GIT_CONFIG_GLOBAL"] = os.devnull
        environment["GIT_CONFIG_NOSYSTEM"] = "1"
        environment["XDG_STATE_HOME"] = str(root / "state")
        _run(
            (uv, "venv", "--python", sys.executable, str(environment_root)),
            cwd=root,
            environment=environment,
        )
        python = _environment_python(environment_root)
        command = _environment_command(environment_root)
        _run(
            (uv, "pip", "install", "--python", str(python), str(artifact)),
            cwd=root,
            environment=environment,
        )

        inventory_code = """
import hashlib
import importlib.metadata
import importlib.util
import json
import platform

from agentic_researcher.schema_registry import PUBLIC_SCHEMAS

print(json.dumps({
    "dvc_installed": importlib.util.find_spec("dvc") is not None,
    "package_version": importlib.metadata.version("agentic-researcher"),
    "python": platform.python_version(),
    "schemas": {
        item.filename: hashlib.sha256(item.rendered().encode("utf-8")).hexdigest()
        for item in PUBLIC_SCHEMAS
    },
}, sort_keys=True))
"""
        inventory = json.loads(
            _run(
                (str(python), "-c", inventory_code),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if inventory["dvc_installed"]:
            raise RuntimeError("DVC was installed by the base distribution")
        if inventory["schemas"] != expected_schemas:
            raise RuntimeError("installed public schemas differ from committed schemas")

        help_result = _run((str(command), "--help"), cwd=root, environment=environment)
        if not help_result.stdout.startswith("usage: agentic-researcher"):
            raise RuntimeError("installed command did not expose its public help")

        initialized_project = root / "initialized-project"
        initialization = json.loads(
            _run(
                (
                    str(command),
                    "--json",
                    "project",
                    "init",
                    "--destination",
                    str(initialized_project),
                    "--template",
                    "local-dvc-v1",
                    "--project-id",
                    "distribution-smoke",
                    "--title",
                    "Distribution smoke Project",
                    "--owner",
                    "Distribution checker",
                    "--actor",
                    "distribution-check",
                    "--preview",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if initialization["plan"]["operation"] != "project.init":
            raise RuntimeError("installed command returned an unexpected init plan")
        if initialized_project.exists():
            raise RuntimeError(
                "installed initialization preview created its destination"
            )
        plan_path = root / "project-init-plan.json"
        plan_path.write_text(json.dumps(initialization), encoding="utf-8")
        initialization_command = (
            str(command),
            "--json",
            "project",
            "init",
            "--plan",
            plan_path.name,
            "--approve-plan",
            initialization["plan_digest"],
            "--actor",
            "distribution-check",
            "--idempotency-key",
            "distribution-project-init",
        )
        initialized = json.loads(
            _run(
                initialization_command,
                cwd=root,
                environment=environment,
            ).stdout
        )
        replayed = json.loads(
            _run(
                initialization_command,
                cwd=root,
                environment=environment,
            ).stdout
        )
        if initialized["status"] != "completed" or replayed["status"] != "replayed":
            raise RuntimeError(
                "installed Project initialization did not replay exactly"
            )
        if not (initialized_project / "project.toml").is_file():
            raise RuntimeError("installed Project initialization omitted project.toml")

        copied_project = root / "project"
        shutil.copytree(project, copied_project)
        shutil.copyfile(reference_pyproject, copied_project / "pyproject.toml")
        shutil.copyfile(reference_lock, copied_project / "uv.lock")
        inspection = json.loads(
            _run(
                (
                    str(command),
                    "--project",
                    str(copied_project),
                    "--json",
                    "project",
                    "inspect",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if inspection["project"]["project_id"] != "tiny-study":
            raise RuntimeError("installed command inspected an unexpected Project")
        diagnosis = json.loads(
            _run(
                (
                    str(command),
                    "--project",
                    str(copied_project),
                    "--json",
                    "project",
                    "doctor",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if diagnosis["operation"] != "project.doctor":
            raise RuntimeError("installed command returned an unexpected diagnosis")
        environment_preview = json.loads(
            _run(
                (
                    str(command),
                    "--project",
                    str(copied_project),
                    "--json",
                    "environment",
                    "prepare",
                    "--profile",
                    "python-uv-v1",
                    "--uv",
                    str(Path(uv).resolve(strict=True)),
                    "--python",
                    str(Path(sys.executable).resolve(strict=True)),
                    "--environment",
                    ".venv",
                    "--actor",
                    "distribution-check",
                    "--preview",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if environment_preview["plan"]["operation"] != "environment.prepare":
            raise RuntimeError(
                "installed command returned an unexpected environment plan"
            )
        if (copied_project / ".venv").exists():
            raise RuntimeError("installed environment preview created its destination")
        if (copied_project / ".research").exists() or (
            copied_project / "results"
        ).exists():
            raise RuntimeError("read-only distribution smoke created runtime state")

        site_path = root / "site.toml"
        allocation_root = root / "dvc-workspaces"
        object_remote_root = root / "dvc-objects"
        site_preview = json.loads(
            _run(
                (
                    str(command),
                    "--project",
                    str(copied_project),
                    "--json",
                    "site",
                    "init",
                    "--output",
                    str(site_path),
                    "--profile-id",
                    "distribution-site",
                    "--executable",
                    f"python={python}",
                    "--allocation-root",
                    str(allocation_root),
                    "--object-remote-root",
                    str(object_remote_root),
                    "--remote-name",
                    "local-objects",
                    "--actor",
                    "distribution-check",
                    "--preview",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if site_preview["plan"]["operation"] != "site.init":
            raise RuntimeError("installed command returned an unexpected Site plan")
        if (
            site_path.exists()
            or allocation_root.exists()
            or object_remote_root.exists()
        ):
            raise RuntimeError("installed Site preview created local bindings")
        site_plan_path = root / "site-init-plan.json"
        site_plan_path.write_text(json.dumps(site_preview), encoding="utf-8")
        site_command = (
            str(command),
            "--project",
            str(copied_project),
            "--json",
            "site",
            "init",
            "--plan",
            site_plan_path.name,
            "--approve-plan",
            site_preview["plan_digest"],
            "--actor",
            "distribution-check",
            "--idempotency-key",
            "distribution-site-init",
        )
        site_created = json.loads(
            _run(site_command, cwd=root, environment=environment).stdout
        )
        site_replayed = json.loads(
            _run(site_command, cwd=root, environment=environment).stdout
        )
        if (
            site_created["status"] != "completed"
            or site_replayed["status"] != "replayed"
        ):
            raise RuntimeError("installed Site initialization did not replay exactly")
        site_verification = json.loads(
            _run(
                (
                    str(command),
                    "--project",
                    str(copied_project),
                    "--site-config",
                    str(site_path),
                    "--json",
                    "site",
                    "verify",
                ),
                cwd=root,
                environment=environment,
            ).stdout
        )
        if site_verification["status"] != "ready":
            raise RuntimeError("installed command did not verify its Site bindings")

        skill_bundle = None
        if skills_root is not None:
            copied_skills = root / "skills"
            shutil.copytree(skills_root, copied_skills)
            packages = _validate_skill_bundle(
                copied_skills, repository=Path(__file__).resolve().parents[1]
            )
            skill_project = _prepare_skill_project(
                project, root=root, environment=environment
            )
            skill_site = _write_skill_site(root, python)
            _run_skill_flow(
                packages,
                command=command,
                project=skill_project,
                site=skill_site,
                cwd=root,
                environment=environment,
            )
            skill_bundle = {
                "package_count": len(packages),
                "source_sha256": hashlib.sha256(
                    b"".join(
                        path.read_bytes()
                        for path in sorted(copied_skills.rglob("*"))
                        if path.is_file()
                    )
                ).hexdigest(),
            }

        onboarding = None
        if onboarding_fixture is not None and dvc is not None:
            onboarding = run_acceptance(
                command=command,
                root=root / "onboarding",
                fixture=onboarding_fixture,
                pyproject=reference_pyproject,
                lock=reference_lock,
                uv=Path(uv),
                python=python,
                dvc=dvc,
                environment=environment,
            )

        return {
            "artifact": artifact.name,
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "dvc_installed": False,
            "onboarding": onboarding,
            "package_version": inventory["package_version"],
            "python": inventory["python"],
            "schema_count": len(inventory["schemas"]),
            "skill_bundle": skill_bundle,
        }


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--onboarding-fixture", type=Path)
    parser.add_argument("--dvc", type=Path)
    parser.add_argument("--skills-root", type=Path)
    parser.add_argument(
        "--single-artifact",
        action="store_true",
        help="permit one artifact for a focused check; normal acceptance needs wheel and sdist",
    )
    parser.add_argument("artifacts", nargs="+", type=Path)
    values = parser.parse_args(arguments)
    uv = shutil.which("uv")
    if uv is None:
        parser.error("uv is required to create isolated distribution environments")
    project = values.project.resolve(strict=True)
    if (values.onboarding_fixture is None) != (values.dvc is None):
        parser.error("--onboarding-fixture and --dvc must be supplied together")
    onboarding_fixture = (
        None
        if values.onboarding_fixture is None
        else values.onboarding_fixture.resolve(strict=True)
    )
    dvc = None if values.dvc is None else values.dvc.resolve(strict=True)
    skills_root = (
        None if values.skills_root is None else values.skills_root.resolve(strict=True)
    )
    if skills_root is not None and not skills_root.is_dir():
        parser.error("--skills-root must name a directory")
    repository = Path(__file__).resolve().parents[1]
    expected_schemas = _schema_hashes(repository / "schemas")
    artifacts = tuple(path.resolve(strict=True) for path in values.artifacts)
    suffixes = {
        "wheel"
        if path.suffix == ".whl"
        else "source"
        if path.name.endswith(".tar.gz")
        else "unknown"
        for path in artifacts
    }
    if not values.single_artifact and suffixes != {"wheel", "source"}:
        parser.error("provide at least one wheel and one .tar.gz source distribution")
    if values.single_artifact and (
        len(artifacts) != 1 or suffixes not in ({"wheel"}, {"source"})
    ):
        parser.error(
            "--single-artifact requires exactly one wheel or source distribution"
        )
    for artifact in artifacts:
        print(
            json.dumps(
                _check_artifact(
                    artifact,
                    project=project,
                    expected_schemas=expected_schemas,
                    reference_pyproject=repository / "pyproject.toml",
                    reference_lock=repository / "uv.lock",
                    uv=uv,
                    onboarding_fixture=onboarding_fixture,
                    dvc=dvc,
                    skills_root=skills_root,
                ),
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

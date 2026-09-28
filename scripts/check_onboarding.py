"""Exercise the installed checkout-to-first-run workflow without package imports."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ANALYTIC_REFERENCE_BYTES = (
    b'{"analytic_derivative":0.8775825618903728,'
    b'"evaluation_point":0.5,"schema_version":1}\n'
)
STUDY_ID = "finite-difference-convergence"
EXPERIMENT_ID = "mesh-convergence"
ACTOR = "researcher:onboarding-acceptance"


def _run(
    argv: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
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


def _json_command(
    command: Path,
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
) -> dict[str, object]:
    completed = _run((str(command), *arguments), cwd=cwd, environment=environment)
    try:
        value = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"installed command emitted invalid JSON for {arguments!r}: "
            f"{completed.stdout!r}"
        ) from error
    if not isinstance(value, dict):
        raise RuntimeError(f"installed command returned a non-object for {arguments!r}")
    return value


def _plan(
    command: Path,
    preview_arguments: tuple[str, ...],
    execute_arguments: tuple[str, ...],
    *,
    plan_path: Path,
    cwd: Path,
    environment: dict[str, str],
) -> dict[str, object]:
    preview = _json_command(
        command, preview_arguments, cwd=cwd, environment=environment
    )
    digest = preview.get("plan_digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        raise RuntimeError(f"preview omitted a plan digest: {preview!r}")
    plan_path.write_text(
        json.dumps(preview, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    result = _json_command(
        command,
        (*execute_arguments, "--plan", plan_path.name, "--approve-plan", digest),
        cwd=cwd,
        environment=environment,
    )
    if result.get("status") not in {"completed", "replayed"}:
        raise RuntimeError(f"planned operation did not complete: {result!r}")
    return result


def _git(
    project: Path,
    arguments: tuple[str, ...],
    *,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return _run(("git", *arguments), cwd=project, environment=environment)


def _configure_git(project: Path, environment: dict[str, str]) -> None:
    _git(project, ("init", "--quiet"), environment=environment)
    _git(
        project,
        ("config", "user.name", "Onboarding acceptance"),
        environment=environment,
    )
    _git(
        project,
        ("config", "user.email", "onboarding@example.invalid"),
        environment=environment,
    )
    _git(project, ("config", "commit.gpgsign", "false"), environment=environment)


def _commit(project: Path, message: str, environment: dict[str, str]) -> None:
    _git(project, ("add", "."), environment=environment)
    _git(project, ("commit", "--quiet", "-m", message), environment=environment)


def _require_clean(project: Path, environment: dict[str, str]) -> None:
    status = _git(
        project,
        ("status", "--porcelain=v1", "--untracked-files=all"),
        environment=environment,
    ).stdout
    if status:
        raise RuntimeError(f"Project is not Git-clean:\n{status}")


def _copy_portable_sources(
    project: Path,
    *,
    fixture: Path,
    pyproject: Path,
    lock: Path,
) -> None:
    shutil.copyfile(pyproject, project / "pyproject.toml")
    shutil.copyfile(lock, project / "uv.lock")
    shutil.copyfile(fixture / "dvc.yaml", project / "dvc.yaml")
    shutil.copyfile(fixture / "params.toml", project / "params.toml")
    shutil.copytree(fixture / "programs", project / "programs")


def _admit_reviewed_local_execution(project: Path) -> None:
    """Apply the fixture researcher's explicit portable execution-policy review."""
    path = project / "project.toml"
    content = path.read_text(encoding="utf-8")
    before = (
        'action = "execute"\n'
        'decision = "require-approval"\n'
        'reason = "Execution requires deliberate researcher approval"'
    )
    after = (
        'action = "execute"\n'
        'decision = "allow"\n'
        'reason = "Reviewed bounded local execution is permitted for this acceptance study"'
    )
    if content.count(before) != 1:
        raise RuntimeError("generated Project execution policy changed unexpectedly")
    path.write_text(content.replace(before, after), encoding="utf-8")


def _reviewed_sources(
    root: Path, fixture: Path, binding_fragment: str
) -> tuple[Path, Path]:
    source_study = (fixture / "research/studies" / STUDY_ID / "study.toml").read_text(
        encoding="utf-8"
    )
    study = (
        source_study.replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            'identity = "generated deterministically from cos(x) at the declared evaluation points"\n\n'
            + binding_fragment,
            1,
        )
        .replace(
            f'id = "{EXPERIMENT_ID}"\nrevision = 2',
            f'id = "{EXPERIMENT_ID}"\nrevision = 3',
            1,
        )
    )
    source_experiment = (
        fixture
        / "research/studies"
        / STUDY_ID
        / "experiments"
        / f"{EXPERIMENT_ID}.toml"
    ).read_text(encoding="utf-8")
    experiment = source_experiment.replace(
        "schema_version = 1", "schema_version = 2", 1
    ).replace("revision = 2", "revision = 3", 1)
    reviewed = root / "reviewed"
    reviewed.mkdir()
    study_path = reviewed / "study.toml"
    experiment_path = reviewed / "experiment.toml"
    study_path.write_text(study, encoding="utf-8")
    experiment_path.write_text(experiment, encoding="utf-8")
    return study_path, experiment_path


def _prepare_environment(
    command: Path,
    project: Path,
    *,
    root: Path,
    uv: Path,
    python: Path,
    key: str,
    environment: dict[str, str],
) -> Path:
    plan = root / f"{key}-environment-plan.json"
    common = ("--project", str(project), "--json", "environment", "prepare")
    _plan(
        command,
        (
            *common,
            "--profile",
            "python-uv-v1",
            "--uv",
            str(uv),
            "--python",
            str(python),
            "--environment",
            ".venv",
            "--actor",
            ACTOR,
            "--preview",
        ),
        (
            *common,
            "--actor",
            ACTOR,
            "--idempotency-key",
            f"{key}-environment",
        ),
        plan_path=plan,
        cwd=root,
        environment=environment,
    )
    verification = _json_command(
        command,
        (
            "--project",
            str(project),
            "--json",
            "environment",
            "verify",
            "--environment",
            ".venv",
        ),
        cwd=root,
        environment=environment,
    )
    if verification.get("status") != "ready":
        raise RuntimeError(f"prepared environment did not verify: {verification!r}")
    prepared_python = (
        project / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    return prepared_python.resolve(strict=True)


def _prepare_site(
    command: Path,
    project: Path,
    *,
    root: Path,
    prepared_python: Path,
    dvc: Path,
    key: str,
    environment: dict[str, str],
) -> tuple[Path, Path]:
    site = root / f"{key}-site.toml"
    allocations = root / f"{key}-workspaces"
    objects = root / f"{key}-objects"
    plan = root / f"{key}-site-plan.json"
    common = ("--project", str(project), "--json", "site", "init")
    _plan(
        command,
        (
            *common,
            "--output",
            str(site),
            "--profile-id",
            f"{key}-site",
            "--executable",
            f"python={prepared_python}",
            "--executable",
            f"dvc={dvc}",
            "--allocation-root",
            str(allocations),
            "--object-remote-root",
            str(objects),
            "--remote-name",
            "local-objects",
            "--actor",
            ACTOR,
            "--preview",
        ),
        (
            *common,
            "--actor",
            ACTOR,
            "--idempotency-key",
            f"{key}-site",
        ),
        plan_path=plan,
        cwd=root,
        environment=environment,
    )
    verification = _json_command(
        command,
        (
            "--project",
            str(project),
            "--site-config",
            str(site),
            "--json",
            "site",
            "verify",
        ),
        cwd=root,
        environment=environment,
    )
    if verification.get("status") != "ready":
        raise RuntimeError(f"Site profile did not verify: {verification!r}")
    return site, objects


def _submit(
    command: Path,
    project: Path,
    site: Path,
    *,
    cwd: Path,
    key: str,
    environment: dict[str, str],
) -> dict[str, object]:
    result = _json_command(
        command,
        (
            "--project",
            str(project),
            "--site-config",
            str(site),
            "--json",
            "run",
            "submit",
            "--study",
            STUDY_ID,
            "--experiment",
            EXPERIMENT_ID,
            "--parameter",
            "step-size=0.1",
            "--actor",
            ACTOR,
            "--idempotency-key",
            key,
        ),
        cwd=cwd,
        environment=environment,
    )
    if result.get("outcome") != "satisfied":
        raise RuntimeError(f"Run was not scientifically satisfied: {result!r}")
    return result


def run_acceptance(
    *,
    command: Path,
    root: Path,
    fixture: Path,
    pyproject: Path,
    lock: Path,
    uv: Path,
    python: Path,
    dvc: Path,
    environment: dict[str, str] | None = None,
) -> dict[str, object]:
    """Run one complete installed-command workflow in an empty workspace."""
    paths = tuple(
        path.resolve(strict=True)
        for path in (command, fixture, pyproject, lock, uv, python, dvc)
    )
    command, fixture, pyproject, lock, uv, python, dvc = paths
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    source_environment = os.environ if environment is None else environment
    process_environment = {
        name: source_environment[name]
        for name in (
            "HOME",
            "LANG",
            "LC_ALL",
            "TEMP",
            "TMP",
            "TMPDIR",
            "UV_CACHE_DIR",
        )
        if name in source_environment
    }
    process_environment.update(
        {
            "DVC_NO_ANALYTICS": "1",
            "DVC_SITE_CACHE_DIR": str(root / "dvc-site-cache"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "PATH": os.pathsep.join(
                (
                    str(command.parent),
                    str(dvc.parent),
                    str(uv.parent),
                    "/usr/bin",
                    "/bin",
                )
            ),
            "PYTHONDONTWRITEBYTECODE": "1",
            "XDG_CACHE_HOME": str(root / "xdg-cache"),
            "XDG_CONFIG_HOME": str(root / "xdg-config"),
            "XDG_STATE_HOME": str(root / "xdg-state"),
        }
    )

    project = root / "project"
    initialization = _plan(
        command,
        (
            "--json",
            "project",
            "init",
            "--destination",
            str(project),
            "--template",
            "local-dvc-v1",
            "--project-id",
            "tiny-study",
            "--title",
            "Installed onboarding acceptance",
            "--owner",
            "Onboarding acceptance researcher",
            "--actor",
            ACTOR,
            "--preview",
        ),
        (
            "--json",
            "project",
            "init",
            "--actor",
            ACTOR,
            "--idempotency-key",
            "initialize-project",
        ),
        plan_path=root / "project-plan.json",
        cwd=root,
        environment=process_environment,
    )
    _copy_portable_sources(project, fixture=fixture, pyproject=pyproject, lock=lock)
    _admit_reviewed_local_execution(project)
    _configure_git(project, process_environment)
    _commit(project, "Initialize portable research Project", process_environment)

    prepared_python = _prepare_environment(
        command,
        project,
        root=root,
        uv=uv,
        python=python,
        key="primary",
        environment=process_environment,
    )
    process_environment["PATH"] = os.pathsep.join(
        (str(prepared_python.parent), process_environment["PATH"])
    )
    site, objects = _prepare_site(
        command,
        project,
        root=root,
        prepared_python=prepared_python,
        dvc=dvc,
        key="primary",
        environment=process_environment,
    )

    input_source = root / "analytic-reference.json"
    input_source.write_bytes(ANALYTIC_REFERENCE_BYTES)
    registration_plan = root / "data-registration-plan.json"
    data_common = (
        "--project",
        str(project),
        "--site-config",
        str(site),
        "--json",
        "data",
        "register",
    )
    registration = _plan(
        command,
        (
            *data_common,
            "--source",
            str(input_source),
            "--target",
            "data/analytic-reference.json",
            "--backend",
            "dvc",
            "--study",
            STUDY_ID,
            "--dataset",
            "analytic-reference",
            "--dvc-metadata",
            "data/analytic-reference.json.dvc",
            "--origin",
            "Deterministic analytic reference fixture",
            "--license-access",
            "Repository acceptance fixture",
            "--actor",
            ACTOR,
            "--preview",
        ),
        (
            *data_common,
            "--actor",
            ACTOR,
            "--idempotency-key",
            "register-analytic-reference",
        ),
        plan_path=registration_plan,
        cwd=root,
        environment=process_environment,
    )
    binding_fragment = registration.get("proposed_toml_fragment")
    if not isinstance(binding_fragment, str):
        raise RuntimeError("data registration omitted its reviewed binding fragment")
    study_source, experiment_source = _reviewed_sources(root, fixture, binding_fragment)

    for noun, source, key in (
        ("study", study_source, "install-study"),
        ("experiment", experiment_source, "install-experiment"),
    ):
        selector = () if noun == "study" else ("--study", STUDY_ID)
        common = ("--project", str(project), "--json", noun, "add")
        _plan(
            command,
            (
                *common,
                *selector,
                "--source",
                str(source),
                "--actor",
                ACTOR,
                "--preview",
            ),
            (
                *common,
                "--actor",
                ACTOR,
                "--idempotency-key",
                key,
            ),
            plan_path=root / f"{noun}-plan.json",
            cwd=root,
            environment=process_environment,
        )

    _commit(project, "Add reviewed study and exact input", process_environment)
    plan = _json_command(
        command,
        (
            "--project",
            str(project),
            "--site-config",
            str(site),
            "--json",
            "experiment",
            "plan",
            "--study",
            STUDY_ID,
            "--experiment",
            EXPERIMENT_ID,
            "--parameter",
            "step-size=0.1",
        ),
        cwd=root,
        environment=process_environment,
    )
    doctor = _json_command(
        command,
        (
            "--project",
            str(project),
            "--site-config",
            str(site),
            "--json",
            "project",
            "doctor",
            "--study",
            STUDY_ID,
            "--experiment",
            EXPERIMENT_ID,
        ),
        cwd=root,
        environment=process_environment,
    )
    if doctor.get("status") != "ready":
        raise RuntimeError(
            "initialized Project is not execution-ready: "
            f"doctor={doctor!r}; experiment_plan={plan!r}"
        )
    first = _submit(
        command,
        project,
        site,
        cwd=root,
        key="primary-run",
        environment=process_environment,
    )
    _require_clean(project, process_environment)

    clone = root / "fresh-clone"
    _run(
        ("git", "clone", "--quiet", "--no-hardlinks", str(project), str(clone)),
        cwd=root,
        environment=process_environment,
    )
    absent = (
        clone / "data/analytic-reference.json",
        clone / ".venv",
        clone / ".research",
        clone / "results",
        clone / ".dvc/cache",
        clone / ".dvc/config.local",
    )
    if any(path.exists() for path in absent):
        raise RuntimeError("fresh clone inherited local or generated state")
    _configure_git(clone, process_environment)

    clone_python = _prepare_environment(
        command,
        clone,
        root=root,
        uv=uv,
        python=python,
        key="clone",
        environment=process_environment,
    )
    process_environment["PATH"] = os.pathsep.join(
        (str(clone_python.parent), process_environment["PATH"])
    )
    clone_site, clone_objects = _prepare_site(
        command,
        clone,
        root=root,
        prepared_python=clone_python,
        dvc=dvc,
        key="clone",
        environment=process_environment,
    )
    shutil.copytree(objects, clone_objects, dirs_exist_ok=True)
    materialized = _json_command(
        command,
        (
            "--project",
            str(clone),
            "--site-config",
            str(clone_site),
            "--json",
            "data",
            "materialize",
            "--study",
            STUDY_ID,
            "--dataset",
            "analytic-reference",
            "--actor",
            ACTOR,
            "--idempotency-key",
            "materialize-analytic-reference",
        ),
        cwd=root,
        environment=process_environment,
    )
    if materialized.get("status") != "completed":
        raise RuntimeError(f"fresh-clone input was not restored: {materialized!r}")
    clone_doctor = _json_command(
        command,
        (
            "--project",
            str(clone),
            "--site-config",
            str(clone_site),
            "--json",
            "project",
            "doctor",
            "--study",
            STUDY_ID,
            "--experiment",
            EXPERIMENT_ID,
        ),
        cwd=root,
        environment=process_environment,
    )
    if clone_doctor.get("status") != "ready":
        raise RuntimeError(f"fresh clone is not execution-ready: {clone_doctor!r}")
    source = _submit(
        command,
        clone,
        clone_site,
        cwd=root,
        key="clone-source-run",
        environment=process_environment,
    )
    selection_path = root / "source-selection.json"
    selection_path.write_text(
        json.dumps(source["selection"], sort_keys=True), encoding="utf-8"
    )
    reproduce_common = (
        "--project",
        str(clone),
        "--site-config",
        str(clone_site),
        "--json",
        "run",
        "reproduce",
        "--source",
        selection_path.name,
        "--actor",
        ACTOR,
        "--idempotency-key",
        "clone-reproduction",
    )
    preview = _json_command(
        command,
        (*reproduce_common, "--preview"),
        cwd=root,
        environment=process_environment,
    )
    if any(
        item.get("status") != "ready"
        for item in preview.get("identity_findings", [])
        if isinstance(item, dict)
    ):
        raise RuntimeError(f"reproduction preview is not ready: {preview!r}")
    reproduction = _json_command(
        command,
        reproduce_common,
        cwd=root,
        environment=process_environment,
    )
    reproduced = reproduction.get("reproduced")
    if (
        not isinstance(reproduced, dict)
        or reproduced.get("outcome") != "satisfied"
        or reproduction.get("comparison") is None
    ):
        raise RuntimeError(
            f"fresh-clone reproduction did not compare: {reproduction!r}"
        )
    _require_clean(clone, process_environment)

    tracked = _git(
        clone, ("ls-files",), environment=process_environment
    ).stdout.splitlines()
    forbidden = (".research/", "results/", ".venv/", ".dvc/config.local")
    if any(path == forbidden[-1] or path.startswith(forbidden[:3]) for path in tracked):
        raise RuntimeError(f"local/generated state became Git-owned: {tracked!r}")
    return {
        "clone_git_clean": True,
        "first_run_outcome": first["outcome"],
        "initialization_status": initialization["status"],
        "installed_process": str(command),
        "planned_experiment": plan.get("experiment"),
        "reproduction_compared": True,
        "reproduction_outcome": reproduced["outcome"],
        "tracked_paths": len(tracked),
    }


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--command",
        type=Path,
        default=Path(sys.executable).with_name("agentic-researcher"),
    )
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--pyproject", required=True, type=Path)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--uv", type=Path, default=shutil.which("uv"))
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--dvc", type=Path, default=shutil.which("dvc"))
    values = parser.parse_args(arguments)
    if values.uv is None or values.dvc is None:
        parser.error("uv and dvc must be supplied explicitly or available on PATH")
    result = run_acceptance(
        command=values.command,
        root=values.workspace,
        fixture=values.fixture,
        pyproject=values.pyproject,
        lock=values.lock,
        uv=values.uv,
        python=values.python,
        dvc=values.dvc,
    )
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

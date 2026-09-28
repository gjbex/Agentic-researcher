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

from check_onboarding import run_acceptance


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
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="agentic-researcher-dist-") as temporary:
        root = Path(temporary)
        environment_root = root / "environment"
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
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
        }


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--onboarding-fixture", type=Path)
    parser.add_argument("--dvc", type=Path)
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
    if suffixes != {"wheel", "source"}:
        parser.error("provide at least one wheel and one .tar.gz source distribution")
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
                ),
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
    uv: str,
) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="agentic-researcher-dist-") as temporary:
        root = Path(temporary)
        environment_root = root / "environment"
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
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

        copied_project = root / "project"
        shutil.copytree(project, copied_project)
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
        if (copied_project / ".research").exists() or (
            copied_project / "results"
        ).exists():
            raise RuntimeError("read-only distribution smoke created runtime state")

        return {
            "artifact": artifact.name,
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "dvc_installed": False,
            "package_version": inventory["package_version"],
            "python": inventory["python"],
            "schema_count": len(inventory["schemas"]),
        }


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("artifacts", nargs="+", type=Path)
    values = parser.parse_args(arguments)
    uv = shutil.which("uv")
    if uv is None:
        parser.error("uv is required to create isolated distribution environments")
    project = values.project.resolve(strict=True)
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
                    uv=uv,
                ),
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

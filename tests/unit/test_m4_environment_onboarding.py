"""M4 WP4 acceptance for exact locked environment preparation."""

from __future__ import annotations

import json
import shutil
import stat
import sys
from io import StringIO
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.application import (
    EnvironmentPreparationPlan,
    ProvisioningPlanDocument,
)
from agentic_researcher.interfaces.cli.main import main


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir(parents=True)
    repository = Path(__file__).resolve().parents[2]
    shutil.copyfile(
        repository / "examples/tiny-study/project.toml", root / "project.toml"
    )
    (root / "pyproject.toml").write_text(
        """[project]
name = "environment-fixture"
version = "0.1.0"
requires-python = ">=3.11,<3.15"
dependencies = []

[tool.uv]
required-version = "==0.12.10"
""",
        encoding="utf-8",
    )
    (root / "uv.lock").write_text(
        'version = 1\nrequires-python = ">=3.11, <3.15"\n', encoding="utf-8"
    )
    return root


def _fake_uv(tmp_path: Path) -> Path:
    executable = tmp_path / "uv"
    executable.write_text(
        """#!/bin/sh
set -eu
if [ "${1:-}" = "--version" ]; then
    echo "uv 0.12.10 (fixture)"
    exit 0
fi
if [ "${1:-}" = "lock" ]; then
    exit 0
fi
if [ "${1:-}" = "sync" ]; then
    check=0
    python=""
    previous=""
    for argument in "$@"; do
        if [ "$argument" = "--check" ]; then check=1; fi
        if [ "$previous" = "--python" ]; then python="$argument"; fi
        previous="$argument"
    done
    if [ "$check" -eq 1 ]; then
        test -f "$UV_PROJECT_ENVIRONMENT/.fixture-synchronized"
        exit 0
    fi
    if [ -f "$(pwd)/environment-unavailable" ]; then
        echo "required distribution was not found in the cache" >&2
        exit 42
    fi
    mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
    ln -s "$python" "$UV_PROJECT_ENVIRONMENT/bin/python"
    printf '%s\n' 'pydantic==2.13.0' > "$UV_PROJECT_ENVIRONMENT/.fixture-inventory"
    : > "$UV_PROJECT_ENVIRONMENT/.fixture-synchronized"
    if [ -f "$(pwd)/environment-fail-once" ]; then
        rm "$(pwd)/environment-fail-once"
        exit 42
    fi
    exit 0
fi
if [ "${1:-}" = "pip" ] && [ "${2:-}" = "freeze" ]; then
    python=""
    previous=""
    for argument in "$@"; do
        if [ "$previous" = "--python" ]; then python="$argument"; fi
        previous="$argument"
    done
    environment=$(dirname "$(dirname "$python")")
    cat "$environment/.fixture-inventory"
    exit 0
fi
exit 64
""",
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return executable


def _python() -> Path:
    return Path(sys.executable).resolve(strict=True)


def _preview(
    root: Path, uv: Path, *, output: StringIO | None = None
) -> ProvisioningPlanDocument:
    destination = output or StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "environment",
            "prepare",
            "--profile",
            "python-uv-v1",
            "--uv",
            str(uv),
            "--python",
            str(_python()),
            "--environment",
            ".venv",
            "--actor",
            "researcher:test",
            "--preview",
        ),
        stdout=destination,
        stderr=StringIO(),
    )
    assert status == 0, destination.getvalue()
    return ProvisioningPlanDocument.model_validate_json(destination.getvalue())


def _execute(
    root: Path,
    plan_path: Path,
    plan: ProvisioningPlanDocument,
    *,
    key: str = "prepare-reference-environment",
) -> tuple[int, dict[str, object]]:
    output = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "environment",
            "prepare",
            "--plan",
            plan_path.name,
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            "researcher:test",
            "--idempotency-key",
            key,
        ),
        stdout=output,
        stderr=StringIO(),
    )
    return status, json.loads(output.getvalue())


def _snapshot(root: Path) -> tuple[tuple[str, str, bytes | None], ...]:
    values = []
    for path in sorted(root.rglob("*")):
        kind = "link" if path.is_symlink() else "directory" if path.is_dir() else "file"
        values.append(
            (
                path.relative_to(root).as_posix(),
                kind,
                path.read_bytes() if kind == "file" else None,
            )
        )
    return tuple(values)


def test_preview_pins_closed_offline_command_without_mutation(tmp_path: Path) -> None:
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    before = _snapshot(tmp_path)

    first = _preview(root, uv)
    second = _preview(root, uv)

    assert first == second
    assert isinstance(first.plan, EnvironmentPreparationPlan)
    assert first.plan.network_mode == "offline"
    assert first.plan.sync_arguments == (
        "sync",
        "--offline",
        "--locked",
        "--no-default-groups",
        "--no-install-project",
        "--python",
        str(_python()),
        "--no-managed-python",
        "--no-python-downloads",
        "--project",
        str(root),
        "--no-config",
        "--no-progress",
        "--color",
        "never",
    )
    assert all(item.status == "ready" for item in first.plan.readiness)
    assert _snapshot(tmp_path) == before


def test_cli_prepares_replays_and_verifies_exact_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    plan = _preview(root, uv)
    plan_path = tmp_path / "environment-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")

    first_status, first = _execute(root, plan_path, plan)
    second_status, second = _execute(root, plan_path, plan)

    assert first_status == second_status == 0, json.dumps(
        (first, second), indent=2, sort_keys=True
    )
    assert first["status"] == "completed"
    assert second["status"] == "replayed"
    assert second["manifest"] == first["manifest"]
    assert first["interpreter_identity"]["sha256"]
    assert first["inventory_identity"]["sha256"]
    assert (root / ".venv/.agentic-researcher-environment.json").is_file()
    assert not (root / ".venv/bin/agentic-researcher").exists()

    before = _snapshot(root)
    output = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "environment",
            "verify",
            "--environment",
            ".venv",
        ),
        stdout=output,
        stderr=StringIO(),
    )
    report = json.loads(output.getvalue())
    assert status == 0
    assert report["status"] == "ready"
    assert [item["code"] for item in report["findings"]] == [
        "environment.manifest",
        "environment.sources",
        "environment.tool",
        "environment.interpreter",
        "environment.inventory",
        "environment.sync",
        "environment.network",
    ]
    assert _snapshot(root) == before


def test_verification_rejects_inventory_and_lock_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    plan = _preview(root, uv)
    plan_path = tmp_path / "environment-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    prepared_status, prepared = _execute(root, plan_path, plan)
    assert prepared_status == 0, prepared

    (root / ".venv/.fixture-inventory").write_text(
        "pydantic==9.9.9\n", encoding="utf-8"
    )
    output = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "environment",
            "verify",
            "--environment",
            ".venv",
        ),
        stdout=output,
        stderr=StringIO(),
    )
    assert status == 7
    assert json.loads(output.getvalue())["error"]["code"] == "integrity.digest-mismatch"

    (root / ".venv/.fixture-inventory").write_text(
        "pydantic==2.13.0\n", encoding="utf-8"
    )
    with (root / "uv.lock").open("a", encoding="utf-8") as stream:
        stream.write("# drift\n")
    output = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "environment",
            "verify",
            "--environment",
            ".venv",
        ),
        stdout=output,
        stderr=StringIO(),
    )
    assert status == 3
    assert json.loads(output.getvalue())["error"]["code"] == "reference.stale"


def test_execution_rejects_tool_drift_and_occupied_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    plan = _preview(root, uv)
    plan_path = tmp_path / "environment-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    with uv.open("a", encoding="utf-8") as stream:
        stream.write("\n# changed\n")

    status, error = _execute(root, plan_path, plan)
    assert status == 3
    assert error["error"]["code"] == "reference.stale"
    assert not (root / ".venv").exists()

    uv = _fake_uv(tmp_path)
    plan = _preview(root, uv)
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    (root / ".venv").mkdir()
    (root / ".venv/researcher.txt").write_text("keep", encoding="utf-8")
    status, error = _execute(root, plan_path, plan, key="occupied-environment")
    assert status == 4
    assert error["error"]["code"] == "conflict.already-exists"
    assert (root / ".venv/researcher.txt").read_text() == "keep"


def test_partial_uv_failure_recovers_without_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    plan = _preview(root, uv)
    plan_path = tmp_path / "environment-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    (root / "environment-fail-once").write_text("fixture", encoding="utf-8")

    first_status, first = _execute(root, plan_path, plan, key="recover-uv")
    second_status, second = _execute(root, plan_path, plan, key="recover-uv")

    assert first_status == 9
    assert first["error"]["code"] == "execution.failed"
    assert first["error"]["effect"] == "partial"
    assert second_status == 0
    assert second["status"] == "completed"
    assert second["effects"][0]["status"] == "reused"


def test_incompatible_python_and_unavailable_offline_packages_are_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    uv = _fake_uv(tmp_path)
    (root / "pyproject.toml").write_text(
        (root / "pyproject.toml")
        .read_text(encoding="utf-8")
        .replace('requires-python = ">=3.11,<3.15"', 'requires-python = "<3.0"'),
        encoding="utf-8",
    )
    blocked = _preview(root, uv)
    interpreter = next(
        item
        for item in blocked.plan.readiness
        if item.code == "environment.interpreter"
    )
    assert interpreter.status == "blocked"
    assert "does not satisfy" in interpreter.message

    root = _project(tmp_path / "unavailable")
    uv = _fake_uv(tmp_path / "unavailable")
    plan = _preview(root, uv)
    plan_path = tmp_path / "unavailable-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    (root / "environment-unavailable").write_text("fixture", encoding="utf-8")
    status, error = _execute(root, plan_path, plan, key="unavailable-packages")
    assert status == 6
    assert error["error"]["code"] == "capability.unavailable"
    assert "configured cache" in error["error"]["message"]
    assert not (root / ".venv").exists()


def test_plan_model_rejects_non_closed_uv_arguments(tmp_path: Path) -> None:
    plan = _preview(_project(tmp_path), _fake_uv(tmp_path))
    assert isinstance(plan.plan, EnvironmentPreparationPlan)

    with pytest.raises(ValidationError, match="closed uv sync command"):
        plan.plan.model_copy(
            update={"sync_arguments": (*plan.plan.sync_arguments, "--upgrade")}
        ).__class__.model_validate(
            {
                **plan.plan.model_dump(mode="python"),
                "sync_arguments": (*plan.plan.sync_arguments, "--upgrade"),
            }
        )


def test_reference_uv_prepares_exact_lock_from_configured_cache_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the real reference uv while Project policy denies network."""
    selected_uv = shutil.which("uv")
    if selected_uv is None:
        pytest.skip("the reference uv executable is unavailable")
    uv = Path(selected_uv).resolve(strict=True)
    if not uv.is_file():
        pytest.skip("the reference uv executable is not a regular file")

    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    repository = Path(__file__).resolve().parents[2]
    shutil.copyfile(repository / "pyproject.toml", root / "pyproject.toml")
    shutil.copyfile(repository / "uv.lock", root / "uv.lock")
    plan = _preview(root, uv)
    assert isinstance(plan.plan, EnvironmentPreparationPlan)
    assert plan.plan.network_mode == "offline"
    plan_path = tmp_path / "reference-environment-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")

    status, result = _execute(
        root, plan_path, plan, key="prepare-real-reference-environment"
    )

    assert status == 0, result
    assert result["status"] == "completed"
    assert (root / ".venv/bin/python").exists()
    assert not (root / ".venv/bin/agentic-researcher").exists()

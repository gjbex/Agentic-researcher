"""M4 WP5 acceptance for exact local SiteProfile onboarding."""

from __future__ import annotations

import json
import shutil
import stat
import sys
import tomllib
from io import StringIO
from pathlib import Path

import pytest

from agentic_researcher.application import (
    ProvisioningPlanDocument,
    SiteInitializationPlan,
)
from agentic_researcher.domain import SiteProfile
from agentic_researcher.interfaces.cli.main import main


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    repository = Path(__file__).resolve().parents[2]
    shutil.copyfile(
        repository / "examples/tiny-study/project.toml", root / "project.toml"
    )
    return root


def _executable(tmp_path: Path, name: str = "python") -> Path:
    selected = tmp_path / name
    shutil.copyfile(Path(sys.executable).resolve(strict=True), selected)
    selected.chmod(0o700)
    return selected


def _preview(
    root: Path,
    executable: Path,
    output: Path,
    allocation: Path,
    remote: Path,
) -> ProvisioningPlanDocument:
    stdout = StringIO()
    stderr = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "site",
            "init",
            "--output",
            str(output),
            "--profile-id",
            "local-test",
            "--executable",
            f"python={executable}",
            "--allocation-root",
            str(allocation),
            "--object-remote-root",
            str(remote),
            "--remote-name",
            "local-objects",
            "--actor",
            "researcher:test",
            "--preview",
        ),
        stdout=stdout,
        stderr=stderr,
    )
    assert status == 0, stderr.getvalue() or stdout.getvalue()
    return ProvisioningPlanDocument.model_validate_json(stdout.getvalue())


def _execute(
    root: Path,
    plan_path: Path,
    plan: ProvisioningPlanDocument,
    *,
    key: str = "create-local-site",
) -> tuple[int, dict[str, object]]:
    stdout = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "site",
            "init",
            "--plan",
            plan_path.name,
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            "researcher:test",
            "--idempotency-key",
            key,
        ),
        stdout=stdout,
        stderr=StringIO(),
    )
    return status, json.loads(stdout.getvalue())


def _verify(root: Path, site: Path) -> tuple[int, dict[str, object]]:
    stdout = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--site-config",
            str(site),
            "--json",
            "site",
            "verify",
        ),
        stdout=stdout,
        stderr=StringIO(),
    )
    return status, json.loads(stdout.getvalue())


def _paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    return (
        tmp_path / "site.toml",
        tmp_path / "workspaces",
        tmp_path / "objects",
    )


def test_preview_is_exact_complete_and_mutation_free(tmp_path: Path) -> None:
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    site, allocation, remote = _paths(tmp_path)
    before = tuple(sorted(str(item) for item in tmp_path.rglob("*")))

    first = _preview(root, executable, site, allocation, remote)
    second = _preview(root, executable, site, allocation, remote)

    assert first == second
    assert isinstance(first.plan, SiteInitializationPlan)
    assert tuple(item.kind for item in first.plan.effects) == (
        "create-directory",
        "create-directory",
        "create-file",
    )
    assert all(item.status == "ready" for item in first.plan.readiness)
    profile = SiteProfile.model_validate(
        tomllib.loads(first.plan.site_document.content)
    )
    assert profile.profile_id == "local-test"
    assert profile.projects[0].project_uid == first.plan.project_uid
    assert profile.projects[0].executables[0].path == str(executable)
    assert profile.projects[0].approval_rules == ()
    assert tuple(sorted(str(item) for item in tmp_path.rglob("*"))) == before


def test_cli_creates_replays_and_verifies_private_site_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    site, allocation, remote = _paths(tmp_path)
    plan = _preview(root, executable, site, allocation, remote)
    plan_path = tmp_path / "site-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")

    status, result = _execute(root, plan_path, plan)
    assert status == 0
    assert result["status"] == "completed"
    assert stat.S_IMODE(site.stat().st_mode) == 0o600
    assert stat.S_IMODE(allocation.stat().st_mode) == 0o700
    assert stat.S_IMODE(remote.stat().st_mode) == 0o700

    replay_status, replay = _execute(root, plan_path, plan)
    assert replay_status == 0
    assert replay["status"] == "replayed"
    verify_status, report = _verify(root, site)
    assert verify_status == 0
    assert report["status"] == "ready"
    assert {item["code"] for item in report["findings"]} == {
        "site.executables",
        "site.manifest",
        "site.projection",
        "site.roots",
        "site.schema",
        "site.secrets",
    }


@pytest.mark.parametrize("drift", ("executable", "site", "root-mode"))
def test_verification_rejects_binding_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drift: str
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    site, allocation, remote = _paths(tmp_path)
    plan = _preview(root, executable, site, allocation, remote)
    plan_path = tmp_path / "site-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    assert _execute(root, plan_path, plan)[0] == 0

    if drift == "executable":
        executable.write_bytes(b"changed executable")
        executable.chmod(0o700)
    elif drift == "site":
        site.write_text(site.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    else:
        allocation.chmod(0o755)

    status, error = _verify(root, site)
    assert status == 7
    assert error["error"]["code"].startswith("integrity.")


def test_preview_blocks_occupied_overlapping_and_project_local_destinations(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    output = root / "site.toml"

    plan = _preview(root, executable, output, occupied, tmp_path / "objects")

    statuses = {item.code: item.status for item in plan.plan.readiness}
    assert statuses["site.output"] == "blocked"
    assert statuses["site.roots"] == "blocked"


def test_preview_rejects_symlink_parent_and_incomplete_dvc_selection(
    tmp_path: Path,
) -> None:
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    plan = _preview(
        root,
        executable,
        alias / "site.toml",
        tmp_path / "workspaces",
        tmp_path / "objects",
    )
    assert (
        next(item.status for item in plan.plan.readiness if item.code == "site.output")
        == "blocked"
    )

    stdout = StringIO()
    status = main(
        (
            "--project",
            str(root),
            "--json",
            "site",
            "init",
            "--output",
            str(tmp_path / "site.toml"),
            "--profile-id",
            "local-test",
            "--executable",
            f"python={executable}",
            "--allocation-root",
            str(tmp_path / "workspaces"),
            "--actor",
            "researcher:test",
            "--preview",
        ),
        stdout=stdout,
        stderr=StringIO(),
    )
    assert status == 2
    assert json.loads(stdout.getvalue())["error"]["code"] == "input.invalid"


def test_execution_rechecks_executable_and_never_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    site, allocation, remote = _paths(tmp_path)
    plan = _preview(root, executable, site, allocation, remote)
    plan_path = tmp_path / "site-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    executable.write_bytes(b"changed after preview")
    executable.chmod(0o700)

    status, error = _execute(root, plan_path, plan)

    assert status == 3
    assert error["error"]["code"] == "reference.stale"
    assert not site.exists()
    assert not allocation.exists()
    assert not remote.exists()


@pytest.mark.parametrize("occupied", ("output", "allocation"))
def test_execution_refuses_destinations_occupied_after_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, occupied: str
) -> None:
    monkeypatch.chdir(tmp_path)
    root = _project(tmp_path)
    executable = _executable(tmp_path)
    site, allocation, remote = _paths(tmp_path)
    plan = _preview(root, executable, site, allocation, remote)
    plan_path = tmp_path / "site-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    if occupied == "output":
        site.write_text("occupied\n", encoding="utf-8")
    else:
        allocation.mkdir(mode=0o700)

    status, error = _execute(root, plan_path, plan)

    assert status == 4
    assert error["error"]["code"] == "conflict.already-exists"
    if occupied == "output":
        assert site.read_text(encoding="utf-8") == "occupied\n"
    else:
        assert not site.exists()

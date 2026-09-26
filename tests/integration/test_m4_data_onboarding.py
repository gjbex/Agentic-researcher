"""M4 WP6 exact local registration and fresh-checkout materialization."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from agentic_researcher.application import ProvisioningPlanDocument


def _invoke(*arguments: str) -> tuple[int, dict[str, object]]:
    command = Path(sys.executable).with_name("agentic-researcher")
    completed = subprocess.run(
        (str(command), *arguments),
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    payload = json.loads(completed.stdout or completed.stderr)
    return completed.returncode, payload


def _site(fixture, tmp_path: Path) -> Path:
    site = tmp_path / "site.toml"
    allocations = tmp_path / "allocations"
    remote = tmp_path / "registered-objects"
    status, preview = _invoke(
        "--project",
        str(fixture.root),
        "--json",
        "site",
        "init",
        "--output",
        str(site),
        "--profile-id",
        "wp6-local",
        "--executable",
        f"dvc={fixture.dvc_executable}",
        "--allocation-root",
        str(allocations),
        "--object-remote-root",
        str(remote),
        "--remote-name",
        "registered",
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, preview
    plan = ProvisioningPlanDocument.model_validate(preview)
    plan_path = tmp_path / "site-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    status, result = _invoke(
        "--project",
        str(fixture.root),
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
        "wp6-site",
    )
    assert status == 0, result
    return site


def test_register_commit_clone_and_materialize_exact_local_dataset(
    dvc_repository, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    fixture = dvc_repository
    site = _site(fixture, tmp_path)
    shutil.rmtree(fixture.root / ".dvc")
    source = tmp_path / "researcher-input.bin"
    payload = b"exact researcher-owned bytes\x00\xff\n"
    source.write_bytes(payload)

    status, preview = _invoke(
        "--project",
        str(fixture.root),
        "--site-config",
        str(site),
        "--json",
        "data",
        "register",
        "--source",
        str(source),
        "--target",
        "data/researcher-input.bin",
        "--backend",
        "dvc",
        "--study",
        "finite-difference-convergence",
        "--dataset",
        "analytic-reference",
        "--dvc-metadata",
        "data/researcher-input.bin.dvc",
        "--origin",
        "local instrument export",
        "--license-access",
        "internal research use",
        "--actor",
        "researcher:test",
        "--preview",
    )
    assert status == 0, preview
    plan = ProvisioningPlanDocument.model_validate(preview)
    assert tuple(item["effect_id"] for item in preview["plan"]["effects"]) == (
        "data.dvc-repository",
        "data.local-remote",
        "data.payload",
        "data.dvc-pointer",
        "data.remote-object",
    )
    plan_path = tmp_path / "registration-plan.json"
    plan_path.write_text(plan.model_dump_json(), encoding="utf-8")
    arguments = (
        "--project",
        str(fixture.root),
        "--site-config",
        str(site),
        "--json",
        "data",
        "register",
        "--plan",
        plan_path.name,
        "--approve-plan",
        plan.plan_digest,
        "--actor",
        "researcher:test",
        "--idempotency-key",
        "wp6-register",
    )
    status, registered = _invoke(*arguments)
    assert status == 0, registered
    assert registered["status"] == "completed"
    assert source.read_bytes() == payload
    assert (fixture.root / "data/researcher-input.bin").read_bytes() == payload
    assert str(tmp_path / "registered-objects") not in (
        fixture.root / ".dvc/config"
    ).read_text(encoding="utf-8")
    assert str(tmp_path / "registered-objects") in (
        fixture.root / ".dvc/config.local"
    ).read_text(encoding="utf-8")
    assert 'origin = "local instrument export"' in registered["proposed_toml_fragment"]
    status, replay = _invoke(*arguments)
    assert status == 0, replay
    assert replay["status"] == "replayed"

    study = fixture.root / "research/studies/finite-difference-convergence/study.toml"
    text = study.read_text(encoding="utf-8")
    fragment = registered["proposed_toml_fragment"]
    study.write_text(
        text.replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            'identity = "generated deterministically from cos(x) at the declared evaluation points"\n\n'
            + fragment,
            1,
        ),
        encoding="utf-8",
    )
    fixture.git(
        "add",
        "data/.gitignore",
        "data/researcher-input.bin.dvc",
        str(study.relative_to(fixture.root)),
    )
    fixture.git("commit", "--quiet", "-m", "Register exact local input")

    clone = tmp_path / "fresh-clone"
    completed = subprocess.run(
        ("git", "clone", "--quiet", "--no-hardlinks", str(fixture.root), str(clone)),
        check=False,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    assert completed.returncode == 0, completed.stderr.decode()
    target = clone / "data/researcher-input.bin"
    assert not target.exists()
    assert not (clone / ".dvc/cache").exists()

    selector = (
        "--project",
        str(clone),
        "--site-config",
        str(site),
        "--json",
        "data",
        "materialize",
        "--study",
        "finite-difference-convergence",
        "--dataset",
        "analytic-reference",
        "--actor",
        "researcher:test",
    )
    status, materialization = _invoke(*selector, "--preview")
    assert status == 0, materialization
    assert (
        materialization["plan"]["binding"]["content"] == registered["content_contract"]
    )
    status, materialized = _invoke(*selector, "--idempotency-key", "wp6-materialize")
    assert status == 0, materialized
    assert materialized["status"] == "completed"
    assert target.read_bytes() == payload
    status, replayed = _invoke(*selector, "--idempotency-key", "wp6-materialize")
    assert status == 0, replayed
    assert replayed["status"] == "replayed"

    target.write_bytes(b"different occupied bytes")
    status, blocked = _invoke(
        *selector, "--idempotency-key", "wp6-materialize-different"
    )
    assert status == 4, blocked
    assert blocked["error"]["code"] == "state.not-ready"
    assert target.read_bytes() == b"different occupied bytes"

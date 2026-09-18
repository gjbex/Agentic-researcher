"""M3 WP1 capability evidence, not a production workspace implementation."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

from tests.dvc_fixture import DvcFixtureRepository


def test_isolated_checkouts_keep_exact_evidence_in_durable_owner(
    dvc_repository: DvcFixtureRepository, tmp_path: Path
) -> None:
    """Two fresh checkouts preserve user edits and survive workspace loss."""
    owner = dvc_repository
    tracked = owner.git("ls-files", "-z").stdout.decode().split("\0")[:-1]
    # Preserve an unrelated, uncommitted researcher edit throughout the spike.
    rationale = "README.md"
    with (owner.root / rationale).open("ab") as stream:
        stream.write(b"\nResearcher edit: preserve these exact bytes.\n")
    original = {path: (owner.root / path).read_bytes() for path in tracked}
    original_status = owner.git("status", "--porcelain=v1").stdout
    cache = owner.root / ".dvc/cache"
    owner.dvc("config", "--local", "cache.type", "copy")
    revisions: list[str] = []
    payloads: list[dict[str, bytes]] = []
    workspaces: list[Path] = []

    for index, step in enumerate(("0.1", "0.05")):
        workspace = tmp_path / f"execution-{index}"
        owner.git("clone", "--quiet", "--no-hardlinks", str(owner.root), str(workspace))
        assert (workspace / ".git").is_dir()
        assert not (workspace / ".git/objects/info/alternates").exists()
        assert (workspace / "project.toml").read_bytes() == original["project.toml"]
        execution = replace(owner, root=workspace)
        execution.git("checkout", "--quiet", "--detach", owner.baseline_revision)
        execution.git("config", "user.name", "WP1 workspace spike")
        execution.git("config", "user.email", "spike@example.invalid")
        execution.git("config", "commit.gpgsign", "false")
        execution.dvc("config", "--local", "cache.dir", str(cache))
        execution.dvc("config", "--local", "cache.type", "copy")
        execution.dvc("checkout", "data/analytic-reference.json.dvc")
        execution.assert_git_clean()
        name = f"wp1-{index}"
        execution.dvc(
            "exp",
            "run",
            "--name",
            name,
            "--no-hydra",
            "--set-param",
            f"params.toml:simulation.step_size={step}",
            "simulate",
        )
        execution.dvc("remote", "add", "--local", "fixture", str(owner.remote))
        execution.dvc(
            "push",
            "--remote",
            "fixture",
            "simulate",
            "data/analytic-reference.json.dvc",
        )
        inventory = json.loads(
            execution.dvc(
                "exp",
                "show",
                "--json",
                "--sha",
                "--rev",
                owner.baseline_revision,
            ).stdout
        )
        selected = next(
            group["revs"][0]
            for group in inventory[1]["experiments"]
            if group["name"] == name
        )
        revision = selected["rev"]
        native_ref = f"refs/exps/{owner.baseline_revision[:2]}/{owner.baseline_revision[2:]}/{name}"
        assert (
            execution.git("rev-parse", native_ref).stdout.decode().strip() == revision
        )
        # Explicit exact-ref transfer; no wildcard fetch or forced replacement.
        owner.git("fetch", "--no-tags", str(workspace), f"{native_ref}:{native_ref}")
        assert (
            owner.git("rev-parse", f"{revision}^1").stdout.decode().strip()
            == owner.baseline_revision
        )
        owner.dvc("exp", "branch", revision, f"ar-wp1-{index}")
        assert (
            owner.git("rev-parse", f"refs/heads/ar-wp1-{index}").stdout.decode().strip()
            == revision
        )
        assert not (workspace / ".dvc/cache").exists()
        revisions.append(revision)
        payloads.append(
            {
                path: (workspace / path).read_bytes()
                for path in (
                    "data/analytic-reference.json",
                    "results/metrics.json",
                    "results/convergence.png",
                )
            }
        )
        workspaces.append(workspace)

    assert revisions[0] != revisions[1]
    assert payloads[0]["results/metrics.json"] != payloads[1]["results/metrics.json"]
    for workspace in workspaces:
        # Only disposable, test-created allocations are removed.
        shutil.rmtree(workspace)

    inventory = json.loads(
        owner.dvc(
            "exp",
            "show",
            "--json",
            "--sha",
            "--rev",
            owner.baseline_revision,
        ).stdout
    )
    rows = {group["name"]: group["revs"][0] for group in inventory[1]["experiments"]}
    for index, revision in enumerate(revisions):
        assert rows[f"wp1-{index}"]["rev"] == revision
        assert (
            rows[f"wp1-{index}"]["data"]["params"]["params.toml"]["data"]["simulation"][
                "step_size"
            ]
            == (0.1, 0.05)[index]
        )
        lock = owner.git("show", f"{revision}:dvc.lock").stdout
        assert b"results/metrics.json" in lock
        for path in (
            "data/analytic-reference.json",
            "results/metrics.json",
            "results/convergence.png",
        ):
            output = tmp_path / f"restored-{index}-{Path(path).name}"
            owner.dvc(
                "get", str(owner.root), path, "--rev", revision, "--out", str(output)
            )
            assert output.read_bytes() == payloads[index][path]
            assert not output.is_symlink()

    difference = json.loads(
        owner.dvc(
            "exp",
            "diff",
            "--json",
            "--all",
            "--param-deps",
            *revisions,
        ).stdout
    )
    change = difference["params"]["params.toml"]["simulation.step_size"]
    assert change["old"] == 0.1 and change["new"] == 0.05
    assert owner.git("status", "--porcelain=v1").stdout == original_status
    assert {path: (owner.root / path).read_bytes() for path in tracked} == original
    # The source HEAD never follows an execution checkout or retention branch.
    assert (
        owner.git("rev-parse", "HEAD").stdout.decode().strip()
        == owner.baseline_revision
    )
    assert all(not workspace.exists() for workspace in workspaces)

    # The shared cache is only a replica: the local backend owns stored bytes.
    shutil.rmtree(cache)
    failed_get = owner.dvc(
        "get",
        str(owner.root),
        "data/analytic-reference.json",
        "--rev",
        revisions[0],
        "--out",
        str(tmp_path / "unbound-restore"),
        check=False,
    )
    assert failed_get.returncode != 0
    for index, revision in enumerate(revisions):
        for path, expected in payloads[index].items():
            output = tmp_path / f"remote-restored-{index}-{Path(path).name}"
            owner.dvc(
                "get",
                str(owner.root),
                path,
                "--rev",
                revision,
                "--out",
                str(output),
                "--config",
                str(owner.root / ".dvc/config.local"),
                "--remote",
                "fixture",
            )
            assert output.read_bytes() == expected
    assert {path: (owner.root / path).read_bytes() for path in tracked} == original


def test_linked_worktree_probe_is_not_execution_support(
    dvc_repository: DvcFixtureRepository, tmp_path: Path
) -> None:
    """Record the narrow root probe; linked worktrees are not selected."""
    owner = dvc_repository
    workspace = tmp_path / "linked-worktree"
    owner.git(
        "worktree",
        "add",
        "--quiet",
        "--detach",
        str(workspace),
        owner.baseline_revision,
    )
    assert (workspace / ".git").is_file()
    completed = subprocess.run(
        (str(owner.dvc_executable), "root"),
        cwd=workspace,
        env=owner.environment,
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    # A successful root probe alone cannot prove execution/cache compatibility.
    assert completed.returncode == 0, completed.stderr.decode()
    reported = Path(completed.stdout.decode().strip())
    assert (workspace / reported).resolve() == workspace.resolve()

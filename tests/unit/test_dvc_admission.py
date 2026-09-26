"""Tests for side-effect-free DVC executable and capability admission."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from agentic_researcher.adapters.dvc import (
    DVC_ADAPTER_VERSION,
    DVC_REFERENCE_VERSION,
    REQUIRED_DVC_CAPABILITIES,
    assess_dvc_version,
    inspect_dvc_executable,
    require_dvc_mutation,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext

CORRELATION_ID = "00000000-0000-4000-8000-0000000000d2"

_HELP_OUTPUTS = {
    "init": "usage: dvc init",
    "add": "usage: dvc add",
    "root": "usage: dvc root",
    "stage list": "usage: dvc stage list --name-only --fail",
    "status": "usage: dvc status --json --no-updates",
    "checkout": "usage: dvc checkout --with-deps",
    "pull": "usage: dvc pull --with-deps --remote",
    "config": "usage: dvc config --local",
    "remote add": "usage: dvc remote add --local --force",
    "push": "usage: dvc push --remote",
    "exp run": "usage: dvc experiments run --name --no-hydra --set-param",
    "exp show": "usage: dvc experiments show --json --sha --rev",
    "exp diff": "usage: dvc experiments diff --json --all --param-deps",
    "diff": "usage: dvc diff --json --show-hash",
    "exp branch": "usage: dvc experiments branch",
}


def _context(operation: str = "dvc.admit") -> OperationContext:
    return OperationContext(correlation_id=CORRELATION_ID, operation=operation)


def _fake_dvc(
    tmp_path: Path,
    *,
    version: str = DVC_REFERENCE_VERSION,
    name: str = "dvc",
    broken_help: str | None = None,
    missing_marker: str | None = None,
    broken_exit: str | None = None,
) -> Path:
    executable = tmp_path / name
    outputs = dict(_HELP_OUTPUTS)
    if broken_help is not None and missing_marker is not None:
        outputs[broken_help] = outputs[broken_help].replace(missing_marker, "")
    script = f"""#!{sys.executable}
import json
import pathlib
import sys

VERSION = {version!r}
HELP = {outputs!r}
BROKEN_EXIT = {broken_exit!r}
arguments = sys.argv[1:]
with pathlib.Path(__file__).with_suffix('.calls').open('a', encoding='utf-8') as stream:
    stream.write(json.dumps(arguments) + '\\n')
if arguments == ['--version']:
    print(VERSION)
    raise SystemExit(0)
if arguments and arguments[-1] == '--help':
    key = ' '.join(arguments[:-1])
    if key == BROKEN_EXIT:
        raise SystemExit(17)
    if key in HELP:
        print(HELP[key])
        raise SystemExit(0)
raise SystemExit(23)
"""
    executable.write_text(script, encoding="utf-8")
    executable.chmod(0o755)
    return executable


def _calls(executable: Path) -> list[list[str]]:
    call_path = executable.with_suffix(".calls")
    if not call_path.exists():
        return []
    return [json.loads(line) for line in call_path.read_text().splitlines()]


@pytest.mark.parametrize(
    ("raw", "status", "normalized"),
    [
        ("3.67.1", "compatible", "3.67.1"),
        ("3.67.9", "compatible", "3.67.9"),
        ("3.67.0", "below-range", "3.67.0"),
        ("3.66.9", "below-range", "3.66.9"),
        ("3.68.0", "above-range", "3.68.0"),
        ("4.0.0", "above-range", "4.0.0"),
        ("3.67.2rc1", "prerelease", "3.67.2rc1"),
        ("3.67.1.dev3", "prerelease", "3.67.1.dev3"),
        ("3.67.1+local", "modified", "3.67.1+local"),
        ("3.67.1.post1", "modified", "3.67.1.post1"),
        ("v3.67.1", "malformed", None),
        ("3.067.1", "malformed", None),
        ("not-a-version", "malformed", None),
    ],
)
def test_version_assessment_is_narrow_and_version_scoped(
    raw: str,
    status: str,
    normalized: str | None,
) -> None:
    assessment = assess_dvc_version(raw)

    assert assessment.status == status
    assert assessment.compatible is (status == "compatible")
    assert (
        assessment.parsed.normalized if assessment.parsed is not None else None
    ) == normalized


def test_explicit_executable_is_fingerprinted_and_every_surface_is_probed(
    tmp_path: Path,
) -> None:
    executable = _fake_dvc(tmp_path, name="selected-dvc")
    fallback = tmp_path / "fallback"
    fallback.mkdir()
    fallback_executable = _fake_dvc(fallback)
    expected_digest = "sha256:" + hashlib.sha256(executable.read_bytes()).hexdigest()

    report = inspect_dvc_executable(
        context=_context(),
        explicit_executable=executable,
        search_path=os.fspath(fallback),
        expected_content_digest=expected_digest,
    )

    assert report.adapter_version == DVC_ADAPTER_VERSION
    assert report.executable.selected_by == "explicit"
    assert report.executable.content_digest == expected_digest
    assert report.executable.portable_value == expected_digest
    assert report.version.parsed is not None
    assert report.version.parsed.normalized == DVC_REFERENCE_VERSION
    assert report.runtime_identity is None
    assert report.runtime_detail.startswith("unavailable:")
    assert tuple(capability.id for capability in report.capabilities) == (
        REQUIRED_DVC_CAPABILITIES
    )
    assert {
        capability.id: (capability.surface, capability.machine_output)
        for capability in report.capabilities
    } == {
        "initialize": ("dvc init", "exit-status"),
        "add": ("dvc add", "exit-status"),
        "repository-root": ("dvc root", "bounded-text"),
        "stage-list": ("dvc stage list --name-only --fail", "bounded-text"),
        "status-json": ("dvc status --json --no-updates", "json"),
        "checkout": ("dvc checkout --with-deps", "exit-status"),
        "pull": ("dvc pull --with-deps --remote", "exit-status"),
        "local-config": ("dvc config --local", "exit-status"),
        "remote-add": ("dvc remote add --local --force", "exit-status"),
        "push": ("dvc push --remote", "exit-status"),
        "experiment-run": (
            "dvc exp run --name --no-hydra --set-param",
            "exit-status",
        ),
        "experiment-show-json": ("dvc exp show --json --sha --rev", "json"),
        "experiment-diff-json": (
            "dvc exp diff --json --all --param-deps",
            "json",
        ),
        "data-diff-json": ("dvc diff --json --show-hash", "json"),
        "retention-branch": ("dvc exp branch", "exit-status"),
    }
    assert all(capability.available for capability in report.capabilities)
    assert _calls(fallback_executable) == []
    assert _calls(executable) == [
        ["--version"],
        ["init", "--help"],
        ["add", "--help"],
        ["root", "--help"],
        ["stage", "list", "--help"],
        ["status", "--help"],
        ["checkout", "--help"],
        ["pull", "--help"],
        ["config", "--help"],
        ["remote", "add", "--help"],
        ["push", "--help"],
        ["exp", "run", "--help"],
        ["exp", "show", "--help"],
        ["exp", "diff", "--help"],
        ["diff", "--help"],
        ["exp", "branch", "--help"],
    ]

    require_dvc_mutation(
        report,
        required_capabilities=REQUIRED_DVC_CAPABILITIES,
        context=_context("dvc.execute"),
    )


def test_explicit_missing_executable_never_falls_back_to_search_path(
    tmp_path: Path,
) -> None:
    fallback = tmp_path / "fallback"
    fallback.mkdir()
    fallback_executable = _fake_dvc(fallback)

    with pytest.raises(FrameworkFailure) as caught:
        inspect_dvc_executable(
            context=_context(),
            explicit_executable=tmp_path / "missing-dvc",
            search_path=os.fspath(fallback),
        )

    assert caught.value.code == "capability.unavailable"
    assert _calls(fallback_executable) == []


def test_unbound_executable_resolves_only_from_the_selected_search_path(
    tmp_path: Path,
) -> None:
    executable = _fake_dvc(tmp_path)

    report = inspect_dvc_executable(
        context=_context(),
        search_path=os.fspath(tmp_path),
    )

    assert report.executable.selected_by == "search-path"
    assert report.executable.selected_path == executable
    assert report.version.compatible


def test_unbound_missing_executable_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(FrameworkFailure) as caught:
        inspect_dvc_executable(
            context=_context(),
            search_path=os.fspath(tmp_path),
        )

    assert caught.value.code == "capability.unavailable"
    assert caught.value.error.error.effect == "none"


def test_explicit_executable_must_be_an_absolute_path() -> None:
    with pytest.raises(FrameworkFailure) as caught:
        inspect_dvc_executable(
            context=_context(),
            explicit_executable="relative/dvc",
        )

    assert caught.value.code == "input.invalid"
    assert caught.value.error.error.effect == "none"


def test_trusted_executable_digest_is_verified_before_any_process_runs(
    tmp_path: Path,
) -> None:
    executable = _fake_dvc(tmp_path)

    with pytest.raises(FrameworkFailure) as caught:
        inspect_dvc_executable(
            context=_context(),
            explicit_executable=executable,
            expected_content_digest="sha256:" + "0" * 64,
        )

    assert caught.value.code == "integrity.digest-mismatch"
    assert caught.value.error.error.effect == "none"
    assert _calls(executable) == []


@pytest.mark.parametrize(
    ("version", "status"),
    [
        ("not-a-version", "malformed"),
        ("3.67.2rc1", "prerelease"),
        ("3.67.0", "below-range"),
        ("3.68.0", "above-range"),
        ("3.67.1+local", "modified"),
    ],
)
def test_incompatible_versions_remain_inspectable_but_cannot_mutate(
    tmp_path: Path,
    version: str,
    status: str,
) -> None:
    executable = _fake_dvc(tmp_path, version=version)

    report = inspect_dvc_executable(
        context=_context(),
        explicit_executable=executable,
    )

    assert report.version.status == status
    assert all(capability.available for capability in report.capabilities)
    with pytest.raises(FrameworkFailure) as caught:
        require_dvc_mutation(
            report,
            required_capabilities=("experiment-run",),
            context=_context("dvc.execute"),
        )
    assert caught.value.code == "capability.incompatible"
    assert caught.value.error.error.effect == "none"


def test_missing_output_marker_is_an_unsupported_operation_capability(
    tmp_path: Path,
) -> None:
    executable = _fake_dvc(
        tmp_path,
        broken_help="exp show",
        missing_marker="--json",
    )

    report = inspect_dvc_executable(
        context=_context(),
        explicit_executable=executable,
    )

    capability = report.capability("experiment-show-json")
    assert capability is not None
    assert not capability.available
    assert capability.failure_code == "capability.unsupported"
    with pytest.raises(FrameworkFailure) as caught:
        require_dvc_mutation(
            report,
            required_capabilities=("experiment-show-json",),
            context=_context("dvc.execute"),
        )
    assert caught.value.code == "capability.unsupported"


def test_failed_probe_is_an_unavailable_operation_capability(tmp_path: Path) -> None:
    executable = _fake_dvc(tmp_path, broken_exit="status")

    report = inspect_dvc_executable(
        context=_context(),
        explicit_executable=executable,
    )

    capability = report.capability("status-json")
    assert capability is not None
    assert not capability.available
    assert capability.failure_code == "capability.unavailable"
    with pytest.raises(FrameworkFailure) as caught:
        require_dvc_mutation(
            report,
            required_capabilities=("status-json",),
            context=_context("dvc.execute"),
        )
    assert caught.value.code == "capability.unavailable"


def test_adapter_admission_has_no_dvc_python_import() -> None:
    module_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "agentic_researcher"
        / "adapters"
        / "dvc"
        / "admission.py"
    )
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    imported_roots = {
        alias.name.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        (node.module or "").partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }

    assert "dvc" not in imported_roots


def test_lock_backed_reference_executable_passes_real_admission() -> None:
    executable = Path(sys.executable).with_name("dvc")
    if not executable.is_file():
        pytest.skip("run with --group dvc-test for the locked DVC contract")

    report = inspect_dvc_executable(
        context=_context(),
        explicit_executable=executable,
        timeout_seconds=30.0,
    )

    assert report.version.parsed is not None
    assert report.version.parsed.normalized == DVC_REFERENCE_VERSION
    assert report.version.compatible
    assert all(capability.available for capability in report.capabilities)
    require_dvc_mutation(
        report,
        required_capabilities=REQUIRED_DVC_CAPABILITIES,
        context=_context("dvc.execute"),
    )

"""Cold Git clones: no cache, payload, or framework state crosses tests."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from tests.contract.test_dvc_commands import _context
from tests.dvc_fixture import build_dvc_fixture
from tests.integration.conftest import _run_version
from tests.integration.test_dvc_materialization import adapter, input_request, project


@pytest.fixture
def dvc_clean_checkout(tmp_path):
    executable = Path(sys.executable).with_name("dvc")
    if not executable.is_file():
        pytest.skip("the optional dvc-test dependency group is not installed")
    assert _run_version(executable) == "3.67.1"
    source = Path(__file__).resolve().parents[2] / "examples/tiny-study"
    before = {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    seed = build_dvc_fixture(tmp_path, executable.resolve())
    clone = tmp_path / "checkout"
    seed.git("clone", "--quiet", "--no-local", str(seed.root), str(clone))
    fixture = replace(seed, root=clone)
    fixture.git("config", "user.name", "Clean checkout acceptance")
    fixture.git("config", "user.email", "fixture@example.invalid")
    fixture.git("config", "commit.gpgsign", "false")
    fixture.dvc("remote", "add", "--local", "fixture", str(fixture.remote))
    fixture.assert_git_clean()
    assert not (clone / "data/analytic-reference.json").exists()
    assert not (clone / ".dvc/cache").exists()
    assert not (clone / ".research").exists()
    assert not (clone / "results").exists()
    yield fixture
    assert {
        p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()
    } == before


@pytest.fixture
def dvc_materialized_checkout(dvc_clean_checkout):
    fixture = dvc_clean_checkout
    with AnchoredPathResolver(
        fixture.root, project(fixture), context=_context()
    ) as resolver:
        result = adapter(fixture, resolver).materialize_input(
            input_request(resolver, remote="fixture"), context=_context()
        )
        assert result.source == "remote"
    fixture.assert_git_clean()
    return fixture

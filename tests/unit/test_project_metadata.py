"""Protect the accepted Python and uv compatibility declarations."""

from __future__ import annotations

import tomllib
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT_PATH = REPOSITORY_ROOT / "pyproject.toml"


def _load_pyproject() -> dict[str, object]:
    with PYPROJECT_PATH.open("rb") as stream:
        return tomllib.load(stream)


def test_python_compatibility_declaration_matches_adr_0008() -> None:
    metadata = _load_pyproject()
    project = metadata["project"]
    tool = metadata["tool"]
    assert isinstance(project, dict)
    assert isinstance(tool, dict)

    assert project["requires-python"] == ">=3.11,<3.15"
    assert set(project["classifiers"]) >= {
        "Programming Language :: Python :: 3 :: Only",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Programming Language :: Python :: 3.14",
        "Programming Language :: Python :: Implementation :: CPython",
    }
    compatibility = tool["agentic-researcher"]["compatibility"]
    assert compatibility == {
        "python-implementation": "cpython",
        "python-minors": ["3.11", "3.12", "3.13", "3.14"],
        "dvc": ">=3.67.1,<3.68",
        "dvc-reference": "3.67.1",
    }


def test_uv_bootstrap_and_build_backend_match_adr_0010() -> None:
    metadata = _load_pyproject()
    build_system = metadata["build-system"]
    tool = metadata["tool"]
    assert isinstance(build_system, dict)
    assert isinstance(tool, dict)

    assert build_system == {
        "requires": ["uv_build==0.12.10"],
        "build-backend": "uv_build",
    }
    assert tool["uv"]["required-version"] == "==0.12.10"


def test_dvc_reference_profile_is_exact_and_not_a_base_dependency() -> None:
    metadata = _load_pyproject()
    project = metadata["project"]
    dependency_groups = metadata["dependency-groups"]
    tool = metadata["tool"]
    assert isinstance(project, dict)
    assert isinstance(dependency_groups, dict)
    assert isinstance(tool, dict)

    assert dependency_groups["dvc-test"] == ["dvc==3.67.1"]
    assert all(
        not requirement.casefold().startswith("dvc")
        for requirement in project["dependencies"]
    )
    assert all(
        not requirement.casefold().startswith("dvc")
        for requirement in dependency_groups["dev"]
    )
    compatibility = tool["agentic-researcher"]["compatibility"]
    assert compatibility["dvc"] == ">=3.67.1,<3.68"
    assert compatibility["dvc-reference"] == "3.67.1"


def test_installed_command_matches_the_accepted_nonconflicting_name() -> None:
    metadata = _load_pyproject()
    project = metadata["project"]
    assert isinstance(project, dict)
    assert project["scripts"] == {
        "agentic-researcher": "agentic_researcher.interfaces.cli:main"
    }

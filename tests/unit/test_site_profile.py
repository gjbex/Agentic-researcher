"""Tests for the deliberately small trusted M2 site-profile contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import (
    DvcWorkspaceBinding,
    SiteProfile,
    site_profile_projection,
    site_profile_provenance,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES


def _site_profile() -> SiteProfile:
    return SiteProfile.model_validate(
        {
            "schema_version": 1,
            "profile_id": "local-lab",
            "projects": [
                {
                    "project_uid": DOMAIN_TEST_VALUES.project_uid,
                    "executables": [
                        {
                            "id": "python",
                            "path": "/opt/research/python",
                            "identity": {
                                "kind": "sha256",
                                "value": "python-executable-digest",
                            },
                        }
                    ],
                    "resource_limits": {
                        "wall_time_seconds": 300,
                        "concurrent_attempts": 1,
                    },
                    "approval_rules": [
                        {
                            "action": "network-access",
                            "decision": "deny",
                            "reason": "This site profile permits local work only.",
                        }
                    ],
                }
            ],
        }
    )


def test_site_profile_round_trips_with_only_non_secret_local_bindings() -> None:
    profile = _site_profile()

    assert SiteProfile.model_validate_json(profile.model_dump_json()) == profile
    project = profile.projects[0]
    assert project.executables[0].id == "python"
    assert project.resource_limits is not None
    assert project.resource_limits.wall_time_seconds == 300


def test_site_profile_rejects_duplicates_and_empty_limits() -> None:
    duplicate_project = _site_profile().model_dump(mode="python")
    duplicate_project["projects"] = (
        *duplicate_project["projects"],
        duplicate_project["projects"][0],
    )
    with pytest.raises(ValidationError, match="duplicate Project sections"):
        SiteProfile.model_validate(duplicate_project)

    duplicate_executable = _site_profile().model_dump(mode="python")
    project = duplicate_executable["projects"][0]
    project["executables"] = (*project["executables"], project["executables"][0])
    with pytest.raises(ValidationError, match="duplicate site executable"):
        SiteProfile.model_validate(duplicate_executable)

    empty_limits = _site_profile().model_dump(mode="python")
    empty_limits["projects"][0]["resource_limits"] = {}
    with pytest.raises(ValidationError, match="at least one ceiling"):
        SiteProfile.model_validate(empty_limits)


def test_site_profile_rejects_secret_or_scientific_configuration_fields() -> None:
    secret = _site_profile().model_dump(mode="python")
    secret["projects"][0]["credentials"] = {"token": "secret"}
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SiteProfile.model_validate(secret)

    scientific = _site_profile().model_dump(mode="python")
    scientific["projects"][0]["parameters"] = {"step-size": 0.1}
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SiteProfile.model_validate(scientific)


def test_dvc_workspace_binding_requires_distinct_absolute_roots() -> None:
    binding = DvcWorkspaceBinding(
        allocation_root="/srv/agentic-researcher/workspaces",
        object_remote_root="/srv/agentic-researcher/dvc-objects",
        remote_name="durable",
    )
    assert binding.remote_name == "durable"

    with pytest.raises(ValidationError, match="absolute host paths"):
        DvcWorkspaceBinding(
            allocation_root="relative/workspaces",
            object_remote_root="/srv/dvc-objects",
            remote_name="durable",
        )
    with pytest.raises(ValidationError, match="must differ"):
        DvcWorkspaceBinding(
            allocation_root="/srv/shared",
            object_remote_root="/srv/shared",
            remote_name="durable",
        )


def test_site_provenance_excludes_other_projects_and_physical_source_location() -> None:
    profile = _site_profile()
    projection = site_profile_projection(
        profile,
        project_uid=DOMAIN_TEST_VALUES.project_uid,
    )
    provenance = site_profile_provenance(
        profile,
        project_uid=DOMAIN_TEST_VALUES.project_uid,
    )

    assert projection["profile_id"] == "local-lab"
    assert projection["project_uid"] == DOMAIN_TEST_VALUES.project_uid
    assert "project_uid" not in projection["project"]
    assert projection["redacted_fields"] == []
    assert provenance.projection == "site-provenance-v1"
    assert provenance.digest.startswith("sha256:")

    data = profile.model_dump(mode="python")
    data["projects"] = (
        *data["projects"],
        {
            **data["projects"][0],
            "project_uid": "00000000-0000-4000-8000-000000000002",
        },
    )
    with_other_project = SiteProfile.model_validate(data)
    assert (
        site_profile_provenance(
            with_other_project,
            project_uid=DOMAIN_TEST_VALUES.project_uid,
        )
        == provenance
    )


def test_site_provenance_matches_normative_canonical_fixture() -> None:
    fixture_path = (
        Path(__file__).parents[2]
        / "docs"
        / "adr"
        / "fixtures"
        / "canonical-digest-v1.json"
    )
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    vector = next(
        item for item in fixture["vectors"] if item["name"] == "site-provenance-v1"
    )
    expected = vector["projected_value"]
    project = {"project_uid": expected["project_uid"], **expected["project"]}
    profile = SiteProfile.model_validate(
        {
            "schema_version": expected["schema_version"],
            "profile_id": expected["profile_id"],
            "projects": [project],
        }
    )

    assert (
        site_profile_projection(
            profile,
            project_uid=expected["project_uid"],
        )
        == expected
    )
    assert (
        site_profile_provenance(
            profile,
            project_uid=expected["project_uid"],
        ).digest
        == vector["digest"]
    )


__all__ = ["_site_profile"]

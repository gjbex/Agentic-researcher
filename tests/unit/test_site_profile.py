"""Tests for the deliberately small trusted M2 site-profile contract."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agentic_researcher.domain import SiteProfile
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


__all__ = ["_site_profile"]

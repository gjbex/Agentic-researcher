"""Trusted, non-portable site bindings and restrictive local constraints."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from agentic_researcher.domain.canonicalization import canonical_digest
from agentic_researcher.domain.identifiers import (
    HumanSlug,
    SupportedSchemaVersion,
    UUIDv4String,
)
from agentic_researcher.domain.models import (
    ApprovalRule,
    IdentityValue,
    NonEmptyString,
    NonNegativeInt,
    PositiveInt,
    SiteProfileProvenance,
)


class _SiteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExecutableBinding(_SiteModel):
    """Trusted host binding for one portable executable identifier."""

    id: HumanSlug
    path: NonEmptyString
    identity: IdentityValue


class DvcWorkspaceBinding(_SiteModel):
    """Trusted host roots used only by isolated DVC attempt execution."""

    allocation_root: NonEmptyString
    object_remote_root: NonEmptyString
    remote_name: HumanSlug

    @model_validator(mode="after")
    def require_absolute_distinct_roots(self) -> Self:
        allocation = Path(self.allocation_root)
        remote = Path(self.object_remote_root)
        if not allocation.is_absolute() or not remote.is_absolute():
            raise ValueError("DVC workspace roots must be absolute host paths")
        if allocation == remote:
            raise ValueError("DVC allocation and object-remote roots must differ")
        return self


class SiteResourceLimits(_SiteModel):
    """Optional stricter site ceilings; omitted values impose no site ceiling."""

    cpu_cores: PositiveInt | None = None
    gpu_count: NonNegativeInt | None = None
    memory_mb: PositiveInt | None = None
    wall_time_seconds: PositiveInt | None = None
    storage_mb: PositiveInt | None = None
    concurrent_attempts: PositiveInt | None = None
    automatic_retries: NonNegativeInt | None = None

    @model_validator(mode="after")
    def require_at_least_one_limit(self) -> Self:
        if all(value is None for value in self.__dict__.values()):
            raise ValueError("site resource limits require at least one ceiling")
        return self


class ProjectSiteProfile(_SiteModel):
    """Bindings and restrictions selected for one exact Project namespace."""

    project_uid: UUIDv4String
    executables: tuple[ExecutableBinding, ...]
    dvc_workspace: DvcWorkspaceBinding | None = None
    resource_limits: SiteResourceLimits | None = None
    approval_rules: tuple[ApprovalRule, ...]

    @model_validator(mode="after")
    def require_unique_members(self) -> Self:
        executable_ids = tuple(binding.id for binding in self.executables)
        if len(executable_ids) != len(set(executable_ids)):
            raise ValueError("duplicate site executable bindings")
        actions = tuple(rule.action for rule in self.approval_rules)
        if len(actions) != len(set(actions)):
            raise ValueError("duplicate site approval actions")
        return self


class SiteProfile(_SiteModel):
    """Small first local-site contract; secret-bearing bindings are unsupported."""

    schema_kind: ClassVar[Literal["site-profile"]] = "site-profile"

    schema_version: SupportedSchemaVersion
    profile_id: HumanSlug
    projects: tuple[ProjectSiteProfile, ...]

    @model_validator(mode="after")
    def require_unique_projects(self) -> Self:
        project_uids = tuple(project.project_uid for project in self.projects)
        if len(project_uids) != len(set(project_uids)):
            raise ValueError("duplicate Project sections in SiteProfile")
        return self


def site_profile_projection(
    profile: SiteProfile,
    *,
    project_uid: str,
) -> dict[str, object]:
    """Build ADR 0009's non-secret ``site-provenance-v1`` projection."""
    project = next(
        (item for item in profile.projects if item.project_uid == project_uid),
        None,
    )
    return {
        "schema_version": profile.schema_version,
        "profile_id": profile.profile_id,
        "project_uid": project_uid,
        "global": {},
        "project": (
            {}
            if project is None
            else project.model_dump(
                mode="python",
                exclude={"project_uid"},
                exclude_none=False,
                exclude_unset=False,
                exclude_defaults=False,
            )
        ),
        "redacted_fields": [],
    }


def site_profile_provenance(
    profile: SiteProfile,
    *,
    project_uid: str,
) -> SiteProfileProvenance:
    """Return the exact redacted site identity retained by a RunPlan."""
    projection = site_profile_projection(profile, project_uid=project_uid)
    return SiteProfileProvenance(
        profile_id=profile.profile_id,
        projection="site-provenance-v1",
        canonicalization="ar-jcs-v1",
        digest=canonical_digest(projection),
    )


__all__ = [
    "DvcWorkspaceBinding",
    "ExecutableBinding",
    "ProjectSiteProfile",
    "SiteProfile",
    "SiteResourceLimits",
    "site_profile_projection",
    "site_profile_provenance",
]

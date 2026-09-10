"""Trusted, non-portable site bindings and restrictive local constraints."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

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
)


class _SiteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExecutableBinding(_SiteModel):
    """Trusted host binding for one portable executable identifier."""

    id: HumanSlug
    path: NonEmptyString
    identity: IdentityValue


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


__all__ = [
    "ExecutableBinding",
    "ProjectSiteProfile",
    "SiteProfile",
    "SiteResourceLimits",
]

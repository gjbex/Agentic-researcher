"""Versioned regular-file content expectations and explicit adapter locators."""

from __future__ import annotations

from typing import Annotated, Literal, Self, TypeAlias

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from agentic_researcher.domain.identifiers import (
    HumanSlug,
    QualifiedSHA256,
    SchemaVersion1,
)
from agentic_researcher.domain.models import (
    NonEmptyString,
    NonNegativeInt,
    _require_portable_project_path,
)
from agentic_researcher.domain.references import SpecificationMemberRef


def _file_path(value: str) -> str:
    _require_portable_project_path(value)
    if value == ".":
        raise ValueError("a regular-file locator cannot select the Project directory")
    return value


PortableFilePath = Annotated[NonEmptyString, AfterValidator(_file_path)]


class _BindingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FileInputLocator(_BindingModel):
    kind: Literal["file"]
    path: PortableFilePath


class DvcInputLocator(_BindingModel):
    kind: Literal["dvc"]
    metadata_path: PortableFilePath
    member_path: PortableFilePath

    @model_validator(mode="after")
    def require_pointer_or_lock(self) -> Self:
        if not self.metadata_path.endswith(".dvc") and (
            self.metadata_path.rsplit("/", 1)[-1] != "dvc.lock"
        ):
            raise ValueError("DVC locator requires an explicit pointer or dvc.lock")
        return self


InputLocator: TypeAlias = Annotated[
    FileInputLocator | DvcInputLocator, Field(discriminator="kind")
]


class InputContentContract(_BindingModel):
    """Authored binding without its enclosing Spec's self-referential digest."""

    schema_version: SchemaVersion1
    kind: Literal["regular-file"]
    logical_path: PortableFilePath
    backend_id: HumanSlug
    sha256: QualifiedSHA256
    size_bytes: NonNegativeInt
    locator: InputLocator

    @model_validator(mode="after")
    def require_same_payload_path(self) -> Self:
        path = (
            self.locator.path
            if isinstance(self.locator, FileInputLocator)
            else self.locator.member_path
        )
        if path != self.logical_path:
            raise ValueError("locator must select the declared logical file")
        if isinstance(self.locator, DvcInputLocator) and (
            self.locator.metadata_path == self.logical_path
        ):
            raise ValueError("DVC metadata and payload must be separate files")
        return self


class PortableInputBinding(_BindingModel):
    """Resolved binding to an exact input or dataset declaration."""

    schema_version: SchemaVersion1
    member: SpecificationMemberRef
    content: InputContentContract

    @model_validator(mode="after")
    def require_input_member(self) -> Self:
        if self.member.kind not in {"input", "dataset"}:
            raise ValueError("an input binding requires an input or dataset member")
        owner_kind = "experiment" if self.member.kind == "input" else "study"
        if self.member.owner.kind != owner_kind:
            raise ValueError("an input binding must name an exact declaration Spec")
        return self

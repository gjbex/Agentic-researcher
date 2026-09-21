"""Exclusive historical Spec snapshots under a trusted durable owner root."""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from agentic_researcher.adapters.filesystem.repositories import _strict_json
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.domain.models import ExperimentSpec, ProjectSpec, StudySpec
from agentic_researcher.domain.references import SpecificationRef
from agentic_researcher.domain.specification_snapshots import SpecificationSnapshot
from agentic_researcher.ports.errors import OperationContext, framework_failure


class FileSpecificationSnapshotRepository:
    """Storage survives scratch loss; no fallback to mutable TOML on exact reads."""

    def __init__(self, durable_root: Path, *, project_uid: str) -> None:
        self._files = RootedFiles(durable_root)
        self._project_uid = project_uid

    def _path(self, reference: SpecificationRef, context: OperationContext) -> Path:
        if reference.project_uid != self._project_uid:
            raise framework_failure(
                "reference.stale",
                "Spec belongs to a different Project owner.",
                context=context,
                retry="never",
                effect="none",
            )
        if reference.kind == "project":
            scope = Path("project", reference.project_id)
        elif reference.kind == "study":
            scope = Path("study", reference.study_id)
        else:
            scope = Path("experiment", reference.study_id, reference.experiment_id)
        # Digest is deliberately absent: differing content at an occupied revision
        # must conflict, rather than creating a second history for that identity.
        return (
            Path("specifications", reference.project_uid)
            / scope
            / (f"{reference.revision}.json")
        )

    def create(
        self, snapshot: SpecificationSnapshot, *, context: OperationContext
    ) -> SpecificationRef:
        snapshot = SpecificationSnapshot.model_validate(
            snapshot.model_dump(mode="python")
        )
        path = self._path(snapshot.reference, context)
        try:
            self._files.publish(
                path, snapshot.model_dump_json().encode(), context=context
            )
        except FileExistsError:
            # Existing provenance may describe another presentation of the same
            # semantic Spec. Its first immutable source trace stays unchanged.
            self.read_snapshot(snapshot.reference, context=context)
            return snapshot.reference
        except OSError as error:
            raise framework_failure(
                "storage.write-failed",
                "Spec snapshot publication failed.",
                context=context,
                retry="after-change",
                effect="unknown",
                details={"errno": error.errno or 0},
            ) from error
        self.read_snapshot(snapshot.reference, context=context)
        return snapshot.reference

    def read_snapshot(
        self, reference: SpecificationRef, *, context: OperationContext
    ) -> SpecificationSnapshot:
        path = self._path(reference, context)
        try:
            payload = self._files.read_bytes(path, context=context)
        except FileNotFoundError as error:
            raise framework_failure(
                "reference.not-found",
                "Exact historical Spec snapshot is unavailable.",
                context=context,
                retry="after-change",
                effect="none",
            ) from error
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "Historical Spec storage could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        try:
            snapshot = SpecificationSnapshot.model_validate(_strict_json(payload))
        except (ValidationError, ValueError, TypeError) as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "Historical Spec snapshot is corrupt.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if snapshot.reference != reference:
            raise framework_failure(
                "integrity.digest-mismatch",
                "Occupied Spec identity has different content.",
                context=context,
                retry="never",
                effect="none",
            )
        return snapshot

    def read(
        self, reference: SpecificationRef, *, context: OperationContext
    ) -> ProjectSpec | StudySpec | ExperimentSpec:
        return self.read_snapshot(reference, context=context).value

"""Attempt work-area and restart-safe artifact finalization services."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import BinaryIO, Literal

from pydantic import TypeAdapter, ValidationError

from agentic_researcher.domain import (
    ArtifactRef,
    ArtifactRole,
    ExecutionAttempt,
    ProjectSpec,
    QualifiedSHA256,
    RecordRef,
    Run,
    UUIDv4String,
    canonical_bytes,
    canonical_digest,
    specification_ref,
)
from agentic_researcher.ports.artifacts import (
    ArtifactCaptureRequest,
    ArtifactStorePort,
    BoundArtifactCaptureRequest,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import FileContentIdentity, PathResolverPort
from agentic_researcher.ports.repositories import (
    FinalizationJournal,
    IdempotencyReservation,
    ImmutableRecordRepository,
)

AttemptState = Literal["succeeded", "failed", "cancelled", "lost"]
_UUID_ADAPTER = TypeAdapter(UUIDv4String)
_DIGEST_ADAPTER = TypeAdapter(QualifiedSHA256)
_MEDIA_TYPES = {
    ".csv": "text/csv",
    ".json": "application/json",
    ".md": "text/markdown; charset=utf-8",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}


@dataclass(frozen=True, slots=True)
class AttemptWorkArea:
    """Logical paths for one private, non-evidence attempt allocation."""

    project_uid: str
    run_id: str
    attempt_id: str
    logical_path: str
    stdout_path: str
    stderr_path: str
    descriptor_path: str
    finalization_plan_path: str


@dataclass(slots=True)
class AttemptLogStreams:
    """Separate descriptors opened by the framework before process launch."""

    stdout: BinaryIO
    stderr: BinaryIO

    def close(self, *, context: OperationContext) -> None:
        """Flush, sync, and close both streams while preserving partial logs."""
        first_error: OSError | None = None
        closed = 0
        for stream in (self.stdout, self.stderr):
            if stream.closed:
                closed += 1
                continue
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except OSError as error:
                first_error = first_error or error
            finally:
                try:
                    stream.close()
                except OSError as error:
                    first_error = first_error or error
                if stream.closed:
                    closed += 1
        if first_error is not None:
            raise framework_failure(
                "storage.write-failed",
                "Attempt log streams could not both be flushed and closed.",
                context=context,
                retry="unknown",
                effect="partial" if closed else "unknown",
                details={"closed_streams": closed, "errno": first_error.errno or 0},
            ) from first_error


@dataclass(frozen=True, slots=True)
class FinalizedArtifact:
    """One verified artifact and its immutable record reference."""

    name: str
    artifact: ArtifactRef
    record: RecordRef
    owner_is_durable: bool


@dataclass(frozen=True, slots=True)
class ArtifactFinalizationResult:
    """Replayable artifact phase, before the terminal attempt is sealed."""

    run: RecordRef
    attempt_id: str
    attempt_state: AttemptState
    artifacts: tuple[FinalizedArtifact, ...]
    reservation: IdempotencyReservation


@dataclass(frozen=True, slots=True)
class FinalizedAttemptResult:
    """Verified terminal attempt and conservative cleanup decision."""

    attempt: RecordRef
    artifacts: tuple[FinalizedArtifact, ...]
    cleanup_eligible: bool
    reservation: IdempotencyReservation


@dataclass(frozen=True, slots=True)
class _PlanItem:
    name: str
    source: str
    artifact_id: str
    media_type: str
    role: ArtifactRole
    owning_backend: str
    content_digest: QualifiedSHA256
    size_bytes: int


class AttemptWorkspaceManager:
    """Allocate and reopen generated per-attempt work areas safely."""

    def __init__(self, project: ProjectSpec, resolver: PathResolverPort) -> None:
        self._project = project
        self._resolver = resolver

    def allocate(
        self, run: Run, attempt_id: str, *, context: OperationContext
    ) -> AttemptWorkArea:
        if run.project_spec != specification_ref(self._project):
            raise framework_failure(
                "reference.stale",
                "The Run does not bind the selected Project specification.",
                context=context,
                retry="never",
                effect="none",
            )
        attempt_id = _UUID_ADAPTER.validate_python(attempt_id)
        work_area = _work_area(self._project, run.id, attempt_id)
        logical_path = work_area.logical_path
        descriptor = _workspace_descriptor(work_area)
        existing = self._read_optional(work_area.descriptor_path, context)
        if existing is not None:
            if existing != descriptor:
                raise framework_failure(
                    "conflict.already-exists",
                    "An attempt work area has a conflicting ownership descriptor.",
                    context=context,
                    retry="never",
                    effect="none",
                    details={"logical_path": work_area.logical_path},
                )
            self._require_private_directory(work_area, context)
            return work_area

        created = False
        try:
            directory = self._resolver.authorize(
                logical_path,
                "generated-state",
                expected_kind="directory",
                create_parents=True,
                context=context,
            )
            self._resolver.create_directory(directory, context=context)
            created = True
            marker = self._resolver.authorize(
                work_area.descriptor_path,
                "generated-state",
                expected_kind="file",
                context=context,
            )
            self._resolver.atomic_create(marker, descriptor, context=context)
        except FrameworkFailure as error:
            if not created:
                raise
            raise framework_failure(
                "storage.write-failed",
                "The attempt work area was created but could not be fully initialized.",
                context=context,
                retry="unknown",
                effect="partial",
                details={
                    "cause_code": error.code,
                    "logical_path": work_area.logical_path,
                },
            ) from error
        self._require_private_directory(work_area, context)
        return work_area

    def open_logs(
        self, work_area: AttemptWorkArea, *, context: OperationContext
    ) -> AttemptLogStreams:
        self._require_owned(work_area, context)
        stdout_capability = self._resolver.authorize(
            work_area.stdout_path,
            "log",
            expected_kind="file",
            context=context,
        )
        stdout = self._resolver.open_new_file(stdout_capability, context=context)
        try:
            stderr_capability = self._resolver.authorize(
                work_area.stderr_path,
                "log",
                expected_kind="file",
                context=context,
            )
            stderr = self._resolver.open_new_file(stderr_capability, context=context)
        except FrameworkFailure as error:
            stdout.close()
            raise framework_failure(
                "storage.write-failed",
                "Only one of the two attempt log destinations was opened.",
                context=context,
                retry="unknown",
                effect="partial",
                details={"cause_code": error.code},
            ) from error
        return AttemptLogStreams(stdout=stdout, stderr=stderr)

    def _require_private_directory(
        self, work_area: AttemptWorkArea, context: OperationContext
    ) -> None:
        capability = self._resolver.authorize(
            work_area.logical_path,
            "read",
            expected_kind="directory",
            context=context,
        )
        identity = capability.entry_identity
        if identity is None or identity.permissions & ~0o700:
            raise framework_failure(
                "state.precondition-failed",
                "The attempt work area does not have private permissions.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )

    def _require_owned(
        self, work_area: AttemptWorkArea, context: OperationContext
    ) -> None:
        if work_area != _work_area(
            self._project, work_area.run_id, work_area.attempt_id
        ):
            raise framework_failure(
                "input.invalid",
                "The attempt work-area paths are not derived from its identifiers.",
                context=context,
                retry="never",
                effect="none",
            )
        payload = self._read_optional(work_area.descriptor_path, context)
        if payload is None:
            raise framework_failure(
                "state.not-ready",
                "The attempt work area has no verified ownership descriptor.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )
        expected = _workspace_descriptor(work_area)
        if payload != expected:
            raise framework_failure(
                "integrity.corrupt-record",
                "The attempt work-area ownership descriptor is invalid.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )

    def _read_optional(
        self, logical_path: str, context: OperationContext
    ) -> bytes | None:
        try:
            capability = self._resolver.authorize(
                logical_path,
                "read",
                expected_kind="file",
                context=context,
            )
        except FrameworkFailure as error:
            if error.code == "reference.not-found":
                return None
            raise
        return self._resolver.read_bytes(capability, context=context)


class ArtifactFinalizationService:
    """Capture declared files, persist exact refs, and seal one attempt."""

    def __init__(
        self,
        project: ProjectSpec,
        resolver: PathResolverPort,
        stores: dict[str, ArtifactStorePort],
        records: ImmutableRecordRepository,
        journal: FinalizationJournal,
        *,
        uuid_factory: Callable[[], object] = uuid.uuid4,
    ) -> None:
        self._project = project
        self._resolver = resolver
        self._stores = dict(stores)
        self._records = records
        self._journal = journal
        self._uuid_factory = uuid_factory
        self._backends = {item.id: item for item in project.storage.backends}
        self._role_owners = {
            item.role: item.owning_backend for item in project.storage.rules
        }

    def finalize_artifacts(
        self,
        run: Run,
        work_area: AttemptWorkArea,
        *,
        attempt_state: AttemptState,
        context: OperationContext,
        unavailable_output_owners: tuple[str, ...] = (),
    ) -> ArtifactFinalizationResult:
        self._validate_scope(run, work_area, context)
        self._preflight_backends(run, context)
        request_digest = canonical_digest(
            {
                "schema_version": 1,
                "project": specification_ref(self._project),
                "run": run.exact_ref(),
                "attempt_id": work_area.attempt_id,
                "attempt_state": attempt_state,
                "outputs": run.expected_outputs,
                "stdout_owner": self._role_owners["stdout"],
                "stderr_owner": self._role_owners["stderr"],
                "unavailable_output_owners": unavailable_output_owners,
            }
        )
        reservation = self._journal.reserve(request_digest, context=context)
        finalized: list[FinalizedArtifact] = []
        captured_count = 0
        try:
            plan = self._load_or_create_plan(
                run,
                work_area,
                attempt_state=attempt_state,
                context=context,
                unavailable_output_owners=unavailable_output_owners,
            )
            for item in plan:
                store = self._stores[item.owning_backend]
                try:
                    source = self._resolver.authorize(
                        item.source,
                        "hash",
                        expected_kind="file",
                        context=context,
                    )
                except FrameworkFailure as error:
                    capture_bound = getattr(store, "capture_bound", None)
                    if error.code != "reference.not-found" or capture_bound is None:
                        raise
                    artifact = capture_bound(
                        BoundArtifactCaptureRequest(
                            logical_path=item.source,
                            artifact_id=item.artifact_id,
                            media_type=item.media_type,
                            role=item.role,
                            expected_digest=item.content_digest,
                            expected_size_bytes=item.size_bytes,
                        ),
                        context=context,
                    )
                else:
                    artifact = store.capture(
                        ArtifactCaptureRequest(
                            source=source,
                            artifact_id=item.artifact_id,
                            media_type=item.media_type,
                            role=item.role,
                            expected_digest=item.content_digest,
                            expected_size_bytes=item.size_bytes,
                        ),
                        context=context,
                    )
                captured_count += 1
                store.verify(artifact, context=context)
                reference = self._records.create(artifact, context=context)
                reloaded = self._records.read(reference, ArtifactRef, context=context)
                if reloaded != artifact:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "The ArtifactRef changed after immutable record reload.",
                        context=context,
                        retry="never",
                        effect="partial",
                    )
                finalized.append(
                    FinalizedArtifact(
                        name=item.name,
                        artifact=artifact,
                        record=reference,
                        owner_is_durable=(
                            self._backends[item.owning_backend].durability == "durable"
                        ),
                    )
                )
        except FrameworkFailure as error:
            raise self._finalization_failure(
                error,
                finalized,
                reservation,
                context,
                effect_occurred=captured_count > 0,
            )

        if reservation.state != "completed":
            reservation = self._journal.record_step(
                reservation, "artifacts.registered", context=context
            )
        return ArtifactFinalizationResult(
            run=run.exact_ref(),
            attempt_id=work_area.attempt_id,
            attempt_state=attempt_state,
            artifacts=tuple(finalized),
            reservation=reservation,
        )

    def seal_attempt(
        self,
        attempt: ExecutionAttempt,
        artifact_result: ArtifactFinalizationResult,
        *,
        context: OperationContext,
    ) -> FinalizedAttemptResult:
        expected_artifacts = tuple(item.artifact for item in artifact_result.artifacts)
        if (
            not attempt.is_finalized
            or attempt.id != artifact_result.attempt_id
            or attempt.run != artifact_result.run
            or attempt.state != artifact_result.attempt_state
            or attempt.artifacts != expected_artifacts
        ):
            raise framework_failure(
                "state.precondition-failed",
                "The terminal attempt does not exactly match finalized artifacts.",
                context=context,
                retry="never",
                effect="none",
            )
        reservation = self._journal.read(context=context)
        if (
            reservation is None
            or reservation.operation != artifact_result.reservation.operation
            or reservation.key != artifact_result.reservation.key
            or reservation.request_digest != artifact_result.reservation.request_digest
            or "artifacts.registered" not in reservation.completed_steps
        ):
            raise framework_failure(
                "state.not-ready",
                "Artifact finalization has no matching completed recovery checkpoint.",
                context=context,
                retry="after-change",
                effect="none",
            )
        try:
            for item in artifact_result.artifacts:
                store = self._stores[item.artifact.owning_backend]
                store.verify(item.artifact, context=context)
                if (
                    self._records.read(item.record, ArtifactRef, context=context)
                    != item.artifact
                ):
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "An ArtifactRef failed final sealing verification.",
                        context=context,
                        retry="never",
                        effect="none",
                    )
            attempt_ref = self._records.create(attempt, context=context)
            if (
                self._records.read(attempt_ref, ExecutionAttempt, context=context)
                != attempt
            ):
                raise framework_failure(
                    "integrity.digest-mismatch",
                    "The terminal attempt changed after immutable record reload.",
                    context=context,
                    retry="never",
                    effect="partial",
                )
            if reservation.state != "completed":
                reservation = self._journal.record_step(
                    reservation, "attempt.sealed", context=context
                )
                reservation = self._journal.complete(
                    reservation, attempt_ref, context=context
                )
            elif reservation.result != attempt_ref:
                raise framework_failure(
                    "conflict.idempotency",
                    "The completed finalization has a different terminal attempt.",
                    context=context,
                    retry="never",
                    effect="none",
                )
        except FrameworkFailure as error:
            raise self._finalization_failure(
                error,
                list(artifact_result.artifacts),
                reservation,
                context,
                effect_occurred=bool(artifact_result.artifacts),
            )

        records_backend = self._backends[
            self._project.storage.generated_records_backend
        ]
        cleanup_eligible = (
            attempt.state == "succeeded"
            and records_backend.durability == "durable"
            and all(
                self._backends[item.artifact.owning_backend].durability == "durable"
                for item in artifact_result.artifacts
            )
        )
        return FinalizedAttemptResult(
            attempt=attempt_ref,
            artifacts=artifact_result.artifacts,
            cleanup_eligible=cleanup_eligible,
            reservation=reservation,
        )

    def recover_sealed_attempt(
        self,
        run: Run,
        work_area: AttemptWorkArea,
        *,
        context: OperationContext,
    ) -> tuple[ExecutionAttempt, FinalizedAttemptResult] | None:
        """Reload and verify a terminal attempt completed before interruption."""
        reservation = self._journal.read(context=context)
        if reservation is None or reservation.state != "completed":
            return None
        reference = reservation.result
        if reference is None or reference.kind != "execution-attempt":
            raise framework_failure(
                "integrity.corrupt-record",
                "The completed finalization does not identify an attempt record.",
                context=context,
                retry="never",
                effect="none",
            )
        attempt = self._records.read(reference, ExecutionAttempt, context=context)
        if (
            not attempt.is_finalized
            or attempt.id != work_area.attempt_id
            or attempt.run != run.exact_ref()
        ):
            raise framework_failure(
                "integrity.corrupt-record",
                "The recovered terminal attempt has the wrong execution scope.",
                context=context,
                retry="never",
                effect="none",
            )
        plan_payload = self._read_optional(work_area.finalization_plan_path, context)
        if plan_payload is None:
            raise framework_failure(
                "integrity.corrupt-record",
                "A completed finalization has no artifact plan.",
                context=context,
                retry="never",
                effect="none",
            )
        plan = self._decode_plan(plan_payload, run, work_area, attempt.state, context)
        artifacts_by_id = {artifact.id: artifact for artifact in attempt.artifacts}
        finalized = []
        for item in plan:
            artifact = artifacts_by_id.get(item.artifact_id)
            if artifact is None:
                raise framework_failure(
                    "integrity.incomplete-inventory",
                    "The recovered attempt is missing a planned artifact.",
                    context=context,
                    retry="never",
                    effect="none",
                    details={"artifact_name": item.name},
                )
            artifact_reference = artifact.exact_ref()
            if (
                self._records.read(artifact_reference, ArtifactRef, context=context)
                != artifact
            ):
                raise framework_failure(
                    "integrity.digest-mismatch",
                    "A recovered attempt artifact changed after finalization.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            self._stores[artifact.owning_backend].verify(artifact, context=context)
            finalized.append(
                FinalizedArtifact(
                    name=item.name,
                    artifact=artifact,
                    record=artifact_reference,
                    owner_is_durable=(
                        self._backends[artifact.owning_backend].durability == "durable"
                    ),
                )
            )
        records_backend = self._backends[
            self._project.storage.generated_records_backend
        ]
        result = FinalizedAttemptResult(
            attempt=reference,
            artifacts=tuple(finalized),
            cleanup_eligible=(
                attempt.state == "succeeded"
                and records_backend.durability == "durable"
                and all(item.owner_is_durable for item in finalized)
            ),
            reservation=reservation,
        )
        return attempt, result

    def _load_or_create_plan(
        self,
        run: Run,
        work_area: AttemptWorkArea,
        *,
        attempt_state: AttemptState,
        context: OperationContext,
        unavailable_output_owners: tuple[str, ...] = (),
    ) -> tuple[_PlanItem, ...]:
        existing = self._read_optional(work_area.finalization_plan_path, context)
        if existing is not None:
            return self._decode_plan(existing, run, work_area, attempt_state, context)

        candidates = []
        for name, source, role, owner in (
            ("stdout", work_area.stdout_path, "stdout", self._role_owners["stdout"]),
            ("stderr", work_area.stderr_path, "stderr", self._role_owners["stderr"]),
        ):
            identity = self._content_identity(source, context)
            candidates.append((name, source, role, owner, identity))
        for output in run.expected_outputs:
            if (
                attempt_state != "succeeded"
                and output.owning_backend in unavailable_output_owners
            ):
                continue
            try:
                identity = self._content_identity(output.path, context)
            except FrameworkFailure as error:
                store = self._stores[output.owning_backend]
                bound_identity = getattr(store, "bound_identity", None)
                if error.code != "reference.not-found" or bound_identity is None:
                    if (
                        error.code == "reference.not-found"
                        and attempt_state != "succeeded"
                    ):
                        continue
                    raise
                identity = bound_identity(output.path, context=context)
            candidates.append(
                (output.id, output.path, "output", output.owning_backend, identity)
            )
        plan = tuple(
            _PlanItem(
                name=name,
                source=source,
                artifact_id=str(self._uuid_factory()),
                media_type=(
                    "application/octet-stream"
                    if role in {"stdout", "stderr"}
                    else _media_type(source)
                ),
                role=role,
                owning_backend=owner,
                content_digest=identity.digest,
                size_bytes=identity.size_bytes,
            )
            for name, source, role, owner, identity in candidates
        )
        self._validate_plan(plan, run, work_area, attempt_state)
        payload = self._encode_plan(plan, run, work_area, attempt_state)
        capability = self._resolver.authorize(
            work_area.finalization_plan_path,
            "generated-state",
            expected_kind="file",
            context=context,
        )
        self._resolver.atomic_create(capability, payload, context=context)
        return plan

    def _encode_plan(
        self,
        plan: tuple[_PlanItem, ...],
        run: Run,
        work_area: AttemptWorkArea,
        attempt_state: AttemptState,
    ) -> bytes:
        return canonical_bytes(
            {
                "schema_version": 1,
                "run": run.exact_ref(),
                "attempt_id": work_area.attempt_id,
                "attempt_state": attempt_state,
                "items": [
                    {
                        "name": item.name,
                        "source": item.source,
                        "artifact_id": item.artifact_id,
                        "media_type": item.media_type,
                        "role": item.role,
                        "owning_backend": item.owning_backend,
                        "content_digest": item.content_digest,
                        "size_bytes": item.size_bytes,
                    }
                    for item in plan
                ],
            }
        )

    def _decode_plan(
        self,
        payload: bytes,
        run: Run,
        work_area: AttemptWorkArea,
        attempt_state: AttemptState,
        context: OperationContext,
    ) -> tuple[_PlanItem, ...]:
        try:
            value = json.loads(payload)
            if set(value) != {
                "schema_version",
                "run",
                "attempt_id",
                "attempt_state",
                "items",
            }:
                raise ValueError("unexpected fields")
            if (
                value["schema_version"] != 1
                or RecordRef.model_validate(value["run"]) != run.exact_ref()
                or value["attempt_id"] != work_area.attempt_id
                or value["attempt_state"] != attempt_state
            ):
                raise ValueError("plan scope changed")
            plan = tuple(_PlanItem(**item) for item in value["items"])
            if self._encode_plan(plan, run, work_area, attempt_state) != payload:
                raise ValueError("plan is not canonical or has invalid fields")
            for item in plan:
                _UUID_ADAPTER.validate_python(item.artifact_id)
                if item.owning_backend not in self._stores:
                    raise ValueError("unknown artifact owner")
            self._validate_plan(plan, run, work_area, attempt_state)
            return plan
        except (KeyError, TypeError, ValueError, ValidationError) as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The active artifact finalization plan is invalid.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": work_area.finalization_plan_path},
            ) from error

    def _preflight_backends(self, run: Run, context: OperationContext) -> None:
        selected = {
            self._role_owners["stdout"],
            self._role_owners["stderr"],
            *(output.owning_backend for output in run.expected_outputs),
        }
        unavailable = sorted(selected - self._stores.keys())
        mismatched = sorted(
            owner
            for owner in selected & self._stores.keys()
            if self._stores[owner].owner_id != owner
        )
        if unavailable or mismatched:
            raise framework_failure(
                "capability.unsupported",
                "A selected artifact owner has no matching local store.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "unavailable_owners": ",".join(unavailable),
                    "mismatched_owners": ",".join(mismatched),
                },
            )

    def _validate_scope(
        self, run: Run, work_area: AttemptWorkArea, context: OperationContext
    ) -> None:
        try:
            _UUID_ADAPTER.validate_python(work_area.attempt_id)
        except ValidationError as error:
            raise framework_failure(
                "input.invalid",
                "The attempt work area has an invalid generated identifier.",
                context=context,
                retry="never",
                effect="none",
            ) from error
        if (
            run.project_spec != specification_ref(self._project)
            or work_area.project_uid != self._project.project_uid
            or work_area.run_id != run.id
            or work_area
            != _work_area(self._project, work_area.run_id, work_area.attempt_id)
        ):
            raise framework_failure(
                "reference.stale",
                "The Run, Project, and attempt work area do not share one scope.",
                context=context,
                retry="never",
                effect="none",
            )
        descriptor = self._read_optional(work_area.descriptor_path, context)
        if descriptor is None:
            raise framework_failure(
                "state.not-ready",
                "The attempt work area has no verified ownership descriptor.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )
        if descriptor != _workspace_descriptor(work_area):
            raise framework_failure(
                "integrity.corrupt-record",
                "The attempt work-area ownership descriptor is invalid.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )
        directory = self._resolver.authorize(
            work_area.logical_path,
            "read",
            expected_kind="directory",
            context=context,
        )
        identity = directory.entry_identity
        if identity is None or identity.permissions & ~0o700:
            raise framework_failure(
                "state.precondition-failed",
                "The attempt work area does not have private permissions.",
                context=context,
                retry="after-change",
                effect="none",
                details={"logical_path": work_area.logical_path},
            )

    def _content_identity(
        self, logical_path: str, context: OperationContext
    ) -> FileContentIdentity:
        capability = self._resolver.authorize(
            logical_path,
            "hash",
            expected_kind="file",
            context=context,
        )
        return self._resolver.hash_file(capability, context=context)

    def _validate_plan(
        self,
        plan: tuple[_PlanItem, ...],
        run: Run,
        work_area: AttemptWorkArea,
        attempt_state: AttemptState,
    ) -> None:
        declared = {
            "stdout": (
                work_area.stdout_path,
                "stdout",
                self._role_owners["stdout"],
            ),
            "stderr": (
                work_area.stderr_path,
                "stderr",
                self._role_owners["stderr"],
            ),
            **{
                output.id: (output.path, "output", output.owning_backend)
                for output in run.expected_outputs
            },
        }
        names = tuple(item.name for item in plan)
        if len(names) != len(set(names)) or names[:2] != ("stdout", "stderr"):
            raise ValueError(
                "artifact plan names are missing, duplicated, or reordered"
            )
        declared_output_order = tuple(output.id for output in run.expected_outputs)
        if tuple(name for name in declared_output_order if name in names) != names[2:]:
            raise ValueError("artifact plan outputs do not preserve declaration order")
        if attempt_state == "succeeded" and names[2:] != declared_output_order:
            raise ValueError("a successful attempt plan must contain every output")
        if len({item.artifact_id for item in plan}) != len(plan):
            raise ValueError("artifact plan identifiers must be unique")
        for item in plan:
            if item.name not in declared:
                raise ValueError("artifact plan contains an undeclared file")
            if (item.source, item.role, item.owning_backend) != declared[item.name]:
                raise ValueError("artifact plan metadata contradicts its declaration")
            if item.media_type != (
                "application/octet-stream"
                if item.role in {"stdout", "stderr"}
                else _media_type(item.source)
            ):
                raise ValueError("artifact plan media type is not deterministic")
            if (
                _DIGEST_ADAPTER.validate_python(item.content_digest)
                != item.content_digest
                or type(item.size_bytes) is not int
                or item.size_bytes < 0
            ):
                raise ValueError("artifact plan content identity is invalid")

    def _read_optional(
        self, logical_path: str, context: OperationContext
    ) -> bytes | None:
        try:
            capability = self._resolver.authorize(
                logical_path,
                "read",
                expected_kind="file",
                context=context,
            )
        except FrameworkFailure as error:
            if error.code == "reference.not-found":
                return None
            raise
        return self._resolver.read_bytes(capability, context=context)

    @staticmethod
    def _finalization_failure(
        error: FrameworkFailure,
        finalized: list[FinalizedArtifact],
        reservation: IdempotencyReservation,
        context: OperationContext,
        *,
        effect_occurred: bool = False,
    ) -> FrameworkFailure:
        prior_effect = error.error.error.effect
        effect = (
            "partial"
            if effect_occurred or finalized or prior_effect in {"partial", "complete"}
            else prior_effect
        )
        return framework_failure(
            "storage.finalization-failed",
            "Artifact or attempt finalization did not complete; recovery state remains.",
            context=context,
            retry="unknown" if effect != "none" else "after-change",
            effect=effect,
            details={
                "cause_code": error.code,
                "finalized_artifacts": len(finalized),
                "recovery_handle": reservation.recovery_handle,
            },
        )


def _media_type(logical_path: str) -> str:
    return _MEDIA_TYPES.get(
        PurePosixPath(logical_path).suffix.lower(), "application/octet-stream"
    )


def _work_area(project: ProjectSpec, run_id: str, attempt_id: str) -> AttemptWorkArea:
    logical_path = (
        f"{project.paths.generated_state_root}/attempts/"
        f"{project.project_uid}/{run_id}/{attempt_id}"
    )
    return AttemptWorkArea(
        project_uid=project.project_uid,
        run_id=run_id,
        attempt_id=attempt_id,
        logical_path=logical_path,
        stdout_path=f"{logical_path}/stdout.bin",
        stderr_path=f"{logical_path}/stderr.bin",
        descriptor_path=f"{logical_path}/workspace.json",
        finalization_plan_path=f"{logical_path}/artifact-finalization.json",
    )


def _workspace_descriptor(work_area: AttemptWorkArea) -> bytes:
    return canonical_bytes(
        {
            "schema_version": 1,
            "project_uid": work_area.project_uid,
            "run_id": work_area.run_id,
            "attempt_id": work_area.attempt_id,
            "logical_path": work_area.logical_path,
        }
    )


__all__ = [
    "ArtifactFinalizationResult",
    "ArtifactFinalizationService",
    "AttemptLogStreams",
    "AttemptWorkArea",
    "AttemptWorkspaceManager",
    "FinalizedArtifact",
    "FinalizedAttemptResult",
]

"""Filesystem implementations of the persistence and recovery ports."""

from __future__ import annotations

import errno
import hashlib
import json
import re
import stat
import tomllib
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.domain import (
    EffectState,
    ExperimentSpec,
    ProjectSpec,
    QualifiedSHA256,
    RecordRef,
    Run,
    RunLifecycleEvent,
    SpecificationRef,
    StudySpec,
    canonical_bytes,
    project_run_state,
    record_ref,
    specification_ref,
)
from agentic_researcher.domain.versions import ExperimentSpecV2, RunV2, StudySpecV2
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.repositories import (
    AttemptOrdinalReservation,
    IdempotencyReservation,
)

RecordT = TypeVar("RecordT", bound=BaseModel)
EventT = TypeVar("EventT", bound=BaseModel)
HistoryValidator = Callable[[tuple[EventT, ...]], object]
FaultInjector = Callable[[str, Path], None]

_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_STEP = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+){0,7}$")
_MAX_COMPLETED_STEPS = 64
_MAX_STEP_PAYLOAD_BYTES = 262_144
_DIGEST_ADAPTER = TypeAdapter(QualifiedSHA256)


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number {value!r} is not allowed")


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON member {key!r}")
        result[key] = value
    return result


def _strict_json(payload: bytes) -> Any:
    return json.loads(
        payload,
        object_pairs_hook=_reject_duplicate_pairs,
        parse_constant=_reject_constant,
    )


def _component(value: str, label: str) -> str:
    if not _SAFE_COMPONENT.fullmatch(value):
        raise ValueError(f"{label} is not a safe filesystem component")
    return value


def _state_key(context: OperationContext) -> str:
    if context.idempotency_key is None:
        raise ValueError("the operation requires an idempotency key")
    source = f"{context.operation}\0{context.idempotency_key}".encode()
    return hashlib.sha256(source).hexdigest()


def _storage_failure(
    error: OSError,
    *,
    context: OperationContext,
    message: str,
    effect: EffectState,
) -> FrameworkFailure:
    code = (
        "storage.quota-exceeded"
        if error.errno == errno.ENOSPC
        else "storage.write-failed"
    )
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change",
        effect=effect,
        details={"errno": error.errno or 0},
    )


def _corrupt(
    message: str, *, context: OperationContext, details: dict[str, str] | None = None
) -> FrameworkFailure:
    return framework_failure(
        "integrity.corrupt-record",
        message,
        context=context,
        retry="never",
        effect="none",
        details=details,
    )


class FileRecordRepository(Generic[RecordT]):
    """Exclusive, canonical storage for immutable generated records."""

    def __init__(
        self,
        root: Path,
        active_root: Path,
        *,
        fault_injector: FaultInjector | None = None,
    ) -> None:
        self._root = root
        self._lock_root = active_root / "locks"
        self._files = RootedFiles(root)
        self._lock_files = RootedFiles(self._lock_root)
        self._fault_injector = fault_injector

    def create(self, record: RecordT, *, context: OperationContext) -> RecordRef:
        reference = record_ref(record)
        path = self._record_path(reference)
        lock = self._lock_root / f"record-{reference.kind}-{reference.id}.lock"
        payload = (
            record.model_dump_json().encode()
            if isinstance(record, RunV2)
            else canonical_bytes(record)
        )
        published = False
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                relative = path.relative_to(self._root)
                if self._files.exists(relative, context=context):
                    return self._resolve_existing(path, payload, reference, context)
                try:
                    self._files.publish(
                        relative,
                        payload,
                        context=context,
                        after_temp=lambda temporary: self._inject(
                            "after-temp-sync", temporary
                        ),
                    )
                except FileExistsError:
                    return self._resolve_existing(path, payload, reference, context)
                published = True
                self._inject("after-publish", path)
                actual = self._files.read_bytes(relative, context=context)
                if actual != payload:
                    raise framework_failure(
                        "integrity.digest-mismatch",
                        "The immutable record did not match its canonical bytes after publication.",
                        context=context,
                        retry="unknown",
                        effect="partial",
                        details={
                            "record_kind": reference.kind,
                            "record_id": reference.id,
                        },
                    )
                return reference
        except FrameworkFailure:
            raise
        except OSError as error:
            try:
                effect: EffectState = (
                    "complete"
                    if self._files.read_bytes(
                        path.relative_to(self._root), context=context
                    )
                    == payload
                    else "none"
                )
                if published and effect == "none":
                    effect = "partial"
            except OSError:
                effect = "unknown" if published else "none"
            raise _storage_failure(
                error,
                context=context,
                message="The immutable record could not be published.",
                effect=effect,
            ) from error

    def read(
        self,
        reference: RecordRef,
        model_type: type[RecordT],
        *,
        context: OperationContext,
    ) -> RecordT:
        path = self._record_path(reference)
        try:
            payload = self._files.read_bytes(
                path.relative_to(self._root), context=context
            )
        except FileNotFoundError as error:
            raise framework_failure(
                "reference.not-found",
                "The requested immutable record does not exist.",
                context=context,
                retry="after-change",
                effect="none",
                details={"record_kind": reference.kind, "record_id": reference.id},
            ) from error
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The immutable record could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        try:
            data = _strict_json(payload)
            if model_type is Run and reference.schema_version == 2:
                model_type = RunV2
            record = model_type.model_validate(data)
            actual = record_ref(record)
        except (ValidationError, ValueError, TypeError) as error:
            raise _corrupt(
                "The immutable record is not a valid typed record.",
                context=context,
                details={"record_kind": reference.kind, "record_id": reference.id},
            ) from error
        if actual != reference:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The immutable record does not match the requested exact reference.",
                context=context,
                retry="never",
                effect="none",
                details={
                    "expected_digest": reference.digest,
                    "actual_digest": actual.digest,
                },
            )
        return record

    def _resolve_existing(
        self,
        path: Path,
        payload: bytes,
        reference: RecordRef,
        context: OperationContext,
    ) -> RecordRef:
        try:
            existing = self._files.read_bytes(
                path.relative_to(self._root), context=context
            )
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "An existing immutable record could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        if existing == payload:
            return reference
        raise framework_failure(
            "conflict.already-exists",
            "A different immutable record already uses this record identity.",
            context=context,
            retry="never",
            effect="none",
            details={"record_kind": reference.kind, "record_id": reference.id},
        )

    def _record_path(self, reference: RecordRef) -> Path:
        return (
            self._root
            / _component(reference.kind, "record kind")
            / f"{_component(reference.id, 'record id')}.json"
        )

    def _inject(self, stage: str, path: Path) -> None:
        if self._fault_injector is not None:
            self._fault_injector(stage, path)


class FileEvidenceQueryRepository:
    """Read-only verified record inventory and Run lifecycle queries."""

    def __init__(self, records_root: Path, operations_root: Path) -> None:
        self._records_root = records_root
        self._records = RootedFiles(records_root)
        self._operations = RootedFiles(operations_root)

    def find(
        self,
        kind: str,
        model_type: type[RecordT],
        *,
        record_id: str | None = None,
        context: OperationContext,
    ) -> tuple[tuple[RecordRef, RecordT], ...]:
        safe_kind = _component(kind, "record kind")
        safe_id = None if record_id is None else _component(record_id, "record id")
        namespace = self._records_root / safe_kind
        try:
            if safe_id is not None:
                paths = (namespace / f"{safe_id}.json",)
            elif not namespace.exists():
                paths = ()
            else:
                paths = tuple(sorted(namespace.iterdir(), key=lambda item: item.name))
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The immutable record inventory could not be inspected.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error

        results: list[tuple[RecordRef, RecordT]] = []
        for path in paths:
            try:
                status = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(status.st_mode) or not stat.S_ISREG(status.st_mode):
                raise framework_failure(
                    "integrity.corrupt-record",
                    "The immutable record inventory contains an unsafe entry.",
                    context=context,
                    retry="never",
                    effect="none",
                    details={"record_kind": safe_kind},
                )
            if path.suffix != ".json":
                continue
            relative = Path(safe_kind, path.name)
            try:
                payload = self._records.read_bytes(relative, context=context)
                data = _strict_json(payload)
                selected_type = model_type
                if model_type is Run and data.get("schema_version") == 2:
                    selected_type = RunV2
                record = selected_type.model_validate(data)
                reference = record_ref(record)
            except FrameworkFailure:
                raise
            except (ValidationError, ValueError, TypeError) as error:
                raise _corrupt(
                    "The immutable record inventory contains an invalid record.",
                    context=context,
                    details={"record_kind": safe_kind, "record_id": path.stem},
                ) from error
            if reference.kind != safe_kind or reference.id != path.stem:
                raise _corrupt(
                    "The immutable record path does not match its typed identity.",
                    context=context,
                    details={"record_kind": safe_kind, "record_id": path.stem},
                )
            results.append((reference, record))
        return tuple(results)

    def read(
        self, run_id: str, *, context: OperationContext
    ) -> tuple[RunLifecycleEvent, ...]:
        safe_id = _component(run_id, "run id")
        relative = Path("journals", "runs", f"{safe_id}.jsonl")
        try:
            if not self._operations.exists(relative, context=context):
                return ()
            payload = self._operations.read_bytes(relative, context=context)
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The Run lifecycle could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        if payload and not payload.endswith(b"\n"):
            raise _corrupt(
                "The Run lifecycle ends with an incomplete event.", context=context
            )
        try:
            events = tuple(
                RunLifecycleEvent.model_validate(_strict_json(line))
                for line in payload.splitlines()
            )
            if events:
                project_run_state(events)
            return events
        except (ValidationError, ValueError, TypeError) as error:
            raise _corrupt(
                "The Run lifecycle contains an invalid event.", context=context
            ) from error


class FileSpecificationRepository:
    """Exact lookup of specifications in the conventional Project layout."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root
        self._files = RootedFiles(project_root)

    def read(
        self, reference: SpecificationRef, *, context: OperationContext
    ) -> ProjectSpec | StudySpec | ExperimentSpec:
        if reference.kind == "project":
            path = self._root / "project.toml"
            model_type: type[ProjectSpec | StudySpec | ExperimentSpec] = ProjectSpec
        elif reference.kind == "study":
            path = (
                self._root
                / "research"
                / "studies"
                / _component(reference.study_id, "study id")
                / "study.toml"
            )
            model_type = StudySpec
        else:
            path = (
                self._root
                / "research"
                / "studies"
                / _component(reference.study_id, "study id")
                / "experiments"
                / f"{_component(reference.experiment_id, 'experiment id')}.toml"
            )
            model_type = ExperimentSpec
        try:
            if reference.schema_version == 2:
                model_type = (
                    StudySpecV2 if reference.kind == "study" else ExperimentSpecV2
                )
            value = model_type.model_validate(
                tomllib.loads(
                    self._files.read_bytes(
                        path.relative_to(self._root), context=context
                    ).decode("utf-8")
                )
            )
            actual = (
                specification_ref(value)
                if reference.kind == "project"
                else specification_ref(value, project_uid=reference.project_uid)
            )
        except FileNotFoundError as error:
            raise framework_failure(
                "reference.not-found",
                "The requested specification does not exist.",
                context=context,
                retry="after-change",
                effect="none",
                details={"specification_kind": reference.kind},
            ) from error
        except (UnicodeDecodeError, tomllib.TOMLDecodeError, ValidationError) as error:
            raise _corrupt(
                "The requested specification is not valid UTF-8 TOML for its type.",
                context=context,
                details={"specification_kind": reference.kind},
            ) from error
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The requested specification could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error
        if actual != reference:
            raise framework_failure(
                "reference.stale",
                "The specification no longer matches the requested exact reference.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "expected_digest": reference.digest,
                    "actual_digest": actual.digest,
                },
            )
        return value


class FileLifecycleJournal(Generic[EventT]):
    """Locked JSONL lifecycle history with interrupted-tail recovery."""

    def __init__(
        self,
        active_root: Path,
        name: str,
        event_type: type[EventT],
        validator: HistoryValidator[EventT],
    ) -> None:
        self._root = active_root / "journals" / _component(name, "journal name")
        self._locks = active_root / "locks"
        self._files = RootedFiles(self._root)
        self._lock_files = RootedFiles(self._locks)
        self._event_type = event_type
        self._validator = validator

    def append(
        self, stream_id: str, event: EventT, *, context: OperationContext
    ) -> tuple[EventT, ...]:
        path, lock = self._paths(stream_id)
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                history = self._load(path, context=context, recover_tail=True)
                existing = next(
                    (
                        item
                        for item in history
                        if item.idempotency_key == event.idempotency_key
                    ),
                    None,
                )
                if existing is not None:
                    if existing == event:
                        return history
                    raise framework_failure(
                        "conflict.idempotency",
                        "The lifecycle idempotency key identifies a different event.",
                        context=context,
                        retry="never",
                        effect="none",
                    )
                candidate = history + (event,)
                try:
                    self._validator(candidate)
                except ValueError as error:
                    raise framework_failure(
                        "state.invalid-transition",
                        f"The lifecycle event is not valid: {error}",
                        context=context,
                        retry="never",
                        effect="none",
                    ) from error
                self._files.append(
                    Path(path.name), canonical_bytes(event) + b"\n", context=context
                )
                return candidate
        except FrameworkFailure:
            raise
        except OSError as error:
            raise _storage_failure(
                error,
                context=context,
                message="The lifecycle event could not be appended.",
                effect="unknown",
            ) from error

    def read(self, stream_id: str, *, context: OperationContext) -> tuple[EventT, ...]:
        path, lock = self._paths(stream_id)
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                return self._load(path, context=context, recover_tail=False)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The lifecycle journal could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error

    def _load(
        self, path: Path, *, context: OperationContext, recover_tail: bool
    ) -> tuple[EventT, ...]:
        if not self._files.exists(Path(path.name), context=context):
            return ()
        payload = self._files.read_bytes(Path(path.name), context=context)
        if payload and not payload.endswith(b"\n"):
            if not recover_tail:
                raise _corrupt(
                    "The lifecycle journal ends with an incomplete event.",
                    context=context,
                )
            complete_length = payload.rfind(b"\n") + 1
            self._files.truncate(Path(path.name), complete_length, context=context)
            payload = payload[:complete_length]
        events: list[EventT] = []
        try:
            for line in payload.splitlines():
                events.append(self._event_type.model_validate(_strict_json(line)))
            history = tuple(events)
            if history:
                self._validator(history)
            return history
        except (ValidationError, ValueError) as error:
            raise _corrupt(
                "The lifecycle journal contains an invalid event.", context=context
            ) from error

    def _paths(self, stream_id: str) -> tuple[Path, Path]:
        safe = _component(stream_id, "stream id")
        return (
            self._root / f"{safe}.jsonl",
            self._locks / f"journal-{self._root.name}-{safe}.lock",
        )


class FileAttemptOrdinalRepository:
    """Atomic, restart-safe reservation of per-Run attempt ordinals."""

    def __init__(self, active_root: Path) -> None:
        self._root = active_root / "attempt-ordinals"
        self._locks = active_root / "locks"
        self._files = RootedFiles(self._root)
        self._lock_files = RootedFiles(self._locks)

    def reserve(
        self,
        run_id: str,
        request_digest: QualifiedSHA256,
        *,
        context: OperationContext,
    ) -> AttemptOrdinalReservation:
        safe_run = _component(run_id, "run id")
        request_digest = _DIGEST_ADAPTER.validate_python(request_digest)
        if context.idempotency_key is None:
            raise ValueError("attempt reservation requires an idempotency key")
        path = self._root / f"{safe_run}.json"
        lock = self._locks / f"attempt-ordinal-{safe_run}.lock"
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                state = self._load(path, safe_run, context)
                for item in state["reservations"]:
                    if item["idempotency_key"] == context.idempotency_key:
                        if item["request_digest"] != request_digest:
                            raise framework_failure(
                                "conflict.idempotency",
                                "The attempt idempotency key identifies a different request.",
                                context=context,
                                retry="never",
                                effect="none",
                            )
                        return AttemptOrdinalReservation(**item)
                reservation = AttemptOrdinalReservation(
                    run_id=safe_run,
                    ordinal=state["next_ordinal"],
                    request_digest=request_digest,
                    idempotency_key=context.idempotency_key,
                )
                state["reservations"].append(asdict(reservation))
                state["next_ordinal"] += 1
                self._files.publish(
                    Path(path.name),
                    canonical_bytes(state),
                    context=context,
                    replace=True,
                )
                if (
                    _strict_json(
                        self._files.read_bytes(Path(path.name), context=context)
                    )
                    != state
                ):
                    raise framework_failure(
                        "storage.finalization-failed",
                        "The attempt ordinal reservation failed readback verification.",
                        context=context,
                        retry="unknown",
                        effect="unknown",
                    )
                return reservation
        except FrameworkFailure:
            raise
        except OSError as error:
            raise _storage_failure(
                error,
                context=context,
                message="The attempt ordinal could not be reserved.",
                effect="unknown",
            ) from error

    def _load(
        self, path: Path, run_id: str, context: OperationContext
    ) -> dict[str, Any]:
        if not self._files.exists(Path(path.name), context=context):
            return {
                "schema_version": 1,
                "run_id": run_id,
                "next_ordinal": 1,
                "reservations": [],
            }
        try:
            state = _strict_json(
                self._files.read_bytes(Path(path.name), context=context)
            )
            if set(state) != {
                "schema_version",
                "run_id",
                "next_ordinal",
                "reservations",
            }:
                raise ValueError("unexpected ordinal state fields")
            if (
                state["schema_version"] != 1
                or state["run_id"] != run_id
                or state["next_ordinal"] != len(state["reservations"]) + 1
            ):
                raise ValueError("invalid ordinal state")
            reservations = [
                AttemptOrdinalReservation(
                    run_id=item["run_id"],
                    ordinal=item["ordinal"],
                    request_digest=_DIGEST_ADAPTER.validate_python(
                        item["request_digest"]
                    ),
                    idempotency_key=item["idempotency_key"],
                )
                for item in state["reservations"]
                if set(item)
                == {"run_id", "ordinal", "request_digest", "idempotency_key"}
            ]
            if len(reservations) != len(state["reservations"]):
                raise ValueError("invalid ordinal reservation fields")
            if any(
                item.run_id != run_id
                or not isinstance(item.ordinal, int)
                or item.ordinal < 1
                or not isinstance(item.idempotency_key, str)
                or not item.idempotency_key
                for item in reservations
            ):
                raise ValueError("invalid ordinal reservation")
            keys = [item.idempotency_key for item in reservations]
            if len(keys) != len(set(keys)):
                raise ValueError("duplicate ordinal reservation key")
            ordinals = [item.ordinal for item in reservations]
            if ordinals != list(range(1, state["next_ordinal"])):
                raise ValueError("non-contiguous ordinal state")
            return state
        except (KeyError, TypeError, ValueError, ValidationError) as error:
            raise _corrupt(
                "The attempt ordinal state is invalid.", context=context
            ) from error


class FileIdempotencyRepository:
    """Bounded JSON descriptors for retry and reconciliation."""

    def __init__(
        self, active_root: Path, *, state_directory: str = "idempotency"
    ) -> None:
        self._root = active_root / _component(state_directory, "state directory")
        self._locks = active_root / "locks"
        self._files = RootedFiles(self._root)
        self._lock_files = RootedFiles(self._locks)

    @contextmanager
    def hold(self, *, context: OperationContext) -> Iterator[None]:
        """Own one delivery until completion/interruption; crash releases the lock."""
        key = _state_key(context)
        with ExitStack() as stack:
            try:
                stack.enter_context(
                    self._lock_files.lock(
                        Path(f"delivery-{key}.lock"), context=context, blocking=False
                    )
                )
            except OSError as error:
                raise _storage_failure(
                    error,
                    context=context,
                    message="Delivery ownership could not be acquired.",
                    effect="none",
                ) from error
            # Do not misclassify an error raised by the owned operation as an
            # acquisition failure or discard its aggregate effect information.
            yield

    def reserve(
        self,
        request_digest: QualifiedSHA256,
        *,
        context: OperationContext,
    ) -> IdempotencyReservation:
        request_digest = _DIGEST_ADAPTER.validate_python(request_digest)
        path, lock, key = self._paths(context)
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                current = self._read_path(path, context)
                if current is not None:
                    if current.request_digest != request_digest:
                        raise framework_failure(
                            "conflict.idempotency",
                            "The idempotency key identifies a different request.",
                            context=context,
                            retry="never",
                            effect="none",
                        )
                    return current
                reservation = IdempotencyReservation(
                    operation=context.operation,
                    key=context.idempotency_key or "",
                    request_digest=request_digest,
                    state="in-progress",
                    recovery_handle=f"reconcile:{key}",
                )
                self._store(path, reservation, context)
                return reservation
        except FrameworkFailure:
            raise
        except OSError as error:
            raise _storage_failure(
                error,
                context=context,
                message="The idempotency reservation could not be stored.",
                effect="unknown",
            ) from error

    def record_step(
        self,
        reservation: IdempotencyReservation,
        step: str,
        *,
        payload: str | None = None,
        context: OperationContext,
    ) -> IdempotencyReservation:
        try:
            return self._record_step(
                reservation, step, payload=payload, context=context
            )
        except FrameworkFailure:
            raise
        except OSError as error:
            raise _storage_failure(
                error,
                context=context,
                message="The operation checkpoint could not be stored.",
                effect="unknown",
            ) from error

    def _record_step(
        self,
        reservation: IdempotencyReservation,
        step: str,
        *,
        payload: str | None,
        context: OperationContext,
    ) -> IdempotencyReservation:
        if not _SAFE_STEP.fullmatch(step):
            raise ValueError("finalization step must be a stable dotted name")
        if (
            payload is not None
            and len(payload.encode("utf-8")) > _MAX_STEP_PAYLOAD_BYTES
        ):
            raise ValueError("checkpoint payload exceeds the bounded descriptor limit")
        path, lock, _ = self._paths(context)
        with self._lock_files.lock(Path(lock.name), context=context):
            current = self._require_current(path, reservation, context)
            if step in current.completed_steps:
                if current.payload_for(step) != payload:
                    raise framework_failure(
                        "conflict.idempotency",
                        "The checkpoint step identifies a different payload.",
                        context=context,
                        retry="never",
                        effect="none",
                    )
                return current
            if current.state == "completed":
                raise framework_failure(
                    "state.invalid-transition",
                    "A completed idempotency reservation cannot gain another step.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            if len(current.completed_steps) >= _MAX_COMPLETED_STEPS:
                raise framework_failure(
                    "policy.limit-exceeded",
                    "The bounded finalization descriptor has reached its step limit.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            updated = replace(
                current,
                completed_steps=current.completed_steps + (step,),
                step_payloads=current.step_payloads + (payload,),
                revision=current.revision + 1,
            )
            self._store(path, updated, context)
            return updated

    def complete(
        self,
        reservation: IdempotencyReservation,
        result: RecordRef,
        *,
        context: OperationContext,
    ) -> IdempotencyReservation:
        try:
            return self._complete(reservation, result, context=context)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise _storage_failure(
                error,
                context=context,
                message="The completed operation result could not be stored.",
                effect="unknown",
            ) from error

    def _complete(
        self,
        reservation: IdempotencyReservation,
        result: RecordRef,
        *,
        context: OperationContext,
    ) -> IdempotencyReservation:
        path, lock, _ = self._paths(context)
        with self._lock_files.lock(Path(lock.name), context=context):
            current = self._require_current(path, reservation, context)
            if current.state == "completed":
                if current.result == result:
                    return current
                raise framework_failure(
                    "conflict.idempotency",
                    "The completed idempotency reservation has a different result.",
                    context=context,
                    retry="never",
                    effect="none",
                )
            updated = replace(
                current,
                state="completed",
                result=result,
                revision=current.revision + 1,
            )
            self._store(path, updated, context)
            return updated

    def read(self, *, context: OperationContext) -> IdempotencyReservation | None:
        path, lock, _ = self._paths(context)
        try:
            with self._lock_files.lock(Path(lock.name), context=context):
                return self._read_path(path, context)
        except FrameworkFailure:
            raise
        except OSError as error:
            raise framework_failure(
                "storage.unavailable",
                "The idempotency reservation could not be read.",
                context=context,
                retry="after-change",
                effect="none",
                details={"errno": error.errno or 0},
            ) from error

    def _require_current(
        self, path: Path, reservation: IdempotencyReservation, context: OperationContext
    ) -> IdempotencyReservation:
        current = self._read_path(path, context)
        if current is None:
            raise framework_failure(
                "state.precondition-failed",
                "The idempotency reservation does not exist.",
                context=context,
                retry="never",
                effect="none",
            )
        if (
            current.operation != reservation.operation
            or current.key != reservation.key
            or current.request_digest != reservation.request_digest
        ):
            raise framework_failure(
                "conflict.idempotency",
                "The supplied reservation does not identify the stored operation.",
                context=context,
                retry="never",
                effect="none",
            )
        return current

    def _read_path(
        self, path: Path, context: OperationContext
    ) -> IdempotencyReservation | None:
        if not self._files.exists(Path(path.name), context=context):
            return None
        try:
            value = _strict_json(
                self._files.read_bytes(Path(path.name), context=context)
            )
            if set(value) != {
                "operation",
                "key",
                "request_digest",
                "state",
                "recovery_handle",
                "completed_steps",
                "step_payloads",
                "result",
                "revision",
            }:
                raise ValueError("unexpected reservation fields")
            result = (
                RecordRef.model_validate(value["result"])
                if value["result"] is not None
                else None
            )
            reservation = IdempotencyReservation(
                operation=value["operation"],
                key=value["key"],
                request_digest=_DIGEST_ADAPTER.validate_python(value["request_digest"]),
                state=value["state"],
                recovery_handle=value["recovery_handle"],
                completed_steps=tuple(value["completed_steps"]),
                step_payloads=tuple(value["step_payloads"]),
                result=result,
                revision=value["revision"],
            )
            expected_revision = (
                1
                + len(reservation.completed_steps)
                + (1 if reservation.state == "completed" else 0)
            )
            if (
                reservation.operation != context.operation
                or reservation.key != context.idempotency_key
                or reservation.state not in {"in-progress", "completed"}
                or not isinstance(reservation.revision, int)
                or isinstance(reservation.revision, bool)
                or reservation.revision < 1
                or reservation.revision != expected_revision
                or len(reservation.completed_steps) > _MAX_COMPLETED_STEPS
                or len(reservation.completed_steps)
                != len(set(reservation.completed_steps))
                or len(reservation.step_payloads) != len(reservation.completed_steps)
                or any(
                    not _SAFE_STEP.fullmatch(step)
                    for step in reservation.completed_steps
                )
                or any(
                    payload is not None
                    and (
                        not isinstance(payload, str)
                        or len(payload.encode("utf-8")) > _MAX_STEP_PAYLOAD_BYTES
                    )
                    for payload in reservation.step_payloads
                )
                or (reservation.state == "completed")
                != (reservation.result is not None)
            ):
                raise ValueError("invalid bounded reservation")
            return reservation
        except (KeyError, TypeError, ValueError, ValidationError) as error:
            raise _corrupt(
                "The idempotency reservation is invalid.", context=context
            ) from error

    def _store(
        self, path: Path, reservation: IdempotencyReservation, context: OperationContext
    ) -> None:
        value = {
            **asdict(reservation),
            "completed_steps": list(reservation.completed_steps),
            "step_payloads": list(reservation.step_payloads),
            "result": reservation.result.model_dump(mode="json")
            if reservation.result
            else None,
        }
        self._files.publish(
            Path(path.name), canonical_bytes(value), context=context, replace=True
        )
        if self._read_path(path, context) != reservation:
            raise framework_failure(
                "storage.finalization-failed",
                "The operation descriptor failed readback verification.",
                context=context,
                retry="unknown",
                effect="unknown",
            )

    def _paths(self, context: OperationContext) -> tuple[Path, Path, str]:
        key = _state_key(context)
        return self._root / f"{key}.json", self._locks / f"operation-{key}.lock", key


class FileFinalizationJournal(FileIdempotencyRepository):
    """Operation descriptors isolated under the active finalization namespace."""

    def __init__(self, active_root: Path) -> None:
        super().__init__(active_root, state_directory="finalization")


__all__ = [
    "FileAttemptOrdinalRepository",
    "FileFinalizationJournal",
    "FileIdempotencyRepository",
    "FileLifecycleJournal",
    "FileRecordRepository",
    "FileSpecificationRepository",
]

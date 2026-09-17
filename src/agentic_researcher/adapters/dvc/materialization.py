"""Recoverable, exact-byte local-cache/local-remote file restoration."""

from __future__ import annotations

import errno
import json
import re
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path, PurePosixPath

from agentic_researcher.adapters.dvc.admission import DvcAdmissionReport
from agentic_researcher.adapters.dvc.artifacts import _evidence, _failure
from agentic_researcher.adapters.dvc.commands import DvcCommandFactory
from agentic_researcher.adapters.dvc.data import (
    file_objects,
    read_local_remote_object,
    storage_config,
    verify_payload,
)
from agentic_researcher.adapters.dvc.git import GitInspectionRunner
from agentic_researcher.adapters.dvc.parameters import (
    DvcProjectionError,
    decode_yaml_projection,
    parameter_path,
    parse_stage_target,
)
from agentic_researcher.adapters.dvc.repository import (
    DvcInspectionLogFactory,
    DvcRepositoryInspector,
    _NeverCancelled,
)
from agentic_researcher.adapters.dvc.runner import DvcCommandRunner
from agentic_researcher.domain import canonical_digest, raw_octets_digest
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcInputMaterializationRequest,
    DvcInputMaterializationResult,
    DvcOperationEvidence,
)
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.paths import PathResolverPort
from agentic_researcher.ports.repositories import FinalizationJournal


class DvcInputMaterializer(DvcRepositoryInspector):
    """Restore explicit file closures, journaling intent before DVC can write.

    Standalone .dvc pointers and concrete stages with Git-owned source deps and
    standalone pointer deps are supported. Upstream pipeline stages, imports,
    directory objects, implicit remotes and network remotes fail closed.
    Every file DVC can restore must have a caller-supplied SHA-256 expectation.
    """

    def __init__(
        self,
        *,
        resolver: PathResolverPort,
        admission: DvcAdmissionReport,
        logs: DvcInspectionLogFactory,
        journal: FinalizationJournal,
        local_remotes: dict[str, Path] | None = None,
        runner: DvcCommandRunner | None = None,
        git: GitInspectionRunner | None = None,
    ) -> None:
        super().__init__(
            resolver=resolver, admission=admission, logs=logs, runner=runner, git=git
        )
        self._journal = journal
        self._local_remotes = dict(local_remotes or {})

    def _metadata(self, path, pins, context):
        payload = self.read_file(path, context=context)
        pins[path] = raw_octets_digest(payload)
        return payload

    def _closure(self, request, pins, context):
        cwd = PurePosixPath(request.location.working_directory.logical_path)
        root = Path(self.resolver.project_root.physical_root)
        tracked_payload = self._git.run("tracked", cwd=root, context=context)
        pins["git:tracked"] = raw_octets_digest(tracked_payload)
        tracked = tracked_payload.decode("utf-8").split("\x00")
        untracked = (
            self._git.run("untracked", cwd=root, context=context)
            .decode("utf-8")
            .split("\x00")
        )
        if any(
            path.endswith(".dvc")
            or PurePosixPath(path).name in {"dvc.yaml", "dvc.lock"}
            for path in untracked
            if path
        ):
            raise DvcProjectionError("untracked DVC graph metadata is unsupported")
        if request.target.endswith(".dvc"):
            parameter_path(request.target)
            metadata = str(cwd / request.target)
            if metadata not in tracked:
                raise DvcProjectionError("materialization metadata must be Git-owned")
            return file_objects(self._metadata(metadata, pins, context), metadata)
        target = parse_stage_target(request.target)
        self.resolve_stage(request_to_binding(request), context=context)
        pipeline = str(cwd / target.pipeline)
        document = decode_yaml_projection(self._metadata(pipeline, pins, context))
        selected = document["stages"][target.stage]
        lock = str(PurePosixPath(pipeline).with_name("dvc.lock"))
        payload = self._metadata(lock, pins, context)
        objects = list(file_objects(payload, lock, target.stage))
        declared_outputs = []
        for category in ("outs", "metrics", "plots"):
            entries = selected.get(category, [])
            if not isinstance(entries, list):
                raise DvcProjectionError("outputs must be concrete cached file lists")
            for entry in entries:
                if isinstance(entry, str):
                    path = entry
                elif isinstance(entry, dict) and len(entry) == 1:
                    path, options = next(iter(entry.items()))
                    if options not in ({}, {"cache": "true"}):
                        raise DvcProjectionError("unsupported output options")
                else:
                    raise DvcProjectionError("unsupported output declaration")
                parameter_path(path)
                declared_outputs.append(str(PurePosixPath(pipeline).parent / path))
        if len(set(declared_outputs)) != len(declared_outputs) or set(
            declared_outputs
        ) != {obj.path for obj in objects}:
            raise DvcProjectionError("pipeline outputs contradict lock metadata")
        pointers = {}
        if pipeline not in tracked or lock not in tracked:
            raise DvcProjectionError("pipeline and lock metadata must be Git-owned")
        for path in tracked:
            if path.endswith(".dvc"):
                for obj in file_objects(self._metadata(path, pins, context), path):
                    if obj.path in pointers:
                        raise DvcProjectionError("ambiguous pointer-owned input")
                    pointers[obj.path] = obj
        deps = selected.get("deps", [])
        if not isinstance(deps, list) or any(not isinstance(dep, str) for dep in deps):
            raise DvcProjectionError("only concrete file dependencies are supported")
        upstream_paths = set()
        for other_lock in tracked:
            if PurePosixPath(other_lock).name == "dvc.lock":
                other_payload = (
                    payload
                    if other_lock == lock
                    else self._metadata(other_lock, pins, context)
                )
                lock_document = decode_yaml_projection(other_payload)
                for stage in lock_document["stages"]:
                    if other_lock == lock and stage == target.stage:
                        continue
                    if not lock_document["stages"][stage].get("outs"):
                        continue
                    for obj in file_objects(other_payload, other_lock, stage):
                        upstream_paths.add(obj.path)
        for dep in deps:
            parameter_path(dep)
            path = str(PurePosixPath(pipeline).parent / dep)
            if path in upstream_paths:
                raise DvcProjectionError("upstream pipeline stages are unsupported")
            if path in pointers:
                objects.append(pointers[path])
            elif path in tracked:
                pins[path] = self.file_identity(
                    "source-dep", path, context=context
                ).identity.value
            else:
                raise DvcProjectionError(
                    "dependency must be Git-owned or have a standalone pointer"
                )
        if len({obj.path for obj in objects}) != len(objects):
            raise DvcProjectionError("duplicate or overlapping restoration paths")
        return tuple(objects)

    def _config(self, request, pins, context):
        payloads = [self._metadata(".dvc/config", pins, context)]
        try:
            payloads.append(self._metadata(".dvc/config.local", pins, context))
        except FrameworkFailure as error:
            if error.code != "reference.not-found":
                raise
            pins[".dvc/config.local"] = "absent"
        config = storage_config(tuple(payloads))
        if request.remote is None:
            return None
        remote = self._local_remotes.get(request.remote)
        if remote is None:
            raise _failure(
                "policy.denied",
                "Remote restoration requires an explicitly bound local remote.",
                context,
            )
        section = f'remote "{request.remote}"'
        if not config.has_section(section) or not config.has_option(section, "url"):
            raise _failure(
                "reference.not-found", "The selected remote is not configured.", context
            )
        url = config.get(section, "url")
        configured = Path(url)
        if not configured.is_absolute():
            configured = (
                Path(self.resolver.project_root.physical_root) / ".dvc" / configured
            )
        # Never normalize a remote URL into a local path, or silently follow a
        # symlink in the operator-selected remote or its configured spelling.
        if ":" in url or not remote.is_absolute() or ".." in configured.parts:
            raise ValueError("only canonical local-filesystem remotes are supported")
        if configured != remote:
            raise _failure(
                "reference.stale",
                "Configured remote differs from its explicit binding.",
                context,
            )
        for parent in (remote, *remote.parents):
            if parent.is_symlink():
                raise _failure(
                    "input.path-invalid",
                    "Local remote paths cannot contain symlinks.",
                    context,
                )
        if not remote.is_dir():
            raise _failure(
                "reference.not-found", "The bound local remote is unavailable.", context
            )
        return str(remote)

    def _verify_pins(self, pins, context):
        for path, expected in pins.items():
            if path == "git:tracked":
                root = Path(self.resolver.project_root.physical_root)
                actual = raw_octets_digest(
                    self._git.run("tracked", cwd=root, context=context)
                )
                if actual != expected:
                    raise _failure(
                        "reference.stale",
                        "The Git-owned metadata selection changed.",
                        context,
                    )
                untracked = (
                    self._git.run("untracked", cwd=root, context=context)
                    .decode("utf-8")
                    .split("\x00")
                )
                if any(
                    item.endswith(".dvc")
                    or PurePosixPath(item).name in {"dvc.yaml", "dvc.lock"}
                    for item in untracked
                    if item
                ):
                    raise _failure(
                        "reference.stale",
                        "Untracked DVC graph metadata appeared.",
                        context,
                    )
                continue
            try:
                actual = self.file_identity(
                    "pinned", path, context=context
                ).identity.value
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                actual = "absent"
            if actual != expected:
                raise _failure(
                    "reference.stale",
                    "DVC metadata or source changed during restoration.",
                    context,
                )

    def _read_object(self, path, obj, digest, context):
        cap = self.resolver.authorize(
            path, "read", expected_kind="file", context=context
        )
        if cap.entry_identity.size != obj.size_bytes:
            raise _failure(
                "integrity.digest-mismatch",
                "DVC payload size contradicts metadata.",
                context,
            )
        payload = self.resolver.read_bytes(cap, context=context)
        try:
            verify_payload(payload, obj, digest)
        except ValueError as error:
            raise _failure(
                "integrity.digest-mismatch",
                "DVC payload bytes contradict the declared input identity.",
                context,
            ) from error
        return cap

    def materialize_input(
        self, request: DvcInputMaterializationRequest, *, context: OperationContext
    ) -> DvcInputMaterializationResult:
        root = self._location(request.location, context=context)
        if self._git_line("root", root, context=context) != str(root):
            raise _failure(
                "input.path-invalid",
                "Git root differs from the pinned Project root.",
                context,
            )
        if context.idempotency_key is None or context.reconciliation_operation is None:
            raise _failure(
                "input.invalid",
                "Materialization requires retry and reconciliation context.",
                context,
            )
        try:
            if request.target.endswith(".dvc"):
                parameter_path(request.target)
            else:
                parse_stage_target(request.target)
            if (
                request.remote is not None
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", request.remote)
                is None
            ):
                raise ValueError("invalid remote name")
        except ValueError as error:
            raise _failure(
                "input.path-invalid",
                "Materialization operands must be canonical and portable.",
                context,
            ) from error
        pins = {}
        try:
            remote_path = self._config(request, pins, context)
            objects = self._closure(request, pins, context)
        except (ValueError, UnicodeError, DvcProjectionError) as error:
            raise _failure(
                "capability.unsupported",
                "Unsupported file restoration metadata or configuration.",
                context,
            ) from error
        remote_identity = (
            self._remote_identity(remote_path, context) if remote_path else None
        )
        expected = {item.path: item for item in request.expected_artifacts}
        if len(expected) != len(request.expected_artifacts) or set(expected) != {
            obj.path for obj in objects
        }:
            raise _failure(
                "input.invalid",
                "Exact expectations must cover every DVC restoration destination once.",
                context,
            )
        baseline = self._git_line("baseline", root, context=context)
        digest = canonical_digest(
            {
                "contract": "dvc-materialization-v1",
                "repository": str(root),
                "project": request.location.repository.project_spec.model_dump(
                    mode="json"
                ),
                "baseline": baseline,
                "cwd": request.location.working_directory.logical_path,
                "target": request.target,
                "remote": request.remote,
                "remote_path": remote_path,
                "remote_identity": remote_identity,
                "artifacts": [asdict(item) for item in request.expected_artifacts],
                "pins": pins,
            }
        )
        reservation = self._journal.reserve(digest, context=context)
        for obj in objects:
            item = expected[obj.path]
            if item.size_bytes != obj.size_bytes or item.dvc_object_id != obj.object_id:
                raise _failure(
                    "reference.stale",
                    "Declared object identity differs from DVC metadata.",
                    context,
                )
        saved = reservation.payload_for("dvc.materialized")
        if saved is not None:
            result = _decode_result(saved)
            for obj in objects:
                self._read_object(
                    obj.path, obj, expected[obj.path].content_digest, context
                )
                try:
                    self._read_object(
                        obj.cache_path, obj, expected[obj.path].content_digest, context
                    )
                except FrameworkFailure as error:
                    if error.code != "reference.not-found":
                        raise
            self._verify_pins(pins, context)
            return result
        sources = []
        destinations = []
        present = {}
        needs_remote = False
        missing_cache = []
        for obj in objects:
            item = expected[obj.path]
            try:
                self._read_object(obj.cache_path, obj, item.content_digest, context)
                cached = True
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                cached = False
                missing_cache.append(obj)
            try:
                present[obj.path] = self._read_object(
                    obj.path, obj, item.content_digest, context
                )
                source = "workspace"
            except FrameworkFailure as error:
                if error.code != "reference.not-found":
                    raise
                source = "cache" if cached else "remote"
                needs_remote |= not cached
                cap = self.resolver.authorize(
                    obj.path,
                    "write",
                    expected_kind="file",
                    create_parents=True,
                    context=context,
                )
                if cap.entry_identity is not None:
                    raise _failure(
                        "state.path-changed",
                        "Restoration destination appeared during admission.",
                        context,
                    )
                destinations.append(cap)
            sources.append((obj.path, source))
        if needs_remote and remote_path is None:
            raise _failure(
                "reference.not-found",
                "The input is absent from workspace/cache and no local remote was admitted.",
                context,
            )
        if needs_remote:
            # DVC can reject or discard a corrupt fetched object. Verify the
            # explicitly admitted local replica before submission so that this
            # does not get mistaken for an absent object after a failed pull.
            for obj in missing_cache:
                try:
                    payload = read_local_remote_object(Path(remote_path), obj)
                    verify_payload(payload, obj, expected[obj.path].content_digest)
                except FileNotFoundError as error:
                    raise _failure(
                        "reference.not-found",
                        "The exact object is absent from the bound local remote.",
                        context,
                    ) from error
                except OSError as error:
                    code = (
                        "input.path-invalid"
                        if error.errno in {errno.ELOOP, errno.ENOTDIR}
                        else "storage.unavailable"
                    )
                    raise _failure(
                        code,
                        "The local remote object could not be read safely.",
                        context,
                    ) from error
                except ValueError as error:
                    raise _failure(
                        "integrity.digest-mismatch",
                        "The local remote replica contradicts its exact object identity.",
                        context,
                    ) from error
        # Persist the origin before submission so a retry after a partial write
        # does not relabel a fetched object as a workspace/cache hit.
        saved_sources = reservation.payload_for("dvc.sources")
        if saved_sources is not None:
            sources = [tuple(item) for item in json.loads(saved_sources)]
        else:
            reservation = self._journal.record_step(
                reservation, "dvc.sources", payload=json.dumps(sources), context=context
            )
        effect = "none"
        try:
            evidence = _evidence()
            recorded = reservation.payload_for(
                "dvc.command-result"
            ) or reservation.payload_for("dvc.submission")
            if recorded is not None:
                evidence = _decode_evidence(json.loads(recorded))
            if destinations:
                # Refresh capabilities after framework-owned parent/journal
                # creation, then check all metadata and destinations again.
                self._verify_pins(pins, context)
                if self._git_line("baseline", root, context=context) != baseline:
                    raise _failure(
                        "reference.stale",
                        "The Git baseline changed before DVC submission.",
                        context,
                    )
                if (
                    remote_path
                    and self._remote_identity(remote_path, context) != remote_identity
                ):
                    raise _failure(
                        "state.path-changed",
                        "The bound local remote changed before submission.",
                        context,
                    )
                for cap in destinations:
                    self.resolver.revalidate(cap, context=context)
                # --with-deps can touch already-present outputs too. Admit the
                # complete closure, not just the files absent at inspection.
                for obj in objects:
                    if obj.path in present:
                        cap = self.resolver.authorize(
                            obj.path,
                            "write",
                            expected_kind="file",
                            replacement="exact",
                            context=context,
                        )
                        previous = present[obj.path]
                        if cap.entry_identity != previous.entry_identity:
                            raise _failure(
                                "state.path-changed",
                                "An existing payload changed before DVC submission.",
                                context,
                            )
                        destinations.append(cap)
                cwd = self.resolver.authorize(
                    request.location.working_directory.logical_path,
                    "read",
                    expected_kind="directory",
                    context=context,
                )
                command = (
                    DvcCommandFactory.pull(remote=request.remote, target=request.target)
                    if needs_remote
                    else DvcCommandFactory.checkout(request.target)
                )
                if reservation.payload_for("dvc.submission") is None:
                    intent = replace(
                        _evidence(effect="unknown"),
                        argv=(
                            str(self.admission.executable.physical_path),
                            *command.arguments,
                        ),
                        output_version=command.output_contract,
                        reconciliation_required=True,
                    )
                    reservation = self._journal.record_step(
                        reservation,
                        "dvc.submission",
                        payload=json.dumps(_encode_evidence(intent), sort_keys=True),
                        context=context,
                    )
                effect = "partial"
                result = self._runner.run(
                    command,
                    executable=self.admission.executable,
                    admission=self.admission,
                    resolver=self.resolver,
                    working_directory=cwd,
                    logs=self._logs(command),
                    cancellation=_NeverCancelled(),
                    timeout_seconds=30.0,
                    context=context,
                )
                evidence = result.operation_evidence()
                if reservation.payload_for("dvc.command-result") is None:
                    reservation = self._journal.record_step(
                        reservation,
                        "dvc.command-result",
                        payload=json.dumps(_encode_evidence(evidence), sort_keys=True),
                        context=context,
                    )
                self._verify_pins(pins, context)
                if self._git_line("baseline", root, context=context) != baseline:
                    raise _failure(
                        "reference.stale",
                        "The Git baseline changed during DVC restoration.",
                        context,
                    )
                if (
                    remote_path
                    and self._remote_identity(remote_path, context) != remote_identity
                ):
                    raise _failure(
                        "state.path-changed",
                        "The bound local remote changed during restoration.",
                        context,
                    )
                for cap in destinations:
                    post = self.resolver.authorize(
                        cap.logical_path, "read", expected_kind="file", context=context
                    )
                    before_parent, after_parent = (
                        cap.parent_identity,
                        post.parent_identity,
                    )
                    if (
                        before_parent.device,
                        before_parent.inode,
                        before_parent.permissions,
                    ) != (
                        after_parent.device,
                        after_parent.inode,
                        after_parent.permissions,
                    ):
                        raise _failure(
                            "state.path-changed",
                            "DVC replaced a restoration parent.",
                            context,
                        )
                # Hash even nonzero/partial results; corruption is not absence
                # and a successful exit is not proof of correct bytes.
                for obj in objects:
                    self._read_object(
                        obj.path, obj, expected[obj.path].content_digest, context
                    )
                    try:
                        self._read_object(
                            obj.cache_path,
                            obj,
                            expected[obj.path].content_digest,
                            context,
                        )
                    except FrameworkFailure as error:
                        if (
                            error.code != "reference.not-found"
                            or obj.path not in present
                        ):
                            raise
                if result.state != "succeeded":
                    code = {
                        "timed-out": "execution.timeout",
                        "cancelled": "execution.cancelled",
                        "lost": "execution.lost",
                    }.get(result.state, result.error_code or "storage.unavailable")
                    raise _failure(
                        code,
                        "DVC restoration did not complete; preserve diagnostics and reconcile.",
                        context,
                    )
            artifacts = tuple(
                DvcArtifactIdentity(
                    obj.path,
                    obj.object_id,
                    expected[obj.path].content_digest,
                    obj.size_bytes,
                )
                for obj in objects
            )
            origins = {source for _path, source in sources}
            source = (
                "remote"
                if "remote" in origins
                else "cache"
                if "cache" in origins
                else "workspace"
            )
            completed = DvcInputMaterializationResult(
                source, artifacts, evidence, tuple(sources)
            )
            self._journal.record_step(
                reservation,
                "dvc.materialized",
                payload=_encode_result(completed),
                context=context,
            )
            return completed
        except FrameworkFailure as error:
            if effect == "none":
                raise
            details = dict(error.error.error.details)
            details.update(
                stdout_ref=evidence.stdout_ref, stderr_ref=evidence.stderr_ref
            )
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="after-change",
                effect="partial",
                details=details,
            ) from error

    @staticmethod
    def _remote_identity(path, context):
        remote = Path(path)
        for parent in (remote, *remote.parents):
            if parent.is_symlink():
                raise _failure(
                    "input.path-invalid",
                    "Local remote paths cannot contain symlinks.",
                    context,
                )
        try:
            status = remote.stat()
        except OSError as error:
            raise _failure(
                "reference.not-found", "The bound remote is unavailable.", context
            ) from error
        if not remote.is_dir():
            raise _failure(
                "input.path-invalid",
                "The bound local remote is not a directory.",
                context,
            )
        return {"device": status.st_dev, "inode": status.st_ino, "mode": status.st_mode}


def request_to_binding(request):
    from agentic_researcher.ports.dvc import DvcStageBindingRequest

    return DvcStageBindingRequest(request.location, request.target)


def _encode_result(result):
    payload = asdict(result)
    payload["evidence"] = _encode_evidence(result.evidence)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _decode_result(payload):
    data = json.loads(payload)
    return DvcInputMaterializationResult(
        data["source"],
        tuple(DvcArtifactIdentity(**item) for item in data["artifacts"]),
        _decode_evidence(data["evidence"]),
        tuple(tuple(item) for item in data["sources"]),
    )


def _encode_evidence(evidence):
    data = asdict(evidence)
    for field in ("started_at", "finished_at"):
        data[field] = getattr(evidence, field).isoformat()
    return data


def _decode_evidence(evidence):
    evidence["argv"] = tuple(evidence["argv"])
    for field in ("started_at", "finished_at"):
        evidence[field] = datetime.fromisoformat(evidence[field])
    return DvcOperationEvidence(**evidence)

"""File-object projection and DVC artifact-store contracts without DVC."""

import hashlib
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.dvc.artifacts import DvcArtifactStore, _evidence
from agentic_researcher.adapters.dvc.data import (
    file_objects,
    read_local_remote_object,
    storage_config,
)
from agentic_researcher.adapters.dvc.materialization import DvcInputMaterializer
from agentic_researcher.adapters.dvc.parameters import DvcProjectionError
from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.adapters.filesystem.repositories import (
    FileIdempotencyRepository,
)
from agentic_researcher.domain import StorageBackendSpec, raw_octets_digest
from agentic_researcher.ports.artifacts import ArtifactCaptureRequest
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcInputMaterializationRequest,
    DvcRepositoryLocation,
)
from agentic_researcher.ports.errors import FrameworkFailure, framework_failure
from tests.contract.test_dvc_commands import _admission, _context, _executable, _Logs
from tests.unit.test_artifact_finalization import _local_project

PAYLOAD = b"exact scientific bytes\n"
OID = hashlib.md5(PAYLOAD, usedforsecurity=False).hexdigest()
REVISION = "a" * 40
POINTER = f"outs:\n- md5: {OID}\n  size: {len(PAYLOAD)}\n  path: input.json\n".encode()
BACKEND = StorageBackendSpec(
    id="dvc", adapter_id="dvc", uri="dvc://default", durability="durable"
)


class Git:
    def __init__(self, root):
        self.root = root
        self.pointer = POINTER
        self.tracked = b"results/input.json.dvc\x00"

    def run(self, operation, **kwargs):
        if operation == "root":
            return str(self.root).encode() + b"\n"
        if operation == "baseline":
            return REVISION.encode() + b"\n"
        if operation == "revision-type":
            return b"commit\n"
        if operation == "tracked":
            return self.tracked
        if operation == "untracked":
            return b""
        if operation == "revision-file":
            assert kwargs["revision"] == REVISION
            assert kwargs["path"] == "results/input.json.dvc"
            return self.pointer
        raise AssertionError(operation)


def prepare(tmp_path):
    (tmp_path / ".dvc").mkdir()
    (tmp_path / ".dvc/config").write_bytes(b"")
    (tmp_path / "results").mkdir()
    (tmp_path / "results/input.json.dvc").write_bytes(POINTER)
    obj = file_objects(POINTER, "results/input.json.dvc")[0]
    cache = tmp_path / obj.cache_path
    cache.parent.mkdir(parents=True)
    cache.write_bytes(PAYLOAD)
    (tmp_path / "results/input.json").write_bytes(PAYLOAD)
    return obj, cache


def store(tmp_path, resolver):
    return DvcArtifactStore(
        BACKEND,
        resolver,
        revision_oid=REVISION,
        bindings={"results/input.json": ("results/input.json.dvc", None)},
        git=Git(tmp_path),
    )


def capture(owner, resolver):
    source = resolver.authorize(
        "results/input.json", "read", expected_kind="file", context=_context()
    )
    return owner.capture(
        ArtifactCaptureRequest(
            source,
            "00000000-0000-4000-8000-000000000066",
            "application/json",
            "input",
            raw_octets_digest(PAYLOAD),
            len(PAYLOAD),
        ),
        context=_context(),
    )


def test_exact_artifact_reads_cache_not_workspace_and_detects_corruption(tmp_path):
    _obj, cache = prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        owner = store(tmp_path, resolver)
        artifact = capture(owner, resolver)
        assert REVISION in artifact.uri
        (tmp_path / "results/input.json").write_bytes(b"changed workspace")
        assert owner.read_bytes(artifact, context=_context()) == PAYLOAD
        cache.write_bytes(b"corrupt")
        with pytest.raises(FrameworkFailure, match="contradict") as caught:
            owner.verify(artifact, context=_context())
        assert caught.value.code == "integrity.digest-mismatch"


def test_capture_and_artifact_ref_cannot_override_dvc_or_framework_digest(tmp_path):
    prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        owner = store(tmp_path, resolver)
        artifact = capture(owner, resolver)
        wrong = artifact.model_copy(
            update={"content_digest": raw_octets_digest(b"wrong")}
        )
        with pytest.raises(FrameworkFailure) as caught:
            owner.read_bytes(wrong, context=_context())
        assert caught.value.code == "integrity.digest-mismatch"
        owner._git.pointer = POINTER.replace(OID.encode(), b"0" * 32)
        with pytest.raises(FrameworkFailure) as caught:
            capture(owner, resolver)
        assert caught.value.code == "integrity.digest-mismatch"


@pytest.mark.parametrize(
    "payload",
    [
        b"outs: []",
        POINTER + b"deps: [external]\n",
        POINTER.replace(OID.encode(), OID.encode() + b".dir"),
        POINTER.replace(b"input.json", b"../escape"),
        POINTER.replace(b"size:", b"unknown:"),
        b"outs: &a [*a]",
    ],
)
def test_unsupported_metadata_fails_closed(payload):
    with pytest.raises((DvcProjectionError, ValueError)):
        file_objects(payload, "results/input.json.dvc")


@pytest.mark.parametrize(
    "payload",
    [
        b"[cache]\ndir = /tmp/other\n",
        b"[cache]\ntype = symlink\n",
        b"[cache]\ntype = hardlink\n",
        b"[DEFAULT]\ndir = /tmp/other\n",
    ],
)
def test_storage_redirects_and_link_types_are_rejected(payload):
    with pytest.raises(ValueError):
        storage_config((payload,))


def materializer(tmp_path, resolver, runner=None):
    return DvcInputMaterializer(
        resolver=resolver,
        admission=_admission(_executable(tmp_path)),
        logs=lambda _command: _Logs(),
        git=Git(tmp_path),
        runner=runner,
        journal=FileIdempotencyRepository(tmp_path / ".research"),
    )


def request(resolver, obj):
    root = resolver.authorize(
        ".", "read", expected_kind="directory", context=_context()
    )
    return DvcInputMaterializationRequest(
        DvcRepositoryLocation(root, root),
        "results/input.json.dvc",
        expected_artifacts=(
            DvcArtifactIdentity(
                obj.path, obj.object_id, raw_octets_digest(PAYLOAD), obj.size_bytes
            ),
        ),
    )


def test_present_input_is_restart_safe_and_conflicting_key_is_rejected(tmp_path):
    obj, _cache = prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        adapter = materializer(tmp_path, resolver)
        result = adapter.materialize_input(request(resolver, obj), context=_context())
        assert result.source == "workspace"
        assert result.evidence.argv == ()
        assert (
            materializer(tmp_path, resolver).materialize_input(
                request(resolver, obj), context=_context()
            )
            == result
        )
        changed = replace(
            request(resolver, obj),
            expected_artifacts=(
                DvcArtifactIdentity(
                    obj.path,
                    obj.object_id,
                    raw_octets_digest(b"different"),
                    obj.size_bytes,
                ),
            ),
        )
        with pytest.raises(FrameworkFailure) as caught:
            adapter.materialize_input(changed, context=_context())
        assert caught.value.code == "conflict.idempotency"


@pytest.mark.parametrize(
    "fault,code",
    [
        ("workspace", "integrity.digest-mismatch"),
        ("cache", "integrity.digest-mismatch"),
        ("symlink", "policy.path-denied"),
        ("missing", "reference.not-found"),
    ],
)
def test_admission_distinguishes_corruption_absence_and_symlink(tmp_path, fault, code):
    obj, cache = prepare(tmp_path)
    source = tmp_path / obj.path
    if fault == "workspace":
        source.write_bytes(b"wrong")
    elif fault == "cache":
        cache.write_bytes(b"corrupt")
    elif fault == "symlink":
        source.unlink()
        source.symlink_to(cache)
    else:
        source.unlink()
        cache.unlink()
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        with pytest.raises(FrameworkFailure) as caught:
            materializer(tmp_path, resolver).materialize_input(
                request(resolver, obj), context=_context()
            )
        assert caught.value.code == code


@pytest.mark.parametrize(
    "fault,code",
    [
        ("partial", "integrity.digest-mismatch"),
        ("symlink", "policy.path-denied"),
        ("parent", "state.path-changed"),
        ("metadata", "reference.stale"),
    ],
)
def test_post_submission_faults_preserve_partial_effect_and_journal(
    tmp_path, fault, code
):
    obj, cache = prepare(tmp_path)
    (tmp_path / obj.path).unlink()

    class Runner:
        def run(self, command, **kwargs):
            assert command.operation == "checkout"
            source = tmp_path / obj.path
            if fault == "partial":
                source.write_bytes(b"partial")
            elif fault == "symlink":
                source.symlink_to(cache)
            elif fault == "parent":
                (tmp_path / "results").rename(tmp_path / "old-results")
                (tmp_path / "results").mkdir()
                (tmp_path / "results/input.json.dvc").write_bytes(POINTER)
                source.write_bytes(PAYLOAD)
            else:
                source.write_bytes(PAYLOAD)
                (tmp_path / "results/input.json.dvc").write_bytes(POINTER + b"\n")
            return SimpleNamespace(
                state="succeeded",
                operation_evidence=lambda: _evidence(effect="complete"),
            )

    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        adapter = materializer(tmp_path, resolver, Runner())
        with pytest.raises(FrameworkFailure) as caught:
            adapter.materialize_input(request(resolver, obj), context=_context())
        assert caught.value.code == code
        assert caught.value.error.error.effect == "partial"
        assert (
            adapter._journal.read(context=_context()).payload_for("dvc.sources")
            is not None
        )


@pytest.mark.parametrize("failed_step", ["dvc.command-result", "dvc.materialized"])
def test_restart_after_successful_write_does_not_rerun_or_invent_process_success(
    tmp_path, failed_step
):
    obj, _cache = prepare(tmp_path)
    (tmp_path / obj.path).unlink()
    calls = []

    class Journal(FileIdempotencyRepository):
        def record_step(self, reservation, step, **kwargs):
            if step == failed_step:
                raise framework_failure(
                    "storage.write-failed",
                    "Injected checkpoint loss.",
                    context=kwargs["context"],
                    retry="after-change",
                    effect="partial",
                )
            return super().record_step(reservation, step, **kwargs)

    class Runner:
        def run(self, command, **kwargs):
            calls.append(command)
            (tmp_path / obj.path).write_bytes(PAYLOAD)
            evidence = replace(
                _evidence(effect="complete"),
                argv=("dvc", *command.arguments),
                exit_status=0,
            )
            return SimpleNamespace(
                state="succeeded", operation_evidence=lambda: evidence
            )

    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        service = materializer(tmp_path, resolver, Runner())
        service._journal = Journal(tmp_path / ".research")
        with pytest.raises(FrameworkFailure) as caught:
            service.materialize_input(request(resolver, obj), context=_context())
        assert caught.value.error.error.effect == "partial"
        recovered = materializer(tmp_path, resolver, Runner()).materialize_input(
            request(resolver, obj), context=_context()
        )
        assert len(calls) == 1
        assert recovered.source == "cache"
        assert recovered.evidence.argv[-1] == "results/input.json.dvc"
        assert recovered.evidence.exit_status == (
            None if failed_step == "dvc.command-result" else 0
        )
        assert recovered.evidence.reconciliation_required == (
            failed_step == "dvc.command-result"
        )


@pytest.mark.parametrize(
    "uri",
    [
        "dvc+artifact://x/latest?path=results%2Finput.json&metadata=results%2Finput.json.dvc",
        "file:results/input.json",
        f"dvc+artifact://x/{REVISION}?path=..%2Fescape&metadata=results%2Finput.json.dvc",
        f"dvc+artifact://x/{REVISION}?path=a&path=b&metadata=m",
    ],
)
def test_invalid_artifact_locators_never_resolve_workspace_paths(tmp_path, uri):
    prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        owner = store(tmp_path, resolver)
        artifact = capture(owner, resolver).model_copy(update={"uri": uri})
        with pytest.raises(FrameworkFailure) as caught:
            owner.read_bytes(artifact, context=_context())
        assert caught.value.code == "input.path-invalid"


def test_symlinked_cache_object_cannot_supply_authoritative_bytes(tmp_path):
    _obj, cache = prepare(tmp_path)
    cache.unlink()
    cache.symlink_to(tmp_path / "results/input.json")
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        with pytest.raises(FrameworkFailure) as caught:
            capture(store(tmp_path, resolver), resolver)
        assert caught.value.code == "policy.path-denied"


def test_missing_or_duplicate_expectations_are_rejected(tmp_path):
    obj, _cache = prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        service = materializer(tmp_path, resolver)
        original = request(resolver, obj)
        for expected in ((), original.expected_artifacts * 2):
            with pytest.raises(FrameworkFailure) as caught:
                service.materialize_input(
                    replace(original, expected_artifacts=expected), context=_context()
                )
            assert caught.value.code == "input.invalid"


@pytest.mark.parametrize(
    "target",
    ["../escape.dvc", "/absolute.dvc", "--all", "results/*.dvc", "simulate other"],
)
def test_materialization_target_escapes_are_typed_admission_failures(tmp_path, target):
    obj, _cache = prepare(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        with pytest.raises(FrameworkFailure) as caught:
            materializer(tmp_path, resolver).materialize_input(
                replace(request(resolver, obj), target=target), context=_context()
            )
        assert caught.value.code == "input.path-invalid"
        assert caught.value.error.error.effect == "none"


def test_configobj_remote_sections_and_overrides_have_one_projection():
    config = storage_config(
        (
            b"['remote \"fixture\"']\nurl = /tmp/remote\n",
            b"['remote \"fixture\"']\nurl = /tmp/other\n",
        )
    )
    assert config.get('remote "fixture"', "url") == "/tmp/other"
    with pytest.raises(ValueError):
        storage_config((b"[cache]\ndir = /tmp/a\ndir = /tmp/b\n",))
    for payload in (b"[CACHE]\ndir = /tmp/external\n", b"[Cache]\ntype = symlink\n"):
        with pytest.raises(ValueError):
            storage_config((payload,))


@pytest.mark.parametrize("changed", ["path", "remote", "repository"])
def test_request_key_binds_destination_remote_and_repository(tmp_path, changed):
    obj, _cache = prepare(tmp_path)
    remote = tmp_path / "remote"
    remote.mkdir()
    (tmp_path / ".dvc/config.local").write_text(f'[remote "fixture"]\nurl = {remote}\n')
    second_pointer = POINTER.replace(b"input.json", b"second.json")
    (tmp_path / "results/second.json.dvc").write_bytes(second_pointer)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        service = materializer(tmp_path, resolver)
        service._local_remotes = {"fixture": remote}
        service._git.tracked += b"results/second.json.dvc\x00"
        service.materialize_input(request(resolver, obj), context=_context())
        if changed == "path":
            other_obj = file_objects(second_pointer, "results/second.json.dvc")[0]
            other = replace(
                request(resolver, obj),
                target="results/second.json.dvc",
                expected_artifacts=(
                    DvcArtifactIdentity(
                        other_obj.path,
                        other_obj.object_id,
                        raw_octets_digest(PAYLOAD),
                        other_obj.size_bytes,
                    ),
                ),
            )
            with pytest.raises(FrameworkFailure) as caught:
                service.materialize_input(other, context=_context())
        elif changed == "remote":
            with pytest.raises(FrameworkFailure) as caught:
                service.materialize_input(
                    replace(request(resolver, obj), remote="fixture"),
                    context=_context(),
                )
        else:
            clone = tmp_path / "another-repository"
            clone.mkdir()
            clone_obj, _cache = prepare(clone)
            with AnchoredPathResolver(
                clone, _local_project(), context=_context()
            ) as clone_resolver:
                another = materializer(clone, clone_resolver)
                another._journal = service._journal
                with pytest.raises(FrameworkFailure) as caught:
                    another.materialize_input(
                        request(clone_resolver, clone_obj), context=_context()
                    )
        assert caught.value.code == "conflict.idempotency"


def test_local_remote_reader_rejects_symlinked_replica(tmp_path):
    obj = file_objects(POINTER, "results/input.json.dvc")[0]
    directory = tmp_path / "files/md5" / OID[:2]
    directory.mkdir(parents=True)
    replica = directory / OID[2:]
    replica.write_bytes(PAYLOAD)
    assert read_local_remote_object(tmp_path, obj) == PAYLOAD
    replica.unlink()
    outside = tmp_path / "outside"
    outside.write_bytes(PAYLOAD)
    replica.symlink_to(outside)
    with pytest.raises(OSError):
        read_local_remote_object(tmp_path, obj)

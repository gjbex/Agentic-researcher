"""Offline WP6 acceptance using only disposable Git/DVC repositories."""

import shutil
from dataclasses import replace

import pytest

from agentic_researcher.adapters.dvc import (
    DvcArtifactStore,
    DvcCommandRunner,
    DvcInputMaterializer,
    inspect_dvc_executable,
)
from agentic_researcher.adapters.dvc.data import file_objects
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileFinalizationJournal,
    FileRecordRepository,
    FilesystemConfigurationLoader,
    LocalArtifactStore,
)
from agentic_researcher.adapters.filesystem.repositories import (
    FileIdempotencyRepository,
)
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
)
from agentic_researcher.domain import ArtifactRef, raw_octets_digest
from agentic_researcher.ports.dvc import (
    DvcArtifactIdentity,
    DvcArtifactVerificationRequest,
    DvcInputMaterializationRequest,
    DvcRepositoryLocation,
)
from agentic_researcher.ports.errors import FrameworkFailure
from tests.contract.test_dvc_commands import _context, _Logs
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES, ANALYTIC_REFERENCE_MD5
from tests.integration.test_dvc_repository import prepare_repository


def project(fixture):
    loader = FilesystemConfigurationLoader()
    return loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id="mesh-convergence",
    ).project.value


def location(resolver):
    root = resolver.authorize(
        ".", "read", expected_kind="directory", context=_context()
    )
    return DvcRepositoryLocation(root, root)


def adapter(fixture, resolver):
    report = inspect_dvc_executable(
        explicit_executable=fixture.dvc_executable, context=_context()
    )
    return DvcInputMaterializer(
        resolver=resolver,
        admission=report,
        logs=lambda _command: _Logs(),
        runner=DvcCommandRunner(operational_environment=fixture.environment),
        journal=FileIdempotencyRepository(fixture.root / ".research"),
        local_remotes={"fixture": fixture.remote},
    )


def input_request(resolver, *, remote=None):
    return DvcInputMaterializationRequest(
        location(resolver),
        "data/analytic-reference.json.dvc",
        remote,
        (
            DvcArtifactIdentity(
                "data/analytic-reference.json",
                ANALYTIC_REFERENCE_MD5,
                raw_octets_digest(ANALYTIC_REFERENCE_BYTES),
                len(ANALYTIC_REFERENCE_BYTES),
            ),
        ),
    )


@pytest.mark.parametrize("origin", ["workspace", "cache", "remote"])
def test_exact_input_restore_and_restart_redelivery(dvc_repository, origin):
    fixture = dvc_repository
    source = fixture.root / "data/analytic-reference.json"
    if origin != "workspace":
        source.unlink()
    if origin == "remote":
        shutil.rmtree(fixture.root / ".dvc/cache")
    with AnchoredPathResolver(
        fixture.root, project(fixture), context=_context()
    ) as resolver:
        service = adapter(fixture, resolver)
        request = input_request(
            resolver, remote="fixture" if origin == "remote" else None
        )
        result = service.materialize_input(request, context=_context())
        assert result.source == origin
        assert result.sources == (("data/analytic-reference.json", origin),)
        assert source.read_bytes() == ANALYTIC_REFERENCE_BYTES
        replay = adapter(fixture, resolver).materialize_input(
            replace(request, location=location(resolver)), context=_context()
        )
        assert replay == result
    fixture.assert_git_clean()


@pytest.mark.parametrize(
    "fault,code",
    [
        ("no-remote", "reference.not-found"),
        ("missing-object", "reference.not-found"),
        ("corrupt-cache", "integrity.digest-mismatch"),
        ("wrong-bytes", "integrity.digest-mismatch"),
        ("symlink", "policy.path-denied"),
        ("unbound-remote", "policy.denied"),
        ("network-remote", "capability.unsupported"),
        ("corrupt-remote", "integrity.digest-mismatch"),
    ],
)
def test_failed_restoration_never_relabels_corruption_as_absence(
    dvc_repository, fault, code
):
    fixture = dvc_repository
    source = fixture.root / "data/analytic-reference.json"
    cache = (
        fixture.root
        / ".dvc/cache/files/md5"
        / ANALYTIC_REFERENCE_MD5[:2]
        / ANALYTIC_REFERENCE_MD5[2:]
    )
    if fault == "corrupt-cache":
        cache.chmod(0o644)
        cache.write_bytes(b"corrupt")
    elif fault == "wrong-bytes":
        source.write_bytes(b"wrong scientific bytes")
    elif fault == "symlink":
        source.unlink()
        source.symlink_to(cache)
    elif fault == "network-remote":
        (fixture.root / ".dvc/config.local").write_text(
            '[remote "fixture"]\nurl = https://example.invalid/data\n'
        )
    elif fault in {"no-remote", "missing-object", "corrupt-remote"}:
        source.unlink()
        shutil.rmtree(fixture.root / ".dvc/cache")
        if fault == "missing-object":
            (
                fixture.remote
                / "files/md5"
                / ANALYTIC_REFERENCE_MD5[:2]
                / ANALYTIC_REFERENCE_MD5[2:]
            ).unlink()
        elif fault == "corrupt-remote":
            remote_object = (
                fixture.remote
                / "files/md5"
                / ANALYTIC_REFERENCE_MD5[:2]
                / ANALYTIC_REFERENCE_MD5[2:]
            )
            remote_object.chmod(0o644)
            remote_object.write_bytes(b"corrupt remote bytes")
    with AnchoredPathResolver(
        fixture.root, project(fixture), context=_context()
    ) as resolver:
        service = adapter(fixture, resolver)
        if fault == "unbound-remote":
            service._local_remotes = {}
        remote = None if fault == "no-remote" else "fixture"
        with pytest.raises(FrameworkFailure) as caught:
            service.materialize_input(
                input_request(resolver, remote=remote), context=_context()
            )
        assert caught.value.code == code
        if fault in {"missing-object", "corrupt-remote"}:
            assert caught.value.error.error.effect == "none"
    fixture.assert_git_clean()


def test_finalized_dvc_output_restores_and_reads_exact_revision_in_clean_clone(
    dvc_repository, tmp_path
):
    fixture = dvc_repository
    prepared, _planning = prepare_repository(fixture)
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    fixture.dvc("repro", "simulate")
    fixture.dvc("push", "--remote", "fixture", "simulate")
    portable = project(fixture)
    backend = next(item for item in portable.storage.backends if item.id == "dvc")
    output = fixture.root / "results/metrics.json"
    exact = output.read_bytes()
    bindings = {
        "results/metrics.json": ("dvc.lock", "simulate"),
        "results/convergence.png": ("dvc.lock", "simulate"),
    }
    with AnchoredPathResolver(fixture.root, portable, context=_context()) as resolver:
        owner = DvcArtifactStore(
            backend, resolver, revision_oid=fixture.baseline_revision, bindings=bindings
        )
        records = FileRecordRepository(
            fixture.root / "results/records", fixture.root / ".research"
        )
        logs_backend = next(
            item for item in portable.storage.backends if item.id == "local-results"
        )
        manager = AttemptWorkspaceManager(portable, resolver)
        area = manager.allocate(
            run, DOMAIN_TEST_VALUES.attempt_ids[0], context=_context()
        )
        streams = manager.open_logs(area, context=_context())
        streams.stdout.write(b"fixture diagnostic\n")
        streams.close(context=_context())
        finalizer = ArtifactFinalizationService(
            portable,
            resolver,
            {"dvc": owner, "local-results": LocalArtifactStore(logs_backend, resolver)},
            records,
            FileFinalizationJournal(fixture.root / ".research"),
        )
        finalized = finalizer.finalize_artifacts(
            run, area, attempt_state="succeeded", context=_context()
        )
        assert [item.name for item in finalized.artifacts] == [
            "stdout",
            "stderr",
            "error-metrics",
            "convergence-plot",
        ]
        item = next(
            item for item in finalized.artifacts if item.name == "error-metrics"
        )
        artifact = records.read(item.record, ArtifactRef, context=_context())
        assert artifact == item.artifact
        assert (
            finalizer.finalize_artifacts(
                run, area, attempt_state="succeeded", context=_context()
            ).artifacts
            == finalized.artifacts
        )
    clone_root = tmp_path / "clean-clone"
    fixture.git(
        "clone", "--quiet", "--no-hardlinks", str(fixture.root), str(clone_root)
    )
    clone = replace(fixture, root=clone_root)
    clone.dvc("remote", "add", "--local", "fixture", str(fixture.remote))
    assert not (clone.root / ".dvc/cache").exists()
    expected = []
    for obj in file_objects(
        (fixture.root / "dvc.lock").read_bytes(), "dvc.lock", "simulate"
    ):
        payload = (fixture.root / obj.path).read_bytes()
        expected.append(
            DvcArtifactIdentity(
                obj.path, obj.object_id, raw_octets_digest(payload), obj.size_bytes
            )
        )
    expected.append(
        DvcArtifactIdentity(
            "data/analytic-reference.json",
            ANALYTIC_REFERENCE_MD5,
            raw_octets_digest(ANALYTIC_REFERENCE_BYTES),
            len(ANALYTIC_REFERENCE_BYTES),
        )
    )
    with AnchoredPathResolver(clone.root, portable, context=_context()) as resolver:
        owner = DvcArtifactStore(
            backend, resolver, revision_oid=clone.baseline_revision, bindings=bindings
        )
        absent = owner.verify_artifact(
            DvcArtifactVerificationRequest(
                location(resolver), clone.baseline_revision, artifact
            ),
            context=_context(),
        )
        assert not absent.available and absent.observed is None
        result = adapter(clone, resolver).materialize_input(
            DvcInputMaterializationRequest(
                location(resolver), "simulate", "fixture", tuple(expected)
            ),
            context=_context(),
        )
        assert result.source == "remote"
        assert owner.read_bytes(artifact, context=_context()) == exact
        available = owner.verify_artifact(
            DvcArtifactVerificationRequest(
                location(resolver), clone.baseline_revision, artifact
            ),
            context=_context(),
        )
        assert (
            available.available
            and available.observed.content_digest == artifact.content_digest
        )
        # Workspace drift cannot change what the exact locator resolves.
        (clone.root / "results/metrics.json").write_bytes(b"workspace drift")
        assert owner.read_bytes(artifact, context=_context()) == exact
    clone.assert_git_clean()

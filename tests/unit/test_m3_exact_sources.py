"""Historical retrieval, verified file bindings and reproduction graph checks."""

from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileRecordRepository,
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.inputs import FileInputVerifier
from agentic_researcher.adapters.filesystem.specifications import (
    FileSpecificationSnapshotRepository,
)
from agentic_researcher.application.configuration import RunConfigurationService
from agentic_researcher.application.evidence_selection import (
    validate_evidence_selection,
    validate_reproduction_source,
)
from agentic_researcher.application.input_bindings import verify_declared_inputs
from agentic_researcher.domain import (
    EvidenceSelection,
    ExecutionAttempt,
    ExperimentSpec,
    ExperimentSpecV2,
    InputContentContract,
    Run,
    RunV2,
    SpecificationSnapshot,
    StudySpecV2,
    canonical_digest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.domain.versions import resolved_input_binding
from agentic_researcher.ports import FrameworkFailure
from agentic_researcher.ports.inputs import VerifiedInput
from agentic_researcher.ports.paths import FileContentIdentity
from tests.unit.test_configuration_resolution import (
    CREATED_AT,
    EXPERIMENT_ID,
    FROZEN_AT,
    STUDY_ID,
    TINY_STUDY_ROOT,
    MutableIdentityResolver,
    _request,
    _snapshot,
)
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_filesystem_repositories import _context
from tests.unit.test_m3_contracts import _source, _versions
from tests.unit.test_runs import RUN_IDS, RUN_PLAN_IDS, _freeze


def _snapshot_spec(specification, project_uid):
    return SpecificationSnapshot(
        schema_version=1,
        reference=specification_ref(specification, project_uid=project_uid),
        value=specification,
        source={
            "logical_path": "research/source.toml",
            "source_digest": "sha256:" + "b" * 64,
        },
    )


def test_snapshot_exact_reads_survive_current_edits_and_cold_restart(tmp_path):
    project, study, experiment, _ = _versions()
    owner = tmp_path / "durable"
    repo = FileSpecificationSnapshotRepository(owner, project_uid=project.project_uid)
    snapshot = _snapshot_spec(experiment, project.project_uid)
    with pytest.raises(FrameworkFailure) as missing:
        repo.read(snapshot.reference, context=_context())
    assert missing.value.code == "reference.not-found"
    assert not owner.exists()
    repo.create(snapshot, context=_context())
    changed = ExperimentSpecV2.model_validate(
        {**experiment.model_dump(mode="python"), "description": "Edited current source"}
    )
    with pytest.raises(FrameworkFailure) as conflict:
        repo.create(_snapshot_spec(changed, project.project_uid), context=_context())
    assert conflict.value.code == "integrity.digest-mismatch"
    cold = FileSpecificationSnapshotRepository(owner, project_uid=project.project_uid)
    assert cold.read(snapshot.reference, context=_context()) == experiment
    assert (
        cold.read_snapshot(snapshot.reference, context=_context()).source
        == snapshot.source
    )


def test_snapshot_same_identity_rejects_new_schema_without_new_revision(tmp_path):
    project, _, experiment, _ = _versions()
    data = experiment.model_dump(mode="python")
    data["schema_version"] = 1
    for item in data["inputs"]:
        item.pop("binding")
    old = ExperimentSpec.model_validate(data)
    repo = FileSpecificationSnapshotRepository(
        tmp_path, project_uid=project.project_uid
    )
    repo.create(_snapshot_spec(old, project.project_uid), context=_context())
    with pytest.raises(FrameworkFailure, match="different content"):
        repo.create(_snapshot_spec(experiment, project.project_uid), context=_context())


def test_snapshot_atomic_redelivery_and_corruption(tmp_path):
    project, study, _, _ = _versions()
    snapshot = _snapshot_spec(study, project.project_uid)
    repo = FileSpecificationSnapshotRepository(
        tmp_path, project_uid=project.project_uid
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        refs = list(
            pool.map(lambda _: repo.create(snapshot, context=_context()), range(8))
        )
    assert refs == [snapshot.reference] * 8
    assert len(list(tmp_path.rglob("*.json"))) == 1
    stored = next(tmp_path.rglob("*.json"))
    payload = json.loads(stored.read_text())
    payload["value"]["title"] = "Corrupt historical content"
    stored.write_text(json.dumps(payload))
    with pytest.raises(FrameworkFailure) as corrupt:
        repo.read(snapshot.reference, context=_context())
    assert corrupt.value.code == "integrity.corrupt-record"


def test_identical_spec_preserves_first_source_trace(tmp_path):
    project, study, _, _ = _versions()
    snapshot = _snapshot_spec(study, project.project_uid)
    repo = FileSpecificationSnapshotRepository(
        tmp_path, project_uid=project.project_uid
    )
    repo.create(snapshot, context=_context())
    another = snapshot.model_copy(
        update={
            "source": snapshot.source.model_copy(
                update={"source_digest": "sha256:" + "c" * 64}
            )
        }
    )
    assert repo.create(another, context=_context()) == snapshot.reference
    assert (
        repo.read_snapshot(snapshot.reference, context=_context()).source
        == snapshot.source
    )


def test_freeze_rechecks_source_drift_during_snapshot_publication(tmp_path):
    checkout = tmp_path / "checkout"
    shutil.copytree(TINY_STUDY_ROOT, checkout)
    request = _request(checkout)
    repo = FileSpecificationSnapshotRepository(
        tmp_path / "durable", project_uid=request.experiment_spec.project_uid
    )

    class EditingSnapshotOwner:
        def create(self, snapshot, *, context):
            reference = repo.create(snapshot, context=context)
            if reference.kind == "experiment":
                path = checkout / snapshot.source.logical_path
                path.write_text(
                    path.read_text().replace("Measure centered", "Edited centered")
                )
            return reference

    service = RunConfigurationService(
        FilesystemConfigurationLoader(),
        MutableIdentityResolver(_snapshot()),
        snapshots=EditingSnapshotOwner(),
    )
    prepared = service.prepare(
        request,
        project_selection=checkout,
        plan_id=RUN_PLAN_IDS[0],
        created_at=CREATED_AT,
    )
    with pytest.raises(FrameworkFailure) as stale:
        prepared.freeze(run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
    assert stale.value.code == "reference.stale"
    assert prepared.plan.state == "validated"


def test_snapshot_rejects_wrong_project_and_symlink_owner(tmp_path):
    project, study, _, _ = _versions()
    snapshot = _snapshot_spec(study, project.project_uid)
    repo = FileSpecificationSnapshotRepository(tmp_path, project_uid=RUN_IDS[1])
    with pytest.raises(FrameworkFailure) as wrong_owner:
        repo.create(snapshot, context=_context())
    assert wrong_owner.value.code == "reference.stale"
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "specifications").symlink_to(outside, target_is_directory=True)
    repo = FileSpecificationSnapshotRepository(
        tmp_path, project_uid=project.project_uid
    )
    with pytest.raises(FrameworkFailure) as link:
        repo.create(snapshot, context=_context())
    assert link.value.code == "input.path-invalid"
    assert list(outside.iterdir()) == []


def test_configured_freeze_snapshots_all_selected_specs_without_preview_writes(
    tmp_path,
):
    checkout = tmp_path / "checkout"
    shutil.copytree(TINY_STUDY_ROOT, checkout)
    loader = FilesystemConfigurationLoader()
    request = _request(checkout)
    owner = tmp_path / "durable"
    repo = FileSpecificationSnapshotRepository(
        owner, project_uid=request.experiment_spec.project_uid
    )
    service = RunConfigurationService(
        loader, MutableIdentityResolver(_snapshot()), snapshots=repo
    )
    prepared = service.prepare(
        request,
        project_selection=checkout,
        plan_id=RUN_PLAN_IDS[0],
        created_at=CREATED_AT,
    )
    assert not owner.exists()
    run = prepared.freeze(run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
    assert len(list(owner.rglob("*.json"))) == 3
    experiment_path = (
        checkout
        / "research"
        / "studies"
        / STUDY_ID
        / "experiments"
        / f"{EXPERIMENT_ID}.toml"
    )
    experiment_path.write_text(
        experiment_path.read_text().replace("Measure centered", "Changed centered")
    )
    shutil.rmtree(checkout)
    cold = FileSpecificationSnapshotRepository(
        owner, project_uid=request.experiment_spec.project_uid
    )
    assert (
        specification_ref(
            cold.read(run.experiment_spec, context=_context()),
            project_uid=run.project_spec.project_uid,
        )
        == run.experiment_spec
    )


def test_snapshot_failure_prevents_freeze(tmp_path):
    checkout = tmp_path / "checkout"
    shutil.copytree(TINY_STUDY_ROOT, checkout)
    # Use an actual no-follow owner failure, preserving typed effect semantics.
    owner = tmp_path / "durable"
    owner.mkdir()
    (owner / "specifications").symlink_to(checkout, target_is_directory=True)
    request = _request(checkout)
    repo = FileSpecificationSnapshotRepository(
        owner, project_uid=request.experiment_spec.project_uid
    )
    service = RunConfigurationService(
        FilesystemConfigurationLoader(),
        MutableIdentityResolver(_snapshot()),
        snapshots=repo,
    )
    prepared = service.prepare(
        request,
        project_selection=checkout,
        plan_id=RUN_PLAN_IDS[0],
        created_at=CREATED_AT,
    )
    with pytest.raises(FrameworkFailure):
        prepared.freeze(run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
    assert prepared.plan.state == "validated"


def _v2_checkout(tmp_path):
    checkout = tmp_path / "checkout"
    shutil.copytree(TINY_STUDY_ROOT, checkout)
    payload = b"reference-v2\n"
    (checkout / "inputs").mkdir()
    (checkout / "inputs" / "reference.txt").write_bytes(payload)
    study_path = checkout / "research" / "studies" / STUDY_ID / "study.toml"
    text = study_path.read_text().replace("schema_version = 1", "schema_version = 2", 1)
    text = text.replace("revision = 3", "revision = 4", 1)
    text = text.replace(
        'id = "mesh-convergence"\nrevision = 2', 'id = "mesh-convergence"\nrevision = 3'
    )
    study_path.write_text(text)
    path = study_path.parent / "experiments" / f"{EXPERIMENT_ID}.toml"
    text = path.read_text().replace("schema_version = 1", "schema_version = 2", 1)
    text = text.replace("revision = 2", "revision = 3", 1)
    text = text.replace('kind = "study-dataset"', 'kind = "path"')
    text = text.replace(
        'reference = "analytic-reference"', 'reference = "inputs/reference.txt"'
    )
    binding = "\n".join(
        [
            "[inputs.binding]",
            "schema_version = 1",
            'kind = "regular-file"',
            'logical_path = "inputs/reference.txt"',
            'backend_id = "local-results"',
            f'sha256 = "{raw_octets_digest(payload)}"',
            f"size_bytes = {len(payload)}",
            "[inputs.binding.locator]",
            'kind = "file"',
            'path = "inputs/reference.txt"',
            "",
        ]
    )
    path.write_text(text.replace("[[variables]]", binding + "\n[[variables]]", 1))
    return checkout


def test_v2_toml_planning_and_freeze_verify_real_content_twice(tmp_path):
    checkout = _v2_checkout(tmp_path)
    request = _request(checkout)
    loader = FilesystemConfigurationLoader()
    portable = loader.load_portable(
        loader.discover_project(checkout),
        study_id=STUDY_ID,
        experiment_id=EXPERIMENT_ID,
    )
    assert isinstance(portable.study.value, StudySpecV2)
    assert isinstance(portable.experiment.value, ExperimentSpecV2)
    owner = FileSpecificationSnapshotRepository(
        tmp_path / "durable", project_uid=request.experiment_spec.project_uid
    )
    with AnchoredPathResolver(
        checkout, portable.project.value, context=_context()
    ) as resolver:
        service = RunConfigurationService(
            loader,
            MutableIdentityResolver(_snapshot()),
            input_verifier=FileInputVerifier(resolver, backend_id="local-results"),
            snapshots=owner,
        )
        prepared = service.prepare(
            request,
            project_selection=checkout,
            plan_id=RUN_PLAN_IDS[0],
            created_at=CREATED_AT,
        )
        assert prepared.plan.schema_version == 2
        assert prepared.plan.inputs[0].expected_identity.startswith(
            "generated deterministically"
        )
        (checkout / "inputs" / "reference.txt").write_bytes(b"changed-input")
        with pytest.raises(FrameworkFailure) as drift:
            prepared.freeze(run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
        assert drift.value.code == "integrity.digest-mismatch"
        assert prepared.plan.state == "validated"
        assert not (tmp_path / "durable").exists()
        (checkout / "inputs" / "reference.txt").write_bytes(b"reference-v2\n")
        run = prepared.freeze(run_id=RUN_IDS[0], frozen_at=FROZEN_AT)
        assert isinstance(run, RunV2)
        assert (
            run.inputs[0].resolved_identity.value
            == run.inputs[0].binding.content.sha256
        )
        assert (
            owner.read(run.experiment_spec, context=_context())
            == portable.experiment.value
        )


def _file_project(tmp_path):
    project, study, experiment, _ = _versions()
    payload = b"reference-v2\n"
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs" / "reference.txt").write_bytes(payload)
    data = experiment.model_dump(mode="python")
    data["inputs"][0]["binding"]["sha256"] = raw_octets_digest(payload)
    return project, study, ExperimentSpecV2.model_validate(data)


def test_real_file_verification_uses_digest_and_size_and_rechecks_changes(tmp_path):
    project, study, experiment = _file_project(tmp_path)
    with AnchoredPathResolver(tmp_path, project, context=_context()) as resolver:
        verifier = FileInputVerifier(resolver, backend_id="local-results")
        result = verify_declared_inputs(
            project, study, experiment, verifier, context=_context()
        )[0]
        assert result.identity.size_bytes == 13
        assert result.identity.digest == experiment.inputs[0].binding.sha256
        (tmp_path / "inputs" / "reference.txt").write_bytes(b"changed-input")
        with pytest.raises(FrameworkFailure) as mismatch:
            verify_declared_inputs(
                project, study, experiment, verifier, context=_context()
            )
        assert mismatch.value.code == "integrity.digest-mismatch"


def test_descriptive_catalog_identity_cannot_be_verified_as_content(tmp_path):
    from tests.unit.test_study_synthesis import _specifications

    project, study, experiment = _specifications()

    class NeverCalled:
        def verify(self, binding, *, context):
            pytest.fail("Legacy descriptive text reached a byte verifier")

    with pytest.raises(FrameworkFailure) as unsupported:
        verify_declared_inputs(
            project, study, experiment, NeverCalled(), context=_context()
        )
    assert unsupported.value.code == "capability.unsupported"
    assert unsupported.value.error.error.effect == "none"
    assert list(tmp_path.iterdir()) == []


def test_owning_adapter_result_must_match_all_content_facts():
    project, study, experiment, _ = _versions()

    class LyingVerifier:
        def verify(self, binding, *, context):
            return VerifiedInput(
                binding, FileContentIdentity(binding.content.sha256, 999)
            )

    with pytest.raises(FrameworkFailure) as mismatch:
        verify_declared_inputs(
            project, study, experiment, LyingVerifier(), context=_context()
        )
    assert mismatch.value.code == "integrity.digest-mismatch"


def test_dataset_binding_retains_exact_study_member():
    project, study, experiment, _ = _versions()
    study_data = study.model_dump(mode="python")
    study_data["datasets"][0]["binding"] = experiment.inputs[0].binding
    bound_study = StudySpecV2.model_validate(study_data)
    data = experiment.model_dump(mode="python")
    data["inputs"][0].update(
        kind="study-dataset", reference=bound_study.datasets[0].id, binding=None
    )
    bound_experiment = ExperimentSpecV2.model_validate(data)
    binding = resolved_input_binding(
        bound_experiment.inputs[0].id,
        bound_study,
        bound_experiment,
        specification_ref(bound_study, project_uid=project.project_uid),
        specification_ref(bound_experiment, project_uid=project.project_uid),
    )
    assert binding.member.kind == "dataset"
    assert binding.member.member_id == bound_study.datasets[0].id
    assert binding.member.owner.digest == canonical_digest(bound_study)


@pytest.mark.parametrize(
    "changes",
    [
        {"sha256": "descriptive catalog identity"},
        {"size_bytes": True},
        {"logical_path": "../outside"},
        {"kind": "directory"},
        {
            "locator": {
                "kind": "dvc",
                "metadata_path": "params.toml",
                "member_path": "inputs/reference.txt",
            }
        },
    ],
)
def test_invalid_content_contract_rejected(changes):
    _, _, experiment, _ = _versions()
    data = experiment.inputs[0].binding.model_dump(mode="python")
    data.update(changes)
    with pytest.raises(ValidationError):
        InputContentContract.model_validate(data)


def test_explicit_dvc_pointer_and_lock_round_trip_without_guessing():
    _, _, experiment, _ = _versions()
    for path in ("metadata/custom-input.dvc", "pipeline/dvc.lock"):
        data = experiment.inputs[0].binding.model_dump(mode="python")
        data["locator"] = {
            "kind": "dvc",
            "metadata_path": path,
            "member_path": data["logical_path"],
        }
        binding = InputContentContract.model_validate(data)
        assert (
            InputContentContract.model_validate_json(binding.model_dump_json())
            == binding
        )
        assert binding.locator.metadata_path == path


def test_selection_checks_exact_references_and_manifest_membership():
    source, attempt, manifest, selection = _source()
    validate_evidence_selection(
        selection,
        run=source,
        attempt=attempt,
        manifest=manifest,
        require_succeeded=True,
    )
    wrong_manifest = _manifest(source, attempts=())
    wrong_selection = selection.model_copy(
        update={"manifest": wrong_manifest.exact_ref()}
    )
    with pytest.raises(ValueError, match="not a member"):
        validate_evidence_selection(
            wrong_selection, run=source, attempt=attempt, manifest=wrong_manifest
        )
    with pytest.raises(ValueError, match="exact references"):
        validate_evidence_selection(
            selection, run=source, attempt=attempt, manifest=wrong_manifest
        )
    active_data = attempt.model_dump(mode="python")
    active_data["events"] = active_data["events"][:-1]
    active_data["execution_context"] = None
    active = ExecutionAttempt.model_validate(active_data)
    with pytest.raises(ValueError, match="finalized before it is citable"):
        active.exact_ref()


def test_reproduction_requires_distinct_run_and_common_ancestry():
    source, attempt, manifest, selection = _source()
    _, study, experiment, plan = _versions()
    plan.reproduction_source = selection
    reproduced = _freeze(plan, study, experiment, run_id=RUN_IDS[1])
    validate_reproduction_source(reproduced, source, manifest, attempt)
    with pytest.raises(ValidationError, match="distinct Run"):
        RunV2.model_validate({**reproduced.model_dump(mode="python"), "id": source.id})
    other_source = source.model_copy(
        update={
            "experiment_spec": source.experiment_spec.model_copy(
                update={"experiment_id": "another"}
            )
        }
    )
    # Ancestry is verified after exact source records, not inferred from UUIDs.
    other_attempt = attempt.model_copy(update={"run": other_source.exact_ref()})
    other_manifest = _manifest(other_source, attempts=(other_attempt,))
    other_selection = EvidenceSelection(
        schema_version=1,
        run=other_source.exact_ref(),
        attempt=other_attempt.exact_ref(),
        manifest=other_manifest.exact_ref(),
    )
    reproduced = reproduced.model_copy(update={"reproduction_source": other_selection})
    with pytest.raises(ValueError, match="ancestry"):
        validate_reproduction_source(
            reproduced, other_source, other_manifest, other_attempt
        )


def test_v2_record_repository_dispatch_preserves_float_types_and_linkage(tmp_path):
    _, study, experiment, plan = _versions()
    plan.reproduction_source = _source()[3]
    run = _freeze(plan, study, experiment, run_id=RUN_IDS[1])
    repo = FileRecordRepository(tmp_path / "durable", tmp_path / ".research")
    reference = repo.create(run, context=_context())
    restored = repo.read(reference, Run, context=_context())
    assert isinstance(restored, RunV2)
    assert type(restored.parameters[0].value) is float
    assert restored == run

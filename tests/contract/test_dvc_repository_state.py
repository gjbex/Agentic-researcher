"""Exact Git-state projections through the read-only repository port."""

import shutil
from dataclasses import replace

import pytest

from agentic_researcher.adapters.dvc import DvcCommandRunner
from agentic_researcher.adapters.dvc.planning import (
    DvcPlanningIdentityResolver,
    DvcPlanningInput,
)
from agentic_researcher.adapters.dvc.repository import DvcRepositoryInspector
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FilesystemConfigurationLoader,
)
from agentic_researcher.application.configuration import RunConfigurationService
from agentic_researcher.domain import ArgvExecution
from agentic_researcher.ports.dvc import (
    DvcRepositoryLocation,
    DvcRepositorySnapshotRequest,
)
from agentic_researcher.ports.errors import FrameworkFailure
from tests.contract.test_dvc_commands import _admission, _context, _executable, _Logs
from tests.contract.test_dvc_stage_binding import InspectionLauncher
from tests.domain_test_values import DOMAIN_TEST_VALUES
from tests.dvc_fixture import ANALYTIC_REFERENCE_BYTES
from tests.unit.test_artifact_finalization import _local_project
from tests.unit.test_configuration_resolution import (
    TINY_STUDY_ROOT,
    MutableIdentityResolver,
    _request,
    _snapshot,
)


class GitFacts:
    digest = "sha256:" + "a" * 64

    def __init__(self, root, dirty=b"", *, format="sha1", baseline="1" * 40):
        self.root = root
        self.dirty = dirty
        self.format = format
        self.baseline = baseline

    def run(self, operation, **_kwargs):
        if operation == "tracked":
            return b"data/analytic-reference.json.dvc\x00"
        return {
            "root": str(self.root).encode() + b"\n",
            "baseline": self.baseline.encode() + b"\n",
            "object-format": self.format.encode() + b"\n",
            "dirty": self.dirty,
        }[operation]


def snapshot(root, dirty=b"", *, git=None, launcher=None):
    (root / ".dvc").mkdir(exist_ok=True)
    (root / ".dvc/config").write_bytes(b"\n")
    executable = _executable(root)
    with AnchoredPathResolver(root, _local_project(), context=_context()) as resolver:
        capability = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        inspector = DvcRepositoryInspector(
            resolver=resolver,
            admission=_admission(executable),
            runner=DvcCommandRunner(launcher=launcher or InspectionLauncher(root)),
            logs=lambda _cmd: _Logs(),
            git=git or GitFacts(root, dirty),
        )
        return inspector.snapshot_repository(
            DvcRepositorySnapshotRequest(DvcRepositoryLocation(capability, capability)),
            context=_context(),
        )


def test_clean_and_dirty_file_bytes_are_portable_exact_identities(tmp_path):
    clean = snapshot(tmp_path)
    assert not clean.dirty
    assert clean.identities[0].identity.value.endswith("/clean")
    file = tmp_path / "source.py"
    file.write_bytes(b"first")
    status = (
        b"1 .M N... 100644 100644 100644 "
        + b"1" * 40
        + b" "
        + b"2" * 40
        + b" source.py\x00"
    )
    first = snapshot(tmp_path, status)
    file.write_bytes(b"other")
    second = snapshot(tmp_path, status)
    assert first.dirty and second.dirty
    assert first.identities[0] != second.identities[0]
    assert all(str(tmp_path) not in item.identity.value for item in first.identities)


def test_dirty_projection_sorts_paths_and_records_symlink_targets_and_absence(tmp_path):
    (tmp_path / "a").write_bytes(b"a")
    (tmp_path / "link").symlink_to("outside-one")
    first = snapshot(tmp_path, b"? link\x00? a\x00? missing\x00")
    assert (
        first.identities
        == snapshot(tmp_path, b"? missing\x00? a\x00? link\x00").identities
    )
    (tmp_path / "link").unlink()
    (tmp_path / "link").symlink_to("outside-two")
    assert (
        first.identities
        != snapshot(tmp_path, b"? link\x00? a\x00? missing\x00").identities
    )


def test_staged_state_and_rename_source_enter_dirty_identity(tmp_path):
    (tmp_path / "new").write_bytes(b"same workspace bytes")
    header = (
        b"2 R. N... 100644 100644 100644 "
        + b"1" * 40
        + b" "
        + b"2" * 40
        + b" R100 new\x00"
    )
    first = snapshot(tmp_path, header + b"old\x00")
    assert first.identities != snapshot(tmp_path, header + b"other-old\x00").identities
    assert (
        first.identities
        != snapshot(tmp_path, header.replace(b"R.", b"RM") + b"old\x00").identities
    )


@pytest.mark.parametrize(
    "status",
    [b"? \xff\x00", b"? ../outside\x00", b"u unresolved\x00", b"1 truncated\x00"],
)
def test_unsupported_git_states_are_typed(status, tmp_path):
    with pytest.raises(FrameworkFailure) as caught:
        snapshot(tmp_path, status)
    assert caught.value.code == "capability.unsupported"


def test_git_root_mismatch_and_unsupported_object_format(tmp_path):
    with pytest.raises(FrameworkFailure) as caught:
        snapshot(tmp_path, git=GitFacts(tmp_path.parent))
    assert caught.value.code == "input.path-invalid"
    with pytest.raises(FrameworkFailure) as caught:
        snapshot(tmp_path, git=GitFacts(tmp_path, format="other"))
    assert caught.value.code == "capability.unsupported"


def test_version_drift_is_stale_even_when_launcher_bytes_are_unchanged(tmp_path):
    launcher = InspectionLauncher(tmp_path)
    launcher.version = b"3.67.2\n"
    with pytest.raises(FrameworkFailure) as caught:
        snapshot(tmp_path, launcher=launcher)
    assert caught.value.code == "reference.stale"
    assert tuple(argv[1:] for argv, _options in launcher.calls) == (("--version",),)


def test_deleted_directory_is_absent_and_git_object_mode_is_portable(tmp_path):
    assert snapshot(tmp_path, b"? removed/file\x00").dirty
    file = tmp_path / "source"
    file.write_bytes(b"same")
    file.chmod(0o600)
    first = snapshot(tmp_path, b"? source\x00")
    file.chmod(0o644)
    assert snapshot(tmp_path, b"? source\x00").identities == first.identities
    file.chmod(0o755)
    assert snapshot(tmp_path, b"? source\x00").identities != first.identities


@pytest.fixture
def planning_setup(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(
        TINY_STUDY_ROOT,
        root,
        ignore=shutil.ignore_patterns(
            ".research",
            "results",
            "cache",
            "tmp",
            "config.local",
            "analytic-reference.json",
        ),
    )
    (root / "data/analytic-reference.json").write_bytes(ANALYTIC_REFERENCE_BYTES)
    loader = FilesystemConfigurationLoader()
    local = MutableIdentityResolver(_snapshot())
    resolver = DvcPlanningIdentityResolver(
        admission=_admission(_executable(root)),
        inputs={
            "analytic-reference": DvcPlanningInput(
                "data/analytic-reference.json", "data/analytic-reference.json.dvc"
            )
        },
        operation_context=_context(),
        logs=lambda _cmd: _Logs(),
        runner=DvcCommandRunner(launcher=InspectionLauncher(root, names=b"simulate\n")),
        git=GitFacts(root),
        local_resolver=local,
    )
    service = RunConfigurationService(loader, resolver)
    prepared = service.prepare(
        _request(root),
        project_selection=root,
        plan_id=DOMAIN_TEST_VALUES.run_plan_ids[0],
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    return root, resolver, prepared, local


def test_real_planning_resolver_keeps_local_resolution_explicit(planning_setup):
    _root, resolver, prepared, local = planning_setup
    experiment = prepared.context.experiment.model_copy(
        update={
            "execution": ArgvExecution(
                kind="argv",
                argv=("python", "programs/finite_difference.py"),
                working_directory=".",
                environment=(),
            )
        }
    )
    context = replace(prepared.context, experiment=experiment)
    assert resolver.capture(context) == local.snapshot
    assert local.contexts == [context]


@pytest.mark.parametrize(
    "mutation", ["missing-mapping", "undeclared-key", "collection", "duplicate-mapping"]
)
def test_planning_rejects_unsupported_mapping_and_parameter_shapes(
    planning_setup, mutation
):
    root, resolver, prepared, _local = planning_setup
    execution = prepared.context.experiment.execution
    first = execution.parameter_overrides[0]
    overrides = (first,)
    if mutation == "missing-mapping":
        overrides = (first.model_copy(update={"parameter_file": None, "key": None}),)
    elif mutation == "undeclared-key":
        overrides = (first.model_copy(update={"key": "simulation.other"}),)
    elif mutation == "collection":
        (root / "params.toml").write_text("[simulation]\nstep_size = [0.1]\n")
    elif mutation == "duplicate-mapping":
        overrides = (first, first)
    experiment = prepared.context.experiment.model_copy(
        update={
            "execution": execution.model_copy(update={"parameter_overrides": overrides})
        }
    )
    with pytest.raises(FrameworkFailure) as caught:
        resolver.capture(replace(prepared.context, experiment=experiment))
    assert caught.value.code == "capability.unsupported"


def test_planning_freeze_and_submission_recheck_ignored_input_bytes(planning_setup):
    root, resolver, prepared, _local = planning_setup
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    assert resolver.verify_run(run, prepared.context)[0].encoded_value == "0.05"
    (root / "data/analytic-reference.json").write_bytes(b"other input")
    with pytest.raises(FrameworkFailure) as caught:
        resolver.verify_run(run, prepared.context)
    assert caught.value.code == "reference.stale"


def test_resolved_process_unsafe_string_fails_before_freeze(planning_setup):
    _root, resolver, prepared, _local = planning_setup
    execution = prepared.plan.execution
    override = execution.parameter_overrides[0].model_copy(
        update={"values": ("${oc.env:SECRET}",)}
    )
    with pytest.raises(FrameworkFailure) as caught:
        resolver.validate_execution(
            prepared.context,
            execution.model_copy(update={"parameter_overrides": (override,)}),
        )
    assert caught.value.code == "capability.unsupported"

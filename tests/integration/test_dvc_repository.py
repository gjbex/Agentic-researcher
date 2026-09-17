"""Offline WP5 acceptance against the exact Git/DVC reference profile."""

import tomllib
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.dvc import (
    DvcCommandFactory,
    DvcCommandRunner,
    inspect_dvc_executable,
)
from agentic_researcher.adapters.dvc.planning import (
    DvcPlanningIdentityResolver,
    DvcPlanningInput,
    bind_parameter_overrides,
)
from agentic_researcher.adapters.dvc.repository import DvcRepositoryInspector
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FilesystemConfigurationLoader,
)
from agentic_researcher.application.configuration import RunConfigurationService
from agentic_researcher.domain import (
    DvcStageExecution,
    RunRequest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports.dvc import (
    DvcParameterDependency,
    DvcRepositoryLocation,
    DvcStageBindingRequest,
)
from agentic_researcher.ports.errors import FrameworkFailure
from tests.contract.test_dvc_commands import _context, _Logs
from tests.domain_test_values import DOMAIN_TEST_VALUES


def prepare_repository(
    fixture, *, record_dirty=False, experiment_id="mesh-convergence"
):
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id=experiment_id,
    )
    request = RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000091",
        experiment_spec=specification_ref(
            loaded.experiment.value, project_uid=loaded.project.value.project_uid
        ),
        idempotency_key="dvc-plan-1",
        actor="researcher:test",
        parameters=(),
        seeds=(),
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    report = inspect_dvc_executable(
        explicit_executable=fixture.dvc_executable, context=_context()
    )
    resolver = DvcPlanningIdentityResolver(
        admission=report,
        inputs={
            "analytic-reference": DvcPlanningInput(
                "data/analytic-reference.json", "data/analytic-reference.json.dvc"
            )
        },
        logs=lambda _command: _Logs(),
        operation_context=_context(),
        runner=DvcCommandRunner(operational_environment=fixture.environment),
        record_dirty=record_dirty,
    )
    prepared = RunConfigurationService(loader, resolver).prepare(
        request,
        project_selection=fixture.root,
        plan_id=DOMAIN_TEST_VALUES.run_plan_ids[0],
        created_at=DOMAIN_TEST_VALUES.utc_timestamp,
    )
    return prepared, resolver


def test_real_dvc_run_freezes_exact_identities_without_mutation(dvc_repository):
    prepared, resolver = prepare_repository(dvc_repository)
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    identities = {item.id: item.identity for item in run.dependency_identities}
    assert not run.code_identity.dirty
    assert run.code_identity.revision == dvc_repository.baseline_revision
    assert identities["dvc-input-0"].value == raw_octets_digest(
        (dvc_repository.root / "data/analytic-reference.json").read_bytes()
    )
    assert identities["dvc-pipeline"].value == raw_octets_digest(
        (dvc_repository.root / "dvc.yaml").read_bytes()
    )
    assert identities["dvc-version"].value == "3.67.1"
    assert identities["dvc-repository-baseline"].value.endswith("/clean")
    overrides = resolver.verify_run(run, prepared.context)
    command = DvcCommandFactory.experiment_run(
        attempt_name="attempt-1", parameters=overrides, target=run.execution.target
    )
    assert command.arguments == (
        "exp",
        "run",
        "--name",
        "attempt-1",
        "--no-hydra",
        "--set-param",
        "params.toml:simulation.step_size=0.1",
        "simulate",
    )
    dvc_repository.assert_git_clean()
    assert not (dvc_repository.root / "results").exists()


@pytest.mark.parametrize(
    "path",
    [
        "dvc.yaml",
        "params.toml",
        "data/analytic-reference.json",
        "data/analytic-reference.json.dvc",
        "dvc.lock",
        ".dvc/config.local",
    ],
)
def test_post_freeze_drift_is_stale_before_mutation(dvc_repository, path):
    prepared, resolver = prepare_repository(dvc_repository)
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    original_ref = run.exact_ref()
    file = dvc_repository.root / path
    file.write_bytes(file.read_bytes() + b"\n")
    with pytest.raises(FrameworkFailure) as caught:
        resolver.verify_run(run, prepared.context)
    assert caught.value.code == "reference.stale"
    assert caught.value.error.error.effect == "none"
    assert run.exact_ref() == original_ref
    assert not (dvc_repository.root / "results").exists()


def test_dirty_baseline_requires_both_project_policy_and_explicit_recording(
    dvc_repository,
):
    source = dvc_repository.root / "programs/finite_difference.py"
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(FrameworkFailure) as caught:
        prepare_repository(dvc_repository, record_dirty=True)
    assert caught.value.code == "state.dirty-repository"
    project = dvc_repository.root / "project.toml"
    project.write_text(
        project.read_text().replace(
            'default_executor_id = "dvc"',
            'default_executor_id = "dvc"\nallow_dirty_dvc_execution = true',
        )
    )
    with pytest.raises(FrameworkFailure) as caught:
        prepare_repository(dvc_repository)
    assert caught.value.code == "state.dirty-repository"
    prepared, resolver = prepare_repository(dvc_repository, record_dirty=True)
    run = prepared.freeze(
        run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=DOMAIN_TEST_VALUES.utc_timestamp
    )
    assert run.code_identity.dirty
    assert len(run.code_identity.dirty_tree_digest) == 64
    resolver.verify_run(run, prepared.context)
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(FrameworkFailure) as caught:
        resolver.verify_run(run, prepared.context)
    assert caught.value.code == "reference.stale"


def test_qualified_stage_and_working_directory_are_resolved_by_real_dvc(dvc_repository):
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(dvc_repository.root),
        study_id="finite-difference-convergence",
        experiment_id="mesh-convergence",
    )
    report = inspect_dvc_executable(
        explicit_executable=dvc_repository.dvc_executable, context=_context()
    )
    with AnchoredPathResolver(
        dvc_repository.root, loaded.project.value, context=_context()
    ) as resolver:
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        inspector = DvcRepositoryInspector(
            resolver=resolver,
            admission=report,
            runner=DvcCommandRunner(operational_environment=dvc_repository.environment),
            logs=lambda _command: _Logs(),
        )
        binding = inspector.resolve_stage(
            DvcStageBindingRequest(
                DvcRepositoryLocation(root, root), "dvc.yaml:simulate"
            ),
            context=_context(),
        )
        assert binding.parameter_dependencies[0].key == "simulation.step_size"
        # A nested concrete pipeline proves cwd-relative qualification and
        # pipeline-relative parameter-file authorization independently.
        nested = dvc_repository.root / "nested"
        nested.mkdir()
        (nested / "dvc.yaml").write_text(
            "stages:\n  solve:\n    cmd: echo solve\n    params:\n      - params.toml: [solver.step]\n"
        )
        (nested / "params.toml").write_text("[solver]\nstep = 0.1\n")
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        nested_binding = inspector.resolve_stage(
            DvcStageBindingRequest(
                DvcRepositoryLocation(root, root), "nested/dvc.yaml:solve"
            ),
            context=_context(),
        )
        assert nested_binding.parameter_dependencies[0].parameter_file == "params.toml"
        cwd = resolver.authorize(
            "nested", "read", expected_kind="directory", context=_context()
        )
        assert (
            inspector.resolve_stage(
                DvcStageBindingRequest(DvcRepositoryLocation(root, cwd), "solve"),
                context=_context(),
            ).parameter_dependencies
            == nested_binding.parameter_dependencies
        )


def test_real_dvc_accepts_encoded_scalars_without_sweep_or_type_coercion(
    dvc_repository,
):
    nested = dvc_repository.root / "scalars"
    nested.mkdir()
    (nested / "dvc.yaml").write_text(
        "stages:\n  probe:\n    cmd: echo scalar-probe\n    params:\n      - params.toml: [enabled, steps, step, mode]\n"
    )
    (nested / "params.toml").write_text(
        'enabled = false\nsteps = 0\nstep = 0.0\nmode = ""\n'
    )
    dvc_repository.git("add", "scalars")
    dvc_repository.git("commit", "--quiet", "-m", "Add scalar override contract probe")
    values = {
        "enabled": True,
        "steps": 7,
        "step": 1e-100,
        "mode": 'true,range(1,3)="λ" \\ hi',
    }
    execution = DvcStageExecution(
        kind="dvc-stage",
        target="scalars/dvc.yaml:probe",
        working_directory=".",
        environment=(),
        parameter_overrides=tuple(
            {
                "parameter_id": key,
                "parameter_file": "params.toml",
                "key": key,
                "values": (value,),
            }
            for key, value in values.items()
        ),
    )
    binding = SimpleNamespace(
        target=execution.target,
        parameter_dependencies=tuple(
            DvcParameterDependency("params.toml", key) for key in values
        ),
    )
    command = DvcCommandFactory.experiment_run(
        attempt_name="scalar-probe",
        parameters=bind_parameter_overrides(execution, binding),
        target=execution.target,
    )
    dvc_repository.dvc(*command.arguments)
    actual = tomllib.loads((nested / "params.toml").read_text())
    assert actual == values
    assert all(type(actual[key]) is type(value) for key, value in values.items())

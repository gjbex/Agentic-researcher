"""Inspection port contract using deterministic admitted CLI responses."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from agentic_researcher.adapters.dvc import DvcCommandRunner
from agentic_researcher.adapters.dvc.planning import bind_parameter_overrides
from agentic_researcher.adapters.dvc.repository import DvcRepositoryInspector
from agentic_researcher.adapters.filesystem import AnchoredPathResolver
from agentic_researcher.domain import DvcStageExecution, raw_octets_digest
from agentic_researcher.ports.dvc import (
    DvcParameterDependency,
    DvcRepositoryLocation,
    DvcStageBindingRequest,
)
from agentic_researcher.ports.errors import FrameworkFailure
from tests.contract.test_dvc_commands import (
    _admission,
    _context,
    _executable,
    _Logs,
    _Process,
)
from tests.unit.test_artifact_finalization import _local_project


class InspectionLauncher:
    def __init__(self, root: Path, *, names: bytes = b"solve\n"):
        self.root = root
        self.names = names
        self.calls = []
        self.version = b"3.67.1\n"

    def launch(self, argv, **options):
        self.calls.append((argv, options))
        if argv[1:] == ("--version",):
            return _Process(stdout=self.version)
        payload = (
            str(self.root).encode() + b"\n" if argv[1:] == ("root",) else self.names
        )
        return _Process(stdout=payload)


def test_named_stage_binding_pins_octets_and_parameter_projection(tmp_path):
    payload = (
        b"stages: {solve: {cmd: arbitrary, params: [{params.toml: [solver.step]}]}}\n"
    )
    (tmp_path / "dvc.yaml").write_bytes(payload)
    (tmp_path / "params.toml").write_text("[solver]\nstep = 0.1\n")
    launcher = InspectionLauncher(tmp_path)
    executable = _executable(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        inspector = DvcRepositoryInspector(
            resolver=resolver,
            admission=_admission(executable),
            runner=DvcCommandRunner(launcher=launcher),
            logs=lambda _cmd: _Logs(),
        )
        result = inspector.resolve_stage(
            DvcStageBindingRequest(DvcRepositoryLocation(root, root), "solve"),
            context=_context(),
        )
        assert result.identities[0].identity.value == raw_octets_digest(payload)
        assert result.parameter_dependencies[0].key == "solver.step"
        assert result.identities[1].identity.value == "absent"
        assert result.evidence.effect == "none"
        assert launcher.calls[0][0] == (
            "dvc",
            "stage",
            "list",
            "--name-only",
            "--fail",
            "dvc.yaml",
        )


@pytest.mark.parametrize(
    "target", ["../dvc.yaml:solve", "/dvc.yaml:solve", "solve other", "--all", "solve*"]
)
def test_unsafe_targets_fail_before_any_cli_call(tmp_path, target):
    launcher = InspectionLauncher(tmp_path)
    executable = _executable(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        inspector = DvcRepositoryInspector(
            resolver=resolver,
            admission=_admission(executable),
            runner=DvcCommandRunner(launcher=launcher),
            logs=lambda _cmd: _Logs(),
        )
        with pytest.raises(FrameworkFailure) as caught:
            inspector.resolve_stage(
                DvcStageBindingRequest(DvcRepositoryLocation(root, root), target),
                context=_context(),
            )
        assert caught.value.code == "input.invalid"
    assert launcher.calls == []


@pytest.mark.parametrize(
    "names,code",
    [
        (b"solve\nsolve\n", "capability.unsupported"),
        (b"other\n", "reference.not-found"),
        (b"--all\n", "capability.unsupported"),
    ],
)
def test_unsupported_or_missing_stage_list_never_guesses(tmp_path, names, code):
    (tmp_path / "dvc.yaml").write_text("stages: {solve: {cmd: arbitrary}}\n")
    executable = _executable(tmp_path)
    with AnchoredPathResolver(
        tmp_path, _local_project(), context=_context()
    ) as resolver:
        root = resolver.authorize(
            ".", "read", expected_kind="directory", context=_context()
        )
        inspector = DvcRepositoryInspector(
            resolver=resolver,
            admission=_admission(executable),
            runner=DvcCommandRunner(launcher=InspectionLauncher(tmp_path, names=names)),
            logs=lambda _cmd: _Logs(),
        )
        with pytest.raises(FrameworkFailure) as caught:
            inspector.resolve_stage(
                DvcStageBindingRequest(DvcRepositoryLocation(root, root), "solve"),
                context=_context(),
            )
        assert caught.value.code == code


def _execution(overrides):
    return DvcStageExecution(
        kind="dvc-stage",
        target="nested/dvc.yaml:solve",
        working_directory=".",
        environment=(),
        parameter_overrides=overrides,
    )


def test_scalar_mapping_order_and_pipeline_relative_file_arguments():
    execution = _execution(
        tuple(
            {
                "parameter_id": id,
                "parameter_file": "params.toml",
                "key": key,
                "values": (value,),
            }
            for id, key, value in [
                ("enabled", "solver.enabled", True),
                ("steps", "solver.steps", 10),
                ("step", "solver.step", 0.125),
                ("mode", "solver.mode", "a,b"),
            ]
        )
    )
    binding = SimpleNamespace(
        target=execution.target,
        parameter_dependencies=tuple(
            DvcParameterDependency(item.parameter_file, item.key)
            for item in execution.parameter_overrides
        ),
    )
    result = bind_parameter_overrides(execution, binding)
    assert tuple(item.encoded_value for item in result) == (
        "true",
        "10",
        "0.125",
        '"a,b"',
    )
    assert tuple(item.parameter_file for item in result) == ("nested/params.toml",) * 4


@pytest.mark.parametrize(
    "overrides,dependencies",
    [
        (({"parameter_id": "step", "values": (0.1,)},), ()),
        (
            (
                {
                    "parameter_id": "step",
                    "values": (0.1,),
                    "parameter_file": "params.toml",
                    "key": "step",
                },
            ),
            (),
        ),
        (
            (
                {
                    "parameter_id": "step",
                    "values": (0.1, 0.2),
                    "parameter_file": "params.toml",
                    "key": "step",
                },
            ),
            (DvcParameterDependency("params.toml", "step"),),
        ),
        (
            (
                {
                    "parameter_id": "step",
                    "values": (0.1,),
                    "parameter_file": "params.toml",
                    "key": "step",
                },
            ),
            (DvcParameterDependency("params.toml", "step"),) * 2,
        ),
        (
            tuple(
                {
                    "parameter_id": id,
                    "values": (0.1,),
                    "parameter_file": "params.toml",
                    "key": "step",
                }
                for id in ("step", "other-step")
            ),
            (DvcParameterDependency("params.toml", "step"),),
        ),
    ],
)
def test_missing_duplicate_ambiguous_and_sweep_mappings(overrides, dependencies):
    execution = _execution(overrides)
    with pytest.raises(ValueError):
        bind_parameter_overrides(
            execution,
            SimpleNamespace(
                target=execution.target, parameter_dependencies=dependencies
            ),
        )

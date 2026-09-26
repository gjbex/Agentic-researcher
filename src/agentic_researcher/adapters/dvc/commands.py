"""Closed, adapter-owned DVC command construction."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, TypeAlias

from agentic_researcher.adapters.dvc.parameters import parse_stage_target

DvcOutputContract: TypeAlias = Literal[
    "dvc-version-line-v1",
    "dvc-bounded-text-v1",
    "dvc-json-object-v1",
    "dvc-json-array-v1",
    "dvc-exit-status-v1",
]
DvcCommandOperation: TypeAlias = Literal[
    "version",
    "capability-probe",
    "repository-root",
    "stage-list",
    "status",
    "initialize",
    "add",
    "checkout",
    "pull",
    "local-config",
    "remote-add",
    "push",
    "experiment-run",
    "experiment-show",
    "experiment-diff",
    "data-diff",
    "retention-branch",
]

_COMMAND_TOKEN = object()
_SAFE_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
_PARAMETER_KEY = re.compile(r"^[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*$")
_FULL_OBJECT_ID = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


@dataclass(frozen=True, slots=True)
class DvcCapabilitySpec:
    """One admitted command surface and its side-effect-free help probe."""

    id: str
    help_argv: tuple[str, ...]
    surface: str
    machine_output: Literal["json", "bounded-text", "exit-status"]
    required_markers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DvcParameterOverride:
    """One adapter-encoded scalar mapping, never a raw caller option."""

    parameter_file: str | None
    key: str
    encoded_value: str


DVC_CAPABILITY_SPECS = (
    DvcCapabilitySpec(
        id="initialize",
        help_argv=("init", "--help"),
        surface="dvc init",
        machine_output="exit-status",
        required_markers=("usage: dvc init",),
    ),
    DvcCapabilitySpec(
        id="add",
        help_argv=("add", "--help"),
        surface="dvc add",
        machine_output="exit-status",
        required_markers=("usage: dvc add",),
    ),
    DvcCapabilitySpec(
        id="repository-root",
        help_argv=("root", "--help"),
        surface="dvc root",
        machine_output="bounded-text",
        required_markers=("usage: dvc root",),
    ),
    DvcCapabilitySpec(
        id="stage-list",
        help_argv=("stage", "list", "--help"),
        surface="dvc stage list --name-only --fail",
        machine_output="bounded-text",
        required_markers=("--name-only", "--fail"),
    ),
    DvcCapabilitySpec(
        id="status-json",
        help_argv=("status", "--help"),
        surface="dvc status --json --no-updates",
        machine_output="json",
        required_markers=("--json", "--no-updates"),
    ),
    DvcCapabilitySpec(
        id="checkout",
        help_argv=("checkout", "--help"),
        surface="dvc checkout --with-deps",
        machine_output="exit-status",
        required_markers=("--with-deps",),
    ),
    DvcCapabilitySpec(
        id="pull",
        help_argv=("pull", "--help"),
        surface="dvc pull --with-deps --remote",
        machine_output="exit-status",
        required_markers=("--with-deps", "--remote"),
    ),
    DvcCapabilitySpec(
        id="local-config",
        help_argv=("config", "--help"),
        surface="dvc config --local",
        machine_output="exit-status",
        required_markers=("--local",),
    ),
    DvcCapabilitySpec(
        id="remote-add",
        help_argv=("remote", "add", "--help"),
        surface="dvc remote add --local --force",
        machine_output="exit-status",
        required_markers=("--local", "--force"),
    ),
    DvcCapabilitySpec(
        id="push",
        help_argv=("push", "--help"),
        surface="dvc push --remote",
        machine_output="exit-status",
        required_markers=("--remote",),
    ),
    DvcCapabilitySpec(
        id="experiment-run",
        help_argv=("exp", "run", "--help"),
        surface="dvc exp run --name --no-hydra --set-param",
        machine_output="exit-status",
        required_markers=("--name", "--no-hydra", "--set-param"),
    ),
    DvcCapabilitySpec(
        id="experiment-show-json",
        help_argv=("exp", "show", "--help"),
        surface="dvc exp show --json --sha --rev",
        machine_output="json",
        required_markers=("--json", "--sha", "--rev"),
    ),
    DvcCapabilitySpec(
        id="experiment-diff-json",
        help_argv=("exp", "diff", "--help"),
        surface="dvc exp diff --json --all --param-deps",
        machine_output="json",
        required_markers=("--json", "--all", "--param-deps"),
    ),
    DvcCapabilitySpec(
        id="data-diff-json",
        help_argv=("diff", "--help"),
        surface="dvc diff --json --show-hash",
        machine_output="json",
        required_markers=("--json", "--show-hash"),
    ),
    DvcCapabilitySpec(
        id="retention-branch",
        help_argv=("exp", "branch", "--help"),
        surface="dvc exp branch",
        machine_output="exit-status",
        required_markers=("usage: dvc experiments branch",),
    ),
)
_CAPABILITY_BY_ID = {spec.id: spec for spec in DVC_CAPABILITY_SPECS}


@dataclass(frozen=True, slots=True)
class DvcCommand:
    """One closed DVC argv suffix constructed by this adapter."""

    operation: DvcCommandOperation
    arguments: tuple[str, ...]
    output_contract: DvcOutputContract
    required_capabilities: tuple[str, ...]
    mutating: bool
    _token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _COMMAND_TOKEN:
            raise TypeError("DVC commands must be constructed by DvcCommandFactory")


def _command(
    operation: DvcCommandOperation,
    *arguments: str,
    output: DvcOutputContract,
    capabilities: tuple[str, ...] = (),
    mutating: bool = False,
) -> DvcCommand:
    return DvcCommand(
        operation=operation,
        arguments=arguments,
        output_contract=output,
        required_capabilities=capabilities,
        mutating=mutating,
        _token=_COMMAND_TOKEN,
    )


def _require_adapter_command(command: object) -> DvcCommand:
    if not isinstance(command, DvcCommand) or command._token is not _COMMAND_TOKEN:
        raise TypeError("the DVC runner accepts only adapter-built commands")
    return command


def _safe_operand(value: str, *, label: str) -> str:
    if (
        not value
        or value.startswith("-")
        or "\x00" in value
        or "\n" in value
        or "\r" in value
    ):
        raise ValueError(f"{label} is not a safe DVC operand")
    return value


def _target(value: str) -> str:
    value = _safe_operand(value, label="target")
    if any(character in value for character in "*?[]"):
        raise ValueError("target wildcards are not supported")
    return value


def _name(value: str, *, label: str) -> str:
    if _SAFE_NAME.fullmatch(value) is None:
        raise ValueError(f"{label} is not a supported DVC name")
    return value


def _object_id(value: str) -> str:
    if _FULL_OBJECT_ID.fullmatch(value) is None:
        raise ValueError("a full lowercase Git object ID is required")
    return value


def _branch_name(value: str) -> str:
    value = _safe_operand(value, label="branch name")
    if (
        value.startswith("/")
        or value.endswith(("/", "."))
        or ".." in value
        or "@{" in value
        or "\\" in value
        or any(character.isspace() for character in value)
    ):
        raise ValueError("branch name is not a safe Git branch operand")
    return value


def _parameter_argument(parameter: DvcParameterOverride) -> str:
    key = parameter.key
    if _PARAMETER_KEY.fullmatch(key) is None:
        raise ValueError("parameter key is not a supported dotted scalar key")
    prefix = ""
    if parameter.parameter_file is not None:
        path = _safe_operand(parameter.parameter_file, label="parameter file")
        parts = path.split("/")
        if (
            path.startswith("/")
            or "\\" in path
            or ":" in path
            or "=" in path
            or any(part in {"", ".", ".."} for part in parts)
        ):
            raise ValueError("parameter file must be a portable relative path")
        prefix = f"{path}:"
    value = parameter.encoded_value
    if "\x00" in value or "\n" in value or "\r" in value:
        raise ValueError("encoded parameter value is not process-safe")
    return f"{prefix}{key}={value}"


class DvcCommandFactory:
    """Construct only the DVC 3.67 command surfaces admitted by ADR 0003."""

    @staticmethod
    def version() -> DvcCommand:
        return _command("version", "--version", output="dvc-version-line-v1")

    @staticmethod
    def initialize() -> DvcCommand:
        return _command(
            "initialize",
            "init",
            output="dvc-exit-status-v1",
            capabilities=("initialize",),
            mutating=True,
        )

    @staticmethod
    def add(target: str) -> DvcCommand:
        return _command(
            "add",
            "add",
            _target(target),
            output="dvc-exit-status-v1",
            capabilities=("add",),
            mutating=True,
        )

    @staticmethod
    def capability_probe(capability_id: str) -> DvcCommand:
        try:
            spec = _CAPABILITY_BY_ID[capability_id]
        except KeyError:
            raise ValueError("unknown DVC capability probe") from None
        return _command(
            "capability-probe",
            *spec.help_argv,
            output="dvc-bounded-text-v1",
        )

    @staticmethod
    def repository_root() -> DvcCommand:
        return _command(
            "repository-root",
            "root",
            output="dvc-bounded-text-v1",
            capabilities=("repository-root",),
        )

    @staticmethod
    def stage_list(dvc_file: str | None = None) -> DvcCommand:
        arguments = ["stage", "list", "--name-only", "--fail"]
        if dvc_file is not None:
            arguments.append(_target(dvc_file))
        return _command(
            "stage-list",
            *arguments,
            output="dvc-bounded-text-v1",
            capabilities=("stage-list",),
        )

    @staticmethod
    def status(target: str | None = None) -> DvcCommand:
        arguments = ["status", "--json", "--no-updates"]
        if target is not None:
            arguments.append(_target(target))
        return _command(
            "status",
            *arguments,
            output="dvc-json-object-v1",
            capabilities=("status-json",),
        )

    @staticmethod
    def checkout(target: str) -> DvcCommand:
        return _command(
            "checkout",
            "checkout",
            "--with-deps",
            _target(target),
            output="dvc-exit-status-v1",
            capabilities=("checkout",),
            mutating=True,
        )

    @staticmethod
    def pull(*, remote: str, target: str) -> DvcCommand:
        return _command(
            "pull",
            "pull",
            "--with-deps",
            "--remote",
            _name(remote, label="remote"),
            _target(target),
            output="dvc-exit-status-v1",
            capabilities=("pull",),
            mutating=True,
        )

    @staticmethod
    def configure_cache(*, directory: str) -> tuple[DvcCommand, DvcCommand]:
        directory = _safe_operand(directory, label="cache directory")
        return (
            _command(
                "local-config",
                "config",
                "--local",
                "cache.dir",
                directory,
                output="dvc-exit-status-v1",
                capabilities=("local-config",),
                mutating=True,
            ),
            _command(
                "local-config",
                "config",
                "--local",
                "cache.type",
                "copy",
                output="dvc-exit-status-v1",
                capabilities=("local-config",),
                mutating=True,
            ),
        )

    @staticmethod
    def remote_add(*, name: str, directory: str) -> DvcCommand:
        return _command(
            "remote-add",
            "remote",
            "add",
            "--local",
            "--force",
            _name(name, label="remote"),
            _safe_operand(directory, label="remote directory"),
            output="dvc-exit-status-v1",
            capabilities=("remote-add",),
            mutating=True,
        )

    @staticmethod
    def push(*, remote: str, targets: tuple[str, ...]) -> DvcCommand:
        if not targets or len(targets) != len(set(targets)):
            raise ValueError("DVC push requires unique explicit targets")
        return _command(
            "push",
            "push",
            "--remote",
            _name(remote, label="remote"),
            *(_target(target) for target in targets),
            output="dvc-exit-status-v1",
            capabilities=("push",),
            mutating=True,
        )

    @staticmethod
    def experiment_run(
        *,
        attempt_name: str,
        parameters: tuple[DvcParameterOverride, ...],
        target: str,
    ) -> DvcCommand:
        parse_stage_target(target)
        arguments = ["exp", "run", "--name", _name(attempt_name, label="attempt")]
        arguments.append("--no-hydra")
        for parameter in parameters:
            arguments.extend(("--set-param", _parameter_argument(parameter)))
        arguments.append(_target(target))
        return _command(
            "experiment-run",
            *arguments,
            output="dvc-exit-status-v1",
            capabilities=("experiment-run",),
            mutating=True,
        )

    @staticmethod
    def experiment_show(baseline_oid: str) -> DvcCommand:
        return _command(
            "experiment-show",
            "exp",
            "show",
            "--json",
            "--sha",
            "--rev",
            _object_id(baseline_oid),
            output="dvc-json-array-v1",
            capabilities=("experiment-show-json",),
        )

    @staticmethod
    def experiment_diff(left_oid: str, right_oid: str) -> DvcCommand:
        return _command(
            "experiment-diff",
            "exp",
            "diff",
            "--json",
            "--all",
            "--param-deps",
            _object_id(left_oid),
            _object_id(right_oid),
            output="dvc-json-object-v1",
            capabilities=("experiment-diff-json",),
        )

    @staticmethod
    def data_diff(left_oid: str, right_oid: str) -> DvcCommand:
        return _command(
            "data-diff",
            "diff",
            "--json",
            "--show-hash",
            _object_id(left_oid),
            _object_id(right_oid),
            output="dvc-json-object-v1",
            capabilities=("data-diff-json",),
        )

    @staticmethod
    def retention_branch(experiment_oid: str, branch_name: str) -> DvcCommand:
        return _command(
            "retention-branch",
            "exp",
            "branch",
            _object_id(experiment_oid),
            _branch_name(branch_name),
            output="dvc-exit-status-v1",
            capabilities=("retention-branch",),
            mutating=True,
        )


__all__ = [
    "DVC_CAPABILITY_SPECS",
    "DvcCapabilitySpec",
    "DvcCommand",
    "DvcCommandFactory",
    "DvcCommandOperation",
    "DvcOutputContract",
    "DvcParameterOverride",
]

"""Side-effect-free DVC executable and capability admission."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeAlias

from agentic_researcher.ports.errors import (
    OperationContext,
    framework_failure,
)

DVC_ADAPTER_VERSION = "dvc-cli-v1"
DVC_REFERENCE_VERSION = "3.67.1"
DVC_MINIMUM_VERSION = (3, 67, 1)
DVC_EXCLUSIVE_MAXIMUM_VERSION = (3, 68, 0)

_MAX_VERSION_OUTPUT_BYTES = 4_096
_MAX_HELP_OUTPUT_BYTES = 1_048_576
_DEFAULT_PROBE_TIMEOUT_SECONDS = 10.0
_STABLE_VERSION_PATTERN = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(.*)$"
)
_QUALIFIED_SHA256_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
_PRERELEASE_PATTERN = re.compile(r"^(?:a|b|rc|dev)[0-9]", re.IGNORECASE)

VersionStatus: TypeAlias = Literal[
    "compatible",
    "below-range",
    "above-range",
    "prerelease",
    "modified",
    "malformed",
]
MachineOutputKind: TypeAlias = Literal["json", "bounded-text", "exit-status"]
CapabilityFailureCode: TypeAlias = Literal[
    "capability.unavailable", "capability.unsupported"
]


@dataclass(frozen=True, slots=True)
class DvcVersion:
    """A fully parsed DVC version, including any unadmitted suffix."""

    major: int
    minor: int
    patch: int
    suffix: str | None

    @property
    def release(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    @property
    def normalized(self) -> str:
        suffix = self.suffix or ""
        return f"{self.major}.{self.minor}.{self.patch}{suffix}"


@dataclass(frozen=True, slots=True)
class DvcVersionAssessment:
    """Compatibility assessment for the exact reported DVC version."""

    raw: str
    parsed: DvcVersion | None
    status: VersionStatus

    @property
    def compatible(self) -> bool:
        return self.status == "compatible"


@dataclass(frozen=True, slots=True)
class DvcExecutableIdentity:
    """Portable executable identity plus explicitly diagnostic local paths."""

    selected_by: Literal["explicit", "search-path"]
    selected_path: Path
    physical_path: Path
    content_digest: str

    @property
    def portable_value(self) -> str:
        return self.content_digest


@dataclass(frozen=True, slots=True)
class DvcCapabilityReport:
    """One operation-specific, side-effect-free DVC capability probe."""

    id: str
    surface: str
    machine_output: MachineOutputKind
    available: bool
    detail: str
    failure_code: CapabilityFailureCode | None = None


@dataclass(frozen=True, slots=True)
class DvcAdmissionReport:
    """Exact executable, version, adapter, runtime, and capability facts."""

    adapter_version: str
    executable: DvcExecutableIdentity
    version: DvcVersionAssessment
    runtime_identity: str | None
    runtime_detail: str
    capabilities: tuple[DvcCapabilityReport, ...]

    def capability(self, capability_id: str) -> DvcCapabilityReport | None:
        return next(
            (
                capability
                for capability in self.capabilities
                if capability.id == capability_id
            ),
            None,
        )


@dataclass(frozen=True, slots=True)
class _CapabilitySpec:
    id: str
    help_argv: tuple[str, ...]
    surface: str
    machine_output: MachineOutputKind
    required_markers: tuple[str, ...]


_CAPABILITY_SPECS = (
    _CapabilitySpec(
        id="repository-root",
        help_argv=("root", "--help"),
        surface="dvc root",
        machine_output="bounded-text",
        required_markers=("usage: dvc root",),
    ),
    _CapabilitySpec(
        id="stage-list",
        help_argv=("stage", "list", "--help"),
        surface="dvc stage list --name-only --fail",
        machine_output="bounded-text",
        required_markers=("--name-only", "--fail"),
    ),
    _CapabilitySpec(
        id="status-json",
        help_argv=("status", "--help"),
        surface="dvc status --json --no-updates",
        machine_output="json",
        required_markers=("--json", "--no-updates"),
    ),
    _CapabilitySpec(
        id="checkout",
        help_argv=("checkout", "--help"),
        surface="dvc checkout --with-deps",
        machine_output="exit-status",
        required_markers=("--with-deps",),
    ),
    _CapabilitySpec(
        id="pull",
        help_argv=("pull", "--help"),
        surface="dvc pull --with-deps --remote",
        machine_output="exit-status",
        required_markers=("--with-deps", "--remote"),
    ),
    _CapabilitySpec(
        id="experiment-run",
        help_argv=("exp", "run", "--help"),
        surface="dvc exp run --name --no-hydra --set-param",
        machine_output="exit-status",
        required_markers=("--name", "--no-hydra", "--set-param"),
    ),
    _CapabilitySpec(
        id="experiment-show-json",
        help_argv=("exp", "show", "--help"),
        surface="dvc exp show --json --sha --rev",
        machine_output="json",
        required_markers=("--json", "--sha", "--rev"),
    ),
    _CapabilitySpec(
        id="experiment-diff-json",
        help_argv=("exp", "diff", "--help"),
        surface="dvc exp diff --json --all --param-deps",
        machine_output="json",
        required_markers=("--json", "--all", "--param-deps"),
    ),
    _CapabilitySpec(
        id="data-diff-json",
        help_argv=("diff", "--help"),
        surface="dvc diff --json --show-hash",
        machine_output="json",
        required_markers=("--json", "--show-hash"),
    ),
    _CapabilitySpec(
        id="retention-branch",
        help_argv=("exp", "branch", "--help"),
        surface="dvc exp branch",
        machine_output="exit-status",
        required_markers=("usage: dvc experiments branch",),
    ),
)

REQUIRED_DVC_CAPABILITIES = tuple(spec.id for spec in _CAPABILITY_SPECS)


def assess_dvc_version(raw: str) -> DvcVersionAssessment:
    """Parse and assess one exact, undecorated DVC version line."""
    match = _STABLE_VERSION_PATTERN.fullmatch(raw)
    if match is None:
        return DvcVersionAssessment(raw=raw, parsed=None, status="malformed")

    suffix = match.group(4) or None
    parsed = DvcVersion(
        major=int(match.group(1)),
        minor=int(match.group(2)),
        patch=int(match.group(3)),
        suffix=suffix,
    )
    if suffix is not None:
        if "+" in suffix or suffix.startswith((".post", "-", ".dirty")):
            status: VersionStatus = "modified"
        elif _PRERELEASE_PATTERN.match(suffix) or suffix.startswith(".dev"):
            status = "prerelease"
        else:
            status = "malformed"
        return DvcVersionAssessment(raw=raw, parsed=parsed, status=status)

    if parsed.release < DVC_MINIMUM_VERSION:
        return DvcVersionAssessment(raw=raw, parsed=parsed, status="below-range")
    if parsed.release >= DVC_EXCLUSIVE_MAXIMUM_VERSION:
        return DvcVersionAssessment(raw=raw, parsed=parsed, status="above-range")
    return DvcVersionAssessment(raw=raw, parsed=parsed, status="compatible")


def inspect_dvc_executable(
    *,
    context: OperationContext,
    explicit_executable: str | os.PathLike[str] | None = None,
    search_path: str | None = None,
    expected_content_digest: str | None = None,
    timeout_seconds: float = _DEFAULT_PROBE_TIMEOUT_SECONDS,
) -> DvcAdmissionReport:
    """Resolve, fingerprint, and probe a DVC executable without repository mutation."""
    executable = _resolve_executable(
        context=context,
        explicit_executable=explicit_executable,
        search_path=search_path,
    )
    if expected_content_digest is not None:
        if _QUALIFIED_SHA256_PATTERN.fullmatch(expected_content_digest) is None:
            raise framework_failure(
                "input.invalid",
                "The expected DVC executable digest is malformed.",
                context=context,
                retry="never",
                effect="none",
                details={"identity_kind": "sha256"},
            )
        if executable.content_digest != expected_content_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The selected DVC executable does not match its trusted identity.",
                context=context,
                retry="after-change",
                effect="none",
                details={
                    "expected_digest": expected_content_digest,
                    "actual_digest": executable.content_digest,
                },
            )

    version_result = _run_probe(
        executable.physical_path,
        ("--version",),
        timeout_seconds=timeout_seconds,
    )
    if version_result.timed_out or version_result.returncode != 0:
        details: dict[str, bool | int | float | str] = {
            "probe": "dvc-version",
        }
        if version_result.returncode is not None:
            details["exit_status"] = version_result.returncode
        raise framework_failure(
            "capability.unavailable",
            "The selected DVC executable could not report its version.",
            context=context,
            retry="after-change",
            effect="none",
            details=details,
        )
    raw_version = _decode_single_line_version(version_result.stdout, context=context)
    assessment = assess_dvc_version(raw_version)

    capabilities = tuple(
        _probe_capability(
            executable.physical_path,
            spec,
            timeout_seconds=timeout_seconds,
        )
        for spec in _CAPABILITY_SPECS
    )
    return DvcAdmissionReport(
        adapter_version=DVC_ADAPTER_VERSION,
        executable=executable,
        version=assessment,
        runtime_identity=None,
        runtime_detail=(
            "unavailable: DVC 3.67.1 exposes no admitted machine-readable "
            "runtime identity"
        ),
        capabilities=capabilities,
    )


def require_dvc_mutation(
    report: DvcAdmissionReport,
    *,
    required_capabilities: tuple[str, ...],
    context: OperationContext,
) -> None:
    """Reject a mutating operation unless version and capabilities are admitted."""
    if not report.version.compatible:
        raise framework_failure(
            "capability.incompatible",
            "The selected DVC version is not admitted for mutation.",
            context=context,
            retry="after-change",
            effect="none",
            details={
                "dvc_version": report.version.raw,
                "version_status": report.version.status,
            },
        )

    missing = tuple(
        capability_id
        for capability_id in required_capabilities
        if (capability := report.capability(capability_id)) is None
        or not capability.available
    )
    if not missing:
        return

    unavailable = any(
        capability is not None and capability.failure_code == "capability.unavailable"
        for capability_id in missing
        if (capability := report.capability(capability_id)) is not None
    )
    code: CapabilityFailureCode = (
        "capability.unavailable" if unavailable else "capability.unsupported"
    )
    raise framework_failure(
        code,
        "The selected DVC executable lacks a required operation capability.",
        context=context,
        retry="after-change",
        effect="none",
        details={"capabilities": ",".join(missing)},
    )


@dataclass(frozen=True, slots=True)
class _ProbeResult:
    returncode: int | None
    stdout: bytes
    stderr: bytes
    timed_out: bool


def _resolve_executable(
    *,
    context: OperationContext,
    explicit_executable: str | os.PathLike[str] | None,
    search_path: str | None,
) -> DvcExecutableIdentity:
    if explicit_executable is not None:
        selected_by: Literal["explicit", "search-path"] = "explicit"
        selected_path = Path(explicit_executable)
        if not selected_path.is_absolute():
            raise framework_failure(
                "input.invalid",
                "An explicitly selected DVC executable path must be absolute.",
                context=context,
                retry="never",
                effect="none",
                details={"selection": "explicit"},
            )
    else:
        selected_by = "search-path"
        found = shutil.which("dvc", path=search_path)
        if found is None:
            raise framework_failure(
                "capability.unavailable",
                "No DVC executable is available from the selected environment.",
                context=context,
                retry="after-change",
                effect="none",
                details={"selection": "search-path"},
            )
        selected_path = Path(found)

    try:
        physical_path = selected_path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise framework_failure(
            "capability.unavailable",
            "The selected DVC executable is unavailable.",
            context=context,
            retry="after-change",
            effect="none",
            details={"selection": selected_by},
        ) from None
    if not physical_path.is_file() or not os.access(physical_path, os.X_OK):
        raise framework_failure(
            "capability.unavailable",
            "The selected DVC executable is not an executable file.",
            context=context,
            retry="after-change",
            effect="none",
            details={"selection": selected_by},
        )
    try:
        content_digest = (
            "sha256:" + hashlib.sha256(physical_path.read_bytes()).hexdigest()
        )
    except OSError:
        raise framework_failure(
            "capability.unavailable",
            "The selected DVC executable could not be identified.",
            context=context,
            retry="after-change",
            effect="none",
            details={"selection": selected_by},
        ) from None
    return DvcExecutableIdentity(
        selected_by=selected_by,
        selected_path=selected_path,
        physical_path=physical_path,
        content_digest=content_digest,
    )


def _run_probe(
    executable: Path,
    arguments: tuple[str, ...],
    *,
    timeout_seconds: float,
) -> _ProbeResult:
    environment = {
        "DVC_NO_ANALYTICS": "1",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PATH": os.environ.get("PATH", ""),
    }
    try:
        completed = subprocess.run(
            (os.fspath(executable), *arguments),
            check=False,
            capture_output=True,
            env=environment,
            shell=False,
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        if isinstance(error, subprocess.TimeoutExpired):
            return _ProbeResult(
                returncode=None,
                stdout=error.stdout or b"",
                stderr=error.stderr or b"",
                timed_out=True,
            )
        return _ProbeResult(returncode=None, stdout=b"", stderr=b"", timed_out=False)
    return _ProbeResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        timed_out=False,
    )


def _decode_single_line_version(
    output: bytes,
    *,
    context: OperationContext,
) -> str:
    if len(output) > _MAX_VERSION_OUTPUT_BYTES:
        raise framework_failure(
            "capability.incompatible",
            "The DVC version output exceeds the admitted bound.",
            context=context,
            retry="after-change",
            effect="none",
            details={"output_bytes": len(output)},
        )
    try:
        decoded = output.decode("utf-8")
    except UnicodeDecodeError:
        raise framework_failure(
            "capability.incompatible",
            "The DVC version output is not valid UTF-8.",
            context=context,
            retry="after-change",
            effect="none",
        ) from None
    lines = decoded.splitlines()
    if len(lines) != 1 or lines[0] != lines[0].strip():
        return decoded.rstrip("\r\n")
    return lines[0]


def _probe_capability(
    executable: Path,
    spec: _CapabilitySpec,
    *,
    timeout_seconds: float,
) -> DvcCapabilityReport:
    result = _run_probe(
        executable,
        spec.help_argv,
        timeout_seconds=timeout_seconds,
    )
    if result.timed_out or result.returncode is None:
        return DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=False,
            detail="probe-unavailable",
            failure_code="capability.unavailable",
        )
    if result.returncode != 0:
        return DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=False,
            detail=f"probe-exit-{result.returncode}",
            failure_code="capability.unavailable",
        )
    if (
        len(result.stdout) > _MAX_HELP_OUTPUT_BYTES
        or len(result.stderr) > _MAX_HELP_OUTPUT_BYTES
    ):
        return DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=False,
            detail="probe-diagnostics-too-large",
            failure_code="capability.unsupported",
        )
    try:
        output = result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=False,
            detail="probe-output-not-utf8",
            failure_code="capability.unsupported",
        )
    missing_markers = tuple(
        marker for marker in spec.required_markers if marker not in output
    )
    if missing_markers:
        return DvcCapabilityReport(
            id=spec.id,
            surface=spec.surface,
            machine_output=spec.machine_output,
            available=False,
            detail="missing:" + ",".join(missing_markers),
            failure_code="capability.unsupported",
        )
    return DvcCapabilityReport(
        id=spec.id,
        surface=spec.surface,
        machine_output=spec.machine_output,
        available=True,
        detail="available",
    )


__all__ = [
    "DVC_ADAPTER_VERSION",
    "DVC_REFERENCE_VERSION",
    "DvcAdmissionReport",
    "DvcCapabilityReport",
    "DvcExecutableIdentity",
    "DvcVersion",
    "DvcVersionAssessment",
    "REQUIRED_DVC_CAPABILITIES",
    "assess_dvc_version",
    "inspect_dvc_executable",
    "require_dvc_mutation",
]

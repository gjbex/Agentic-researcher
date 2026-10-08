"""Filesystem and subprocess adapters for the bounded Python/uv profile."""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tomllib
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from agentic_researcher.adapters.filesystem.configuration import (
    FilesystemConfigurationLoader,
)
from agentic_researcher.adapters.filesystem.repository_io import RootedFiles
from agentic_researcher.application.configuration import ConfigurationIssue
from agentic_researcher.application.environment_onboarding import (
    EnvironmentInspection,
)
from agentic_researcher.application.onboarding import (
    EnvironmentPreparationPlan,
    EnvironmentPreparePreviewRequest,
    EnvironmentVerificationReport,
    EnvironmentVerifyRequest,
    ProvisioningEffect,
    ProvisioningInputIdentity,
    ProvisioningManifest,
    ProvisioningReadinessFinding,
    ProvisioningToolIdentity,
)
from agentic_researcher.domain import (
    ProjectSpec,
    canonical_bytes,
    canonical_digest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.domain.identifiers import QualifiedSHA256, UUIDv4String
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

_UV_VERSION = "0.12.23"
_MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
_MAX_EXECUTABLE_BYTES = 512 * 1024 * 1024
_MAX_TOOL_OUTPUT = 1024 * 1024
_RECEIPT = ".agentic-researcher-environment.json"
_VERSION_CLAUSE = re.compile(r"^(>=|<=|==|!=|>|<)\s*([0-9]+(?:\.[0-9]+){0,2})$")


class _EnvironmentReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    profile: Literal["python-uv-v1"]
    project_uid: UUIDv4String
    project_root: str
    request: EnvironmentPreparePreviewRequest
    approved_plan_digest: QualifiedSHA256
    network_mode: Literal["offline", "configured"]
    inputs: tuple[ProvisioningInputIdentity, ...]
    tools: tuple[ProvisioningToolIdentity, ...]
    sync_arguments: tuple[str, ...]
    environment_identity: ProvisioningInputIdentity
    interpreter_identity: ProvisioningInputIdentity
    inventory_identity: ProvisioningInputIdentity


class FilesystemEnvironmentInspector:
    """Pin Project sources, uv, Python, and an absent confined destination."""

    def __init__(self, project_selection: str | Path | None) -> None:
        self._selection = project_selection
        self._loader = FilesystemConfigurationLoader()

    def inspect(
        self, request: EnvironmentPreparePreviewRequest, *, context: OperationContext
    ) -> EnvironmentInspection:
        try:
            anchor = self._loader.discover_project(self._selection)
            loaded = self._loader.load_project(anchor)
        except ConfigurationIssue as error:
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="after-change",
                effect="none",
                details=error.details,
            ) from error
        root = Path(anchor.location)
        project = loaded.value
        inputs: list[ProvisioningInputIdentity] = []
        source_errors: list[str] = []
        parsed_project: dict[str, object] | None = None
        parsed_lock: dict[str, object] | None = None
        for logical in ("project.toml", "pyproject.toml", "uv.lock"):
            try:
                identity, payload = _regular_file_identity(
                    root / logical,
                    logical=logical,
                    owner="portable-git",
                    maximum=_MAX_DOCUMENT_BYTES,
                    context=context,
                )
                inputs.append(identity)
                if logical == "pyproject.toml":
                    parsed_project = tomllib.loads(payload.decode("utf-8"))
                elif logical == "uv.lock":
                    parsed_lock = tomllib.loads(payload.decode("utf-8"))
            except (
                FrameworkFailure,
                OSError,
                UnicodeError,
                tomllib.TOMLDecodeError,
            ) as error:
                source_errors.append(f"{logical}: {_safe_reason(error)}")

        uv_tool: ProvisioningToolIdentity | None = None
        tool_error: str | None = None
        try:
            uv_identity, _ = _regular_file_identity(
                Path(request.uv),
                logical="uv",
                owner="bootstrap-tool",
                maximum=_MAX_EXECUTABLE_BYTES,
                context=context,
            )
            _require_executable(Path(request.uv), context)
            version = _one_line(
                _run_tool(
                    Path(request.uv),
                    ("--version",),
                    cwd=root,
                    context=context,
                    operation="uv-version",
                    expected_digest=uv_identity.sha256,
                ).stdout,
                "uv version",
                context,
            )
            compatible = version == f"uv {_UV_VERSION}"
            if version.startswith(f"uv {_UV_VERSION} "):
                compatible = True
            uv_tool = ProvisioningToolIdentity(
                tool_id="uv",
                path=request.uv,
                sha256=uv_identity.sha256,
                size_bytes=uv_identity.size_bytes,
                observed_version=version,
                compatibility="admitted" if compatible else "incompatible",
            )
            if not compatible:
                tool_error = f"uv {_UV_VERSION} is required; observed {version}."
        except (FrameworkFailure, OSError, ValueError) as error:
            tool_error = _safe_reason(error)

        python_error: str | None = None
        python_version: tuple[int, int, int] | None = None
        try:
            python_identity, _ = _regular_file_identity(
                Path(request.python),
                logical="bootstrap-python",
                owner="bootstrap-tool",
                maximum=_MAX_EXECUTABLE_BYTES,
                context=context,
            )
            _require_executable(Path(request.python), context)
            probe = _run_tool(
                Path(request.python),
                (
                    "-I",
                    "-S",
                    "-c",
                    "import json,sys; print(json.dumps({'implementation':sys.implementation.name,'version':list(sys.version_info[:3])},sort_keys=True))",
                ),
                cwd=root,
                context=context,
                operation="python-version",
                expected_digest=python_identity.sha256,
            )
            observed = json.loads(_one_line(probe.stdout, "Python version", context))
            if (
                observed.get("implementation") != "cpython"
                or not isinstance(observed.get("version"), list)
                or len(observed["version"]) != 3
                or any(type(item) is not int for item in observed["version"])
            ):
                raise ValueError("selected interpreter is not a supported CPython")
            python_version = tuple(observed["version"])
            inputs.append(
                python_identity.model_copy(
                    update={
                        "source_token": (
                            f"cpython:{python_version[0]}.{python_version[1]}.{python_version[2]}:{request.python}"
                        )
                    }
                )
            )
            if not (python_version[0] == 3 and 11 <= python_version[1] < 15):
                python_error = "python-uv-v1 supports CPython 3.11 through 3.14."
            elif parsed_project is not None and not _project_allows_python(
                parsed_project, python_version
            ):
                python_error = (
                    "The selected interpreter does not satisfy project.requires-python."
                )
            elif parsed_lock is not None and not _lock_allows_python(
                parsed_lock, python_version
            ):
                python_error = (
                    "The selected interpreter does not satisfy uv.lock requires-python."
                )
        except (FrameworkFailure, OSError, ValueError, json.JSONDecodeError) as error:
            python_error = _safe_reason(error)

        if (
            not source_errors
            and uv_tool is not None
            and uv_tool.compatibility == "admitted"
            and python_error is None
        ):
            try:
                _check_lock(
                    Path(request.uv),
                    Path(request.python),
                    root,
                    uv_digest=uv_tool.sha256,
                    python_digest=_input(
                        tuple(inputs), "bootstrap-python", context
                    ).sha256,
                    context=context,
                )
            except FrameworkFailure:
                source_errors.append(
                    "uv.lock is stale or incompatible with pyproject.toml"
                )

        destination = _environment_path(root, request.environment, context)
        destination_ready, destination_message = _destination_ready(
            root, destination, project, context
        )
        network_mode: Literal["offline", "configured"] = (
            "offline"
            if project.approvals.decision_for("network-access") == "deny"
            else "configured"
        )
        findings = (
            _finding(
                "environment.sources",
                not source_errors,
                (
                    "project.toml, pyproject.toml, and uv.lock are exact, parseable, and lock-consistent."
                    if not source_errors
                    else "Locked environment sources are unavailable or inconsistent: "
                    + "; ".join(source_errors)
                ),
                "Add or refresh the reviewed pyproject.toml and uv.lock with the admitted uv version."
                if source_errors
                else None,
            ),
            _finding(
                "environment.tool",
                uv_tool is not None and uv_tool.compatibility == "admitted",
                (
                    f"The exact uv {_UV_VERSION} executable is admitted."
                    if tool_error is None
                    else f"The selected uv executable is unavailable or incompatible: {tool_error}"
                ),
                f"Select an executable regular file reporting uv {_UV_VERSION}."
                if tool_error is not None
                else None,
            ),
            _finding(
                "environment.interpreter",
                python_error is None and python_version is not None,
                (
                    f"CPython {'.'.join(str(item) for item in python_version)} satisfies the Project and lock."
                    if python_error is None and python_version is not None
                    else f"The selected Python interpreter is unavailable or incompatible: {python_error}"
                ),
                "Select an exact CPython interpreter admitted by project.requires-python and uv.lock."
                if python_error is not None
                else None,
            ),
            _finding(
                "environment.destination",
                destination_ready,
                destination_message,
                "Choose an absent, symlink-free Project-relative environment destination."
                if not destination_ready
                else None,
            ),
            ProvisioningReadinessFinding(
                code="environment.network",
                status="ready",
                message=(
                    "Project policy denies network access; synchronization is pinned to offline mode and requires a populated cache."
                    if network_mode == "offline"
                    else "Project policy admits reviewed network use; package availability is resolved during approved synchronization."
                ),
                remedy=None,
            ),
        )
        return EnvironmentInspection(
            project_root=root,
            project_uid=project.project_uid,
            project_reference=specification_ref(project),
            generated_records_owner=project.storage.generated_records_backend,
            results_root=project.paths.results_root,
            network_mode=network_mode,
            inputs=tuple(inputs),
            tools=() if uv_tool is None else (uv_tool,),
            findings=findings,
        )


class UvEnvironmentEffectExecutor:
    """Run or reconcile exactly one approved uv synchronization effect."""

    def __init__(
        self,
        plan: EnvironmentPreparationPlan,
        *,
        allow_existing_replay: bool,
        context: OperationContext,
        approved_plan_digest: QualifiedSHA256 | None = None,
    ) -> None:
        self._plan = plan
        self._root = Path(plan.destination_binding)
        self._environment = _environment_path(
            self._root, plan.request.environment, context
        )
        self._allow_existing = allow_existing_replay
        self._approved_plan_digest = approved_plan_digest or canonical_digest(plan)
        self._receipt_files = RootedFiles(self._environment)

    def apply(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        self._require_effect(effect, context)
        kind = _entry_kind(self._environment)
        if kind != "absent" and not self._allow_existing:
            raise framework_failure(
                "conflict.already-exists",
                "The selected environment destination became occupied after preview.",
                context=context,
                retry="never",
                effect="none",
                details={"environment": self._plan.request.environment},
            )
        if kind not in {"absent", "directory"}:
            raise framework_failure(
                "conflict.already-exists",
                "The selected environment destination is not a safe directory.",
                context=context,
                retry="never",
                effect="none",
            )
        if kind == "absent":
            self._sync(context)
            status = "created"
        else:
            self._check(context)
            status = "reused"
        receipt = self._observe(context)
        self._publish_or_verify_receipt(receipt, context)
        self._verify_receipt(receipt, context)
        return effect.model_copy(
            update={"status": status, "observed_identity": effect.proposed_identity}
        )

    def verify(
        self, effect: ProvisioningEffect, *, context: OperationContext
    ) -> ProvisioningEffect:
        self._require_effect(effect, context)
        receipt = self._read_receipt(context)
        self._check(context)
        self._verify_receipt(receipt, context)
        return effect.model_copy(
            update={"status": "verified", "observed_identity": effect.proposed_identity}
        )

    def receipt(self, context: OperationContext) -> _EnvironmentReceipt:
        """Return the validated local observation after a successful verify."""
        return self._read_receipt(context)

    def _sync(self, context: OperationContext) -> None:
        _run_tool(
            Path(self._plan.request.uv),
            self._plan.sync_arguments,
            cwd=self._root,
            context=context,
            operation="uv-sync",
            environment_path=self._environment,
            expected_digest=self._plan.tools[0].sha256,
            timeout=600,
        )

    def _check(self, context: OperationContext) -> None:
        arguments = _sync_check_arguments(self._plan.sync_arguments)
        _run_tool(
            Path(self._plan.request.uv),
            arguments,
            cwd=self._root,
            context=context,
            operation="uv-sync-check",
            environment_path=self._environment,
            expected_digest=self._plan.tools[0].sha256,
        )

    def _observe(self, context: OperationContext) -> _EnvironmentReceipt:
        interpreter = _environment_interpreter(self._environment, context)
        interpreter_identity, _ = _regular_file_identity(
            interpreter.resolve(strict=True),
            logical="environment-interpreter",
            owner="environment-local",
            maximum=_MAX_EXECUTABLE_BYTES,
            context=context,
            source_token=f"file:{interpreter}",
        )
        bootstrap = _input(self._plan.inputs, "bootstrap-python", context)
        if (
            interpreter_identity.sha256 != bootstrap.sha256
            or interpreter_identity.size_bytes != bootstrap.size_bytes
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The prepared environment interpreter differs from the approved Python executable.",
                context=context,
                retry="never",
                effect="partial",
            )
        inventory = _inventory_identity(
            Path(self._plan.request.uv),
            self._plan.tools[0],
            interpreter,
            self._root,
            context,
        )
        return _EnvironmentReceipt(
            schema_version=1,
            profile=self._plan.request.profile,
            project_uid=self._plan.project_uid,
            project_root=str(self._root),
            request=self._plan.request,
            approved_plan_digest=self._approved_plan_digest,
            network_mode=self._plan.network_mode,
            inputs=self._plan.inputs,
            tools=self._plan.tools,
            sync_arguments=self._plan.sync_arguments,
            environment_identity=self._plan.environment_identity,
            interpreter_identity=interpreter_identity,
            inventory_identity=inventory,
        )

    def _publish_or_verify_receipt(
        self, receipt: _EnvironmentReceipt, context: OperationContext
    ) -> None:
        relative = Path(_RECEIPT)
        payload = canonical_bytes(receipt)
        try:
            if self._receipt_files.exists(relative, context=context):
                if self._receipt_files.read_bytes(relative, context=context) != payload:
                    raise framework_failure(
                        "conflict.already-exists",
                        "The environment receipt differs from the approved exact environment.",
                        context=context,
                        retry="never",
                        effect="partial",
                    )
                return
            self._receipt_files.publish(relative, payload, context=context)
        except FileExistsError:
            if self._receipt_files.read_bytes(relative, context=context) != payload:
                raise framework_failure(
                    "conflict.concurrent-change",
                    "A different environment receipt was published concurrently.",
                    context=context,
                    retry="never",
                    effect="partial",
                )

    def _read_receipt(self, context: OperationContext) -> _EnvironmentReceipt:
        try:
            payload = self._receipt_files.read_bytes(Path(_RECEIPT), context=context)
            return _EnvironmentReceipt.model_validate_json(payload)
        except FrameworkFailure:
            raise
        except (OSError, ValidationError, ValueError) as error:
            raise framework_failure(
                "integrity.corrupt-record",
                "The prepared environment receipt is missing or invalid.",
                context=context,
                retry="never",
                effect="none",
            ) from error

    def _verify_receipt(
        self, receipt: _EnvironmentReceipt, context: OperationContext
    ) -> None:
        observed = self._observe(context)
        if receipt != observed:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The prepared environment or its installed inventory drifted from its receipt.",
                context=context,
                retry="never",
                effect="none",
            )

    def _require_effect(
        self, effect: ProvisioningEffect, context: OperationContext
    ) -> None:
        if (
            effect.kind != "invoke-uv"
            or effect.logical_target != self._plan.request.environment
            or effect.proposed_identity != self._plan.environment_identity
        ):
            raise framework_failure(
                "input.invalid",
                "The environment executor received an unsupported effect.",
                context=context,
                retry="never",
                effect="none",
            )


class FilesystemEnvironmentVerifier:
    """Read-only exact verification against the latest preparation manifest."""

    def __init__(self, project_selection: str | Path | None) -> None:
        self._selection = project_selection
        self._loader = FilesystemConfigurationLoader()

    def verify(
        self, request: EnvironmentVerifyRequest, *, context: OperationContext
    ) -> EnvironmentVerificationReport:
        try:
            anchor = self._loader.discover_project(self._selection)
            loaded = self._loader.load_project(anchor)
        except ConfigurationIssue as error:
            raise framework_failure(
                error.code,
                str(error),
                context=context,
                retry="after-change",
                effect="none",
                details=error.details,
            ) from error
        root = Path(anchor.location)
        project = loaded.value
        environment = _environment_path(root, request.environment, context)
        files = RootedFiles(environment)
        try:
            receipt = _EnvironmentReceipt.model_validate_json(
                files.read_bytes(Path(_RECEIPT), context=context)
            )
        except (OSError, ValidationError, ValueError) as error:
            raise framework_failure(
                "reference.not-found",
                "No valid preparation receipt exists for the selected environment.",
                context=context,
                retry="after-change",
                effect="none",
            ) from error
        if (
            receipt.project_uid != project.project_uid
            or receipt.project_root != str(root)
            or receipt.request.environment != request.environment
        ):
            raise framework_failure(
                "reference.stale",
                "The environment receipt belongs to another Project or destination.",
                context=context,
                retry="never",
                effect="none",
            )
        manifest = _latest_environment_manifest(
            root, project, request.environment, context
        )
        if (
            manifest.approved_plan_digest != receipt.approved_plan_digest
            or manifest.inputs != receipt.inputs
            or manifest.tools != receipt.tools
            or manifest.effects[0].observed_identity != receipt.environment_identity
        ):
            raise framework_failure(
                "integrity.digest-mismatch",
                "The environment receipt does not match its durable preparation manifest.",
                context=context,
                retry="never",
                effect="none",
            )
        inspection = FilesystemEnvironmentInspector(root).inspect(
            receipt.request, context=context
        )
        if (
            inspection.project_uid != receipt.project_uid
            or inspection.inputs != receipt.inputs
            or inspection.tools != receipt.tools
            or any(
                item.status != "ready"
                for item in inspection.findings
                if item.code != "environment.destination"
            )
        ):
            raise framework_failure(
                "reference.stale",
                "The Project lock, uv tool, or bootstrap interpreter changed after preparation.",
                context=context,
                retry="never",
                effect="none",
            )
        plan = EnvironmentPreparationPlan(**_manifest_to_plan_fields(manifest, receipt))
        executor = UvEnvironmentEffectExecutor(
            plan,
            allow_existing_replay=True,
            context=context,
            approved_plan_digest=receipt.approved_plan_digest,
        )
        executor.verify(manifest.effects[0], context=context)
        observed = executor.receipt(context)
        findings = (
            _ready(
                "environment.manifest",
                "The latest preparation manifest and receipt agree.",
            ),
            _ready(
                "environment.sources",
                "project.toml, pyproject.toml, and uv.lock retain their exact identities.",
            ),
            _ready(
                "environment.tool",
                f"The exact uv {_UV_VERSION} executable remains admitted.",
            ),
            _ready(
                "environment.interpreter",
                "The prepared interpreter matches the approved bootstrap Python bytes.",
            ),
            _ready(
                "environment.inventory",
                "The installed distribution inventory matches the preparation receipt.",
            ),
            _ready(
                "environment.sync",
                "uv reports that the environment is synchronized with the exact lock.",
            ),
            _ready(
                "environment.network",
                "Verification was read-only and required no package or network mutation.",
            ),
        )
        return EnvironmentVerificationReport(
            schema_version=1,
            project_uid=project.project_uid,
            status="ready",
            inputs=(
                *receipt.inputs,
                observed.interpreter_identity,
                observed.inventory_identity,
            ),
            tools=receipt.tools,
            findings=findings,
        )


def _manifest_to_plan_fields(
    manifest: ProvisioningManifest, receipt: _EnvironmentReceipt
) -> dict[str, object]:
    """Reconstruct only the exact approved plan needed for read-only replay checks."""
    return {
        "schema_version": 1,
        "actor": receipt.request.actor,
        "project_uid": receipt.project_uid,
        "destination_binding": receipt.project_root,
        "request": receipt.request,
        "inputs": receipt.inputs,
        "tools": receipt.tools,
        "policy": (
            {
                "policy_id": "python-uv-profile",
                "status": "admitted",
                "detail": "The exact sources, tools, interpreter, and destination admit python-uv-v1.",
            },
        ),
        "effects": tuple(
            item.model_copy(update={"status": "planned", "observed_identity": None})
            for item in manifest.effects
        ),
        "readiness": (
            _ready("environment.sources", "verified"),
            _ready("environment.tool", "verified"),
            _ready("environment.interpreter", "verified"),
            _ready("environment.destination", "verified"),
            _ready("environment.network", "verified"),
        ),
        "limitations": manifest.limitations,
        "environment_identity": receipt.environment_identity,
        "network_mode": receipt.network_mode,
        "sync_arguments": receipt.sync_arguments,
    }


def _regular_file_identity(
    path: Path,
    *,
    logical: str,
    owner: str,
    maximum: int,
    context: OperationContext,
    source_token: str | None = None,
) -> tuple[ProvisioningInputIdentity, bytes]:
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
            raise OSError("path is not a regular non-symlink file")
        if before.st_size > maximum:
            raise OSError("file exceeds the admitted size bound")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            opened = os.fstat(fd)
            chunks: list[bytes] = []
            total = 0
            while chunk := os.read(fd, 1024 * 1024):
                total += len(chunk)
                if total > maximum:
                    raise OSError("file exceeded the admitted size bound")
                chunks.append(chunk)
            after = os.fstat(fd)
        finally:
            os.close(fd)
        at_path = path.lstat()
        if (
            _stat_identity(before) != _stat_identity(opened)
            or _stat_identity(opened) != _stat_identity(after)
            or _stat_identity(after) != _stat_identity(at_path)
        ):
            raise OSError("file changed during identity capture")
        payload = b"".join(chunks)
        return (
            ProvisioningInputIdentity(
                kind="regular-file"
                if logical not in {"project.toml", "pyproject.toml", "uv.lock"}
                else "document",
                owner=owner,
                logical_target=logical,
                sha256=raw_octets_digest(payload),
                size_bytes=len(payload),
                source_token=source_token or f"file:{path}",
            ),
            payload,
        )
    except FrameworkFailure:
        raise
    except OSError as error:
        raise framework_failure(
            "input.path-invalid",
            "An environment source or executable is unavailable as an exact regular file.",
            context=context,
            retry="after-change",
            effect="none",
            details={"path": str(path)},
        ) from error


def _run_tool(
    executable: Path,
    arguments: tuple[str, ...],
    *,
    cwd: Path,
    context: OperationContext,
    operation: str,
    environment_path: Path | None = None,
    expected_digest: str | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[bytes]:
    if expected_digest is not None:
        identity, _ = _regular_file_identity(
            executable,
            logical="selected-executable",
            owner="bootstrap-tool",
            maximum=_MAX_EXECUTABLE_BYTES,
            context=context,
        )
        if identity.sha256 != expected_digest:
            raise framework_failure(
                "integrity.digest-mismatch",
                "The selected executable changed before invocation.",
                context=context,
                retry="never",
                effect="none",
            )
    environment = {
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PATH": os.defpath,
        "UV_CACHE_DIR": _uv_cache_root(),
    }
    if environment_path is not None:
        environment["UV_PROJECT_ENVIRONMENT"] = str(environment_path)
    try:
        completed = subprocess.run(
            (str(executable), *arguments),
            cwd=cwd,
            env=environment,
            check=False,
            shell=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise framework_failure(
            "capability.unavailable"
            if operation.endswith("version")
            else "execution.failed",
            f"The bounded {operation} invocation could not complete.",
            context=context,
            retry="after-change",
            effect="unknown" if operation == "uv-sync" else "none",
        ) from error
    if (
        len(completed.stdout) > _MAX_TOOL_OUTPUT
        or len(completed.stderr) > _MAX_TOOL_OUTPUT
    ):
        raise framework_failure(
            "policy.limit-exceeded",
            f"The bounded {operation} diagnostics exceeded their size limit.",
            context=context,
            retry="never",
            effect="unknown" if operation == "uv-sync" else "none",
        )
    if completed.returncode != 0:
        unavailable_offline_package = (
            operation == "uv-sync"
            and "--offline" in arguments
            and any(
                marker in completed.stderr.lower()
                for marker in (
                    b"not found in the cache",
                    b"network connectivity is disabled",
                    b"not available in the cache",
                )
            )
        )
        raise framework_failure(
            (
                "capability.unavailable"
                if unavailable_offline_package
                else "execution.failed"
                if operation.startswith("uv-sync")
                else "capability.unsupported"
            ),
            (
                "The offline locked synchronization could not obtain every required package from the configured cache."
                if unavailable_offline_package
                else f"The admitted {operation} invocation failed."
            ),
            context=context,
            retry="after-change",
            effect="partial" if operation == "uv-sync" else "none",
            details={"exit_status": completed.returncode, "operation": operation},
        )
    return completed


def _check_lock(
    uv: Path,
    python: Path,
    root: Path,
    *,
    uv_digest: QualifiedSHA256,
    python_digest: QualifiedSHA256,
    context: OperationContext,
) -> None:
    observed_python, _ = _regular_file_identity(
        python,
        logical="bootstrap-python",
        owner="bootstrap-tool",
        maximum=_MAX_EXECUTABLE_BYTES,
        context=context,
    )
    if observed_python.sha256 != python_digest:
        raise framework_failure(
            "integrity.digest-mismatch",
            "The selected Python executable changed before lock verification.",
            context=context,
            retry="never",
            effect="none",
        )
    _run_tool(
        uv,
        (
            "lock",
            "--check",
            "--offline",
            "--no-cache",
            "--python",
            str(python),
            "--no-managed-python",
            "--no-python-downloads",
            "--project",
            str(root),
            "--no-config",
            "--no-progress",
            "--color",
            "never",
        ),
        cwd=root,
        context=context,
        operation="uv-lock-check",
        expected_digest=uv_digest,
    )


def _sync_check_arguments(arguments: tuple[str, ...]) -> tuple[str, ...]:
    """Use the prepared venv itself; selecting bootstrap Python would replace it."""
    checked: list[str] = [arguments[0], "--check"]
    skip = False
    for argument in arguments[1:]:
        if skip:
            skip = False
            continue
        if argument == "--python":
            skip = True
            continue
        if argument == "--no-managed-python":
            continue
        checked.append(argument)
    return tuple(checked)


def _inventory_identity(
    uv: Path,
    tool: ProvisioningToolIdentity,
    interpreter: Path,
    root: Path,
    context: OperationContext,
) -> ProvisioningInputIdentity:
    result = _run_tool(
        uv,
        (
            "pip",
            "freeze",
            "--strict",
            "--python",
            str(interpreter),
            "--no-managed-python",
            "--no-python-downloads",
            "--no-config",
            "--no-progress",
            "--color",
            "never",
        ),
        cwd=root,
        context=context,
        operation="uv-inventory",
        expected_digest=tool.sha256,
    )
    try:
        lines = tuple(
            sorted(
                line.strip()
                for line in result.stdout.decode("utf-8").splitlines()
                if line.strip()
            )
        )
    except UnicodeError as error:
        raise framework_failure(
            "integrity.corrupt-record",
            "The installed distribution inventory is not UTF-8.",
            context=context,
            retry="never",
            effect="none",
        ) from error
    payload = canonical_bytes({"profile": "uv-pip-freeze-v1", "distributions": lines})
    return ProvisioningInputIdentity(
        kind="operation-receipt",
        owner="environment-local",
        logical_target="installed-distributions",
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
        source_token="uv-pip-freeze-v1",
    )


def _latest_environment_manifest(
    root: Path,
    project: ProjectSpec,
    environment: str,
    context: OperationContext,
) -> ProvisioningManifest:
    manifest_root = (
        root
        / project.paths.results_root
        / "records"
        / project.project_uid
        / "provisioning-manifest"
    )
    candidates: list[ProvisioningManifest] = []
    try:
        entry = manifest_root.lstat()
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise OSError("unsafe manifest owner")
        files = RootedFiles(manifest_root)
        for path in manifest_root.iterdir():
            status = path.lstat()
            if not stat.S_ISREG(status.st_mode) or stat.S_ISLNK(status.st_mode):
                raise OSError("unsafe manifest entry")
            payload = files.read_bytes(Path(path.name), context=context)
            if len(payload) > _MAX_DOCUMENT_BYTES:
                raise OSError("manifest exceeds the admitted size bound")
            manifest = ProvisioningManifest.model_validate_json(payload)
            if (
                manifest.operation == "environment.prepare"
                and manifest.project_uid == project.project_uid
                and manifest.local_bindings == (environment,)
            ):
                candidates.append(manifest)
    except (OSError, ValidationError, ValueError) as error:
        raise framework_failure(
            "integrity.corrupt-record",
            "Environment preparation manifests are unavailable or invalid.",
            context=context,
            retry="after-change",
            effect="none",
        ) from error
    if not candidates:
        raise framework_failure(
            "reference.not-found",
            "No durable preparation manifest exists for the selected environment.",
            context=context,
            retry="after-change",
            effect="none",
        )
    return max(candidates, key=lambda item: (item.completed_at, item.id))


def _environment_path(root: Path, logical: str, context: OperationContext) -> Path:
    relative = PurePosixPath(logical)
    if relative.is_absolute() or any(
        part in {"", ".", ".."} for part in relative.parts
    ):
        raise framework_failure(
            "input.path-invalid",
            "Environment destination must be a normalized Project-relative directory.",
            context=context,
            retry="never",
            effect="none",
        )
    path = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts[:-1]:
        current /= part
        try:
            entry = current.lstat()
        except FileNotFoundError:
            break
        if not stat.S_ISDIR(entry.st_mode) or stat.S_ISLNK(entry.st_mode):
            raise framework_failure(
                "input.path-invalid",
                "Environment destination traverses an unsafe path component.",
                context=context,
                retry="never",
                effect="none",
            )
    return path


def _destination_ready(
    root: Path,
    path: Path,
    project: ProjectSpec,
    context: OperationContext,
) -> tuple[bool, str]:
    del context
    relative = path.relative_to(root)
    protected = {
        "project.toml",
        "pyproject.toml",
        "uv.lock",
        ".git",
        ".dvc",
        project.paths.generated_state_root.split("/")[0],
        project.paths.results_root.split("/")[0],
        "research",
        "data",
    }
    if relative.parts[0] in protected:
        return False, "The environment destination overlaps a protected Project owner."
    kind = _entry_kind(path)
    if kind == "absent":
        return (
            True,
            "The Project-relative environment destination is absent and confined.",
        )
    return False, f"The environment destination is occupied by a {kind}."


def _environment_interpreter(environment: Path, context: OperationContext) -> Path:
    path = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        resolved = path.resolve(strict=True)
        entry = resolved.lstat()
    except OSError as error:
        raise framework_failure(
            "reference.not-found",
            "The prepared environment interpreter is unavailable.",
            context=context,
            retry="after-change",
            effect="none",
        ) from error
    if not stat.S_ISREG(entry.st_mode):
        raise framework_failure(
            "input.path-invalid",
            "The prepared environment interpreter is not a regular file.",
            context=context,
            retry="never",
            effect="none",
        )
    return path


def _project_allows_python(
    data: dict[str, object], version: tuple[int, int, int]
) -> bool:
    project = data.get("project")
    if not isinstance(project, dict) or not isinstance(
        project.get("requires-python"), str
    ):
        return False
    return _allows_version(project["requires-python"], version)


def _lock_allows_python(data: dict[str, object], version: tuple[int, int, int]) -> bool:
    value = data.get("requires-python")
    return isinstance(value, str) and _allows_version(value, version)


def _allows_version(specifier: str, version: tuple[int, int, int]) -> bool:
    clauses = tuple(item.strip() for item in specifier.split(",") if item.strip())
    if not clauses:
        return False
    for clause in clauses:
        match = _VERSION_CLAUSE.fullmatch(clause)
        if match is None:
            return False
        expected = tuple(int(item) for item in match.group(2).split("."))
        expected = (*expected, *(0 for _ in range(3 - len(expected))))
        operator = match.group(1)
        if not {
            ">=": version >= expected,
            "<=": version <= expected,
            ">": version > expected,
            "<": version < expected,
            "==": version == expected,
            "!=": version != expected,
        }[operator]:
            return False
    return True


def _input(
    inputs: tuple[ProvisioningInputIdentity, ...],
    logical: str,
    context: OperationContext,
) -> ProvisioningInputIdentity:
    value = next((item for item in inputs if item.logical_target == logical), None)
    if value is None:
        raise framework_failure(
            "integrity.incomplete-inventory",
            "The environment plan omitted a required exact input.",
            context=context,
            retry="never",
            effect="none",
        )
    return value


def _require_executable(path: Path, context: OperationContext) -> None:
    if not os.access(path, os.X_OK):
        raise framework_failure(
            "capability.unavailable",
            "The selected bootstrap tool is not executable.",
            context=context,
            retry="after-change",
            effect="none",
            details={"path": str(path)},
        )


def _one_line(payload: bytes, label: str, context: OperationContext) -> str:
    try:
        value = payload.decode("utf-8").removesuffix("\n")
    except UnicodeError as error:
        raise framework_failure(
            "capability.unsupported",
            f"{label} output must be UTF-8.",
            context=context,
            retry="never",
            effect="none",
        ) from error
    if not value or "\n" in value or "\r" in value:
        raise framework_failure(
            "capability.unsupported",
            f"{label} output must be one bounded line.",
            context=context,
            retry="never",
            effect="none",
        )
    return value


def _stat_identity(value: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (
        value.st_dev,
        value.st_ino,
        value.st_mode,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
    )


def _entry_kind(path: Path) -> str:
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return "absent"
    if stat.S_ISLNK(entry.st_mode):
        return "symlink"
    if stat.S_ISDIR(entry.st_mode):
        return "directory"
    if stat.S_ISREG(entry.st_mode):
        return "regular-file"
    return "special-file"


def _finding(
    code: str, ready: bool, message: str, remedy: str | None
) -> ProvisioningReadinessFinding:
    return ProvisioningReadinessFinding(
        code=code,
        status="ready" if ready else "blocked",
        message=message,
        remedy=remedy,
    )


def _ready(code: str, message: str) -> ProvisioningReadinessFinding:
    return ProvisioningReadinessFinding(
        code=code, status="ready", message=message, remedy=None
    )


def _uv_cache_root() -> str:
    configured = os.environ.get("UV_CACHE_DIR")
    if configured and Path(configured).is_absolute():
        return configured
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg and Path(xdg).is_absolute():
        return str(Path(xdg) / "uv")
    return str(Path.home() / ".cache" / "uv")


def _safe_reason(error: BaseException) -> str:
    if isinstance(error, FrameworkFailure):
        return error.error.error.message
    return str(error) or error.__class__.__name__


__all__ = [
    "FilesystemEnvironmentInspector",
    "FilesystemEnvironmentVerifier",
    "UvEnvironmentEffectExecutor",
]

"""Pure lexical and Project-policy authorization for portable paths."""

from __future__ import annotations

import re

from agentic_researcher.domain import ProjectSpec, specification_ref
from agentic_researcher.ports.errors import OperationContext, framework_failure
from agentic_researcher.ports.paths import (
    EntryKind,
    LogicalPathAuthorization,
    PathOperation,
    ReplacementPolicy,
    RootKind,
)

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_EXPANSION_CHARACTERS = frozenset("~$*?[]{}%")
_MUTATING_OPERATIONS = frozenset(
    {"write", "generated-state", "results", "log", "temporary"}
)
_PATH_OPERATIONS = _MUTATING_OPERATIONS | {"read", "hash"}
_ENTRY_KINDS = frozenset({"file", "directory"})
_REPLACEMENT_POLICIES = frozenset({"forbid", "exact"})


def portable_path_parts(value: str) -> tuple[str, ...]:
    """Validate canonical portable POSIX spelling without normalizing it."""
    if not isinstance(value, str) or not value:
        raise ValueError("a portable path must be a non-empty string")
    if value == ".":
        return ()
    if (
        value.startswith("/")
        or value.endswith("/")
        or "//" in value
        or "\\" in value
        or "\0" in value
        or _SCHEME.match(value)
    ):
        raise ValueError("a portable path must be canonical and relative")
    if any(character in value for character in _EXPANSION_CHARACTERS):
        raise ValueError("a portable path cannot contain expansion syntax")
    parts = tuple(value.split("/"))
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("a portable path contains a forbidden component")
    return parts


def _is_within(path: tuple[str, ...], root: tuple[str, ...]) -> bool:
    return path[: len(root)] == root


class ProjectPathAuthorizer:
    """Apply Project path policy before any physical filesystem inspection."""

    def __init__(self, project: ProjectSpec) -> None:
        self._project = project
        self._project_ref = specification_ref(project)

    def authorize(
        self,
        logical_path: str,
        operation: PathOperation,
        *,
        expected_kind: EntryKind,
        replacement: ReplacementPolicy = "forbid",
        create_parents: bool = False,
        context: OperationContext,
    ) -> LogicalPathAuthorization:
        if (
            operation not in _PATH_OPERATIONS
            or expected_kind not in _ENTRY_KINDS
            or replacement not in _REPLACEMENT_POLICIES
        ):
            raise framework_failure(
                "input.invalid",
                "The path operation, expected type, or replacement policy is unknown.",
                context=context,
                retry="never",
                effect="none",
            )
        if operation in _MUTATING_OPERATIONS and (
            context.idempotency_key is None or context.reconciliation_operation is None
        ):
            raise framework_failure(
                "input.invalid",
                "A mutating path operation requires idempotency and reconciliation context.",
                context=context,
                retry="never",
                effect="none",
            )
        try:
            path_parts = portable_path_parts(logical_path)
            roots, root_kind = self._roots_for(operation)
            candidates = []
            for root in roots:
                root_parts = portable_path_parts(root)
                if _is_within(path_parts, root_parts):
                    candidates.append((root_parts, root))
        except ValueError as error:
            raise framework_failure(
                "input.path-invalid",
                f"The logical path is not canonical portable POSIX syntax: {error}",
                context=context,
                retry="never",
                effect="none",
                details={"reason": "non-canonical-portable-path"},
            ) from error

        if not candidates:
            raise framework_failure(
                "policy.path-denied",
                "Project policy does not authorize the requested path operation.",
                context=context,
                retry="never",
                effect="none",
                details={"logical_path": logical_path, "operation_kind": operation},
            )
        root_parts, logical_root = max(candidates, key=lambda item: len(item[0]))
        relative_parts = path_parts[len(root_parts) :]
        relative_path = "." if not relative_parts else "/".join(relative_parts)

        if operation not in _MUTATING_OPERATIONS and (
            replacement != "forbid" or create_parents
        ):
            raise framework_failure(
                "input.invalid",
                "Read-only path operations cannot create or replace entries.",
                context=context,
                retry="never",
                effect="none",
            )
        if replacement == "exact" and operation not in _MUTATING_OPERATIONS:
            raise framework_failure(
                "input.invalid",
                "Exact replacement requires a mutating operation.",
                context=context,
                retry="never",
                effect="none",
            )
        return LogicalPathAuthorization(
            project_spec=self._project_ref,
            logical_path=logical_path,
            logical_root=logical_root,
            relative_path=relative_path,
            operation=operation,
            expected_kind=expected_kind,
            replacement=replacement,
            create_parents=create_parents,
            root_kind=root_kind,
        )

    def _roots_for(self, operation: PathOperation) -> tuple[tuple[str, ...], RootKind]:
        paths = self._project.paths
        if operation in {"read", "hash"}:
            return paths.readable_roots, "readable-root"
        if operation == "write":
            return paths.writable_roots, "writable-root"
        if operation == "results":
            return (paths.results_root,), "results-root"
        if operation == "log":
            return (paths.generated_state_root,), "log-root"
        if operation == "temporary":
            return (paths.generated_state_root,), "temporary-root"
        return (paths.generated_state_root,), "generated-state-root"


__all__ = ["ProjectPathAuthorizer", "portable_path_parts"]

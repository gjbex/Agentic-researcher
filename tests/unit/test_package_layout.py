"""Package-layout and backend-independent domain boundary tests."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from agentic_researcher import (
    __version__,
    adapters,
    application,
    domain,
    interfaces,
    policy,
    ports,
)
from agentic_researcher import validation as validation_package

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DOMAIN_ROOT = REPOSITORY_ROOT / "src" / "agentic_researcher" / "domain"
APPLICATION_ROOT = REPOSITORY_ROOT / "src" / "agentic_researcher" / "application"
CLI_ROOT = REPOSITORY_ROOT / "src" / "agentic_researcher" / "interfaces" / "cli"
ALLOWED_DOMAIN_DEPENDENCIES = frozenset({"pydantic", "rfc8785"})


def test_package_is_importable() -> None:
    assert __version__ == "0.1.0"


def test_architectural_packages_are_importable() -> None:
    packages = (
        adapters,
        application,
        domain,
        interfaces,
        policy,
        ports,
        validation_package,
    )

    assert all(package.__doc__ for package in packages)


def test_wp2_public_contracts_and_ports_are_exported() -> None:
    assert application.RunSubmitIntent.__name__ == "RunSubmitIntent"
    assert application.StudyReviewDraft.__name__ == "StudyReviewDraft"
    assert ports.InputVerificationPort.__name__ == "InputVerificationPort"
    assert ports.SpecificationSnapshotRepository.__name__ == (
        "SpecificationSnapshotRepository"
    )
    assert application.ProvisioningPlanDocument.__name__ == ("ProvisioningPlanDocument")
    assert application.ProvisioningDeliveryService.__name__ == (
        "ProvisioningDeliveryService"
    )


def test_domain_imports_remain_backend_independent() -> None:
    violations: list[str] = []

    for path in sorted(DOMAIN_ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules: tuple[str, ...]
            if isinstance(node, ast.Import):
                modules = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                modules = (node.module,)
            else:
                continue

            for module in modules:
                root = module.partition(".")[0]
                allowed = (
                    root in sys.stdlib_module_names
                    or root in ALLOWED_DOMAIN_DEPENDENCIES
                    or module == "agentic_researcher.domain"
                    or module.startswith("agentic_researcher.domain.")
                )
                if not allowed:
                    violations.append(f"{path.name}:{node.lineno}: {module}")

    assert violations == [], "domain import boundary violations:\n" + "\n".join(
        violations
    )


def test_domain_and_application_do_not_execute_dvc_or_subprocesses() -> None:
    violations: list[str] = []

    for root in (DOMAIN_ROOT, APPLICATION_ROOT):
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = tuple(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module is not None:
                    modules = (node.module,)
                else:
                    continue
                for module in modules:
                    if module.partition(".")[0] in {"dvc", "subprocess"}:
                        violations.append(
                            f"{path.relative_to(REPOSITORY_ROOT)}:{node.lineno}"
                        )

    assert violations == []


def test_application_and_ports_do_not_import_adapters_or_interfaces() -> None:
    violations: list[str] = []
    roots = (APPLICATION_ROOT, REPOSITORY_ROOT / "src" / "agentic_researcher" / "ports")
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = tuple(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module is not None:
                    modules = (node.module,)
                else:
                    continue
                for module in modules:
                    if module.startswith(
                        ("agentic_researcher.adapters", "agentic_researcher.interfaces")
                    ):
                        violations.append(f"{path.name}:{node.lineno}: {module}")
    assert violations == []


def test_cli_parser_handlers_and_renderers_do_not_import_adapters() -> None:
    violations: list[str] = []

    for name in ("cancellation.py", "parser.py", "handlers.py", "rendering.py"):
        path = CLI_ROOT / name
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                modules = (node.module,)
            else:
                continue
            for module in modules:
                if module.startswith("agentic_researcher.adapters"):
                    violations.append(f"{name}:{node.lineno}: {module}")

    assert violations == []

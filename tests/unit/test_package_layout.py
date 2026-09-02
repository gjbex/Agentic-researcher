"""Smoke tests for the initial package layout."""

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

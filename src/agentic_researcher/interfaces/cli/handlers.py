"""Thin operation dispatcher over the public application facade."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from agentic_researcher.interfaces.cli.parser import CliInvocation
from agentic_researcher.ports import OperationContext


class CommandApplication(Protocol):
    """Structural command surface shared by CLI and future interfaces."""


_METHODS = {
    "data.register": "data_register",
    "data.materialize": "data_materialize",
    "environment.prepare": "environment_prepare",
    "environment.verify": "environment_verify",
    "project.init": "project_init",
    "project.doctor": "project_doctor",
    "site.init": "site_init",
    "site.verify": "site_verify",
    "project.inspect": "project_inspect",
    "study.validate": "study_validate",
    "study.add": "study_add",
    "study.plan": "study_plan",
    "study.get": "study_get",
    "study.synthesize": "study_synthesize",
    "experiment.validate": "experiment_validate",
    "experiment.add": "experiment_add",
    "experiment.plan": "experiment_plan",
    "run.submit": "run_submit",
    "run.status": "run_status",
    "run.compare": "run_compare",
    "run.reproduce": "run_reproduce",
    "run.promote": "run_promote",
}


def dispatch(
    application: CommandApplication,
    invocation: CliInvocation,
    *,
    context: OperationContext,
) -> BaseModel:
    """Dispatch one already validated request without backend decisions."""
    method = getattr(application, _METHODS[invocation.operation])
    result = method(invocation.request, context=context)
    if not isinstance(result, BaseModel):
        raise TypeError("application command did not return a public model")
    return result


__all__ = ["CommandApplication", "dispatch"]

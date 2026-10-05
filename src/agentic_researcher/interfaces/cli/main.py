"""Installed CLI entry point with one consistent exception boundary."""

from __future__ import annotations

import sys
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from typing import TextIO

from pydantic import BaseModel

from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import FrameworkError
from agentic_researcher.interfaces.cli.cancellation import foreground_cancellation
from agentic_researcher.interfaces.cli.handlers import CommandApplication, dispatch
from agentic_researcher.interfaces.cli.parser import (
    CliInvocation,
    CliUsageError,
    parse_cli,
)
from agentic_researcher.interfaces.cli.rendering import (
    exit_status,
    render_human,
    render_json,
)
from agentic_researcher.onboarding_bootstrap import project_onboarding_application
from agentic_researcher.ports import (
    CancellationPort,
    FrameworkFailure,
    OperationContext,
    framework_failure,
)

ApplicationFactory = Callable[
    [CliInvocation, OperationContext], AbstractContextManager[CommandApplication]
]
_PRODUCTION_OPERATIONS = frozenset(
    {
        "environment.prepare",
        "environment.verify",
        "project.init",
        "project.doctor",
        "site.init",
        "site.verify",
        "data.register",
        "data.materialize",
        "study.add",
        "experiment.add",
        "project.inspect",
        "study.validate",
        "study.plan",
        "study.get",
        "study.synthesize",
        "experiment.validate",
        "experiment.plan",
        "run.submit",
        "run.status",
        "run.compare",
        "run.reproduce",
        "run.promote",
    }
)
_MUTATING_OPERATIONS = frozenset(
    {
        "environment.prepare",
        "project.init",
        "site.init",
        "data.register",
        "data.materialize",
        "study.add",
        "experiment.add",
        "run.submit",
        "run.compare",
        "run.reproduce",
        "run.promote",
    }
)


def main(
    arguments: Sequence[str] | None = None,
    *,
    application_factory: ApplicationFactory | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Parse, dispatch, render, and classify exactly one synchronous command."""
    args = tuple(sys.argv[1:] if arguments is None else arguments)
    output = stdout or sys.stdout
    errors = stderr or sys.stderr
    correlation_id = str(uuid.uuid4())
    operation = _infer_operation(args)
    json_output = "--json" in args
    context = OperationContext(correlation_id=correlation_id, operation=operation)
    try:
        invocation = parse_cli(args)
        context = _invocation_context(correlation_id, invocation)
        factory = application_factory or _production_application
        with factory(invocation, context) as application:
            result = dispatch(application, invocation, context=context)
    except CliUsageError as error:
        result = _input_error(str(error), context)
    except FrameworkFailure as error:
        result = error.error
    except Exception:
        effect = "unknown" if context.idempotency_key is not None else "none"
        result = framework_failure(
            "internal.unexpected",
            "An unexpected internal failure prevented command completion.",
            context=context,
            retry="unknown",
            effect=effect,
        ).error
    _emit(result, json_output=json_output, stdout=output, stderr=errors)
    return exit_status(result)


def _invocation_context(
    correlation_id: str, invocation: CliInvocation
) -> OperationContext:
    """Preserve reconciliation data when a mutation path fails unexpectedly."""
    key = getattr(invocation.request, "idempotency_key", None)
    if invocation.operation in _MUTATING_OPERATIONS and isinstance(key, str):
        return OperationContext(
            correlation_id=correlation_id,
            operation=invocation.operation,
            idempotency_key=key,
            reconciliation_operation=invocation.operation,
        )
    return OperationContext(
        correlation_id=correlation_id, operation=invocation.operation
    )


@contextmanager
def _production_application(
    invocation: CliInvocation, context: OperationContext
) -> Iterator[CommandApplication]:
    if invocation.operation not in _PRODUCTION_OPERATIONS:
        raise framework_failure(
            "capability.unavailable",
            f"Operation {invocation.operation!r} is reserved for a later work package.",
            context=context,
            retry="after-change",
            effect="none",
        )
    if invocation.operation in {
        "project.init",
        "project.doctor",
        "environment.prepare",
        "environment.verify",
        "site.init",
        "site.verify",
        "data.register",
        "data.materialize",
        "study.add",
        "experiment.add",
    }:
        yield project_onboarding_application(invocation, context)
        return
    if invocation.operation in {"run.submit", "run.reproduce"}:
        with foreground_cancellation() as cancellation:
            with _bootstrap(invocation, context) as bootstrap:
                if invocation.operation == "run.reproduce":
                    yield bootstrap.reproduction_application(
                        invocation.request,
                        cancellation=cancellation,
                        context=context,
                    )
                else:
                    yield _experiment_application(
                        bootstrap,
                        invocation,
                        context,
                        cancellation=cancellation,
                    )
        return
    with _bootstrap(invocation, context) as bootstrap:
        if invocation.operation == "run.compare":
            yield bootstrap.comparison_application(invocation.request, context=context)
        elif invocation.operation == "run.promote":
            yield bootstrap.promotion_application(invocation.request, context=context)
        elif invocation.operation == "study.synthesize":
            yield bootstrap.study_review_application(
                invocation.request, context=context
            )
        elif invocation.operation == "experiment.plan":
            yield _experiment_application(bootstrap, invocation, context)
        else:
            yield bootstrap.application()


def _bootstrap(
    invocation: CliInvocation, context: OperationContext
) -> ProductionBootstrap:
    return ProductionBootstrap(
        project_selection=invocation.project,
        site_selection=invocation.site_config,
        context=context,
    )


def _experiment_application(
    bootstrap: ProductionBootstrap,
    invocation: CliInvocation,
    context: OperationContext,
    *,
    cancellation: CancellationPort | None = None,
) -> CommandApplication:
    request = invocation.request
    selector = request.experiment
    if selector.kind == "current":
        study_id = selector.study_id
        experiment_id = selector.experiment_id
    else:
        study_id = selector.reference.study_id
        experiment_id = selector.reference.experiment_id
    composition = bootstrap.compose(
        study_id=study_id,
        experiment_id=experiment_id,
        record_dirty=request.record_dirty,
        cancellation=cancellation,
        context=context,
    )
    return composition.application


def _emit(
    result: BaseModel,
    *,
    json_output: bool,
    stdout: TextIO,
    stderr: TextIO,
) -> None:
    if json_output:
        stdout.write(render_json(result) + "\n")
        return
    destination = stderr if isinstance(result, FrameworkError) else stdout
    destination.write(render_human(result) + "\n")


def _input_error(message: str, context: OperationContext) -> FrameworkError:
    return framework_failure(
        "input.invalid",
        message or "The command invocation is invalid.",
        context=context,
        retry="never",
        effect="none",
    ).error


def _infer_operation(arguments: Sequence[str]) -> str:
    pairs = {
        ("environment", "prepare"),
        ("environment", "verify"),
        ("project", "init"),
        ("project", "doctor"),
        ("project", "inspect"),
        ("study", "validate"),
        ("study", "add"),
        ("study", "plan"),
        ("study", "get"),
        ("study", "synthesize"),
        ("experiment", "validate"),
        ("experiment", "add"),
        ("experiment", "plan"),
        ("run", "submit"),
        ("run", "status"),
        ("run", "compare"),
        ("run", "reproduce"),
        ("run", "promote"),
    }
    for index, value in enumerate(arguments[:-1]):
        pair = (value, arguments[index + 1])
        if pair in pairs:
            return ".".join(pair)
    return "cli.parse"


if __name__ == "__main__":  # pragma: no cover - exercised through subprocesses
    raise SystemExit(main())


__all__ = ["ApplicationFactory", "main"]

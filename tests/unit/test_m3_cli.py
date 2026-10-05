"""M3 WP7 parser, dispatcher, renderer, and stream acceptance."""

from __future__ import annotations

import io
import json
import os
import signal
from contextlib import nullcontext
from pathlib import Path

import pytest

from agentic_researcher.application import (
    ProjectInspection,
    RunSubmissionResult,
    RunSubmitIntent,
    SpecificationValidationReport,
)
from agentic_researcher.domain import EvidenceSelection, FrameworkError
from agentic_researcher.interfaces.cli.cancellation import foreground_cancellation
from agentic_researcher.interfaces.cli.handlers import dispatch
from agentic_researcher.interfaces.cli.main import main
from agentic_researcher.interfaces.cli.parser import CliUsageError, parse_cli
from agentic_researcher.ports import OperationContext, framework_failure
from tests.unit.test_evidence_manifest import _manifest
from tests.unit.test_evidence_records import _run
from tests.unit.test_m3_discovery import _failed_attempt

CORRELATION_ID = "00000000-0000-4000-8000-000000000971"


def _context(operation: str) -> OperationContext:
    return OperationContext(correlation_id=CORRELATION_ID, operation=operation)


def _write(path: Path, value) -> str:
    path.write_text(value.model_dump_json(), encoding="utf-8")
    return path.name


@pytest.fixture
def exact_inputs(tmp_path: Path, monkeypatch):
    run = _run(ordinal=1, parameter=0.1)
    attempt = _failed_attempt(run)
    manifest = _manifest(run, attempts=(attempt,))
    selection = {
        "schema_version": 1,
        "run": run.exact_ref(),
        "attempt": attempt.exact_ref(),
        "manifest": manifest.exact_ref(),
    }
    selection_json = {
        name: value.model_dump(mode="json") if hasattr(value, "model_dump") else value
        for name, value in selection.items()
    }
    files = {
        "study": _write(tmp_path / "study.json", run.study_spec),
        "experiment": _write(tmp_path / "experiment.json", run.experiment_spec),
        "run": _write(tmp_path / "run.json", run.exact_ref()),
        "attempt": _write(tmp_path / "attempt.json", attempt.exact_ref()),
        "manifest": _write(tmp_path / "manifest.json", manifest.exact_ref()),
    }
    (tmp_path / "selection.json").write_text(
        json.dumps(selection_json),
        encoding="utf-8",
    )
    (tmp_path / "exclusion.json").write_text(
        json.dumps({"selection": selection_json, "reason": "controlled exclusion"}),
        encoding="utf-8",
    )
    files["selection"] = "selection.json"
    files["exclusion"] = "exclusion.json"
    monkeypatch.chdir(tmp_path)
    return files


def test_toml_overrides_preserve_scalar_kinds_presence_and_order() -> None:
    invocation = parse_cli(
        (
            "experiment",
            "plan",
            "--study",
            "study-a",
            "--experiment",
            "experiment-a",
            "--parameter",
            "boolean=true",
            "--parameter",
            "integer=1",
            "--parameter",
            "float=1.0",
            "--parameter",
            'string="1"',
            "--seed",
            "rng=42",
            "--cpu-cores",
            "2",
            "--source-traces",
        )
    )

    values = tuple(item.value for item in invocation.request.parameters)
    assert tuple(type(value) for value in values) == (bool, int, float, str)
    assert invocation.request.seeds[0].value == 42
    assert invocation.request.resources.cpu_cores == 2
    assert invocation.request.resources.model_fields_set == {"cpu_cores"}
    assert invocation.request.source_traces is True


@pytest.mark.parametrize(
    "arguments",
    [
        ("--parameter", "value=[1]"),
        ("--parameter", "value={ key = 1 }"),
        ("--parameter", "value=nan"),
        ("--parameter", "value=unquoted"),
        ("--parameter", "value=1", "--parameter", "value=2"),
        ("--seed", "rng=true"),
    ],
)
def test_invalid_or_duplicate_scientific_overrides_fail_before_dispatch(arguments):
    with pytest.raises(CliUsageError):
        parse_cli(
            (
                "experiment",
                "plan",
                "--study",
                "study-a",
                "--experiment",
                "experiment-a",
                *arguments,
            )
        )


def test_exact_selectors_and_all_twelve_operations_parse(exact_inputs) -> None:
    common = ("--actor", "researcher:test", "--idempotency-key", "delivery-1")
    commands = (
        ("project", "inspect"),
        ("study", "validate", "--study-ref", exact_inputs["study"]),
        ("study", "plan", "--study", "study-a"),
        (
            "study",
            "get",
            "--study-ref",
            exact_inputs["study"],
            "--evidence",
            exact_inputs["selection"],
        ),
        (
            "study",
            "synthesize",
            "--study-ref",
            exact_inputs["study"],
            "--exclude",
            exact_inputs["exclusion"],
        ),
        (
            "experiment",
            "validate",
            "--experiment-ref",
            exact_inputs["experiment"],
        ),
        (
            "experiment",
            "plan",
            "--study",
            "study-a",
            "--experiment",
            "experiment-a",
        ),
        (
            "run",
            "submit",
            "--study",
            "study-a",
            "--experiment",
            "experiment-a",
            *common,
            "--preview",
        ),
        (
            "run",
            "status",
            "--run-ref",
            exact_inputs["run"],
            "--attempt-ref",
            exact_inputs["attempt"],
            "--manifest-ref",
            exact_inputs["manifest"],
        ),
        (
            "run",
            "compare",
            "--left",
            exact_inputs["selection"],
            "--right",
            exact_inputs["selection"],
            *common,
            "--preview",
        ),
        (
            "run",
            "reproduce",
            "--source",
            exact_inputs["selection"],
            *common,
            "--preview",
        ),
        (
            "run",
            "promote",
            "--selection",
            exact_inputs["selection"],
            "--rationale",
            "reviewed evidence",
            "--intended-use",
            "local retention",
            *common,
            "--preview",
        ),
    )

    invocations = tuple(parse_cli(command) for command in commands)

    assert tuple(item.operation for item in invocations) == (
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
    )
    assert isinstance(invocations[7].request, RunSubmitIntent)


class _Application:
    def __init__(self, result=None, failure=None) -> None:
        self.result = result
        self.failure = failure
        self.calls = []

    def __getattr__(self, name):
        def call(request, *, context):
            self.calls.append((name, request, context))
            if self.failure is not None:
                raise self.failure
            return self.result

        return call


def _inspection() -> ProjectInspection:
    run = _run(ordinal=1, parameter=0.1)
    return ProjectInspection(
        schema_version=1,
        project=run.project_spec,
        studies=(run.study_spec,),
        owners=(),
        capabilities=(),
        readiness=(),
    )


def test_dispatch_calls_public_operation_method() -> None:
    application = _Application(result=_inspection())
    invocation = parse_cli(("project", "inspect"))

    result = dispatch(application, invocation, context=_context(invocation.operation))

    assert result == _inspection()
    assert application.calls[0][0] == "project_inspect"
    assert application.calls[0][1] == invocation.request


def test_json_success_and_parser_error_each_emit_one_stdout_document() -> None:
    application = _Application(result=_inspection())

    def factory(_invocation, _context):
        return nullcontext(application)

    stdout = io.StringIO()
    stderr = io.StringIO()

    status = main(
        ("--json", "project", "inspect"),
        application_factory=factory,
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 0
    assert ProjectInspection.model_validate_json(stdout.getvalue()) == _inspection()
    assert stdout.getvalue().count("\n") == 1
    assert stderr.getvalue() == ""

    stdout = io.StringIO()
    status = main(
        ("--json", "project", "inspect", "--unknown"),
        application_factory=factory,
        stdout=stdout,
        stderr=stderr,
    )
    error = FrameworkError.model_validate_json(stdout.getvalue())
    assert status == 2
    assert error.error.code == "input.invalid"
    assert stdout.getvalue().count("\n") == 1
    assert stderr.getvalue() == ""


def test_human_errors_use_stderr_and_category_exit_status(exact_inputs) -> None:
    failure = framework_failure(
        "capability.unavailable",
        "The requested command is not available.",
        context=_context("run.compare"),
        retry="after-change",
        effect="none",
    )
    application = _Application(failure=failure)

    def factory(_invocation, _context):
        return nullcontext(application)

    stdout = io.StringIO()
    stderr = io.StringIO()

    status = main(
        (
            "run",
            "compare",
            "--left",
            exact_inputs["selection"],
            "--right",
            exact_inputs["selection"],
            "--actor",
            "researcher:test",
            "--idempotency-key",
            "compare-1",
        ),
        application_factory=factory,
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 6
    assert stdout.getvalue() == ""
    assert stderr.getvalue().startswith("capability.unavailable:")


def test_unexpected_mutation_failure_requires_reconciliation(exact_inputs) -> None:
    application = _Application(failure=RuntimeError("injected failure after effect"))
    stdout = io.StringIO()

    status = main(
        (
            "--json",
            "run",
            "submit",
            "--study",
            "study-a",
            "--experiment",
            "experiment-a",
            "--actor",
            "researcher:test",
            "--idempotency-key",
            "submit-reconcile-1",
        ),
        application_factory=lambda *_: nullcontext(application),
        stdout=stdout,
    )

    error = FrameworkError.model_validate_json(stdout.getvalue()).error
    assert status == 70
    assert error.code == "internal.unexpected"
    assert error.effect == "unknown"
    assert error.details == {
        "idempotency_key": "submit-reconcile-1",
        "reconciliation_operation": "run.submit",
    }


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("input.invalid", 2),
        ("reference.not-found", 3),
        ("conflict.idempotency", 4),
        ("state.precondition-failed", 4),
        ("policy.denied", 5),
        ("capability.unavailable", 6),
        ("integrity.digest-mismatch", 7),
        ("storage.unavailable", 8),
        ("execution.failed", 9),
        ("internal.unexpected", 70),
    ],
)
@pytest.mark.parametrize("json_output", [False, True])
def test_every_error_category_has_stable_human_and_json_streams(
    code: str, expected: int, json_output: bool
) -> None:
    failure = framework_failure(
        code,
        "Controlled category failure.",
        context=_context("project.inspect"),
        retry="never",
        effect="none",
    )
    application = _Application(failure=failure)
    stdout = io.StringIO()
    stderr = io.StringIO()
    arguments = (
        ("--json", "project", "inspect")
        if json_output
        else (
            "project",
            "inspect",
        )
    )

    status = main(
        arguments,
        application_factory=lambda *_: nullcontext(application),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected
    if json_output:
        assert FrameworkError.model_validate_json(stdout.getvalue()).error.code == code
        assert stdout.getvalue().count("\n") == 1
        assert stderr.getvalue() == ""
    else:
        assert stdout.getvalue() == ""
        assert stderr.getvalue() == f"{code}: Controlled category failure.\n"


@pytest.mark.parametrize(
    ("outcome", "run_state", "expected"),
    [
        ("invocation-unsuccessful", "failed", 9),
        ("checks-unsatisfied", "verified", 10),
    ],
)
@pytest.mark.parametrize("json_output", [False, True])
def test_completed_nonzero_outcomes_are_results_in_both_stream_modes(
    exact_inputs,
    outcome: str,
    run_state: str,
    expected: int,
    json_output: bool,
) -> None:
    selection = EvidenceSelection.model_validate_json(
        Path(exact_inputs["selection"]).read_text(encoding="utf-8")
    )
    result = RunSubmissionResult(
        schema_version=1,
        selection=selection,
        outcome=outcome,
        run_state=run_state,
        findings=(),
    )
    application = _Application(result=result)
    stdout = io.StringIO()
    stderr = io.StringIO()
    arguments = (
        "run",
        "submit",
        "--study",
        "study-a",
        "--experiment",
        "experiment-a",
        "--actor",
        "researcher:test",
        "--idempotency-key",
        "outcome-stream-test",
    )
    if json_output:
        arguments = ("--json", *arguments)

    status = main(
        arguments,
        application_factory=lambda *_: nullcontext(application),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == expected
    assert stderr.getvalue() == ""
    if json_output:
        assert RunSubmissionResult.model_validate_json(stdout.getvalue()) == result
        assert stdout.getvalue().count("\n") == 1
    else:
        assert f"Outcome: {outcome}" in stdout.getvalue()


def test_invalid_validation_report_uses_exit_two() -> None:
    report = SpecificationValidationReport(
        schema_version=1,
        target={"kind": "current", "study_id": "study-a"},
        valid=False,
        specification=None,
        findings=(
            {
                "code": "input.invalid",
                "status": "invalid",
                "message": "The Study is invalid.",
            },
        ),
    )
    application = _Application(result=report)
    stdout = io.StringIO()
    stderr = io.StringIO()

    status = main(
        ("study", "validate", "--study", "study-a"),
        application_factory=lambda *_: nullcontext(application),
        stdout=stdout,
        stderr=stderr,
    )

    assert status == 2
    assert stdout.getvalue().startswith("Invalid\n")
    assert stderr.getvalue() == ""


def test_first_sigint_requests_cancellation_and_second_interrupts_host() -> None:
    previous = signal.getsignal(signal.SIGINT)

    with foreground_cancellation() as cancellation:
        os.kill(os.getpid(), signal.SIGINT)
        assert cancellation.is_cancelled()
        with pytest.raises(KeyboardInterrupt):
            os.kill(os.getpid(), signal.SIGINT)

    assert signal.getsignal(signal.SIGINT) == previous

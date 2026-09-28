"""Standard-library parser for the bounded researcher command surface."""

from __future__ import annotations

import argparse
import json
import math
import os
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from agentic_researcher.application import (
    DataMaterializeRequest,
    DataRegisterExecutionRequest,
    DataRegisterPreviewRequest,
    EnvironmentPrepareExecutionRequest,
    EnvironmentPreparePreviewRequest,
    EnvironmentVerifyRequest,
    EvidenceExclusion,
    ExecutableSelection,
    ExperimentAddExecutionRequest,
    ExperimentAddPreviewRequest,
    ExperimentPlanRequest,
    ExperimentValidateRequest,
    ProjectDoctorRequest,
    ProjectInitExecutionRequest,
    ProjectInitPreviewRequest,
    ProjectInspectRequest,
    ProvisioningPlanDocument,
    RunCompareRequest,
    RunPromoteRequest,
    RunReproduceRequest,
    RunStatusRequest,
    RunSubmitIntent,
    SiteInitExecutionRequest,
    SiteInitPreviewRequest,
    SiteVerifyRequest,
    StudyAddExecutionRequest,
    StudyAddPreviewRequest,
    StudyGetRequest,
    StudyPlanRequest,
    StudySynthesizeRequest,
    StudyValidateRequest,
)
from agentic_researcher.domain import (
    EvidenceSelection,
    ExperimentSpecificationRef,
    RecordRef,
    StudySpecificationRef,
)

RequestT = TypeVar("RequestT", bound=BaseModel)


class CliUsageError(ValueError):
    """A malformed invocation that must become one typed input error."""


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise CliUsageError(message)


@dataclass(frozen=True, slots=True)
class CliInvocation:
    operation: str
    request: BaseModel
    project: Path | None
    site_config: Path | None
    json_output: bool


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="agentic-researcher",
        description="Inspect, plan, and execute reproducible computational studies.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--project", type=Path, help="directory containing project.toml"
    )
    parser.add_argument(
        "--site-config",
        type=Path,
        help="explicit trusted Site TOML file (overrides environment/default)",
    )
    parser.add_argument(
        "--json", action="store_true", help="emit one machine-readable JSON document"
    )
    nouns = parser.add_subparsers(dest="noun", required=True)

    project = nouns.add_parser("project", help="Project discovery commands")
    project_verbs = project.add_subparsers(dest="verb", required=True)
    project_verbs.add_parser("inspect", help="inspect Project membership and readiness")
    project_init = project_verbs.add_parser(
        "init", help="preview or execute exact Project initialization"
    )
    project_init.add_argument("--destination", metavar="DIRECTORY")
    project_init.add_argument("--template", choices=("local-dvc-v1",))
    project_init.add_argument("--project-id", metavar="SLUG")
    project_init.add_argument("--title")
    project_init.add_argument("--owner", action="append", default=[])
    project_init.add_argument("--plan", metavar="FILE")
    project_init.add_argument("--approve-plan", metavar="SHA256")
    project_init.add_argument("--actor")
    project_init.add_argument("--idempotency-key")
    project_init.add_argument("--preview", action="store_true")
    project_doctor = project_verbs.add_parser(
        "doctor", help="report independent Project readiness without repair"
    )
    project_doctor.add_argument("--study", metavar="SLUG")
    project_doctor.add_argument("--experiment", metavar="SLUG")

    environment = nouns.add_parser(
        "environment", help="Locked reference-environment commands"
    )
    environment_verbs = environment.add_subparsers(dest="verb", required=True)
    environment_prepare = environment_verbs.add_parser(
        "prepare", help="preview or execute exact locked uv synchronization"
    )
    environment_prepare.add_argument("--profile", choices=("python-uv-v1",))
    environment_prepare.add_argument("--uv", metavar="ABSOLUTE-FILE")
    environment_prepare.add_argument("--python", metavar="ABSOLUTE-FILE")
    environment_prepare.add_argument("--environment", metavar="PROJECT-DIRECTORY")
    environment_prepare.add_argument("--plan", metavar="FILE")
    environment_prepare.add_argument("--approve-plan", metavar="SHA256")
    environment_prepare.add_argument("--actor")
    environment_prepare.add_argument("--idempotency-key")
    environment_prepare.add_argument("--preview", action="store_true")
    environment_verify = environment_verbs.add_parser(
        "verify", help="verify a prepared environment without repair"
    )
    environment_verify.add_argument(
        "--environment", required=True, metavar="PROJECT-DIRECTORY"
    )

    site = nouns.add_parser("site", help="Trusted local Site binding commands")
    site_verbs = site.add_subparsers(dest="verb", required=True)
    site_init = site_verbs.add_parser(
        "init", help="preview or create one exact local SiteProfile"
    )
    site_init.add_argument("--output", metavar="ABSOLUTE-FILE")
    site_init.add_argument("--profile-id", metavar="SLUG")
    site_init.add_argument(
        "--executable", action="append", default=[], metavar="ID=ABSOLUTE-FILE"
    )
    site_init.add_argument("--allocation-root", metavar="ABSOLUTE-DIRECTORY")
    site_init.add_argument("--object-remote-root", metavar="ABSOLUTE-DIRECTORY")
    site_init.add_argument("--remote-name", metavar="SLUG")
    site_init.add_argument("--plan", metavar="FILE")
    site_init.add_argument("--approve-plan", metavar="SHA256")
    site_init.add_argument("--actor")
    site_init.add_argument("--idempotency-key")
    site_init.add_argument("--preview", action="store_true")
    site_verbs.add_parser("verify", help="verify selected Site bindings without repair")

    data = nouns.add_parser("data", help="Exact local dataset commands")
    data_verbs = data.add_subparsers(dest="verb", required=True)
    data_register = data_verbs.add_parser(
        "register", help="preview or register one exact local regular file"
    )
    data_register.add_argument("--source", metavar="ABSOLUTE-FILE")
    data_register.add_argument("--target", metavar="PROJECT-FILE")
    data_register.add_argument("--backend", metavar="ID")
    _add_data_selector(data_register)
    data_register.add_argument("--dvc-metadata", metavar="PROJECT-FILE")
    data_register.add_argument("--origin")
    data_register.add_argument("--license-access")
    data_register.add_argument("--plan", metavar="FILE")
    data_register.add_argument("--approve-plan", metavar="SHA256")
    data_register.add_argument("--actor")
    data_register.add_argument("--idempotency-key")
    data_register.add_argument("--preview", action="store_true")
    data_materialize = data_verbs.add_parser(
        "materialize", help="restore or verify one exact declared input"
    )
    _add_data_selector(data_materialize)
    data_materialize.add_argument("--actor", required=True)
    data_materialize.add_argument("--idempotency-key")
    data_materialize.add_argument("--preview", action="store_true")

    study = nouns.add_parser("study", help="Study commands")
    study_verbs = study.add_subparsers(dest="verb", required=True)
    study_validate = study_verbs.add_parser("validate", help="validate one Study")
    _add_study_selector(study_validate)
    study_add = study_verbs.add_parser(
        "add", help="preview or install one complete reviewed Study"
    )
    _add_specification_install_options(study_add)
    study_plan = study_verbs.add_parser("plan", help="preview a Study evidence plan")
    _add_study_selector(study_plan)
    study_plan.add_argument("--source-traces", action="store_true")
    study_get = study_verbs.add_parser("get", help="retrieve Study evidence inventory")
    _add_study_selector(study_get)
    study_get.add_argument("--evidence", action="append", default=[], metavar="FILE")
    synthesize = study_verbs.add_parser(
        "synthesize",
        help="assemble a read-only Study review draft",
        description=(
            "Assemble exact evidence for researcher review without accepting claim "
            "dispositions or completing the Study. Accepted synthesis and the full "
            "claim-evidence workflow belong to roadmap milestone 6."
        ),
    )
    synthesize.add_argument("--study-ref", required=True, metavar="FILE")
    synthesize.add_argument("--evidence", action="append", default=[], metavar="FILE")
    synthesize.add_argument("--exclude", action="append", default=[], metavar="FILE")

    experiment = nouns.add_parser("experiment", help="Experiment commands")
    experiment_verbs = experiment.add_subparsers(dest="verb", required=True)
    experiment_validate = experiment_verbs.add_parser(
        "validate", help="validate one Experiment"
    )
    _add_experiment_selector(experiment_validate)
    experiment_add = experiment_verbs.add_parser(
        "add", help="preview or install one complete reviewed Experiment"
    )
    experiment_add.add_argument("--study", metavar="SLUG")
    _add_specification_install_options(experiment_add)
    experiment_plan = experiment_verbs.add_parser(
        "plan", help="resolve a read-only Run plan"
    )
    _add_experiment_selector(experiment_plan)
    _add_scientific_overrides(experiment_plan)
    experiment_plan.add_argument("--record-dirty", action="store_true")
    experiment_plan.add_argument("--source-traces", action="store_true")

    run = nouns.add_parser("run", help="Run and evidence commands")
    run_verbs = run.add_subparsers(dest="verb", required=True)
    submit = run_verbs.add_parser("submit", help="preview or submit one Run")
    _add_experiment_selector(submit)
    _add_scientific_overrides(submit)
    _add_mutation_options(submit)
    submit.add_argument("--record-dirty", action="store_true")
    submit.add_argument("--source-traces", action="store_true")

    status = run_verbs.add_parser("status", help="inspect one Run lifecycle")
    selected_run = status.add_mutually_exclusive_group(required=True)
    selected_run.add_argument("--run", metavar="UUID")
    selected_run.add_argument("--run-ref", metavar="FILE")
    status.add_argument("--manifest-ref", metavar="FILE")
    status.add_argument("--attempt-ref", metavar="FILE")

    compare = run_verbs.add_parser("compare", help="compare two exact snapshots")
    compare.add_argument("--left", required=True, metavar="FILE")
    compare.add_argument("--right", required=True, metavar="FILE")
    _add_mutation_options(compare)

    reproduce = run_verbs.add_parser(
        "reproduce", help="preview or execute an exact linked reproduction"
    )
    reproduce.add_argument("--source", required=True, metavar="FILE")
    reproduce.add_argument("--allow-environment-change", action="store_true")
    _add_mutation_options(reproduce)

    promote = run_verbs.add_parser(
        "promote", help="preview or promote an exact evidence closure"
    )
    promote.add_argument("--selection", required=True, metavar="FILE")
    promote.add_argument("--rationale", required=True)
    promote.add_argument("--intended-use", required=True)
    promote.add_argument("--approve-plan", metavar="SHA256")
    _add_mutation_options(promote)
    return parser


def parse_cli(arguments: Sequence[str] | None = None) -> CliInvocation:
    namespace = build_parser().parse_args(arguments)
    operation = f"{namespace.noun}.{namespace.verb}"
    try:
        if operation == "project.init" and (
            namespace.project is not None or namespace.site_config is not None
        ):
            raise CliUsageError(
                "project init does not accept --project or --site-config"
            )
        if operation.startswith("environment.") and namespace.site_config is not None:
            raise CliUsageError("environment commands do not accept --site-config")
        if operation == "site.init" and namespace.site_config is not None:
            raise CliUsageError("site init does not accept --site-config")
        request = _request(operation, namespace)
    except (ValidationError, ValueError, OSError, json.JSONDecodeError) as error:
        if isinstance(error, CliUsageError):
            raise
        raise CliUsageError(str(error)) from error
    return CliInvocation(
        operation=operation,
        request=request,
        project=namespace.project,
        site_config=namespace.site_config,
        json_output=namespace.json,
    )


def _request(operation: str, values: argparse.Namespace) -> BaseModel:
    if operation == "project.inspect":
        return ProjectInspectRequest(schema_version=1)
    if operation == "project.init":
        return _project_init_request(values)
    if operation == "project.doctor":
        return ProjectDoctorRequest(
            schema_version=1,
            study_id=values.study,
            experiment_id=values.experiment,
        )
    if operation == "environment.prepare":
        return _environment_prepare_request(values)
    if operation == "environment.verify":
        return EnvironmentVerifyRequest(
            schema_version=1, environment=values.environment
        )
    if operation == "site.init":
        return _site_init_request(values)
    if operation == "site.verify":
        return SiteVerifyRequest(schema_version=1)
    if operation == "data.register":
        return _data_register_request(values)
    if operation == "data.materialize":
        if values.preview == (values.idempotency_key is not None):
            raise CliUsageError(
                "data materialize requires either --preview or --idempotency-key"
            )
        return DataMaterializeRequest(
            schema_version=1,
            actor=values.actor,
            selection=_data_selection(values),
            preview=values.preview,
            idempotency_key=values.idempotency_key,
        )
    if operation == "study.validate":
        return StudyValidateRequest(schema_version=1, study=_study_selector(values))
    if operation == "study.add":
        return _specification_add_request(values, study=True)
    if operation == "study.plan":
        return StudyPlanRequest(
            schema_version=1,
            study=_study_selector(values),
            source_traces=values.source_traces,
        )
    if operation == "study.get":
        return StudyGetRequest(
            schema_version=1,
            study=_study_selector(values),
            evidence=tuple(
                _load_json(path, EvidenceSelection) for path in values.evidence
            ),
        )
    if operation == "study.synthesize":
        return StudySynthesizeRequest(
            schema_version=1,
            study=_load_json(values.study_ref, StudySpecificationRef),
            evidence=tuple(
                _load_json(path, EvidenceSelection) for path in values.evidence
            ),
            excluded=tuple(
                _load_json(path, EvidenceExclusion) for path in values.exclude
            ),
        )
    if operation == "experiment.validate":
        return ExperimentValidateRequest(
            schema_version=1, experiment=_experiment_selector(values)
        )
    if operation == "experiment.add":
        return _specification_add_request(values, study=False)
    if operation == "experiment.plan":
        return ExperimentPlanRequest(
            schema_version=1,
            experiment=_experiment_selector(values),
            **_scientific_overrides(values),
            record_dirty=values.record_dirty,
            source_traces=values.source_traces,
        )
    if operation == "run.submit":
        return RunSubmitIntent(
            schema_version=1,
            experiment=_experiment_selector(values),
            **_scientific_overrides(values),
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            preview=values.preview,
            record_dirty=values.record_dirty,
            source_traces=values.source_traces,
        )
    if operation == "run.status":
        selector = (
            {"kind": "current", "run_id": values.run}
            if values.run is not None
            else {"kind": "exact", "reference": _load_json(values.run_ref, RecordRef)}
        )
        return RunStatusRequest(
            schema_version=1,
            run=selector,
            manifest=_optional_ref(values.manifest_ref),
            attempt=_optional_ref(values.attempt_ref),
        )
    if operation == "run.compare":
        return RunCompareRequest(
            schema_version=1,
            left=_load_json(values.left, EvidenceSelection),
            right=_load_json(values.right, EvidenceSelection),
            **_mutation_fields(values),
        )
    if operation == "run.reproduce":
        return RunReproduceRequest(
            schema_version=1,
            source=_load_json(values.source, EvidenceSelection),
            allow_environment_change=values.allow_environment_change,
            **_mutation_fields(values),
        )
    if operation == "run.promote":
        return RunPromoteRequest(
            schema_version=1,
            selection=_load_json(values.selection, EvidenceSelection),
            rationale=values.rationale,
            intended_use=values.intended_use,
            approve_plan=values.approve_plan,
            **_mutation_fields(values),
        )
    raise CliUsageError(f"unsupported command operation {operation!r}")


def _project_init_request(values: argparse.Namespace) -> BaseModel:
    if values.plan is not None:
        forbidden = {
            "--destination": values.destination,
            "--template": values.template,
            "--project-id": values.project_id,
            "--title": values.title,
            "--owner": values.owner,
            "--preview": values.preview,
        }
        supplied = tuple(name for name, value in forbidden.items() if value)
        if supplied:
            raise CliUsageError(
                "plan execution cannot combine --plan with " + ", ".join(supplied)
            )
        if not values.actor or not values.idempotency_key or not values.approve_plan:
            raise CliUsageError(
                "plan execution requires --actor, --idempotency-key, and --approve-plan"
            )
        plan = _load_json(values.plan, ProvisioningPlanDocument)
        return ProjectInitExecutionRequest(
            schema_version=1,
            plan=plan,
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            approved_plan_digest=values.approve_plan,
        )

    required = {
        "--destination": values.destination,
        "--template": values.template,
        "--project-id": values.project_id,
        "--title": values.title,
        "--owner": values.owner,
        "--actor": values.actor,
    }
    missing = tuple(name for name, value in required.items() if not value)
    if missing or not values.preview:
        suffix = ", ".join(missing) if missing else "--preview"
        raise CliUsageError(f"project init preview requires {suffix}")
    if values.idempotency_key is not None or values.approve_plan is not None:
        raise CliUsageError(
            "project init preview does not accept --idempotency-key or --approve-plan"
        )
    destination = Path(values.destination)
    if not destination.is_absolute():
        destination = Path.cwd().resolve(strict=True) / destination
    destination = Path(os.path.abspath(destination))
    return ProjectInitPreviewRequest(
        schema_version=1,
        actor=values.actor,
        destination=str(destination),
        template=values.template,
        project_id=values.project_id,
        title=values.title,
        owners=tuple(values.owner),
    )


def _environment_prepare_request(values: argparse.Namespace) -> BaseModel:
    if values.plan is not None:
        forbidden = {
            "--profile": values.profile,
            "--uv": values.uv,
            "--python": values.python,
            "--environment": values.environment,
            "--preview": values.preview,
        }
        supplied = tuple(name for name, value in forbidden.items() if value)
        if supplied:
            raise CliUsageError(
                "plan execution cannot combine --plan with " + ", ".join(supplied)
            )
        if not values.actor or not values.idempotency_key or not values.approve_plan:
            raise CliUsageError(
                "plan execution requires --actor, --idempotency-key, and --approve-plan"
            )
        plan = _load_json(values.plan, ProvisioningPlanDocument)
        return EnvironmentPrepareExecutionRequest(
            schema_version=1,
            plan=plan,
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            approved_plan_digest=values.approve_plan,
        )

    required = {
        "--profile": values.profile,
        "--uv": values.uv,
        "--python": values.python,
        "--environment": values.environment,
        "--actor": values.actor,
    }
    missing = tuple(name for name, value in required.items() if not value)
    if missing or not values.preview:
        suffix = ", ".join(missing) if missing else "--preview"
        raise CliUsageError(f"environment prepare preview requires {suffix}")
    if values.idempotency_key is not None or values.approve_plan is not None:
        raise CliUsageError(
            "environment prepare preview does not accept --idempotency-key or --approve-plan"
        )
    return EnvironmentPreparePreviewRequest(
        schema_version=1,
        actor=values.actor,
        profile=values.profile,
        uv=values.uv,
        python=values.python,
        environment=values.environment,
    )


def _site_init_request(values: argparse.Namespace) -> BaseModel:
    if values.plan is not None:
        forbidden = {
            "--output": values.output,
            "--profile-id": values.profile_id,
            "--executable": values.executable,
            "--allocation-root": values.allocation_root,
            "--object-remote-root": values.object_remote_root,
            "--remote-name": values.remote_name,
            "--preview": values.preview,
        }
        supplied = tuple(name for name, value in forbidden.items() if value)
        if supplied:
            raise CliUsageError(
                "plan execution cannot combine --plan with " + ", ".join(supplied)
            )
        if not values.actor or not values.idempotency_key or not values.approve_plan:
            raise CliUsageError(
                "plan execution requires --actor, --idempotency-key, and --approve-plan"
            )
        plan = _load_json(values.plan, ProvisioningPlanDocument)
        return SiteInitExecutionRequest(
            schema_version=1,
            plan=plan,
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            approved_plan_digest=values.approve_plan,
        )

    required = {
        "--output": values.output,
        "--profile-id": values.profile_id,
        "--executable": values.executable,
        "--actor": values.actor,
    }
    missing = tuple(name for name, value in required.items() if not value)
    if missing or not values.preview:
        suffix = ", ".join(missing) if missing else "--preview"
        raise CliUsageError(f"site init preview requires {suffix}")
    if values.idempotency_key is not None or values.approve_plan is not None:
        raise CliUsageError(
            "site init preview does not accept --idempotency-key or --approve-plan"
        )
    executables = tuple(_executable_selection(value) for value in values.executable)
    return SiteInitPreviewRequest(
        schema_version=1,
        actor=values.actor,
        output=values.output,
        profile_id=values.profile_id,
        executables=executables,
        allocation_root=values.allocation_root,
        object_remote_root=values.object_remote_root,
        remote_name=values.remote_name,
    )


def _data_register_request(values: argparse.Namespace) -> BaseModel:
    if values.plan is not None:
        forbidden = {
            "--source": values.source,
            "--target": values.target,
            "--backend": values.backend,
            "--study": values.study,
            "--dataset": values.dataset,
            "--experiment": values.experiment,
            "--input": values.input,
            "--dvc-metadata": values.dvc_metadata,
            "--origin": values.origin,
            "--license-access": values.license_access,
            "--preview": values.preview,
        }
        supplied = tuple(name for name, value in forbidden.items() if value)
        if supplied:
            raise CliUsageError(
                "plan execution cannot combine --plan with " + ", ".join(supplied)
            )
        if not values.actor or not values.idempotency_key or not values.approve_plan:
            raise CliUsageError(
                "plan execution requires --actor, --idempotency-key, and --approve-plan"
            )
        return DataRegisterExecutionRequest(
            schema_version=1,
            plan=_load_json(values.plan, ProvisioningPlanDocument),
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            approved_plan_digest=values.approve_plan,
        )
    required = {
        "--source": values.source,
        "--target": values.target,
        "--backend": values.backend,
        "--origin": values.origin,
        "--actor": values.actor,
    }
    missing = tuple(name for name, value in required.items() if not value)
    if missing or not values.preview:
        suffix = ", ".join(missing) if missing else "--preview"
        raise CliUsageError(f"data register preview requires {suffix}")
    if values.idempotency_key is not None or values.approve_plan is not None:
        raise CliUsageError(
            "data register preview does not accept --idempotency-key or --approve-plan"
        )
    return DataRegisterPreviewRequest(
        schema_version=1,
        actor=values.actor,
        source=values.source,
        target=values.target,
        backend_id=values.backend,
        selection=_data_selection(values),
        dvc_metadata=values.dvc_metadata,
        origin=values.origin,
        license_access=values.license_access,
    )


def _add_specification_install_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", metavar="ABSOLUTE-FILE")
    parser.add_argument("--plan", metavar="FILE")
    parser.add_argument("--approve-plan", metavar="SHA256")
    parser.add_argument("--actor")
    parser.add_argument("--idempotency-key")
    parser.add_argument("--preview", action="store_true")


def _specification_add_request(values: argparse.Namespace, *, study: bool) -> BaseModel:
    label = "study" if study else "experiment"
    if values.plan is not None:
        forbidden = {
            "--source": values.source,
            "--study": None if study else values.study,
            "--preview": values.preview,
        }
        supplied = tuple(name for name, value in forbidden.items() if value)
        if supplied:
            raise CliUsageError(
                "plan execution cannot combine --plan with " + ", ".join(supplied)
            )
        if not values.actor or not values.idempotency_key or not values.approve_plan:
            raise CliUsageError(
                "plan execution requires --actor, --idempotency-key, and --approve-plan"
            )
        model = StudyAddExecutionRequest if study else ExperimentAddExecutionRequest
        return model(
            schema_version=1,
            plan=_load_json(values.plan, ProvisioningPlanDocument),
            actor=values.actor,
            idempotency_key=values.idempotency_key,
            approved_plan_digest=values.approve_plan,
        )

    required = {"--source": values.source, "--actor": values.actor}
    if not study:
        required["--study"] = values.study
    missing = tuple(name for name, value in required.items() if not value)
    if missing or not values.preview:
        suffix = ", ".join(missing) if missing else "--preview"
        raise CliUsageError(f"{label} add preview requires {suffix}")
    if values.idempotency_key is not None or values.approve_plan is not None:
        raise CliUsageError(
            f"{label} add preview does not accept --idempotency-key or --approve-plan"
        )
    if study:
        return StudyAddPreviewRequest(
            schema_version=1, actor=values.actor, source=values.source
        )
    return ExperimentAddPreviewRequest(
        schema_version=1,
        actor=values.actor,
        study_id=values.study,
        source=values.source,
    )


def _executable_selection(value: str) -> ExecutableSelection:
    identifier, separator, path = value.partition("=")
    if not separator or not identifier or not path:
        raise CliUsageError("--executable requires ID=ABSOLUTE-FILE")
    return ExecutableSelection(executable_id=identifier, path=path)


def _add_study_selector(parser: argparse.ArgumentParser) -> None:
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--study", metavar="SLUG")
    selection.add_argument("--study-ref", metavar="FILE")


def _add_data_selector(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--study", metavar="SLUG")
    selected = parser.add_mutually_exclusive_group()
    selected.add_argument("--dataset", metavar="SLUG")
    selected.add_argument("--input", metavar="SLUG")
    parser.add_argument("--experiment", metavar="SLUG")


def _data_selection(values: argparse.Namespace) -> dict[str, str]:
    if values.study is None:
        raise CliUsageError("data selection requires --study")
    if values.dataset is not None:
        if values.experiment is not None:
            raise CliUsageError("dataset selection does not accept --experiment")
        return {
            "kind": "dataset",
            "study_id": values.study,
            "dataset_id": values.dataset,
        }
    if values.input is None:
        raise CliUsageError("data selection requires either --dataset or --input")
    if values.experiment is None:
        raise CliUsageError("input selection requires --experiment")
    return {
        "kind": "input",
        "study_id": values.study,
        "experiment_id": values.experiment,
        "input_id": values.input,
    }


def _add_experiment_selector(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--study", metavar="SLUG")
    parser.add_argument("--experiment", metavar="SLUG")
    parser.add_argument("--experiment-ref", metavar="FILE")


def _add_scientific_overrides(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--parameter", action="append", default=[], metavar="ID=VALUE")
    parser.add_argument("--seed", action="append", default=[], metavar="ID=INTEGER")
    parser.add_argument("--cpu-cores", type=int)
    parser.add_argument("--gpu-count", type=int)
    parser.add_argument("--memory-mb", type=int)
    parser.add_argument("--wall-time-seconds", type=int)


def _add_mutation_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True)
    parser.add_argument("--idempotency-key", required=True)
    parser.add_argument("--preview", action="store_true")


def _study_selector(values: argparse.Namespace) -> dict[str, object]:
    if values.study is not None:
        return {"kind": "current", "study_id": values.study}
    return {
        "kind": "exact",
        "reference": _load_json(values.study_ref, StudySpecificationRef),
    }


def _experiment_selector(values: argparse.Namespace) -> dict[str, object]:
    if values.experiment_ref is not None:
        if values.experiment is not None:
            raise CliUsageError(
                "--experiment and --experiment-ref are mutually exclusive"
            )
        reference = _load_json(values.experiment_ref, ExperimentSpecificationRef)
        if values.study is not None and values.study != reference.study_id:
            raise CliUsageError("--study does not match --experiment-ref ancestry")
        return {"kind": "exact", "reference": reference}
    if values.study is None or values.experiment is None:
        raise CliUsageError(
            "current Experiment selection requires both --study and --experiment"
        )
    return {
        "kind": "current",
        "study_id": values.study,
        "experiment_id": values.experiment,
    }


def _scientific_overrides(values: argparse.Namespace) -> dict[str, object]:
    parameters = _named_scalars(values.parameter, seed=False)
    seeds = _named_scalars(values.seed, seed=True)
    resource_names = (
        "cpu_cores",
        "gpu_count",
        "memory_mb",
        "wall_time_seconds",
    )
    supplied_resources = {
        name: getattr(values, name)
        for name in resource_names
        if getattr(values, name) is not None
    }
    result: dict[str, object] = {"parameters": parameters, "seeds": seeds}
    if supplied_resources:
        result["resources"] = supplied_resources
    return result


def _named_scalars(
    values: Sequence[str], *, seed: bool
) -> tuple[dict[str, object], ...]:
    result: list[dict[str, object]] = []
    seen: set[str] = set()
    for assignment in values:
        name, separator, literal = assignment.partition("=")
        if not separator or not name or not literal:
            raise CliUsageError("scientific overrides require ID=TOML-scalar")
        if name in seen:
            raise CliUsageError(f"duplicate scientific override {name!r}")
        seen.add(name)
        value = _toml_scalar(literal)
        if seed and type(value) is not int:
            raise CliUsageError(f"seed {name!r} requires a TOML integer")
        result.append({"id": name, "value": value})
    return tuple(result)


def _toml_scalar(literal: str) -> bool | int | float | str:
    try:
        document = tomllib.loads(f"value = {literal}\n")
    except tomllib.TOMLDecodeError as error:
        raise CliUsageError(f"invalid TOML scalar {literal!r}: {error}") from error
    value = document["value"]
    if type(value) not in {bool, int, float, str}:
        raise CliUsageError(
            "override values must be TOML Boolean, integer, float, or string scalars"
        )
    if isinstance(value, float) and not math.isfinite(value):
        raise CliUsageError("override floats must be finite")
    return value


def _mutation_fields(values: argparse.Namespace) -> dict[str, object]:
    return {
        "actor": values.actor,
        "idempotency_key": values.idempotency_key,
        "preview": values.preview,
    }


def _optional_ref(path: str | None) -> RecordRef | None:
    return None if path is None else _load_json(path, RecordRef)


def _load_json(path_text: str, model_type: type[RequestT]) -> RequestT:
    path = Path(path_text)
    if path.is_absolute() or ".." in path.parts:
        raise CliUsageError("reference inputs must be confined relative paths")
    root = Path.cwd().resolve(strict=True)
    path = (root / path).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise CliUsageError(
            "reference input is outside the invocation directory or not a file"
        )
    value = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_unique_object,
        parse_constant=lambda value: _raise_json_constant(value),
    )
    return TypeAdapter(model_type).validate_python(value)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    value: dict[str, object] = {}
    for name, member in pairs:
        if name in value:
            raise CliUsageError(f"duplicate JSON member {name!r}")
        value[name] = member
    return value


def _raise_json_constant(value: str) -> object:
    raise CliUsageError(f"non-finite JSON value {value!r} is unsupported")


__all__ = ["CliInvocation", "CliUsageError", "build_parser", "parse_cli"]

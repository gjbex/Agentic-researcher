"""M4 WP2 public onboarding contract acceptance."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from agentic_researcher.application import onboarding as api
from agentic_researcher.domain import canonical_digest
from agentic_researcher.ports import FrameworkFailure, OperationContext
from agentic_researcher.schema_registry import PUBLIC_M4_SCHEMAS

PROJECT_UID = "00000000-0000-4000-8000-000000000401"
DIGEST = "sha256:" + "a" * 64


def _identity(
    target: str = "project.toml",
    *,
    digest: str = DIGEST,
    size_bytes: int = 12,
    kind: str = "document",
    owner: str = "portable-git",
) -> api.ProvisioningInputIdentity:
    return api.ProvisioningInputIdentity(
        kind=kind,
        owner=owner,
        logical_target=target,
        sha256=digest,
        size_bytes=size_bytes,
        source_token=f"planned:{target}",
    )


def _effect(
    target: str = "project.toml",
    *,
    identity: api.ProvisioningInputIdentity | None = None,
    ownership: str = "portable-git",
    kind: str = "create-file",
) -> api.ProvisioningEffect:
    return api.ProvisioningEffect(
        effect_id="target." + target.strip(".").replace("/", "."),
        ownership=ownership,
        kind=kind,
        logical_target=target,
        required_before="absent",
        proposed_identity=identity or _identity(target),
        reversible=True,
        recovery="verify-and-reuse",
    )


def _document(target: str, content: str) -> api.ProvisioningDocumentProjection:
    payload = content.encode()
    from agentic_researcher.domain import raw_octets_digest

    return api.ProvisioningDocumentProjection(
        logical_target=target,
        content=content,
        sha256=raw_octets_digest(payload),
        size_bytes=len(payload),
    )


def _binding():
    content = {
        "schema_version": 1,
        "kind": "regular-file",
        "logical_path": "inputs/reference.txt",
        "backend_id": "local-results",
        "sha256": DIGEST,
        "size_bytes": 12,
        "locator": {"kind": "file", "path": "inputs/reference.txt"},
    }
    return {
        "schema_version": 1,
        "member": {
            "kind": "input",
            "member_id": "reference",
            "owner": {
                "kind": "experiment",
                "project_uid": PROJECT_UID,
                "study_id": "study",
                "experiment_id": "experiment",
                "revision": 1,
                "schema_version": 2,
                "canonicalization": "ar-jcs-v1",
                "digest": DIGEST,
            },
        },
        "content": content,
    }


def _base(operation: str, request, effect: api.ProvisioningEffect | None = None):
    return {
        "schema_version": 1,
        "operation": operation,
        "actor": "researcher:test",
        "project_uid": PROJECT_UID,
        "destination_binding": "project:planned",
        "request": request,
        "effects": (_effect() if effect is None else effect,),
        "readiness": (
            {
                "code": "onboarding.ready",
                "status": "ready",
                "message": "The exact plan is ready.",
            },
        ),
    }


def _plans() -> tuple[api.ProvisioningPlanBase, ...]:
    actor = "researcher:test"
    project_request = api.ProjectInitPreviewRequest(
        schema_version=1,
        actor=actor,
        destination="/tmp/study",
        template="local-dvc-v1",
        project_id="study",
        title="Study",
        owners=("Researcher",),
    )
    environment_request = api.EnvironmentPreparePreviewRequest(
        schema_version=1,
        actor=actor,
        profile="python-uv-v1",
        uv="/usr/bin/uv",
        python="/usr/bin/python3",
        environment=".venv",
    )
    site_request = api.SiteInitPreviewRequest(
        schema_version=1,
        actor=actor,
        output="/tmp/site.toml",
        profile_id="local",
        executables=(
            api.ExecutableSelection(executable_id="python", path="/usr/bin/python3"),
        ),
    )
    selection = api.InputSelection(
        kind="input",
        study_id="study",
        experiment_id="experiment",
        input_id="reference",
    )
    register_request = api.DataRegisterPreviewRequest(
        schema_version=1,
        actor=actor,
        source="/tmp/reference.txt",
        target="inputs/reference.txt",
        backend_id="local-results",
        selection=selection,
        origin="Local reference fixture",
    )
    materialize_request = api.DataMaterializeRequest(
        schema_version=1,
        actor=actor,
        selection=selection,
        preview=True,
    )
    study_request = api.StudyAddPreviewRequest(
        schema_version=1, actor=actor, source="/tmp/study.toml"
    )
    experiment_request = api.ExperimentAddPreviewRequest(
        schema_version=1,
        actor=actor,
        study_id="study",
        source="/tmp/experiment.toml",
    )
    content = _binding()["content"]
    project_document = _document("project.toml", "schema_version = 1\n")
    site_document = _document("site.toml", "schema_version = 1\n")
    study_document = _document("research/studies/study/study.toml", "id = 'study'\n")
    experiment_document = _document(
        "research/studies/study/experiments/experiment.toml",
        "id = 'experiment'\n",
    )
    environment_identity = api.ProvisioningInputIdentity(
        kind="directory",
        owner="environment-local",
        logical_target=".venv",
        source_token="planned:.venv",
    )
    environment_base = _base(
        "environment.prepare",
        environment_request,
        _effect(
            ".venv",
            identity=environment_identity,
            ownership="environment-local",
            kind="create-directory",
        ),
    )
    environment_base["destination_binding"] = "/tmp/study"
    content_identity = _identity(
        content["logical_path"],
        digest=content["sha256"],
        size_bytes=content["size_bytes"],
        kind="regular-file",
        owner=content["backend_id"],
    )
    return (
        api.ProjectInitializationPlan(
            **_base(
                "project.init",
                project_request,
                _effect(
                    project_document.logical_target,
                    identity=_identity(
                        project_document.logical_target,
                        digest=project_document.sha256,
                        size_bytes=project_document.size_bytes,
                    ),
                ),
            ),
            documents=(project_document,),
        ),
        api.EnvironmentPreparationPlan(
            **environment_base,
            environment_identity=environment_identity,
            network_mode="offline",
            sync_arguments=api.environment_sync_arguments(
                environment_request,
                project_root="/tmp/study",
                network_mode="offline",
            ),
        ),
        api.SiteInitializationPlan(
            **_base(
                "site.init",
                site_request,
                _effect(
                    site_document.logical_target,
                    identity=_identity(
                        site_document.logical_target,
                        digest=site_document.sha256,
                        size_bytes=site_document.size_bytes,
                        owner="site-local",
                    ),
                    ownership="site-local",
                ),
            ),
            site_document=site_document,
        ),
        api.DataRegistrationPlan(
            **_base(
                "data.register",
                register_request,
                _effect(
                    content["logical_path"],
                    identity=content_identity,
                    ownership="dvc-payload",
                    kind="copy-payload",
                ),
            ),
            content_contract=content,
            proposed_toml_fragment="binding = 'review-required'",
        ),
        api.DataMaterializationPlan(
            **_base(
                "data.materialize",
                materialize_request,
                _effect(
                    content["logical_path"],
                    identity=content_identity,
                    ownership="dvc-payload",
                    kind="copy-payload",
                ),
            ),
            binding=_binding(),
        ),
        api.StudyInstallationPlan(
            **_base(
                "study.add",
                study_request,
                _effect(
                    study_document.logical_target,
                    identity=_identity(
                        study_document.logical_target,
                        digest=study_document.sha256,
                        size_bytes=study_document.size_bytes,
                    ),
                ),
            ),
            document=study_document,
        ),
        api.ExperimentInstallationPlan(
            **_base(
                "experiment.add",
                experiment_request,
                _effect(
                    experiment_document.logical_target,
                    identity=_identity(
                        experiment_document.logical_target,
                        digest=experiment_document.sha256,
                        size_bytes=experiment_document.size_bytes,
                    ),
                ),
            ),
            document=experiment_document,
        ),
    )


def _public_values() -> dict[type, object]:
    plans = {plan.operation: plan for plan in _plans()}
    documents = {
        operation: api.ProvisioningPlanDocument.from_plan(plan)
        for operation, plan in plans.items()
    }
    execution_classes = {
        "project.init": api.ProjectInitExecutionRequest,
        "environment.prepare": api.EnvironmentPrepareExecutionRequest,
        "site.init": api.SiteInitExecutionRequest,
        "data.register": api.DataRegisterExecutionRequest,
        "study.add": api.StudyAddExecutionRequest,
        "experiment.add": api.ExperimentAddExecutionRequest,
    }
    executions = {
        operation: model(
            schema_version=1,
            plan=documents[operation],
            actor="researcher:test",
            idempotency_key=f"{operation}-1",
            approved_plan_digest=documents[operation].plan_digest,
        )
        for operation, model in execution_classes.items()
    }
    terminal = tuple(
        effect.model_copy(
            update={
                "status": "created",
                "observed_identity": effect.proposed_identity,
            }
        )
        for effect in plans["project.init"].effects
    )
    manifest = api.ProvisioningManifest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000402",
        operation="project.init",
        project_uid=PROJECT_UID,
        actor="researcher:test",
        intent_digest=DIGEST,
        approved_plan_digest=documents["project.init"].plan_digest,
        started_at=datetime(2026, 9, 24, tzinfo=UTC),
        completed_at=datetime(2026, 9, 24, 0, 0, 1, tzinfo=UTC),
        inputs=(),
        tools=(),
        effects=terminal,
        created_portable_paths=("project.toml",),
        local_bindings=(),
        generated_records_owner="project:generated-records",
        child_manifests=(),
        limitations=(),
    )
    result = {
        "schema_version": 1,
        "status": "completed",
        "manifest": manifest.exact_ref(),
        "identities": tuple(item.observed_identity for item in terminal),
        "effects": terminal,
        "limitations": (),
        "remaining_readiness": (),
    }

    def result_for(operation: str) -> dict[str, object]:
        return {
            **result,
            "manifest": manifest.exact_ref().model_copy(
                update={"operation": operation}
            ),
        }

    ready = {
        "schema_version": 1,
        "project_uid": PROJECT_UID,
        "status": "ready",
        "findings": (),
    }
    values: dict[type, object] = {
        api.ProvisioningPlanBase: api.ProvisioningPlanBase.model_validate(
            plans["project.init"].model_dump(
                mode="python", include=set(api.ProvisioningPlanBase.model_fields)
            )
        ),
        api.ProvisioningPlanDocument: documents["project.init"],
        api.ProvisioningExecutionRequest: api.ProvisioningExecutionRequest.model_validate(
            executions["project.init"].model_dump(mode="python")
        ),
        api.ProvisioningManifest: manifest,
        api.ProvisioningResultBase: api.ProvisioningResultBase(
            operation="project.init", **result
        ),
        api.ProjectInitPreviewRequest: plans["project.init"].request,
        api.ProjectInitializationPlan: plans["project.init"],
        api.ProjectInitExecutionRequest: executions["project.init"],
        api.ProjectInitializationResult: api.ProjectInitializationResult(**result),
        api.ProjectDoctorRequest: api.ProjectDoctorRequest(schema_version=1),
        api.ProjectReadinessReport: api.ProjectReadinessReport(**ready),
        api.EnvironmentPreparePreviewRequest: plans["environment.prepare"].request,
        api.EnvironmentPreparationPlan: plans["environment.prepare"],
        api.EnvironmentPrepareExecutionRequest: executions["environment.prepare"],
        api.EnvironmentPreparationResult: api.EnvironmentPreparationResult(
            **result_for("environment.prepare"),
            interpreter_identity=_identity(
                "environment-interpreter",
                digest="sha256:" + "3" * 64,
                size_bytes=1,
                kind="regular-file",
                owner="environment-local",
            ),
            inventory_identity=_identity(
                "installed-distributions",
                digest="sha256:" + "4" * 64,
                size_bytes=1,
                kind="operation-receipt",
                owner="environment-local",
            ),
        ),
        api.EnvironmentVerifyRequest: api.EnvironmentVerifyRequest(
            schema_version=1, environment=".venv"
        ),
        api.EnvironmentVerificationReport: api.EnvironmentVerificationReport(**ready),
        api.SiteInitPreviewRequest: plans["site.init"].request,
        api.SiteInitializationPlan: plans["site.init"],
        api.SiteInitExecutionRequest: executions["site.init"],
        api.SiteInitializationResult: api.SiteInitializationResult(
            **result_for("site.init")
        ),
        api.SiteVerifyRequest: api.SiteVerifyRequest(schema_version=1),
        api.SiteVerificationReport: api.SiteVerificationReport(**ready),
        api.DataRegisterPreviewRequest: plans["data.register"].request,
        api.DataRegistrationPlan: plans["data.register"],
        api.DataRegisterExecutionRequest: executions["data.register"],
        api.DataRegistrationResult: api.DataRegistrationResult(
            **result_for("data.register"),
            content_contract=plans["data.register"].content_contract,
            proposed_toml_fragment="binding = 'review-required'",
        ),
        api.DataMaterializeRequest: plans["data.materialize"].request,
        api.DataMaterializationPlan: plans["data.materialize"],
        api.DataMaterializationResult: api.DataMaterializationResult(
            **result_for("data.materialize"),
            binding=plans["data.materialize"].binding,
        ),
        api.StudyAddPreviewRequest: plans["study.add"].request,
        api.StudyInstallationPlan: plans["study.add"],
        api.StudyAddExecutionRequest: executions["study.add"],
        api.StudyInstallationResult: api.StudyInstallationResult(
            **result_for("study.add")
        ),
        api.ExperimentAddPreviewRequest: plans["experiment.add"].request,
        api.ExperimentInstallationPlan: plans["experiment.add"],
        api.ExperimentAddExecutionRequest: executions["experiment.add"],
        api.ExperimentInstallationResult: api.ExperimentInstallationResult(
            **result_for("experiment.add")
        ),
    }
    assert set(values) == {item.root_type for item in PUBLIC_M4_SCHEMAS}
    return values


@pytest.mark.parametrize(
    "registration", PUBLIC_M4_SCHEMAS, ids=lambda item: item.filename
)
def test_every_public_onboarding_root_round_trips_and_is_strict(registration) -> None:
    adapter = TypeAdapter(registration.root_type)
    value = _public_values()[registration.root_type]
    payload = adapter.dump_json(value)

    assert adapter.validate_json(payload) == value
    data = adapter.dump_python(value, mode="python")
    with pytest.raises(ValidationError, match="Extra inputs"):
        adapter.validate_python({**data, "unexpected": True})
    with pytest.raises(ValidationError):
        adapter.validate_python({**data, "schema_version": "1"})


@pytest.mark.parametrize("plan", _plans(), ids=lambda plan: plan.operation)
def test_every_mutation_has_an_exact_read_only_plan_document(plan) -> None:
    document = api.ProvisioningPlanDocument.from_plan(plan)
    payload = TypeAdapter(api.ProvisioningPlanDocument).dump_json(document)

    restored = TypeAdapter(api.ProvisioningPlanDocument).validate_json(payload)

    assert restored == document
    assert restored.plan_digest == canonical_digest(plan)
    assert all(effect.status == "planned" for effect in restored.plan.effects)
    assert "idempotency_key" not in plan.request.model_dump(
        mode="json", exclude_none=True
    )


def test_execution_requires_the_exact_plan_actor_operation_and_digest() -> None:
    document = api.ProvisioningPlanDocument.from_plan(_plans()[0])
    valid = {
        "schema_version": 1,
        "operation": "project.init",
        "plan": document,
        "actor": "researcher:test",
        "idempotency_key": "project-init-1",
        "approved_plan_digest": document.plan_digest,
    }
    request = api.ProjectInitExecutionRequest.model_validate(valid)
    assert request.plan == document

    for field, value in (
        ("actor", "researcher:other"),
        ("operation", "study.add"),
        ("approved_plan_digest", "sha256:" + "b" * 64),
    ):
        with pytest.raises(ValidationError):
            api.ProjectInitExecutionRequest.model_validate({**valid, field: value})


def test_plan_and_effect_cannot_diverge_from_their_approved_semantics() -> None:
    plan = _plans()[0]
    with pytest.raises(ValidationError, match="operation and actor"):
        api.ProjectInitializationPlan.model_validate(
            {**plan.model_dump(mode="python"), "actor": "researcher:other"}
        )

    proposed = plan.effects[0]
    changed_identity = proposed.proposed_identity.model_copy(
        update={"sha256": "sha256:" + "b" * 64}
    )
    with pytest.raises(ValidationError, match="approved after identity"):
        api.ProvisioningEffect.model_validate(
            {
                **proposed.model_dump(mode="python"),
                "status": "created",
                "observed_identity": changed_identity,
            }
        )


def test_materialization_execution_must_select_the_resolved_preview_binding() -> None:
    plan = _plans()[4]
    document = api.ProvisioningPlanDocument.from_plan(plan)
    request = api.DataMaterializeRequest(
        schema_version=1,
        actor="researcher:test",
        selection=api.DatasetSelection(
            kind="dataset", study_id="study", dataset_id="different"
        ),
        preview=False,
        idempotency_key="materialize-1",
    )
    service = api.ProvisioningDeliveryService(
        deliveries=object(),  # type: ignore[arg-type]
        checkpoints=object(),  # type: ignore[arg-type]
    )
    context = OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000404",
        operation="data.materialize",
        idempotency_key="materialize-1",
        reconciliation_operation="data.materialize",
    )

    with pytest.raises(FrameworkFailure) as failure:
        service.deliver(
            request,
            executor=object(),  # type: ignore[arg-type]
            resolved_targets=(),
            materialization_plan=document,
            context=context,
        )
    assert failure.value.code == "input.invalid"


def test_public_models_are_closed_versioned_and_content_bound() -> None:
    request = _plans()[0].request.model_dump(mode="python")
    with pytest.raises(ValidationError, match="Extra inputs"):
        api.ProjectInitPreviewRequest.model_validate({**request, "shell": "uv sync"})
    with pytest.raises(ValidationError):
        api.ProjectInitPreviewRequest.model_validate({**request, "schema_version": "1"})
    with pytest.raises(ValidationError, match="digest or size"):
        api.ProvisioningDocumentProjection(
            logical_target="project.toml",
            content="changed",
            sha256=DIGEST,
            size_bytes=7,
        )


def test_readiness_reports_are_typed_read_only_results() -> None:
    request = api.ProjectDoctorRequest(
        schema_version=1, study_id="study", experiment_id="experiment"
    )
    report = api.ProjectReadinessReport(
        schema_version=1,
        project_uid=PROJECT_UID,
        status="blocked",
        findings=(
            api.ProvisioningReadinessFinding(
                code="environment.missing",
                status="blocked",
                message="Prepare the locked environment.",
                remedy="Run environment prepare after reviewing its plan.",
            ),
        ),
    )
    assert request.operation == "project.doctor"
    assert report.status == "blocked"

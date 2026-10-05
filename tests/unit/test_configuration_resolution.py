"""Tests for deterministic typed Run request resolution and safe freezing."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.application import (
    FrameworkFailure,
    PlanningContext,
    PlanningIdentitySnapshot,
    ResolvedInputIdentity,
    RunConfigurationService,
)
from agentic_researcher.domain import (
    CapabilityCheck,
    CodeIdentity,
    IdentityValue,
    NamedIdentity,
    RunRequest,
    specification_ref,
)
from tests.domain_test_values import DOMAIN_TEST_VALUES

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TINY_STUDY_ROOT = REPOSITORY_ROOT / "examples" / "tiny-study"
STUDY_ID = "finite-difference-convergence"
EXPERIMENT_ID = "mesh-convergence"
CREATED_AT = DOMAIN_TEST_VALUES.utc_timestamp
FROZEN_AT = CREATED_AT.replace(minute=CREATED_AT.minute + 1)


class MutableIdentityResolver:
    def __init__(self, snapshot: PlanningIdentitySnapshot) -> None:
        self.snapshot = snapshot
        self.contexts: list[PlanningContext] = []

    def capture(self, context: PlanningContext) -> PlanningIdentitySnapshot:
        self.contexts.append(context)
        return self.snapshot


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    destination = tmp_path / "tiny-study"
    shutil.copytree(TINY_STUDY_ROOT, destination)
    return destination


def _snapshot() -> PlanningIdentitySnapshot:
    return PlanningIdentitySnapshot(
        inputs=(
            ResolvedInputIdentity(
                input_id="analytic-reference",
                identity=IdentityValue(
                    kind="analytic-definition",
                    value="generated deterministically from cos(x) at the declared evaluation points",
                ),
            ),
        ),
        code=CodeIdentity(
            repository=".",
            revision="0123456789abcdef0123456789abcdef01234567",
            dirty=False,
        ),
        control_plane=NamedIdentity(
            id="agentic-researcher",
            identity=IdentityValue(kind="python-package", value="0.1.0"),
        ),
        program=NamedIdentity(
            id="dvc-program",
            identity=IdentityValue(kind="declared-stage", value="simulate"),
        ),
        dependencies=(
            NamedIdentity(
                id="control-plane-lock",
                identity=IdentityValue(
                    kind="raw-file-sha256", value="sha256:" + "a" * 64
                ),
            ),
        ),
        environment=(
            NamedIdentity(
                id="python",
                identity=IdentityValue(kind="interpreter", value="CPython 3.11"),
            ),
        ),
        capabilities=tuple(
            CapabilityCheck(id=name, available=True, detail="deterministic test probe")
            for name in (
                "dvc",
                "framework-path-confinement",
                "wall-timeout",
                "cancellation",
                "atomic-output-registration",
            )
        ),
        control_plane_details=(
            NamedIdentity(
                id="agentic-researcher-lock",
                identity=IdentityValue(
                    kind="raw-file-sha256", value="sha256:" + "b" * 64
                ),
            ),
        ),
    )


def _request(project_root: Path, **updates: object) -> RunRequest:
    loader = FilesystemConfigurationLoader()
    anchor = loader.discover_project(project_root)
    loaded = loader.load_portable(
        anchor,
        study_id=STUDY_ID,
        experiment_id=EXPERIMENT_ID,
    )
    data: dict[str, object] = {
        "schema_version": 1,
        "id": "00000000-0000-4000-8000-000000000091",
        "experiment_spec": specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        "idempotency_key": "configuration-resolution-1",
        "actor": "researcher:test",
        "parameters": [{"id": "step-size", "value": 0.05}],
        "seeds": [],
        "resources": {"wall_time_seconds": 30},
        "created_at": CREATED_AT,
    }
    data.update(updates)
    return RunRequest.model_validate(data)


def _prepare(
    project_root: Path,
    *,
    request: RunRequest | None = None,
    resolver: MutableIdentityResolver | None = None,
    site_selection: Path | None = None,
):
    resolver = resolver or MutableIdentityResolver(_snapshot())
    service = RunConfigurationService(FilesystemConfigurationLoader(), resolver)
    prepared = service.prepare(
        request or _request(project_root),
        project_selection=project_root,
        site_selection=site_selection,
        plan_id=DOMAIN_TEST_VALUES.run_plan_ids[0],
        created_at=CREATED_AT,
    )
    return prepared, resolver


def test_exact_request_deterministically_resolves_values_and_origins(
    project_root: Path,
) -> None:
    prepared, resolver = _prepare(project_root)
    plan = prepared.plan

    assert plan.state == "validated"
    assert plan.parameters[0].value == 0.05
    assert plan.resources is not None
    assert plan.resources.wall_time_seconds == 30
    assert plan.execution is not None
    assert plan.execution.parameter_overrides[0].values == (0.05,)
    assert plan.project_spec.digest == prepared.configuration.project.model_digest
    assert plan.experiment_spec.digest == prepared.configuration.experiment.model_digest
    assert plan.inputs[0].resolved_identity == _snapshot().inputs[0].identity
    assert len(resolver.contexts) == 2

    origins = {(origin.category, origin.name): origin for origin in plan.value_origins}
    parameter = origins[("parameter", "step-size")]
    assert parameter.source == "run-override"
    assert parameter.request_id == "00000000-0000-4000-8000-000000000091"
    assert parameter.request_idempotency_key == "configuration-resolution-1"
    assert parameter.field_path == "/parameters/step-size"
    resource = origins[("resource", "cpu_cores")]
    assert resource.source == "experiment"
    assert resource.source_reference == plan.experiment_spec
    assert resource.field_path == "/resources/cpu_cores"

    parameter_trace = next(
        trace
        for trace in prepared.resolution_traces
        if (trace.category, trace.name) == ("parameter", "step-size")
    )
    assert tuple((layer.layer, layer.status) for layer in parameter_trace.layers) == (
        ("run-override", "present"),
        ("experiment", "present"),
        ("study-default", "not-applicable"),
        ("project-default", "not-applicable"),
        ("built-in-default", "not-applicable"),
    )
    resource_trace = next(
        trace
        for trace in prepared.resolution_traces
        if (trace.category, trace.name) == ("resource", "cpu_cores")
    )
    assert resource_trace.layers[0].status == "absent"
    assert resource_trace.layers[3].source_reference == plan.project_spec


def test_omission_inherits_experiment_values_but_explicit_empty_is_retained(
    project_root: Path,
) -> None:
    request = _request(
        project_root,
        parameters=[],
        resources={"scientifically_relevant": []},
    )
    prepared, _ = _prepare(project_root, request=request)
    plan = prepared.plan

    assert plan.parameters[0].value == 0.1
    assert plan.resources is not None
    assert plan.resources.wall_time_seconds == 60
    origins = {(origin.category, origin.name): origin for origin in plan.value_origins}
    assert origins[("parameter", "step-size")].source == "experiment"
    assert origins[("resource", "wall_time_seconds")].source == "experiment"
    assert origins[("resource", "scientifically_relevant")].source == "run-override"


def test_freeze_rechecks_sources_and_mutable_identities(project_root: Path) -> None:
    prepared, resolver = _prepare(project_root)
    run = prepared.freeze(run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=FROZEN_AT)
    assert run.value_origins == prepared.plan.value_origins
    assert run.inputs[0].resolved_identity == _snapshot().inputs[0].identity

    second, resolver = _prepare(project_root)
    resolver.snapshot = replace(
        resolver.snapshot,
        environment=(
            NamedIdentity(
                id="python",
                identity=IdentityValue(kind="interpreter", value="CPython 3.12"),
            ),
        ),
    )
    with pytest.raises(FrameworkFailure) as changed:
        second.freeze(run_id=DOMAIN_TEST_VALUES.run_ids[1], frozen_at=FROZEN_AT)
    assert changed.value.code == "conflict.concurrent-change"
    assert second.plan.state == "validated"


def test_source_change_blocks_freeze_without_creating_a_run(project_root: Path) -> None:
    prepared, _ = _prepare(project_root)
    experiment_path = project_root / prepared.configuration.experiment.location
    text = experiment_path.read_text(encoding="utf-8")
    experiment_path.write_text(
        text.replace("Measure centered", "Observe centered", 1),
        encoding="utf-8",
    )

    with pytest.raises(FrameworkFailure) as captured:
        prepared.freeze(run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=FROZEN_AT)

    assert captured.value.code == "reference.stale"
    assert prepared.plan.state == "validated"


def test_stale_request_unknown_member_and_policy_limit_fail_before_plan(
    project_root: Path,
) -> None:
    stale_data = _request(project_root).model_dump(mode="python")
    stale_data["experiment_spec"]["digest"] = "sha256:" + "f" * 64
    stale_request = RunRequest.model_validate(stale_data)
    with pytest.raises(FrameworkFailure) as stale:
        _prepare(project_root, request=stale_request)
    assert stale.value.code == "reference.stale"

    unknown = _request(project_root, parameters=[{"id": "unknown", "value": 1}])
    with pytest.raises(FrameworkFailure) as unknown_error:
        _prepare(project_root, request=unknown)
    assert unknown_error.value.code == "input.invalid"

    excessive = _request(project_root, resources={"cpu_cores": 5})
    with pytest.raises(FrameworkFailure) as policy:
        _prepare(project_root, request=excessive)
    assert policy.value.code == "policy.limit-exceeded"


def test_required_executor_capability_must_be_available(project_root: Path) -> None:
    snapshot = _snapshot()
    resolver = MutableIdentityResolver(
        replace(
            snapshot,
            capabilities=tuple(
                report
                for report in snapshot.capabilities
                if report.id != "wall-timeout"
            ),
        )
    )

    with pytest.raises(FrameworkFailure) as captured:
        _prepare(project_root, resolver=resolver)

    assert captured.value.code == "capability.unavailable"
    assert captured.value.error.error.details["capability"] == "wall-timeout"


def test_resolved_input_must_match_the_declared_expected_identity(
    project_root: Path,
) -> None:
    snapshot = _snapshot()
    resolver = MutableIdentityResolver(
        replace(
            snapshot,
            inputs=(
                ResolvedInputIdentity(
                    input_id="analytic-reference",
                    identity=IdentityValue(
                        kind="analytic-definition",
                        value="different analytic definition",
                    ),
                ),
            ),
        )
    )

    with pytest.raises(FrameworkFailure) as captured:
        _prepare(project_root, resolver=resolver)

    assert captured.value.code == "integrity.digest-mismatch"


def test_site_limit_and_provenance_are_applied(
    project_root: Path, tmp_path: Path
) -> None:
    site_path = tmp_path / "site.toml"
    site_path.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "test-site"',
                "",
                "[[projects]]",
                f'project_uid = "{DOMAIN_TEST_VALUES.project_uid}"',
                "executables = []",
                "approval_rules = []",
                "",
                "[projects.resource_limits]",
                "wall_time_seconds = 45",
                "",
            )
        ),
        encoding="utf-8",
    )
    prepared, _ = _prepare(project_root, site_selection=site_path)
    assert prepared.plan.site_profile is not None
    assert prepared.plan.site_profile.profile_id == "test-site"

    excessive = _request(project_root, resources={"wall_time_seconds": 46})
    with pytest.raises(FrameworkFailure) as captured:
        _prepare(project_root, request=excessive, site_selection=site_path)
    assert captured.value.code == "policy.limit-exceeded"
    assert captured.value.error.error.details["limit"] == 45

    text = site_path.read_text(encoding="utf-8")
    site_path.write_text(
        text.replace('profile_id = "test-site"', 'profile_id = "next-site"', 1),
        encoding="utf-8",
    )
    with pytest.raises(FrameworkFailure) as stale:
        prepared.freeze(run_id=DOMAIN_TEST_VALUES.run_ids[0], frozen_at=FROZEN_AT)
    assert stale.value.code == "reference.stale"

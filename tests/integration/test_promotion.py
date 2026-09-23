"""WP11 application-level DVC promotion and fresh-process replay."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.application import RunPromoteRequest
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import (
    EvidenceSelection,
    RunParameterSelection,
    RunRequest,
    raw_octets_digest,
    specification_ref,
)
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.unit.test_dvc_executor import _FaultJournal


def _configure(fixture, tmp_path: Path):
    payload = fixture.root / "data" / "analytic-reference.json"
    study = fixture.root / "research/studies/finite-difference-convergence/study.toml"
    study.write_text(
        study.read_text()
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 3", "revision = 4", 1)
        .replace(
            'identity = "generated deterministically from cos(x) at the declared evaluation points"',
            "\n".join(
                (
                    'identity = "generated deterministically from cos(x) at the declared evaluation points"',
                    "",
                    "[datasets.binding]",
                    "schema_version = 1",
                    'kind = "regular-file"',
                    'logical_path = "data/analytic-reference.json"',
                    'backend_id = "dvc"',
                    f'sha256 = "{raw_octets_digest(payload.read_bytes())}"',
                    f"size_bytes = {payload.stat().st_size}",
                    "",
                    "[datasets.binding.locator]",
                    'kind = "dvc"',
                    'metadata_path = "data/analytic-reference.json.dvc"',
                    'member_path = "data/analytic-reference.json"',
                )
            ),
            1,
        )
        .replace(
            'id = "mesh-convergence"\nrevision = 2',
            'id = "mesh-convergence"\nrevision = 3',
            1,
        )
    )
    experiment = study.parent / "experiments" / "mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text()
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 2", "revision = 3", 1)
    )
    fixture.git("add", str(study.relative_to(fixture.root)))
    fixture.git("add", str(experiment.relative_to(fixture.root)))
    fixture.git("commit", "--quiet", "-m", "Add exact WP11 input binding")

    executable = Path(fixture.dvc_executable).resolve(strict=True)
    allocations = tmp_path / "allocations"
    allocations.mkdir()
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp11-dvc"',
                "",
                "[[projects]]",
                'project_uid = "00000000-0000-4000-8000-000000000001"',
                "approval_rules = []",
                "",
                "[projects.dvc_workspace]",
                f'allocation_root = "{allocations}"',
                f'object_remote_root = "{fixture.remote}"',
                'remote_name = "fixture"',
                "",
                "[[projects.executables]]",
                'id = "dvc"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{raw_octets_digest(executable.read_bytes())}"',
            )
        )
    )
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id="mesh-convergence",
    )
    request = RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000001101",
        experiment_spec=specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        idempotency_key="wp11-dvc-source",
        actor="researcher:test",
        parameters=(RunParameterSelection(id="step-size", value=0.1),),
        seeds=(),
        created_at=datetime(2026, 9, 23, tzinfo=UTC),
    )
    return site, request


def test_dvc_promotion_creates_exact_local_root_and_replays_fresh(
    dvc_repository, tmp_path: Path
) -> None:
    fixture = dvc_repository
    site, run_request = _configure(fixture, tmp_path)
    context = OperationContext(
        correlation_id="00000000-0000-4000-8000-000000001102",
        operation="run.promote",
    )
    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id="finite-difference-convergence",
            experiment_id="mesh-convergence",
        )
        executed = composition.runs.execute_run(
            run_request,
            project_selection=fixture.root,
            site_selection=site,
        )
        selection = EvidenceSelection(
            schema_version=1,
            run=executed.run,
            manifest=executed.evidence_manifest,
            attempt=executed.attempts[0],
        )
        preview_request = RunPromoteRequest(
            schema_version=1,
            selection=selection,
            actor="researcher:test",
            idempotency_key="wp11-dvc-promotion",
            preview=True,
            rationale="Retain exact DVC evidence for review.",
            intended_use="Local scientific review and later synthesis.",
        )
        preview = composition.promotion.preview(preview_request, context=context)
        request = RunPromoteRequest(
            schema_version=1,
            selection=selection,
            actor="researcher:test",
            idempotency_key="wp11-dvc-promotion",
            rationale=preview_request.rationale,
            intended_use=preview_request.intended_use,
            approve_plan=preview.plan_digest,
        )
        roots = composition.promotion._protection._roots
        roots._journal = _FaultJournal(roots._journal, "retention.command", after=True)
        with pytest.raises(FrameworkFailure) as interrupted:
            composition.promotion.promote(request, context=context)

    assert interrupted.value.error.error.effect == "partial"
    assert not tuple(fixture.root.rglob("promotion/*.json"))

    assert len(preview.plan.native_destinations) == 1
    destination = preview.plan.native_destinations[0]
    retained = (
        fixture.git("rev-parse", f"refs/heads/{destination.reference_name}")
        .stdout.decode()
        .strip()
    )
    assert retained == destination.expected_revision

    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        result = bootstrap.promotion_application(request, context=context).run_promote(
            request, context=context
        )
    assert result.approved_plan == preview.plan_digest
    assert len(result.native_evidence) == 1
    assert any(
        reference.kind == "artifact-ref" for reference in result.closure.artifacts
    )

    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        replay = bootstrap.promotion_application(request, context=context).run_promote(
            request, context=context
        )
    assert replay == result

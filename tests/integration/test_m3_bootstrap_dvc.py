"""Native-DVC acceptance for WP3's declared-binding composition path."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentic_researcher.adapters.filesystem import FilesystemConfigurationLoader
from agentic_researcher.bootstrap import ProductionBootstrap
from agentic_researcher.domain import RunRequest, raw_octets_digest, specification_ref
from agentic_researcher.ports import FrameworkFailure, OperationContext


def test_production_dvc_planning_uses_declared_input_binding(
    dvc_repository, tmp_path: Path
) -> None:
    fixture = dvc_repository
    payload = fixture.root / "data" / "analytic-reference.json"
    digest = raw_octets_digest(payload.read_bytes())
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
                    f'sha256 = "{digest}"',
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
        ),
        encoding="utf-8",
    )
    experiment = study.parent / "experiments" / "mesh-convergence.toml"
    experiment.write_text(
        experiment.read_text()
        .replace("schema_version = 1", "schema_version = 2", 1)
        .replace("revision = 2", "revision = 3", 1),
        encoding="utf-8",
    )
    fixture.git("add", str(study.relative_to(fixture.root)))
    fixture.git("add", str(experiment.relative_to(fixture.root)))
    fixture.git("commit", "--quiet", "-m", "Add exact WP3 input binding")

    executable = Path(fixture.dvc_executable).resolve(strict=True)
    site = tmp_path / "site.toml"
    site.write_text(
        "\n".join(
            (
                "schema_version = 1",
                'profile_id = "wp3-dvc"',
                "",
                "[[projects]]",
                'project_uid = "00000000-0000-4000-8000-000000000001"',
                "approval_rules = []",
                "",
                "[[projects.executables]]",
                'id = "dvc"',
                f'path = "{executable}"',
                "",
                "[projects.executables.identity]",
                'kind = "raw-file-sha256"',
                f'value = "{raw_octets_digest(executable.read_bytes())}"',
                "",
            )
        ),
        encoding="utf-8",
    )
    loader = FilesystemConfigurationLoader()
    loaded = loader.load_portable(
        loader.discover_project(fixture.root),
        study_id="finite-difference-convergence",
        experiment_id="mesh-convergence",
    )
    request = RunRequest(
        schema_version=1,
        id="00000000-0000-4000-8000-000000000841",
        experiment_spec=specification_ref(
            loaded.experiment.value,
            project_uid=loaded.project.value.project_uid,
        ),
        idempotency_key="wp3-dvc-plan",
        actor="researcher:test",
        parameters=(),
        seeds=(),
        created_at=datetime(2026, 9, 21, tzinfo=UTC),
    )
    context = OperationContext(correlation_id=request.id, operation="runtime.bootstrap")
    before_generated = {
        path: path.exists()
        for path in (fixture.root / ".research", fixture.root / "results")
    }
    with ProductionBootstrap(
        project_selection=fixture.root,
        site_selection=site,
        context=context,
    ) as bootstrap:
        composition = bootstrap.compose(
            study_id="finite-difference-convergence",
            experiment_id="mesh-convergence",
        )
        prepared = composition.configuration.prepare(
            request,
            project_selection=fixture.root,
            site_selection=site,
            plan_id="00000000-0000-4000-8000-000000000842",
            created_at=datetime(2026, 9, 21, tzinfo=UTC),
        )

    assert prepared.plan.inputs[0].resolved_identity.value == digest
    assert prepared.plan.inputs[0].binding.content.locator.metadata_path.endswith(
        ".dvc"
    )
    assert composition.executable_id == "dvc"
    assert composition.comparison is not None
    with pytest.raises(FrameworkFailure) as unavailable:
        composition.runs.execute_run(
            request,
            project_selection=fixture.root,
            site_selection=site,
        )
    assert unavailable.value.code == "capability.unavailable"
    assert before_generated == {
        path: path.exists()
        for path in (fixture.root / ".research", fixture.root / "results")
    }

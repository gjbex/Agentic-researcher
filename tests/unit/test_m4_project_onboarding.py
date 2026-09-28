"""WP3 acceptance for exact Project initialization and read-only diagnosis."""

from __future__ import annotations

import json
import tomllib
from io import StringIO
from pathlib import Path

import pytest
from pydantic import ValidationError

from agentic_researcher.adapters.filesystem import (
    FilesystemProjectDestinationInspector,
)
from agentic_researcher.application import (
    ProjectInitializationService,
    ProjectInitPreviewRequest,
    ProvisioningPlanDocument,
)
from agentic_researcher.domain import ExperimentSpec, ProjectSpec, StudySpec
from agentic_researcher.interfaces.cli.main import main
from agentic_researcher.ports import OperationContext

_CORRELATION_ID = "00000000-0000-4000-8000-000000000301"
_PROJECT_UID = "00000000-0000-4000-8000-000000000302"


def _context(operation: str = "project.init") -> OperationContext:
    return OperationContext(correlation_id=_CORRELATION_ID, operation=operation)


def _preview_request(destination: Path) -> ProjectInitPreviewRequest:
    return ProjectInitPreviewRequest(
        schema_version=1,
        actor="Researcher",
        destination=str(destination),
        template="local-dvc-v1",
        project_id="new-study",
        title="New study",
        owners=("Researcher",),
    )


def _tree_snapshot(root: Path) -> tuple[tuple[str, str, bytes | None], ...]:
    values = []
    for path in sorted(root.rglob("*")):
        kind = "link" if path.is_symlink() else "directory" if path.is_dir() else "file"
        values.append(
            (
                path.relative_to(root).as_posix(),
                kind,
                path.read_bytes() if kind == "file" else None,
            )
        )
    return tuple(values)


def test_preview_is_exact_and_has_no_filesystem_effect(tmp_path: Path) -> None:
    destination = tmp_path / "new-study"
    service = ProjectInitializationService(
        inspector=FilesystemProjectDestinationInspector(),
        uuid_factory=lambda: _PROJECT_UID,
    )

    first = service.preview(_preview_request(destination), context=_context())
    second = service.preview(_preview_request(destination), context=_context())

    assert first == second
    assert first.plan_digest == second.plan_digest
    assert first.plan.project_uid == _PROJECT_UID
    assert not destination.exists()
    assert all(item.status == "ready" for item in first.plan.readiness)
    documents = {item.logical_target: item for item in first.plan.documents}
    assert documents[".dvcignore"].content == ".research\n.venv\n"
    assert "results" not in documents[".dvcignore"].content
    assert next(
        item for item in first.plan.documents if item.logical_target == "project.toml"
    ).content


def test_preview_blocks_occupied_and_nested_destinations(tmp_path: Path) -> None:
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "keep.txt").write_text("researcher content", encoding="utf-8")
    inspector = FilesystemProjectDestinationInspector()

    occupied_findings = inspector.inspect(occupied, context=_context())
    assert [item.status for item in occupied_findings] == ["ready", "blocked"]

    project = tmp_path / "existing"
    project.mkdir()
    (project / "project.toml").write_text("marker", encoding="utf-8")
    nested_findings = inspector.inspect(project / "nested", context=_context())
    assert [item.status for item in nested_findings] == ["blocked", "ready"]


def test_cli_initializes_exactly_replays_and_keeps_starters_inactive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    destination = tmp_path / "new-study"
    preview_output = StringIO()
    preview_status = main(
        (
            "--json",
            "project",
            "init",
            "--destination",
            str(destination),
            "--template",
            "local-dvc-v1",
            "--project-id",
            "new-study",
            "--title",
            "New study",
            "--owner",
            "Researcher",
            "--actor",
            "Researcher",
            "--preview",
        ),
        stdout=preview_output,
        stderr=StringIO(),
    )
    assert preview_status == 0
    plan = ProvisioningPlanDocument.model_validate_json(preview_output.getvalue())
    assert not destination.exists()
    Path("project-init-plan.json").write_text(plan.model_dump_json(), encoding="utf-8")

    command = (
        "--json",
        "project",
        "init",
        "--plan",
        "project-init-plan.json",
        "--approve-plan",
        plan.plan_digest,
        "--actor",
        "Researcher",
        "--idempotency-key",
        "initialize-new-study",
    )
    first_output = StringIO()
    first_status = main(command, stdout=first_output, stderr=StringIO())
    assert first_status == 0, first_output.getvalue()
    first = json.loads(first_output.getvalue())
    assert first["status"] == "completed"
    assert ProjectSpec.model_validate(
        tomllib.loads((destination / "project.toml").read_text())
    )
    assert not (destination / ".git").exists()
    assert not (destination / ".dvc").exists()

    with pytest.raises(ValidationError):
        StudySpec.model_validate(
            tomllib.loads(
                (destination / "research/templates/study-v2.toml").read_text()
            )
        )
    with pytest.raises(ValidationError):
        ExperimentSpec.model_validate(
            tomllib.loads(
                (destination / "research/templates/experiment-v2.toml").read_text()
            )
        )

    before = _tree_snapshot(destination)
    replay_output = StringIO()
    replay_status = main(command, stdout=replay_output, stderr=StringIO())
    assert replay_status == 0, replay_output.getvalue()
    replay = json.loads(replay_output.getvalue())
    assert replay["status"] == "replayed"
    assert replay["manifest"] == first["manifest"]
    assert _tree_snapshot(destination) == before


def test_initialization_rejects_differing_occupied_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    destination = tmp_path / "occupied"
    destination.mkdir()
    (destination / "README.md").write_text("existing", encoding="utf-8")
    preview = StringIO()
    assert (
        main(
            (
                "--json",
                "project",
                "init",
                "--destination",
                str(destination),
                "--template",
                "local-dvc-v1",
                "--project-id",
                "occupied",
                "--title",
                "Occupied",
                "--owner",
                "Researcher",
                "--actor",
                "Researcher",
                "--preview",
            ),
            stdout=preview,
            stderr=StringIO(),
        )
        == 0
    )
    plan = ProvisioningPlanDocument.model_validate_json(preview.getvalue())
    assert plan.plan.readiness[-1].status == "blocked"
    assert plan.plan.policy[0].status == "denied"


def test_execution_rejects_path_occupied_after_ready_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    destination = tmp_path / "concurrent"
    service = ProjectInitializationService(
        inspector=FilesystemProjectDestinationInspector(),
        uuid_factory=lambda: _PROJECT_UID,
    )
    plan = service.preview(_preview_request(destination), context=_context())
    Path("plan.json").write_text(plan.model_dump_json(), encoding="utf-8")
    destination.mkdir()
    (destination / "README.md").write_text("different bytes", encoding="utf-8")
    output = StringIO()

    status = main(
        (
            "--json",
            "project",
            "init",
            "--plan",
            "plan.json",
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            "Researcher",
            "--idempotency-key",
            "concurrent-occupation",
        ),
        stdout=output,
        stderr=StringIO(),
    )

    assert status == 4
    assert json.loads(output.getvalue())["error"]["code"] == "conflict.already-exists"
    assert (destination / "README.md").read_text() == "different bytes"


def test_execution_rejects_self_signed_non_template_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    destination = tmp_path / "crafted"
    service = ProjectInitializationService(
        inspector=FilesystemProjectDestinationInspector(),
        uuid_factory=lambda: _PROJECT_UID,
    )
    preview = service.preview(_preview_request(destination), context=_context())
    changed_input = preview.plan.inputs[0].model_copy(
        update={"source_token": "project-template:crafted:v1"}
    )
    changed_plan = preview.plan.model_copy(update={"inputs": (changed_input,)})
    plan = ProvisioningPlanDocument.from_plan(changed_plan)
    Path("crafted-plan.json").write_text(plan.model_dump_json(), encoding="utf-8")
    output = StringIO()

    status = main(
        (
            "--json",
            "project",
            "init",
            "--plan",
            "crafted-plan.json",
            "--approve-plan",
            plan.plan_digest,
            "--actor",
            "Researcher",
            "--idempotency-key",
            "crafted-plan",
        ),
        stdout=output,
        stderr=StringIO(),
    )

    assert status == 2
    assert json.loads(output.getvalue())["error"]["code"] == "input.invalid"
    assert not destination.exists()


def test_project_doctor_is_read_only_and_reports_dimensions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / "invalid-checkout"
    project.mkdir()
    (project / "project.toml").write_text("schema_version = 1\n", encoding="utf-8")
    before = _tree_snapshot(project)
    output = StringIO()

    status = main(
        ("--json", "--project", str(project), "project", "doctor"),
        stdout=output,
        stderr=StringIO(),
    )

    assert status == 0
    report = json.loads(output.getvalue())
    assert report["status"] == "blocked"
    assert report["project_uid"] is None
    assert [item["code"] for item in report["findings"]] == [
        "project.schema",
        "project.git",
        "project.dvc",
        "project.inputs",
        "project.environment",
        "project.site",
        "project.owner",
        "project.execution",
    ]
    assert _tree_snapshot(project) == before

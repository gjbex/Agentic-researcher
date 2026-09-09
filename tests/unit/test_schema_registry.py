"""Contract tests for the complete public Milestone 1 schema registry."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel

import agentic_researcher.domain as domain
from agentic_researcher.domain import (
    ArtifactRef,
    Comparison,
    ExecutionAttempt,
    ExperimentSpec,
    Observation,
    PolicyDecision,
    ProjectSpec,
    RecordRef,
    Run,
    RunEvidenceManifest,
    RunLifecycleEvent,
    RunPlan,
    SpecificationMemberRef,
    SpecificationRef,
    StudyLifecycleEvent,
    StudySpec,
    StudySynthesis,
    ValidationResult,
)
from agentic_researcher.schema_registry import PUBLIC_M1_SCHEMAS, PublicSchema
from scripts.generate_schemas import check_schemas, main, write_schemas

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIRECTORY = REPOSITORY_ROOT / "schemas"

EXPECTED_PUBLIC_ROOTS = {
    "artifact-ref-v1.schema.json": ArtifactRef,
    "comparison-v1.schema.json": Comparison,
    "execution-attempt-v1.schema.json": ExecutionAttempt,
    "experiment-spec-v1.schema.json": ExperimentSpec,
    "observation-v1.schema.json": Observation,
    "policy-decision-v1.schema.json": PolicyDecision,
    "project-spec-v1.schema.json": ProjectSpec,
    "record-ref-v1.schema.json": RecordRef,
    "run-evidence-manifest-v1.schema.json": RunEvidenceManifest,
    "run-lifecycle-event-v1.schema.json": RunLifecycleEvent,
    "run-plan-v1.schema.json": RunPlan,
    "run-v1.schema.json": Run,
    "specification-member-ref-v1.schema.json": SpecificationMemberRef,
    "specification-ref-v1.schema.json": SpecificationRef,
    "study-lifecycle-event-v1.schema.json": StudyLifecycleEvent,
    "study-spec-v1.schema.json": StudySpec,
    "study-synthesis-v1.schema.json": StudySynthesis,
    "validation-result-v1.schema.json": ValidationResult,
}


def test_registry_contains_every_public_m1_root_once_in_filename_order() -> None:
    filenames = tuple(registration.filename for registration in PUBLIC_M1_SCHEMAS)

    assert filenames == tuple(sorted(EXPECTED_PUBLIC_ROOTS))
    assert len(filenames) == len(set(filenames))
    assert all(
        re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*-v1\.schema\.json", filename)
        for filename in filenames
    )
    for registration in PUBLIC_M1_SCHEMAS:
        assert registration.root_type is EXPECTED_PUBLIC_ROOTS[registration.filename]


def test_registry_covers_every_public_top_level_domain_contract() -> None:
    public_models = {
        value
        for name in domain.__all__
        if inspect.isclass(value := getattr(domain, name))
        and issubclass(value, BaseModel)
        and (
            getattr(value, "specification_kind", None) is not None
            or getattr(value, "record_kind", None) is not None
            or name.endswith("LifecycleEvent")
            or name == "RunPlan"
        )
    }

    assert set(EXPECTED_PUBLIC_ROOTS.values()) == public_models | {
        RecordRef,
        SpecificationMemberRef,
        SpecificationRef,
    }


@pytest.mark.parametrize(
    "registration", PUBLIC_M1_SCHEMAS, ids=lambda item: item.filename
)
def test_committed_schema_matches_registered_pydantic_contract(
    registration: PublicSchema,
) -> None:
    committed = json.loads(
        (SCHEMA_DIRECTORY / registration.filename).read_text(encoding="utf-8")
    )

    assert committed == registration.json_schema()


def test_check_mode_accepts_the_complete_committed_schema_set() -> None:
    assert main(["--check"]) == 0
    assert check_schemas() == ()


def test_check_mode_reports_all_drift_without_modifying_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_schemas(tmp_path)
    missing = tmp_path / PUBLIC_M1_SCHEMAS[0].filename
    stale = tmp_path / PUBLIC_M1_SCHEMAS[1].filename
    unexpected = tmp_path / "obsolete-v1.schema.json"
    missing.unlink()
    stale.write_text("{}\n", encoding="utf-8")
    unexpected.write_text("{}\n", encoding="utf-8")
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    assert main(["--check"], schema_directory=tmp_path) == 1

    assert capsys.readouterr().err.splitlines() == [
        f"missing generated schema: {missing.name}",
        f"stale generated schema: {stale.name}",
        f"unregistered generated schema: {unexpected.name}",
    ]
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before

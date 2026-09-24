"""M3 WP12 exact-evidence boundaries for the read-only Study review draft."""

from __future__ import annotations

import pytest

from agentic_researcher.application import StudyReviewService, StudySynthesizeRequest
from agentic_researcher.domain import specification_ref
from agentic_researcher.ports import FrameworkFailure, OperationContext
from tests.unit.test_m3_contracts import _source
from tests.unit.test_study_synthesis import _specifications


class _Configuration:
    def __init__(self, project, study) -> None:
        self._project = project
        self._study = study

    def resolve_study(self, selector, *, context):
        del selector, context
        return self._project, self._study


class _Records:
    def __init__(self, *records) -> None:
        self._records = records

    def find(self, kind, model_type, *, record_id=None, context):
        del context
        return tuple(
            (record.exact_ref(), record)
            for record in self._records
            if isinstance(record, model_type)
            and record.exact_ref().kind == kind
            and (record_id is None or record.exact_ref().id == record_id)
        )


def _context() -> OperationContext:
    return OperationContext(
        correlation_id="00000000-0000-4000-8000-000000000912",
        operation="study.synthesize",
    )


def test_review_rejects_evidence_from_another_exact_study_revision() -> None:
    project, study, _ = _specifications()
    study_ref = specification_ref(study, project_uid=project.project_uid)
    run, _, _, selection = _source()
    other_study = study_ref.model_copy(update={"digest": "sha256:" + "f" * 64})
    foreign_run = run.model_copy(update={"study_spec": other_study})
    request = StudySynthesizeRequest(
        schema_version=1,
        study=study_ref,
        evidence=(selection.model_copy(update={"run": foreign_run.exact_ref()}),),
    )
    service = StudyReviewService(
        _Configuration(project, study),
        _Records(foreign_run),
    )

    with pytest.raises(FrameworkFailure) as captured:
        service.synthesize(request, context=_context())

    assert captured.value.code == "reference.stale"
    assert "another exact Study revision" in str(captured.value)


def test_review_rejects_a_digest_stale_evidence_selection() -> None:
    project, study, _ = _specifications()
    study_ref = specification_ref(study, project_uid=project.project_uid)
    run, _, _, selection = _source()
    stale_run_ref = run.exact_ref().model_copy(update={"digest": "sha256:" + "f" * 64})
    request = StudySynthesizeRequest(
        schema_version=1,
        study=study_ref,
        evidence=(selection.model_copy(update={"run": stale_run_ref}),),
    )
    service = StudyReviewService(
        _Configuration(project, study),
        _Records(run),
    )

    with pytest.raises(FrameworkFailure) as captured:
        service.synthesize(request, context=_context())

    assert captured.value.code == "reference.stale"
    assert "does not match its exact reference" in str(captured.value)

"""Stable human and JSON rendering plus CLI exit classification."""

from __future__ import annotations

from pydantic import BaseModel

from agentic_researcher.application import (
    ComparisonPreview,
    DataMaterializationResult,
    DataRegistrationResult,
    EnvironmentPreparationResult,
    EnvironmentVerificationReport,
    ExperimentInstallationResult,
    ProjectInitializationResult,
    ProjectInspection,
    ProjectReadinessReport,
    PromotionPreview,
    ProvisioningPlanDocument,
    ReproductionPreview,
    RunComparisonResult,
    RunPlanPreview,
    RunPromotionResult,
    RunReproductionResult,
    RunStatusView,
    RunSubmissionResult,
    SiteInitializationResult,
    SiteVerificationReport,
    SpecificationValidationReport,
    StudyEvidenceView,
    StudyInstallationResult,
    StudyPlanPreview,
    StudyReviewDraft,
)
from agentic_researcher.domain import FrameworkError

_ERROR_EXITS = {
    "input": 2,
    "reference": 3,
    "conflict": 4,
    "state": 4,
    "policy": 5,
    "capability": 6,
    "integrity": 7,
    "storage": 8,
    "execution": 9,
    "internal": 70,
}


def render_json(value: BaseModel) -> str:
    """Render exactly one compact public JSON document."""
    return value.model_dump_json()


def render_human(value: BaseModel) -> str:
    """Render concise summaries while retaining exact identifiers."""
    if isinstance(value, ProvisioningPlanDocument):
        lines = [
            f"{value.plan.operation} preview",
            f"Plan digest: {value.plan_digest}",
            f"Project UID: {value.plan.project_uid}",
            f"Destination: {value.plan.destination_binding}",
            f"Proposed effects: {len(value.plan.effects)}",
        ]
        lines.extend(_finding_lines(value.plan.readiness))
        return "\n".join(lines)
    if isinstance(value, ProjectInitializationResult):
        lines = [
            f"Project initialization: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Completed effects: {len(value.effects)}",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, EnvironmentPreparationResult):
        lines = [
            f"Environment preparation: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Interpreter: {value.interpreter_identity.sha256}",
            f"Installed inventory: {value.inventory_identity.sha256}",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, EnvironmentVerificationReport):
        lines = [
            f"Environment verification: {value.status}",
            f"Project UID: {value.project_uid}",
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, SiteInitializationResult):
        lines = [
            f"Site initialization: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Completed effects: {len(value.effects)}",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, SiteVerificationReport):
        lines = [
            f"Site verification: {value.status}",
            f"Project UID: {value.project_uid}",
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, DataRegistrationResult):
        lines = [
            f"Data registration: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Input: {value.content_contract.logical_path}",
            f"SHA-256: {value.content_contract.sha256}",
            "Review and install the returned TOML fragment in a complete v2 specification.",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, DataMaterializationResult):
        lines = [
            f"Data materialization: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Input: {value.binding.content.logical_path}",
            f"SHA-256: {value.binding.content.sha256}",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, (StudyInstallationResult, ExperimentInstallationResult)):
        label = "Study" if isinstance(value, StudyInstallationResult) else "Experiment"
        lines = [
            f"{label} installation: {value.status}",
            f"Manifest: {value.manifest.id}",
            f"Completed effects: {len(value.effects)}",
        ]
        lines.extend(_finding_lines(value.remaining_readiness))
        return "\n".join(lines)
    if isinstance(value, ProjectReadinessReport):
        lines = [
            f"Project readiness: {value.status}",
            f"Project UID: {value.project_uid or 'unavailable'}",
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, ProjectInspection):
        lines = [
            f"Project {value.project.project_id} revision {value.project.revision}",
            f"Project UID: {value.project.project_uid}",
            f"Studies: {len(value.studies)}",
        ]
        lines.extend(
            f"- {item.study_id} (revision {item.revision})" for item in value.studies
        )
        lines.extend(_finding_lines(value.readiness))
        return "\n".join(lines)
    if isinstance(value, SpecificationValidationReport):
        lines = ["Valid" if value.valid else "Invalid"]
        if value.specification is not None:
            lines.append(f"Specification: {value.specification.digest}")
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, StudyPlanPreview):
        lines = [
            f"Study plan: {value.study.study_id}",
            "Dependency order: " + ", ".join(value.dependency_order),
            f"Claim requirements: {len(value.claim_requirements)}",
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, StudyEvidenceView):
        lines = [
            f"Study evidence: {value.study.study_id}",
            f"Selections: {len(value.evidence)}",
            f"Runs: {len(value.projected_runs)}",
        ]
        lines.extend(_finding_lines(value.missing))
        return "\n".join(lines)
    if isinstance(value, StudyReviewDraft):
        lines = [
            f"Study review draft: {value.study.study_id}",
            "Draft only: no claims were accepted and no Study was completed.",
            f"Included selections: {len(value.included)}",
            f"Excluded selections: {len(value.excluded)}",
            f"Candidate associations: {len(value.candidates)}",
        ]
        lines.extend(
            f"- [{item.disposition}] {item.requirement.member_id}: Run {item.evidence.run.id} — {item.reason}"
            for item in value.candidates
        )
        lines.extend(
            f"- [excluded] Run {item.selection.run.id}: {item.reason}"
            for item in value.excluded
        )
        lines.extend(_finding_lines(value.gaps))
        lines.append("Limitations:")
        lines.extend(f"- {item}" for item in value.limitations)
        return "\n".join(lines)
    if isinstance(value, RunPlanPreview):
        lines = [
            f"Experiment plan: {value.study.study_id}/{value.experiment.experiment_id}",
            f"Parameters: {len(value.parameters)}",
            f"Inputs: {len(value.inputs)}",
            f"Proposed effects: {', '.join(item.kind for item in value.proposed_effects)}",
        ]
        if value.source_traces:
            lines.append("Source traces:")
            lines.extend(
                f"- {item.category}.{item.name}: {item.selected_source}"
                for item in value.source_traces
            )
        lines.extend(_finding_lines(value.readiness))
        return "\n".join(lines)
    if isinstance(value, RunStatusView):
        return "\n".join(
            (
                f"Run: {value.run.id}",
                f"State: {value.projected_state.state}",
                f"Finalized attempts: {len(value.finalized_attempts)}",
                f"Evidence manifests: {len(value.manifests)}",
            )
        )
    if isinstance(value, RunSubmissionResult):
        return "\n".join(
            (
                f"Run: {value.selection.run.id}",
                f"Outcome: {value.outcome}",
                f"State: {value.run_state}",
                f"Attempt: {value.selection.attempt.id}",
                f"Manifest: {value.selection.manifest.id}",
            )
        )
    if isinstance(value, ComparisonPreview):
        lines = [
            f"Comparison preview: {value.left.run.id} -> {value.right.run.id}",
            f"Proposed effects: {', '.join(item.kind for item in value.proposed_effects)}",
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, RunComparisonResult):
        lines = [
            f"Comparison: {value.comparison.id}",
            "Successor manifests: "
            + ", ".join(manifest.id for manifest in value.manifests),
        ]
        lines.extend(_finding_lines(value.findings))
        return "\n".join(lines)
    if isinstance(value, ReproductionPreview):
        lines = [
            f"Reproduction preview: {value.source.run.id}",
            f"Environment change allowed: {str(value.allow_environment_change).lower()}",
            f"Proposed effects: {', '.join(item.kind for item in value.plan.proposed_effects)}",
        ]
        lines.extend(_finding_lines(value.identity_findings))
        return "\n".join(lines)
    if isinstance(value, RunReproductionResult):
        lines = [
            f"Source Run: {value.source.run.id}",
            f"Reproduced Run: {value.reproduced.selection.run.id}",
            f"Outcome: {value.reproduced.outcome}",
            f"Comparison: {value.comparison.comparison.id if value.comparison else 'unavailable'}",
        ]
        lines.extend(_finding_lines(value.environment_changes))
        return "\n".join(lines)
    if isinstance(value, PromotionPreview):
        lines = [
            f"Promotion preview: {value.plan.selection.run.id}",
            f"Plan digest: {value.plan_digest}",
            f"Protected records: {len(value.plan.closure.records)}",
            f"Protected artifacts: {len(value.plan.closure.artifacts)}",
            f"Native destinations: {len(value.plan.native_destinations)}",
        ]
        lines.extend(_finding_lines(value.readiness))
        return "\n".join(lines)
    if isinstance(value, RunPromotionResult):
        lines = [
            f"Promotion: {value.promotion.id}",
            f"Run: {value.selection.run.id}",
            f"Approved plan: {value.approved_plan}",
            f"Protected artifacts: {len(value.closure.artifacts)}",
        ]
        lines.extend(_finding_lines(value.verification))
        return "\n".join(lines)
    if isinstance(value, FrameworkError):
        return f"{value.error.code}: {value.error.message}"
    return value.__class__.__name__


def exit_status(value: BaseModel) -> int:
    if isinstance(value, FrameworkError):
        return _ERROR_EXITS[value.error.category]
    if isinstance(value, SpecificationValidationReport) and not value.valid:
        return 2
    if isinstance(value, RunSubmissionResult):
        if value.outcome == "invocation-unsuccessful":
            return 9
        if value.outcome == "checks-unsatisfied":
            return 10
    if isinstance(value, RunReproductionResult):
        if value.reproduced.outcome == "invocation-unsuccessful":
            return 9
        if value.reproduced.outcome == "checks-unsatisfied":
            return 10
    return 0


def _finding_lines(findings) -> list[str]:
    return [f"- [{item.status}] {item.code}: {item.message}" for item in findings]


__all__ = ["exit_status", "render_human", "render_json"]

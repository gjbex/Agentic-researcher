"""Trusted production composition for local Project runtimes.

This module is deliberately outside the domain, application, and interface
layers.  It binds host paths and executables once, then injects only public
ports into the existing application services.
"""

from __future__ import annotations

import io
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from agentic_researcher.adapters.dvc import (
    DvcArtifactStore,
    DvcAttemptArtifactStore,
    DvcCommandRunner,
    DvcEvidenceQueries,
    DvcInputVerifier,
    DvcPlanningIdentityResolver,
    DvcPlanningInput,
    DvcProcessExecutor,
    DvcRetentionRoots,
    DvcWorkspaceAllocator,
    IsolatedDvcExecutor,
    inspect_dvc_executable,
)
from agentic_researcher.adapters.dvc.parameters import parse_stage_target
from agentic_researcher.adapters.filesystem import (
    AnchoredPathResolver,
    FileAttemptOrdinalRepository,
    FileDeliveryRepository,
    FileEvidenceQueryRepository,
    FileFinalizationJournal,
    FileIdempotencyRepository,
    FileInputVerifier,
    FileLifecycleJournal,
    FileRecordRepository,
    FileSpecificationSnapshotRepository,
    FilesystemConfigurationLoader,
    LocalArtifactStore,
)
from agentic_researcher.adapters.local import (
    LocalEvidenceQueries,
    LocalPlanningIdentityResolver,
    LocalProcessExecutor,
    NeverCancelled,
    inspect_local_executable,
)
from agentic_researcher.adapters.promotion import (
    DvcPromotionProtection,
    LocalPromotionProtection,
)
from agentic_researcher.application import (
    ArtifactFinalizationService,
    AttemptWorkspaceManager,
    ConfigurationQueryService,
    EvidenceQueryService,
    ExperimentPlanningService,
    ResearchApplication,
    RunApplication,
    RunComparisonApplication,
    RunComparisonService,
    RunConfigurationService,
    RunPromotionService,
    RunReproductionService,
    RunRuntime,
    RunSubmissionService,
    StudyQueryService,
    StudyReviewService,
)
from agentic_researcher.application.configuration import (
    ConfigurationIssue,
    LoadedDocument,
    PortableConfiguration,
    PortableProjectGraph,
    ProjectAnchor,
    SiteConfiguration,
    select_executor_policy,
)
from agentic_researcher.application.contracts import (
    CapabilityLimit,
    OwnerSummary,
    RunCompareRequest,
    RunPromoteRequest,
    RunReproduceRequest,
    StudySynthesizeRequest,
)
from agentic_researcher.application.paths import (
    ProjectPathAuthorizer,
    portable_path_parts,
)
from agentic_researcher.domain import (
    DvcStageExecution,
    ExecutableBinding,
    ExperimentSpec,
    ProjectSpec,
    Run,
    RunLifecycleEvent,
    StudySpec,
    project_run_state,
    site_profile_provenance,
    specification_ref,
)
from agentic_researcher.domain.input_bindings import DvcInputLocator
from agentic_researcher.domain.versions import resolved_input_binding
from agentic_researcher.policy import ProjectPolicyAdmission
from agentic_researcher.ports.dvc import DvcRepositoryLocation
from agentic_researcher.ports.errors import (
    FrameworkFailure,
    OperationContext,
    framework_failure,
)
from agentic_researcher.ports.inputs import InputVerificationPort, VerifiedInput
from agentic_researcher.validation import ValidationEngine

_DIAGNOSTIC_LIMIT = 1_048_576
_DIAGNOSTIC_STREAM_LIMIT = 256


class _BoundedBuffer(io.BytesIO):
    def __init__(self, limit: int) -> None:
        super().__init__()
        self._limit = limit

    def write(self, value: bytes) -> int:
        if self.tell() + len(value) > self._limit:
            raise OSError("diagnostic output exceeds its framework bound")
        return super().write(value)

    def close(self) -> None:
        # Inspection diagnostics remain available to the owning factory for the
        # lifetime of this composition, without creating preview side effects.
        self.flush()


@dataclass(slots=True)
class _DiagnosticStreams:
    stdout: BinaryIO
    stderr: BinaryIO
    stdout_ref: str
    stderr_ref: str

    def close(self, *, context: OperationContext) -> None:
        del context
        self.stdout.flush()
        self.stderr.flush()


class BoundedDiagnosticLogFactory:
    """Own bounded, non-durable diagnostics for read-only native inspection."""

    def __init__(self, *, correlation_id: str) -> None:
        self._correlation_id = correlation_id
        self._streams: list[_DiagnosticStreams] = []

    def __call__(self, _command) -> _DiagnosticStreams:
        if len(self._streams) >= _DIAGNOSTIC_STREAM_LIMIT:
            raise framework_failure(
                "policy.limit-exceeded",
                "Native inspection exceeded its diagnostic stream bound.",
                context=OperationContext(
                    operation="runtime.bootstrap",
                    correlation_id=self._correlation_id,
                ),
                retry="after-change",
                effect="none",
            )
        index = len(self._streams) + 1
        prefix = f"memory:dvc-inspection/{self._correlation_id}/{index}"
        streams = _DiagnosticStreams(
            stdout=_BoundedBuffer(_DIAGNOSTIC_LIMIT),
            stderr=_BoundedBuffer(_DIAGNOSTIC_LIMIT),
            stdout_ref=f"{prefix}/stdout",
            stderr_ref=f"{prefix}/stderr",
        )
        self._streams.append(streams)
        return streams


class _InputVerifierRouter:
    def __init__(self, verifiers: dict[str, InputVerificationPort]) -> None:
        self._verifiers = dict(verifiers)

    def verify(self, binding, *, context: OperationContext) -> VerifiedInput:
        verifier = self._verifiers.get(binding.content.backend_id)
        if verifier is None:
            raise framework_failure(
                "capability.unavailable",
                "No verifier is bound for the declared input owner.",
                context=context,
                retry="after-change",
                effect="none",
                details={"backend_id": binding.content.backend_id},
            )
        return verifier.verify(binding, context=context)


class _BoundConfigurationLoader:
    """Keep later planning on the Project and Site selected at bootstrap."""

    def __init__(
        self,
        delegate: FilesystemConfigurationLoader,
        anchor: ProjectAnchor,
        project: LoadedDocument[ProjectSpec],
        site: SiteConfiguration | None,
        site_selection: Path | None,
    ) -> None:
        self._delegate = delegate
        self._anchor = anchor
        self._project = project
        self._site = site
        self._site_selection = site_selection

    def discover_project(self, selection: str | Path | None) -> ProjectAnchor:
        candidate = self._delegate.discover_project(
            self._anchor.location if selection is None else selection
        )
        if candidate != self._anchor:
            raise ConfigurationIssue(
                "reference.stale",
                "The selected Project differs from the trusted bootstrap binding.",
            )
        return self._anchor

    def load_project(self, anchor: ProjectAnchor) -> LoadedDocument[ProjectSpec]:
        if anchor != self._anchor:
            raise ConfigurationIssue(
                "reference.stale", "Project anchor differs from trusted bootstrap."
            )
        project = self._delegate.load_project(anchor)
        self._require_project(project)
        return project

    def load_study(self, anchor: ProjectAnchor, *, study_id: str):
        if anchor != self._anchor:
            raise ConfigurationIssue(
                "reference.stale", "Project anchor differs from trusted bootstrap."
            )
        self._require_project(self._delegate.load_project(anchor))
        return self._delegate.load_study(anchor, study_id=study_id)

    def load_experiment(
        self, anchor: ProjectAnchor, *, study_id: str, experiment_id: str
    ):
        if anchor != self._anchor:
            raise ConfigurationIssue(
                "reference.stale", "Project anchor differs from trusted bootstrap."
            )
        self._require_project(self._delegate.load_project(anchor))
        return self._delegate.load_experiment(
            anchor, study_id=study_id, experiment_id=experiment_id
        )

    def load_graph(self, anchor: ProjectAnchor) -> PortableProjectGraph:
        if anchor != self._anchor:
            raise ConfigurationIssue(
                "reference.stale", "Project anchor differs from trusted bootstrap."
            )
        graph = self._delegate.load_graph(anchor)
        self._require_project(graph.project)
        return graph

    def load_portable(
        self, anchor: ProjectAnchor, *, study_id: str, experiment_id: str
    ) -> PortableConfiguration:
        if anchor != self._anchor:
            raise ConfigurationIssue(
                "reference.stale", "Project anchor differs from trusted bootstrap."
            )
        configuration = self._delegate.load_portable(
            anchor, study_id=study_id, experiment_id=experiment_id
        )
        self._require_project(configuration.project)
        return configuration

    def load_site(self, selection: str | Path | None) -> SiteConfiguration | None:
        if self._site_selection is None:
            if selection is not None:
                raise ConfigurationIssue(
                    "reference.stale",
                    "Site selection cannot change after trusted bootstrap.",
                )
        else:
            selected = self._site_selection if selection is None else Path(selection)
            if (
                not selected.is_absolute()
                or selected.absolute() != self._site_selection
            ):
                raise ConfigurationIssue(
                    "reference.stale",
                    "Site selection cannot change after trusted bootstrap.",
                )
        self._delegate.verify_site(self._site)
        return self._site

    def verify_portable(self, configuration: PortableConfiguration) -> None:
        self._delegate.verify_portable(configuration)
        self._require_project(configuration.project)

    def verify_site(self, configuration: SiteConfiguration | None) -> None:
        if configuration != self._site:
            raise ConfigurationIssue(
                "reference.stale", "Site configuration differs from trusted bootstrap."
            )
        self._delegate.verify_site(configuration)

    def _require_project(self, project: LoadedDocument[ProjectSpec]) -> None:
        if project != self._project:
            raise ConfigurationIssue(
                "reference.stale",
                "Project configuration changed after trusted bootstrap.",
            )


@dataclass(frozen=True, slots=True)
class ProductionComposition:
    """Public services and non-secret effective bindings for one Experiment."""

    project: ProjectSpec
    study: StudySpec
    experiment: ExperimentSpec
    configuration: RunConfigurationService
    executor_id: str
    executable_id: str
    runs: RunApplication
    submission: RunSubmissionService
    reproduction: RunReproductionService
    promotion: RunPromotionService
    application: ResearchApplication
    comparison: RunComparisonApplication
    capabilities: tuple[CapabilityLimit, ...]
    owners: tuple[OwnerSummary, ...]


class ProductionBootstrap:
    """Pin trusted configuration once and compose one or more runtimes lazily."""

    def __init__(
        self,
        *,
        project_selection: str | Path | None,
        site_selection: str | Path | None = None,
        context: OperationContext,
    ) -> None:
        self._context = context
        self._loader = FilesystemConfigurationLoader()
        self._closed = False
        self._resolver: AnchoredPathResolver | None = None
        try:
            self.anchor = self._loader.discover_project(project_selection)
            self.project_document = self._loader.load_project(self.anchor)
            self.site_selection = self._site_path(site_selection)
            self.site_configuration = self._loader.load_site(self.site_selection)
            self._loader.verify_site(self.site_configuration)
            self.project = self.project_document.value
            self.project_root = Path(self.anchor.location)
            self._preflight_roots()
            self._resolver = AnchoredPathResolver(
                self.project_root, self.project, context=context
            )
            self._bound_loader = _BoundConfigurationLoader(
                self._loader,
                self.anchor,
                self.project_document,
                self.site_configuration,
                self.site_selection,
            )
        except ConfigurationIssue as issue:
            self.close()
            raise _configuration_failure(issue, context) from issue
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> ProductionBootstrap:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._resolver is not None:
            self._resolver.close()

    def compose(
        self,
        *,
        study_id: str,
        experiment_id: str,
        record_dirty: bool = False,
        cancellation=None,
        context: OperationContext | None = None,
    ) -> ProductionComposition:
        """Assemble the selected execution backend without ambient fallback."""
        operation = context or self._context
        resolver = self._require_open(operation)
        try:
            configuration = self._bound_loader.load_portable(
                self.anchor, study_id=study_id, experiment_id=experiment_id
            )
            project = configuration.project.value
            study = configuration.study.value
            experiment = configuration.experiment.value
            execution_kind = (
                "dvc"
                if isinstance(experiment.execution, DvcStageExecution)
                else "local"
            )
            executor_policy = select_executor_policy(project, execution_kind)
            executable = self._executable_binding(experiment, execution_kind, operation)
            bindings = self._input_bindings(study, experiment, operation)
            verifiers = self._input_verifiers(resolver)
            input_verifier = _InputVerifierRouter(verifiers)
            records, operations_root = self._repositories(operation)
            snapshots = FileSpecificationSnapshotRepository(
                self._records_root(), project_uid=project.project_uid
            )
            stores = {
                backend.id: LocalArtifactStore(backend, resolver)
                for backend in project.storage.backends
                if backend.uri.startswith("file:")
            }
            logs = BoundedDiagnosticLogFactory(correlation_id=operation.correlation_id)
            prepare_artifacts = None
            input_stores = dict(stores)
            dvc_promotion_configuration = None
            if execution_kind == "local":
                executor = LocalProcessExecutor()
                identity_resolver = LocalPlanningIdentityResolver(
                    resolver=resolver,
                    executable=executable,
                    inputs=input_verifier,
                    executor=executor,
                    operation_context=operation,
                )
                queries = LocalEvidenceQueries(stores)
            else:
                dvc_inputs = self._dvc_planning_inputs(bindings, operation)
                admission = inspect_dvc_executable(
                    explicit_executable=executable.path,
                    expected_content_digest=executable.identity.value,
                    context=operation,
                )
                runner = DvcCommandRunner()
                identity_resolver = DvcPlanningIdentityResolver(
                    admission=admission,
                    inputs=dvc_inputs,
                    logs=logs,
                    operation_context=operation,
                    runner=runner,
                    record_dirty=record_dirty,
                )
                dvc_backend = next(
                    iter(self._dvc_output_owners(experiment, operation)), None
                )
                if dvc_backend is None:
                    raise _failure(
                        "capability.unavailable",
                        "DVC execution has no declared DVC artifact owner.",
                        operation,
                    )
                workspace_binding = self._dvc_workspace_binding(operation)
                dvc_store = DvcAttemptArtifactStore(
                    dvc_backend,
                    resolver,
                    bindings=self._dvc_output_bindings(
                        experiment, backend_id=dvc_backend.id
                    ),
                    local_remote=Path(workspace_binding.object_remote_root),
                )
                stores[dvc_backend.id] = dvc_store
                dvc_input_store = DvcAttemptArtifactStore(
                    dvc_backend,
                    resolver,
                    bindings={
                        binding.content.locator.member_path: (
                            binding.content.locator.metadata_path,
                            None,
                        )
                        for binding in bindings.values()
                        if isinstance(binding.content.locator, DvcInputLocator)
                    },
                    local_remote=Path(workspace_binding.object_remote_root),
                )
                input_stores[dvc_backend.id] = dvc_input_store
                planning_context = _planning_context(
                    self.project_root,
                    project,
                    study,
                    experiment,
                    self.site_configuration,
                )
                source_executor = DvcProcessExecutor(
                    planning=identity_resolver,
                    planning_context=planning_context,
                    journal=FileIdempotencyRepository(
                        operations_root, state_directory="dvc-execution"
                    ),
                    resolver=resolver,
                    admission=admission,
                    logs=logs,
                    runner=runner,
                )
                allocator = DvcWorkspaceAllocator(
                    allocation_root=Path(workspace_binding.allocation_root),
                    source_root=self.project_root,
                    project=project,
                )
                executor = IsolatedDvcExecutor(
                    project=project,
                    binding=workspace_binding,
                    allocator=allocator,
                    source_executor=source_executor,
                    source_planning=identity_resolver,
                    source_context=planning_context,
                    source_resolver=resolver,
                    admission=admission,
                    inputs=dvc_inputs,
                    logs=logs,
                    runner=runner,
                    isolation_journal=FileIdempotencyRepository(
                        operations_root, state_directory="dvc-isolation"
                    ),
                    execution_journal=FileIdempotencyRepository(
                        operations_root, state_directory="dvc-workspace-execution"
                    ),
                )
                prepare_artifacts = dvc_store.bind_attempt
                queries = DvcEvidenceQueries(
                    stores=stores,
                    resolver=resolver,
                    admission=admission,
                    logs=logs,
                    runner=runner,
                )
                dvc_promotion_configuration = (
                    admission,
                    runner,
                    workspace_binding,
                    logs,
                )
            comparison = RunComparisonApplication(
                records=records,
                operations=FileIdempotencyRepository(
                    operations_root, state_directory="comparisons"
                ),
                queries=queries,
                validator=ValidationEngine(stores),
            )
            if project.storage.generated_records_backend not in stores:
                raise _failure(
                    "capability.unavailable",
                    "Generated records require a configured local durable owner.",
                    operation,
                )
            run_configuration = RunConfigurationService(
                self._bound_loader,
                identity_resolver,
                snapshots=snapshots,
                input_verifier=input_verifier,
            )
            run_lifecycle = FileLifecycleJournal(
                operations_root,
                "runs",
                RunLifecycleEvent,
                project_run_state,
            )
            runtime = RunRuntime(
                project=project,
                resolver=resolver,
                records=records,
                operations=FileIdempotencyRepository(
                    operations_root, state_directory="run-execution"
                ),
                attempt_ordinals=FileAttemptOrdinalRepository(operations_root),
                run_lifecycle=run_lifecycle,
                workspaces=AttemptWorkspaceManager(project, resolver),
                finalizer=ArtifactFinalizationService(
                    project,
                    resolver,
                    stores,
                    records,
                    FileFinalizationJournal(operations_root),
                ),
                executor=executor,
                validator=ValidationEngine(stores),
                policy=ProjectPolicyAdmission(),
                executable=executable,
                generated_records_owner=project.storage.generated_records_backend,
                available_storage_owners=tuple(sorted(stores)),
                cancellation=cancellation or NeverCancelled(),
                prepare_artifacts=prepare_artifacts,
            )
            run_service = RunApplication(run_configuration, runtime)
            capabilities = _capability_projection(executor)
            owners = _owner_projection(project, stores, execution_kind)
            configuration_queries = ConfigurationQueryService(
                self._bound_loader,
                project_selection=self.project_root,
                exact_specifications=snapshots,
                owners=owners,
                capabilities=capabilities,
            )
            planning = ExperimentPlanningService(
                run_configuration,
                self._bound_loader,
                project_selection=self.project_root,
                site_selection=self.site_selection,
                capabilities=capabilities,
            )
            submission = RunSubmissionService(
                configuration=configuration_queries,
                planning=planning,
                runs=run_service,
                deliveries=FileDeliveryRepository(operations_root),
                project_uid=project.project_uid,
                project_selection=self.project_root,
                site_selection=self.site_selection,
                expected_experiment=specification_ref(
                    experiment, project_uid=project.project_uid
                ),
                record_dirty=record_dirty,
            )
            comparison_commands = RunComparisonService(
                comparison=comparison,
                records=records,
                deliveries=FileDeliveryRepository(operations_root),
                project_uid=project.project_uid,
                generated_records_owner=project.storage.generated_records_backend,
            )
            reproduction = RunReproductionService(
                planning=planning,
                runs=run_service,
                comparisons=comparison_commands,
                records=records,
                specifications=snapshots,
                artifact_stores=stores,
                deliveries=FileDeliveryRepository(operations_root),
                project_uid=project.project_uid,
                project_selection=self.project_root,
                site_selection=self.site_selection,
                site_profile=(
                    None
                    if self.site_configuration is None
                    else site_profile_provenance(
                        self.site_configuration.profile.value,
                        project_uid=project.project_uid,
                    )
                ),
                generated_records_owner=project.storage.generated_records_backend,
            )
            if dvc_promotion_configuration is None:
                protection = LocalPromotionProtection(
                    stores=stores,
                    input_stores=input_stores,
                    resolver=resolver,
                    records=records,
                )
            else:
                admission, runner, workspace_binding, promotion_logs = (
                    dvc_promotion_configuration
                )
                capability = resolver.authorize(
                    ".", "read", expected_kind="directory", context=operation
                )
                roots = DvcRetentionRoots(
                    records=records,
                    specifications=snapshots,
                    lifecycle=run_lifecycle,
                    journal=FileIdempotencyRepository(
                        operations_root, state_directory="dvc-retention"
                    ),
                    resolver=resolver,
                    admission=admission,
                    stores=stores,
                    logs=promotion_logs,
                    runner=runner,
                )
                protection = DvcPromotionProtection(
                    roots=roots,
                    location=DvcRepositoryLocation(capability, capability),
                    stores=stores,
                    input_stores=input_stores,
                    resolver=resolver,
                    records=records,
                )
            query_repository = FileEvidenceQueryRepository(
                self._records_root(), operations_root
            )
            promotion = RunPromotionService(
                project=project,
                site_profile=(
                    None
                    if self.site_configuration is None
                    else self.site_configuration.profile.value
                ),
                site_provenance=(
                    None
                    if self.site_configuration is None
                    else site_profile_provenance(
                        self.site_configuration.profile.value,
                        project_uid=project.project_uid,
                    )
                ),
                records=records,
                record_queries=query_repository,
                specifications=snapshots,
                lifecycle=run_lifecycle,
                deliveries=FileDeliveryRepository(operations_root),
                protection=protection,
                owners=owners,
                generated_records_owner=project.storage.generated_records_backend,
            )
            application = self._application(
                configuration=configuration_queries,
                experiments=planning,
                submissions=submission,
                comparisons=comparison_commands,
                reproductions=reproduction,
                promotions=promotion,
                artifact_stores=stores,
            )
            return ProductionComposition(
                project=project,
                study=study,
                experiment=experiment,
                configuration=run_configuration,
                executor_id=executor_policy.id,
                executable_id=executable.id,
                runs=run_service,
                submission=submission,
                reproduction=reproduction,
                promotion=promotion,
                application=application,
                comparison=comparison,
                capabilities=capabilities,
                owners=owners,
            )
        except ConfigurationIssue as issue:
            raise _configuration_failure(issue, operation) from issue

    def application(self) -> ResearchApplication:
        """Compose backend-independent query commands without an executor."""
        self._require_open(self._context)
        return self._application()

    def comparison_application(
        self, request: RunCompareRequest, *, context: OperationContext | None = None
    ) -> ResearchApplication:
        """Compose exact comparison queries without resolving mutable labels."""
        operation = context or self._context
        resolver = self._require_open(operation)
        records, operations_root = self._repositories(operation)
        runs = tuple(
            records.read(selection.run, Run, context=operation)
            for selection in (request.left, request.right)
        )
        project_ref = specification_ref(self.project)
        if any(run.project_spec != project_ref for run in runs):
            raise _failure(
                "reference.stale",
                "Selected comparison Runs do not belong to the pinned Project revision.",
                operation,
            )
        execution_kinds = {run.execution.kind for run in runs}
        if len(execution_kinds) != 1:
            raise _failure(
                "capability.incompatible",
                "Selected comparison Runs use different execution backends.",
                operation,
            )

        stores = {}
        for backend in self.project.storage.backends:
            if backend.uri.startswith("file:"):
                stores[backend.id] = LocalArtifactStore(backend, resolver)
        if execution_kinds == {"dvc-stage"}:
            executable = self._executable_binding_id("dvc", operation)
            admission = inspect_dvc_executable(
                explicit_executable=executable.path,
                expected_content_digest=executable.identity.value,
                context=operation,
            )
            workspace = self._dvc_workspace_binding(operation)
            for backend in self.project.storage.backends:
                if not backend.uri.startswith("dvc://"):
                    continue
                stores[backend.id] = DvcArtifactStore(
                    backend,
                    resolver,
                    revision_oid="0" * 40,
                    bindings={},
                    local_remote=Path(workspace.object_remote_root),
                )
            queries = DvcEvidenceQueries(
                stores=stores,
                resolver=resolver,
                admission=admission,
                logs=BoundedDiagnosticLogFactory(
                    correlation_id=operation.correlation_id
                ),
                runner=DvcCommandRunner(),
            )
        else:
            queries = LocalEvidenceQueries(stores)
        generated_owner = self.project.storage.generated_records_backend
        if generated_owner not in stores:
            raise _failure(
                "capability.unavailable",
                "Generated comparison records require a configured durable owner.",
                operation,
            )
        comparison = RunComparisonApplication(
            records=records,
            operations=FileIdempotencyRepository(
                operations_root, state_directory="comparisons"
            ),
            queries=queries,
            validator=ValidationEngine(stores),
        )
        commands = RunComparisonService(
            comparison=comparison,
            records=records,
            deliveries=FileDeliveryRepository(operations_root),
            project_uid=self.project.project_uid,
            generated_records_owner=generated_owner,
        )
        return self._application(
            comparisons=commands,
            artifact_stores=stores,
        )

    def reproduction_application(
        self,
        request: RunReproduceRequest,
        *,
        cancellation=None,
        context: OperationContext | None = None,
    ) -> ResearchApplication:
        """Compose the source Run's exact Experiment without resolving labels."""
        operation = context or self._context
        self._require_open(operation)
        records, _operations_root = self._repositories(operation)
        source = records.read(request.source.run, Run, context=operation)
        if source.project_spec != specification_ref(self.project):
            raise _failure(
                "reference.stale",
                "The reproduction source does not match the prepared Project baseline.",
                operation,
            )
        return self.compose(
            study_id=source.study_spec.study_id,
            experiment_id=source.experiment_spec.experiment_id,
            record_dirty=source.code_identity.dirty,
            cancellation=cancellation,
            context=operation,
        ).application

    def promotion_application(
        self,
        request: RunPromoteRequest,
        *,
        context: OperationContext | None = None,
    ) -> ResearchApplication:
        """Compose the selected Run's exact execution backend for promotion."""
        operation = context or self._context
        self._require_open(operation)
        records, _operations_root = self._repositories(operation)
        source = records.read(request.selection.run, Run, context=operation)
        if source.project_spec != specification_ref(self.project):
            raise _failure(
                "reference.stale",
                "Promotion source does not match the current policy Project.",
                operation,
            )
        return self.compose(
            study_id=source.study_spec.study_id,
            experiment_id=source.experiment_spec.experiment_id,
            record_dirty=source.code_identity.dirty,
            context=operation,
        ).application

    def study_review_application(
        self,
        request: StudySynthesizeRequest,
        *,
        context: OperationContext | None = None,
    ) -> ResearchApplication:
        """Compose exact artifact owners without resolving mutable Run labels."""
        operation = context or self._context
        resolver = self._require_open(operation)
        records, _operations_root = self._repositories(operation)
        selections = (
            *request.evidence,
            *(item.selection for item in request.excluded),
        )
        runs = tuple(
            records.read(selection.run, Run, context=operation)
            for selection in selections
        )
        project_ref = specification_ref(self.project)
        if any(run.project_spec != project_ref for run in runs):
            raise _failure(
                "reference.stale",
                "Selected review evidence does not belong to the pinned Project revision.",
                operation,
            )

        stores = {
            backend.id: LocalArtifactStore(backend, resolver)
            for backend in self.project.storage.backends
            if backend.uri.startswith("file:")
        }
        if any(run.execution.kind == "dvc-stage" for run in runs):
            workspace = self._dvc_workspace_binding(operation)
            stores.update(
                {
                    backend.id: DvcArtifactStore(
                        backend,
                        resolver,
                        revision_oid="0" * 40,
                        bindings={},
                        local_remote=Path(workspace.object_remote_root),
                    )
                    for backend in self.project.storage.backends
                    if backend.uri.startswith("dvc://")
                }
            )
        return self._application(artifact_stores=stores)

    def _application(
        self,
        *,
        configuration: ConfigurationQueryService | None = None,
        experiments: ExperimentPlanningService | None = None,
        submissions: RunSubmissionService | None = None,
        comparisons: RunComparisonService | None = None,
        reproductions: RunReproductionService | None = None,
        promotions: RunPromotionService | None = None,
        artifact_stores=None,
    ) -> ResearchApplication:
        if artifact_stores is None:
            resolver = self._require_open(self._context)
            artifact_stores = {
                backend.id: LocalArtifactStore(backend, resolver)
                for backend in self.project.storage.backends
                if backend.uri.startswith("file:")
            }
        snapshots = FileSpecificationSnapshotRepository(
            self._records_root(), project_uid=self.project.project_uid
        )
        configuration = configuration or ConfigurationQueryService(
            self._bound_loader,
            project_selection=self.project_root,
            exact_specifications=snapshots,
        )
        query_repository = FileEvidenceQueryRepository(
            self._records_root(), self._operations_root()
        )
        evidence = EvidenceQueryService(
            query_repository,
            query_repository,
            project_uid=self.project.project_uid,
            artifact_stores=artifact_stores,
        )
        review = StudyReviewService(
            configuration,
            query_repository,
            artifact_stores=artifact_stores,
        )
        return ResearchApplication(
            configuration=configuration,
            studies=StudyQueryService(configuration, evidence),
            experiments=experiments,
            submissions=submissions,
            evidence=evidence,
            comparisons=comparisons,
            reproductions=reproductions,
            promotions=promotions,
            reviews=review,
        )

    def _require_open(self, context: OperationContext) -> AnchoredPathResolver:
        if self._closed or self._resolver is None:
            raise _failure(
                "state.not-ready", "Production bootstrap is closed.", context
            )
        return self._resolver

    def _site_path(self, selection: str | Path | None) -> Path | None:
        if selection is None:
            return None
        path = Path(selection)
        if not path.is_absolute():
            # Preserve the loader's explicit no-fallback contract and error.
            return path
        return path.absolute()

    def _preflight_roots(self) -> None:
        uid = self.project.project_uid
        path_context = OperationContext(
            correlation_id=self._context.correlation_id,
            operation="runtime.bootstrap",
            idempotency_key="bootstrap-root-preflight",
            reconciliation_operation="runtime.bootstrap",
        )
        for logical, operation in (
            (self.project.paths.generated_state_root, "generated-state"),
            (self.project.paths.results_root, "results"),
            (f"{self.project.paths.results_root}/records/{uid}", "results"),
            (f"{self.project.paths.results_root}/operations/{uid}", "results"),
        ):
            ProjectPathAuthorizer(self.project).authorize(
                logical,
                operation,
                expected_kind="directory",
                create_parents=True,
                context=path_context,
            )
            _require_safe_existing_prefix(self.project_root, logical, self._context)
        for backend in self.project.storage.backends:
            if backend.uri.startswith("file:"):
                logical = backend.uri.removeprefix("file:")
                ProjectPathAuthorizer(self.project).authorize(
                    logical,
                    "results" if backend.durability == "durable" else "generated-state",
                    expected_kind="directory",
                    create_parents=True,
                    context=path_context,
                )
                _require_safe_existing_prefix(self.project_root, logical, self._context)

    def _records_root(self) -> Path:
        return (
            self.project_root
            / self.project.paths.results_root
            / "records"
            / self.project.project_uid
        )

    def _repositories(
        self, context: OperationContext
    ) -> tuple[FileRecordRepository, Path]:
        records_root = self._records_root()
        operations_root = self._operations_root()
        _require_safe_existing_prefix(
            self.project_root, str(records_root.relative_to(self.project_root)), context
        )
        _require_safe_existing_prefix(
            self.project_root,
            str(operations_root.relative_to(self.project_root)),
            context,
        )
        return FileRecordRepository(records_root, operations_root), operations_root

    def _operations_root(self) -> Path:
        return (
            self.project_root
            / self.project.paths.results_root
            / "operations"
            / self.project.project_uid
        )

    def _site_project(self):
        profile = (
            None
            if self.site_configuration is None
            else self.site_configuration.profile.value
        )
        return next(
            (
                item
                for item in (() if profile is None else profile.projects)
                if item.project_uid == self.project.project_uid
            ),
            None,
        )

    def _executable_binding(
        self,
        experiment: ExperimentSpec,
        kind: str,
        context: OperationContext,
    ) -> ExecutableBinding:
        binding_id = "dvc" if kind == "dvc" else experiment.execution.argv[0]
        return self._executable_binding_id(binding_id, context)

    def _executable_binding_id(
        self, binding_id: str, context: OperationContext
    ) -> ExecutableBinding:
        project = self._site_project()
        binding = (
            None
            if project is None
            else next(
                (item for item in project.executables if item.id == binding_id), None
            )
        )
        if binding is None:
            raise _failure(
                "capability.unavailable",
                f"No trusted Site executable binding exists for {binding_id!r}.",
                context,
            )
        if binding.identity.kind != "raw-file-sha256":
            raise _failure(
                "capability.incompatible",
                "Executable bindings require raw-file-sha256 identity.",
                context,
            )
        return inspect_local_executable(binding, context=context)

    def _dvc_workspace_binding(self, context: OperationContext):
        project = self._site_project()
        binding = None if project is None else project.dvc_workspace
        if binding is None:
            raise _failure(
                "capability.unavailable",
                "DVC execution requires an explicit isolated-workspace Site binding.",
                context,
            )
        allocation = _trusted_external_directory(
            Path(binding.allocation_root), "allocation", context
        )
        remote = _trusted_external_directory(
            Path(binding.object_remote_root), "object-remote", context
        )
        project_root = self.project_root.resolve(strict=True)
        pairs = (
            (allocation, remote),
            (allocation, project_root),
            (remote, project_root),
        )
        if any(_paths_overlap(left, right) for left, right in pairs):
            raise _failure(
                "input.path-invalid",
                "DVC allocation, object-remote, and source Project roots must not overlap.",
                context,
            )
        return binding.model_copy(
            update={
                "allocation_root": str(allocation),
                "object_remote_root": str(remote),
            }
        )

    def _input_bindings(
        self,
        study: StudySpec,
        experiment: ExperimentSpec,
        context: OperationContext,
    ) -> dict[str, object]:
        study_ref = specification_ref(study, project_uid=self.project.project_uid)
        experiment_ref = specification_ref(
            experiment, project_uid=self.project.project_uid
        )
        result = {}
        declared = {item.id for item in self.project.storage.backends}
        for item in experiment.inputs:
            binding = resolved_input_binding(
                item.id, study, experiment, study_ref, experiment_ref
            )
            if binding is None:
                raise _failure(
                    "capability.unsupported",
                    "Input has no executable content binding.",
                    context,
                    details={"input_id": item.id},
                )
            if binding.content.backend_id not in declared:
                raise _failure(
                    "input.invalid",
                    "Input binding names an undeclared storage owner.",
                    context,
                    details={"input_id": item.id},
                )
            result[item.id] = binding
        return result

    def _input_verifiers(
        self, resolver: AnchoredPathResolver
    ) -> dict[str, InputVerificationPort]:
        result = {}
        for backend in self.project.storage.backends:
            if backend.uri.startswith("file:"):
                result[backend.id] = FileInputVerifier(resolver, backend_id=backend.id)
            elif backend.uri.startswith("dvc://"):
                result[backend.id] = DvcInputVerifier(resolver, backend_id=backend.id)
        return result

    @staticmethod
    def _dvc_planning_inputs(
        bindings: dict[str, object], context: OperationContext
    ) -> dict[str, DvcPlanningInput]:
        result = {}
        for input_id, binding in bindings.items():
            locator = binding.content.locator
            if not isinstance(locator, DvcInputLocator):
                raise _failure(
                    "capability.unsupported",
                    "DVC planning requires an explicit DVC input locator.",
                    context,
                    details={"input_id": input_id},
                )
            result[input_id] = DvcPlanningInput(
                path=locator.member_path, pointer=locator.metadata_path
            )
        return result

    def _dvc_output_owners(self, experiment: ExperimentSpec, context: OperationContext):
        backends = {item.id: item for item in self.project.storage.backends}
        owners = tuple(
            backends[owner]
            for owner in sorted(
                {
                    output.owning_backend
                    for output in experiment.expected_outputs
                    if output.owning_backend in backends
                    and backends[output.owning_backend].uri.startswith("dvc://")
                }
            )
        )
        if len(owners) != 1:
            raise _failure(
                "capability.unsupported",
                "DVC execution requires exactly one DVC output owner.",
                context,
                details={"owner_count": len(owners)},
            )
        return owners

    @staticmethod
    def _dvc_output_bindings(experiment: ExperimentSpec, *, backend_id: str):
        target = parse_stage_target(experiment.execution.target)
        pipeline = PurePosixPath(target.pipeline)
        lock = pipeline.with_suffix(".lock")
        working = PurePosixPath(experiment.execution.working_directory)
        metadata = str(lock if str(working) == "." else working / lock)
        return {
            output.path: (metadata, target.stage)
            for output in experiment.expected_outputs
            if output.owning_backend == backend_id
        }


def _planning_context(
    root: Path,
    project: ProjectSpec,
    study: StudySpec,
    experiment: ExperimentSpec,
    site: SiteConfiguration | None,
):
    from agentic_researcher.application.configuration import PlanningContext

    return PlanningContext(
        project_root=str(root),
        project=project,
        study=study,
        experiment=experiment,
        site_profile=None if site is None else site.profile.value,
    )


def _capability_projection(executor) -> tuple[CapabilityLimit, ...]:
    return tuple(
        CapabilityLimit(
            capability=item.capability,
            declared=True,
            admitted=item.level != "unavailable",
            limitation=None if item.level != "unavailable" else item.detail,
        )
        for item in executor.inspect()
    )


def _owner_projection(project, stores, execution_kind) -> tuple[OwnerSummary, ...]:
    values = [
        OwnerSummary(
            role="specifications",
            backend_id=project.storage.generated_records_backend,
            writable=True,
        ),
        OwnerSummary(
            role="generated-records",
            backend_id=project.storage.generated_records_backend,
            writable=True,
        ),
    ]
    values.extend(
        OwnerSummary(role="artifacts", backend_id=owner, writable=True)
        for owner in sorted(stores)
    )
    if execution_kind == "dvc":
        native_owners = tuple(
            item.id
            for item in project.storage.backends
            if item.id in stores and item.uri.startswith("dvc://")
        )
        values.extend(
            OwnerSummary(role="native-evidence", backend_id=owner, writable=True)
            for owner in native_owners
        )
    return tuple(values)


def _require_safe_existing_prefix(
    root: Path, logical: str, context: OperationContext
) -> None:
    current = root
    for part in portable_path_parts(logical):
        current /= part
        try:
            entry = current.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(entry.st_mode) or not stat.S_ISDIR(entry.st_mode):
            raise _failure(
                "input.path-invalid",
                "A trusted owner root contains a symlink or non-directory component.",
                context,
                details={"logical_path": logical},
            )


def _trusted_external_directory(
    path: Path, label: str, context: OperationContext
) -> Path:
    if not path.is_absolute():
        raise _failure(
            "input.path-invalid",
            "Trusted DVC workspace bindings must be absolute paths.",
            context,
            details={"binding": label},
        )
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            current /= part
            entry = current.lstat()
            if stat.S_ISLNK(entry.st_mode) or not stat.S_ISDIR(entry.st_mode):
                raise OSError("unsafe external root")
        return path.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise _failure(
            "input.path-invalid",
            "A trusted DVC workspace binding is missing, symlinked, or not a directory.",
            context,
            details={"binding": label},
        ) from error


def _paths_overlap(left: Path, right: Path) -> bool:
    return left == right or left in right.parents or right in left.parents


def _configuration_failure(
    issue: ConfigurationIssue, context: OperationContext
) -> FrameworkFailure:
    return framework_failure(
        issue.code,
        str(issue),
        context=context,
        retry=(
            "never"
            if issue.code
            in {"input.invalid", "input.unknown-field", "input.path-invalid"}
            else "after-change"
        ),
        effect="none",
        details=issue.details,
    )


def _failure(
    code: str,
    message: str,
    context: OperationContext,
    *,
    details: dict[str, bool | int | float | str] | None = None,
) -> FrameworkFailure:
    return framework_failure(
        code,
        message,
        context=context,
        retry="after-change",
        effect="none",
        details=details,
    )


__all__ = [
    "BoundedDiagnosticLogFactory",
    "ProductionBootstrap",
    "ProductionComposition",
]

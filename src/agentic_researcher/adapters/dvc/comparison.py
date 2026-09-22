"""Read-only exact-attempt metric queries and native comparison."""

from dataclasses import asdict
from pathlib import Path, PurePosixPath

from agentic_researcher.adapters.dvc.commands import DvcCommandFactory
from agentic_researcher.adapters.dvc.inventory import revisions, verify_parameters
from agentic_researcher.adapters.dvc.parameters import (
    decode_yaml_projection,
    parse_stage_target,
)
from agentic_researcher.adapters.dvc.queries import (
    diff_projection,
    metric_projection,
    parameter_projection,
    scalar_metrics,
)
from agentic_researcher.adapters.dvc.repository import DvcRepositoryInspector
from agentic_researcher.domain import (
    canonical_digest,
    raw_octets_digest,
)
from agentic_researcher.ports.comparisons import (
    NativeComparisonEvidence,
    NativeQueryEvidence,
    RunMetricEvidence,
)
from agentic_researcher.ports.dvc import (
    DvcComparisonRequest,
    DvcComparisonResult,
    DvcMetricRetrievalRequest,
    DvcMetricRetrievalResult,
    DvcRepositoryLocation,
)
from agentic_researcher.validation.checks import parse_metric_json


class DvcEvidenceQueries(DvcRepositoryInspector):
    """DvcPort retrieval/comparison plus the backend-neutral comparison port.

    All selectors originate in immutable attempt identities. Logs must be
    supplied by the caller as durable/recoverable diagnostic destinations.
    """

    def __init__(self, *, stores, **configuration):
        super().__init__(**configuration)
        self._stores = dict(stores)

    def _selection(self, run, attempt, context):
        version = self.admission.version.parsed
        if version is None or (version.major, version.minor) != (3, 67):
            raise self._failure(
                "capability.unsupported",
                "Native queries require the version-scoped DVC 3.67 projection.",
                context,
            )
        if run is None or attempt is None or run.execution.kind != "dvc-stage":
            raise self._failure(
                "input.invalid", "Exact frozen DVC Run/attempt required.", context
            )
        root = self.resolver.authorize(
            ".", "read", expected_kind="directory", context=context
        )
        if run.project_spec != root.project_spec:
            raise self._failure(
                "reference.stale", "Run belongs to another Project.", context
            )
        if (
            attempt.run != run.exact_ref()
            or not attempt.is_finalized
            or attempt.state != "succeeded"
        ):
            raise self._failure(
                "state.not-ready",
                "Metrics require the exact finalized successful attempt.",
                context,
            )
        identities = {item.id: item.identity for item in attempt.identities}
        frozen = {item.id: item.identity for item in run.dependency_identities}
        try:
            baseline = frozen["dvc-repository-baseline"]
            revision = identities["dvc-experiment-revision"]
            prefix = baseline.value.split("/", 1)[0].rsplit(":", 1)[0]
            object_format = (
                "sha1" if len(run.code_identity.revision) == 40 else "sha256"
            )
            if (
                baseline.kind != "dvc-repository-baseline-v1"
                or prefix != f"{root.project_spec.project_uid}@git-{object_format}"
                or not baseline.value.startswith(
                    f"{prefix}:{run.code_identity.revision}/"
                )
            ):
                raise ValueError("baseline namespace mismatch")
            oid = revision.value.removeprefix(prefix + ":")
            if (
                revision.kind != "dvc-experiment-revision-v1"
                or revision.value != f"{prefix}:{oid}"
                or not prefix.startswith(f"{root.project_spec.project_uid}@git-")
                or len(oid) != len(run.code_identity.revision)
            ):
                raise ValueError("revision namespace mismatch")
            DvcCommandFactory.experiment_diff(oid, oid)
            if frozen["dvc-version"].value != self.admission.version.raw:
                raise ValueError("query version differs from frozen version")
            if (
                frozen["dvc-executable"].value
                != self.admission.executable.content_digest
            ):
                raise ValueError("query executable differs from frozen executable")
        except (KeyError, ValueError) as error:
            raise self._failure(
                "reference.stale",
                "Exact revision/toolchain identity unavailable.",
                context,
            ) from error
        cwd = self.resolver.authorize(
            run.execution.working_directory,
            "read",
            expected_kind="directory",
            context=context,
        )
        return oid, DvcRepositoryLocation(root, cwd)

    def _outputs(self, run, attempt, oid, context):
        declared = {output.path: output for output in run.expected_outputs}
        found = {}
        for artifact in attempt.artifacts:
            if artifact.role != "output":
                continue
            store = self._stores.get(artifact.owning_backend)
            if store is None:
                raise self._failure(
                    "integrity.ambiguous-owner", "No exact DVC output owner.", context
                )
            locator = store.inspect_locator(artifact, context=context)
            target = parse_stage_target(run.execution.target)
            parent = (
                PurePosixPath(run.execution.working_directory)
                / PurePosixPath(target.pipeline).parent
            )
            if (
                locator.metadata_path != str(parent / "dvc.lock")
                or locator.stage != target.stage
            ):
                raise self._failure(
                    "reference.stale",
                    "Artifact binding contradicts the frozen stage.",
                    context,
                )
            output = declared.get(locator.path)
            if (
                output is None
                or output.id in found
                or locator.revision_oid != oid
                or output.owning_backend != artifact.owning_backend
            ):
                raise self._failure(
                    "integrity.corrupt-record",
                    "Attempt output inventory contradicts the frozen Run/revision.",
                    context,
                )
            store.verify(artifact, context=context)
            found[output.id] = artifact
        if set(found) != {output.id for output in run.expected_outputs}:
            raise self._failure(
                "reference.not-found",
                "Declared exact attempt output is missing.",
                context,
            )
        return found

    @staticmethod
    def _parameters(run):
        parent = PurePosixPath(parse_stage_target(run.execution.target).pipeline).parent
        return {
            (str(parent / item.parameter_file), item.key): item.values[0]
            for item in run.execution.parameter_overrides
        }

    def _known_metrics(self, run, oid, context):
        pipeline = PurePosixPath(parse_stage_target(run.execution.target).pipeline)
        path = str(PurePosixPath(run.execution.working_directory) / pipeline)
        payload = self._git.run(
            "revision-file",
            cwd=Path(self.resolver.project_root.physical_root),
            revision=oid,
            path=path,
            context=context,
        )
        frozen = {item.id: item.identity for item in run.dependency_identities}
        if frozen["dvc-pipeline"].value != raw_octets_digest(payload):
            raise ValueError("exact revision pipeline differs from the frozen pipeline")
        document = decode_yaml_projection(payload)
        if not isinstance(document, dict) or not isinstance(
            document.get("stages"), dict
        ):
            raise ValueError("pipeline metric declarations unavailable")
        known = set()
        for stage in document["stages"].values():
            if not isinstance(stage, dict) or not isinstance(
                stage.get("metrics", []), list
            ):
                raise ValueError("pipeline metric declarations unsupported")
            for item in stage.get("metrics", []):
                if not isinstance(item, str) and (
                    not isinstance(item, dict) or len(item) != 1
                ):
                    raise ValueError("pipeline metric path is ambiguous")
                metric = item if isinstance(item, str) else next(iter(item))
                known.add(str(pipeline.parent / metric))
        return known

    def retrieve_metrics(self, request: DvcMetricRetrievalRequest, *, context):
        oid, location = self._selection(request.run, request.attempt, context)
        self._location(request.location, context=context)
        if (
            oid != request.revision_oid
            or request.baseline_oid != request.run.code_identity.revision
            or request.location.working_directory.logical_path
            != location.working_directory.logical_path
        ):
            raise self._failure(
                "reference.stale",
                "Query selectors contradict the frozen Run/attempt.",
                context,
            )
        outputs = self._outputs(request.run, request.attempt, oid, context)
        expected_paths = {
            item.path for item in request.run.expected_outputs if item.kind == "metric"
        }
        if set(request.metric_paths) != expected_paths or len(
            request.metric_paths
        ) != len(expected_paths):
            raise self._failure(
                "input.invalid",
                "Query must select every declared metric path exactly once.",
                context,
            )
        result = self._run(
            DvcCommandFactory.experiment_show(request.baseline_oid),
            location,
            context=context,
        )
        try:
            selected = [
                row
                for row in revisions(result.machine_output, request.baseline_oid)
                if row.oid == oid
            ]
            if len(selected) != 1 or selected[0].active:
                raise ValueError("exact revision missing, ambiguous, or active")
            verify_parameters(
                selected[0],
                (
                    (path, key, value)
                    for (path, key), value in self._parameters(request.run).items()
                ),
            )
            parameter_projection(selected[0], self._parameters(request.run))
            expected = {}
            for output in request.run.expected_outputs:
                if output.kind != "metric":
                    continue
                artifact = outputs[output.id]
                payload = self._stores[artifact.owning_backend].read_bytes(
                    artifact, context=context
                )
                path = str(
                    PurePosixPath(output.path).relative_to(
                        request.run.execution.working_directory
                    )
                )
                expected[path] = scalar_metrics(parse_metric_json(payload))
            metrics = metric_projection(
                selected[0], expected, self._known_metrics(request.run, oid, context)
            )
        except ValueError as error:
            raise self._failure_with_diagnostics(
                "integrity.incomplete-inventory", str(error), result, context
            ) from error
        return DvcMetricRetrievalResult(
            oid, metrics, tuple(outputs.values()), result.operation_evidence()
        )

    def _failure_with_diagnostics(self, code, reason, result, context):
        from agentic_researcher.ports.errors import framework_failure

        return framework_failure(
            code,
            "Required native query facts are unavailable or contradictory.",
            context=context,
            retry="after-change",
            effect="none",
            details={
                "reason": reason,
                "stdout_ref": result.stdout_ref,
                "stderr_ref": result.stderr_ref,
            },
        )

    def retrieve(self, run, attempt, *, context):
        oid, location = self._selection(run, attempt, context)
        result = self.retrieve_metrics(
            DvcMetricRetrievalRequest(
                location,
                run.code_identity.revision,
                oid,
                tuple(
                    item.path for item in run.expected_outputs if item.kind == "metric"
                ),
                run,
                attempt,
            ),
            context=context,
        )
        outputs = self._outputs(run, attempt, oid, context)
        return RunMetricEvidence(
            run,
            attempt,
            tuple(sorted(outputs.items())),
            (self._query(result.evidence, result.metrics),),
        )

    @staticmethod
    def _query(evidence, projection):
        return NativeQueryEvidence(
            evidence.argv,
            f"{evidence.output_version}/dvc-query-3.67-v1",
            canonical_digest(tuple(asdict(item) for item in projection)),
            evidence.stdout_ref,
            evidence.stderr_ref,
        )

    def compare(self, request: DvcComparisonRequest, *, context):
        retrieved = []
        for run, attempt, requested_oid in (
            (request.left_run, request.left_attempt, request.left_oid),
            (request.right_run, request.right_attempt, request.right_oid),
        ):
            oid, location = self._selection(run, attempt, context)
            if requested_oid != oid:
                raise self._failure(
                    "reference.stale",
                    "Diff selector contradicts exact attempt identity.",
                    context,
                )
            self._location(request.location, context=context)
            if (
                request.location.working_directory.logical_path
                != location.working_directory.logical_path
            ):
                raise self._failure(
                    "reference.stale", "Diff cwd contradicts frozen execution.", context
                )
            retrieved.append(
                self.retrieve_metrics(
                    DvcMetricRetrievalRequest(
                        location,
                        run.code_identity.revision,
                        oid,
                        tuple(
                            item.path
                            for item in run.expected_outputs
                            if item.kind == "metric"
                        ),
                        run,
                        attempt,
                    ),
                    context=context,
                )
            )
        result = self._run(
            DvcCommandFactory.experiment_diff(request.left_oid, request.right_oid),
            request.location,
            context=context,
        )
        try:
            metrics = [
                {(item.path, item.key): item.value for item in side.metrics}
                for side in retrieved
            ]
            values = diff_projection(
                result.machine_output,
                *metrics,
                self._parameters(request.left_run),
                self._parameters(request.right_run),
            )
        except ValueError as error:
            raise self._failure_with_diagnostics(
                "integrity.incomplete-inventory", str(error), result, context
            ) from error
        return DvcComparisonResult(
            request.left_oid,
            request.right_oid,
            values,
            tuple(side.evidence for side in retrieved) + (result.operation_evidence(),),
        )

    def compare_evidence(self, left, right, *, context):
        left_oid, location = self._selection(left.run, left.attempt, context)
        right_oid, _ = self._selection(right.run, right.attempt, context)
        result = self.compare(
            DvcComparisonRequest(
                location,
                left_oid,
                right_oid,
                left.run,
                left.attempt,
                right.run,
                right.attempt,
            ),
            context=context,
        )
        return NativeComparisonEvidence(
            (self._query(result.evidence[-1], result.values),),
            (
                "Native scalar projections omit metric sequences; scientific differences use verified artifact observations.",
                "Local revision/cache availability does not guarantee retention or promotion.",
            ),
        )

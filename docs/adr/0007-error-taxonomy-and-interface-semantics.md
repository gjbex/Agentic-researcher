# ADR 0007: Error taxonomy and interface semantics

- Status: accepted
- Date: 2026-09-04
- Amended: 2026-09-15 (operation-specific DVC adapter mappings)
- Amended: 2026-09-18 (synchronous CLI and command-specific results, ADR 0011)

## Context

The framework exposes the same application services through Python, a command-
line interface, and Model Context Protocol (MCP) tools and resources. Those
surfaces must report the same failure consistently enough for a researcher,
shell script, agent, or client to decide whether to correct input, request
approval, wait for external state, retry safely, inspect preserved evidence,
or report a framework defect.

Raw Python exceptions, Pydantic messages, subprocess statuses, scheduler
diagnostics, DVC output, and MCP protocol errors are not a stable public
taxonomy. They expose implementation details, change across dependency
versions, and conflate conditions with different scientific and operational
meanings. For example, a missing DVC executable, an incompatible DVC version,
a corrupt cached artifact, and a dirty Git worktree must remain distinguishable
even if one adapter reports all four as command failures.

The framework must also preserve distinctions established by ADR 0001:

- an execution attempt can fail without making the application request fail;
- a process can succeed while declared scientific criteria do not pass;
- `VERIFIED` means checks were evaluated, not that they passed;
- a status or inspection operation can successfully report a failed Run; and
- promotion, publication, and study completion are separate decisions.

An error response therefore cannot be inferred only from an unsuccessful
scientific or lifecycle state. Conversely, accepting an asynchronous job does
not guarantee that execution or finalization will later succeed. Mutating
operations may also fail after a partial effect, so a nonzero exit status or
MCP error must not imply that nothing changed.

This decision defines first-release application error categories, stable error
codes and fields, retry and side-effect semantics, CLI exit behavior, and MCP
mapping. It does not define logging infrastructure, user-interface
localization, scheduler-specific diagnostic parsers, or an observability
backend.

## Decision

[ADR 0011](0011-application-cli-and-local-workspaces.md) and its
[command matrix](../application-command-contracts.md) select synchronous local
CLI execution without background handles and specify command-specific assertion
outcomes, preview, and replay. The asynchronous mappings below apply only when
an asynchronous service is implemented; they do not authorize a fabricated CLI
job. Structural target validation uses typed reports with exit 2 when invalid;
completed scientific assertions use exit 10. Status remains successful retrieval
of negative lifecycle facts, and CLI signal termination is not observed recorded
cancellation.

### Separate operation errors, domain states, and negative findings

The application layer returns one of two top-level forms:

1. an **operation result**, meaning the requested application service completed
   and returned its typed domain result; or
2. a **framework error**, meaning the requested application service could not
   complete according to its contract.

Successful completion describes the service call, not the scientific claim.
The following are operation results rather than framework errors when they are
the facts the caller asked to inspect or evaluate:

- `run_status` finds an attempt in `FAILED`, `CANCELLED`, or `LOST`;
- `artifact_verify` completes and reports a digest mismatch;
- a validation command evaluates every declared criterion and reports one or
  more failed or unavailable checks;
- `run_compare` reports that two runs are not scientifically comparable; or
- a planning operation reports that approval or a capability will be required
  before execution.

Those results contain explicit typed findings and may cause a nonzero CLI exit
status when the command is intended as an assertion. An MCP tool returns them
as a normal tool result with `isError` false.

The same fact becomes a framework error when it prevents a different requested
operation from completing. For example, a digest mismatch returned by
`artifact_verify` is a verification finding, while the same mismatch blocking
`run_submit` is `integrity.digest-mismatch`. A plan may normally report
`approval-required`; attempting the unauthorized mutation returns
`policy.approval-required`.

Likewise, a well-formed request whose purpose is to validate a target
specification returns an itemized validation result when that specification is
invalid. The same invalid specification passed to an execution or mutation
operation returns `input.invalid`. A malformed CLI invocation or MCP tool
argument never reaches the target-validation contract and is an interface
input error.

Malformed interface input, inability to resolve a required reference, policy
denial, unavailable capability, failed state transition, storage failure, and
unexpected implementation faults are framework errors. A handler must not
turn a domain result into an error merely because its content is unfavorable.

### Use one versioned framework error envelope

Application services represent expected failures as a transport-neutral
`FrameworkError`. CLI and MCP interfaces serialize the same required fields:

```json
{
  "kind": "error",
  "error": {
    "schema_version": 1,
    "code": "capability.unavailable",
    "category": "capability",
    "message": "The requested DVC executor is not available.",
    "operation": "run.submit",
    "retry": "after-change",
    "effect": "none",
    "correlation_id": "01993e8e-7f10-7abc-8def-0123456789ab",
    "related": {
      "project_spec": {
        "kind": "project-spec",
        "project_uid": "00000000-0000-4000-8000-000000000000",
        "revision": 1,
        "schema_version": 1,
        "canonicalization": "ar-jcs-v1",
        "digest": "sha256:0000000000000000000000000000000000000000000000000000000000000000"
      }
    },
    "details": {
      "capability": "dvc-execution"
    }
  }
}
```

The required fields have these meanings:

| Field | Meaning |
|---|---|
| `schema_version` | Version of the error-envelope contract, independent of domain schema versions |
| `code` | Stable, machine-readable dotted code identifying the specific condition |
| `category` | Stable broad class used for fallback handling and CLI exit mapping |
| `message` | Concise, actionable, human-readable summary; never parsed for control flow |
| `operation` | Stable application operation name, independent of CLI spelling or MCP tool name |
| `retry` | Whether and under what conditions the same logical request may be retried |
| `effect` | What is known about externally visible effects of the failed operation |
| `correlation_id` | Opaque identifier linking the response to safe diagnostics and audit records |
| `related` | Exact identifiers or references for relevant Project, Study, Experiment, Run, attempt, artifact, job, or plan |
| `details` | Category-specific structured fields defined by the code's schema |

`code` values use lowercase dotted names of the form `category.reason`. A code
is never renamed or reused with different semantics within one envelope schema
version. New codes may be added compatibly; consumers must handle an unknown
code through its known category. Removing a code, changing its category, or
changing required field meanings requires a new envelope schema version.

The human message may improve without a schema-version change. Automation uses
`code`, typed details, and exact references rather than matching text. Adapter
exception types, command output, and dependency-specific numeric codes are
preserved in referenced diagnostics when useful but are not public framework
codes.

`internal.unexpected` is reserved for the outer process or protocol boundary
when an exception has no safe semantic translation. It is not raised by normal
domain control flow. The CLI renders the generic envelope and exit status `70`;
MCP uses its internal protocol-error mechanism and includes only the stable
code and correlation ID in safe error data.

### Make retry and side-effect state explicit

`retry` has one of these values:

| Value | Meaning |
|---|---|
| `safe` | The same canonical request may be retried, subject to normal policy and idempotency rules |
| `after-change` | Retry only after identified input, configuration, approval, capability, resource, or external state changes |
| `never` | Repeating the same request cannot resolve the condition |
| `unknown` | The framework cannot establish whether retry is appropriate; inspect diagnostics or reconcile state first |

This value is a diagnostic hint, not authorization. An automatic retry still
requires policy permission and a bounded retry budget. A mutating request is
safe to redeliver only with the same idempotency key and canonical payload.
Retrying an application operation is also distinct from creating another
ExecutionAttempt; the latter follows the Run and attempt rules in ADR 0001.

`effect` has one of these values:

| Value | Meaning |
|---|---|
| `none` | The framework verified that the requested mutation did not take effect |
| `partial` | Some declared effects occurred; structured details and durable records identify them |
| `complete` | The requested effect completed, but a later response, reporting, or acknowledgement step failed |
| `unknown` | The effect could not be established; status or reconciliation is required before retry |

Errors after submission, remote writes, finalization, promotion, archive, or
deletion must not default to `none`. An `unknown` or `partial` effect includes
an idempotency key, job or plan reference, and a safe reconciliation operation
when available. The application preserves any append-only lifecycle events and
receipts already written; an interface error never rewrites history to make an
operation appear atomic.

### Define stable first-release categories and codes

The first-release categories and minimum codes are:

| Category | Representative stable codes | Meaning |
|---|---|---|
| `input` | `input.invalid`, `input.unknown-field`, `input.path-invalid` | Interface arguments or supplied configuration are malformed or semantically invalid before the requested operation can begin |
| `reference` | `reference.not-found`, `reference.ambiguous`, `reference.stale` | An exact or human reference cannot be resolved uniquely to an available logical record |
| `conflict` | `conflict.already-exists`, `conflict.idempotency`, `conflict.revision`, `conflict.concurrent-change` | The request conflicts with an existing identity, prior request, revision, or concurrent mutation |
| `state` | `state.precondition-failed`, `state.invalid-transition`, `state.not-ready`, `state.dirty-repository`, `state.path-changed` | Existing state is known but does not permit the requested operation |
| `policy` | `policy.denied`, `policy.approval-required`, `policy.limit-exceeded`, `policy.path-denied` | Project or site policy does not authorize the operation as requested |
| `capability` | `capability.unavailable`, `capability.incompatible`, `capability.unsupported` | A required adapter, executable, protocol feature, platform primitive, or compatible version is absent |
| `integrity` | `integrity.digest-mismatch`, `integrity.corrupt-record`, `integrity.ambiguous-owner`, `integrity.incomplete-inventory` | Existing data or metadata contradict recorded identity, ownership, or completeness claims |
| `storage` | `storage.unavailable`, `storage.materialization-failed`, `storage.write-failed`, `storage.finalization-failed`, `storage.quota-exceeded` | An authorized storage operation could not provide, persist, or finalize required state |
| `execution` | `execution.submit-failed`, `execution.failed`, `execution.timeout`, `execution.cancelled`, `execution.lost` | An executor could not start or complete the requested invocation |
| `internal` | `internal.unexpected` | An invariant or implementation failed without a more specific safe classification |

Codes are selected by semantic cause, not by the component that detected them.
For example:

- missing DVC is `capability.unavailable`, while an installed but unsupported
  version is `capability.incompatible`;
- a known artifact whose owner is temporarily unreachable is
  `storage.unavailable`, while an identifier that never existed is
  `reference.not-found`;
- a present object with the wrong digest is `integrity.digest-mismatch`;
- lexical `../` traversal is `input.path-invalid`, while a well-formed path
  outside an authorized root is `policy.path-denied` and a path changed after
  approval is `state.path-changed`;
- a disallowed lifecycle edge is `state.invalid-transition`; and
- reuse of an idempotency key for a different canonical payload is
  `conflict.idempotency`.

The framework may deliberately return `reference.not-found` instead of
revealing that an unauthorized resource exists. The internal audit record keeps
the actual policy decision, but public details do not enable resource
enumeration.

Adapters translate native failures at their boundary. They preserve useful
facts such as executable name and version, scheduler reason, child exit status,
signal, remote name, or expected and actual digest in safe typed details. They
do not classify every nonzero child status as an application error: a terminal
attempt event remains the authoritative record of execution outcome.

For the first DVC adapter, the following mappings are normative. A more
specific verified cause in the table wins over a generic native exit status or
message:

| DVC operation condition | Framework result or code | Retry | Effect before submission |
|---|---|---|---|
| Explicitly selected executable is absent or cannot be invoked for inspection | `capability.unavailable` | `after-change` | `none` |
| DVC version is malformed, modified, prerelease, or outside the accepted window | `capability.incompatible` | `after-change` | `none` |
| Required command/output mode or bounded parser projection is unsupported | `capability.unsupported` | `after-change` | `none` |
| Bound repository path does not exist | `reference.not-found` | `after-change` | `none` |
| Path exists but is not the pinned Git/DVC Project repository | `state.precondition-failed` | `after-change` | `none` |
| Selected stage is absent | `reference.not-found` | `after-change` | `none` |
| Target spelling or parameter mapping resolves to more than one stage/member | `reference.ambiguous` | `never` for the same request | `none` |
| Unrecorded dirty state is present when a clean or exact recorded state is required | `state.dirty-repository` | `after-change` | `none` |
| A frozen repository, pipeline, parameter, lock, executable, or input identity changed before submission | `reference.stale` | `after-change`; restore the exact frozen state or plan a new Run | `none` |
| A concurrent or unexpected tracked change is detected during/after the DVC operation | `conflict.concurrent-change` | `unknown` until reconciliation | determined by read-back |
| DVC experiment process cannot be launched | `execution.submit-failed` | `safe` with the same idempotency key after verified `none` | `none` |
| Launched DVC experiment exits nonzero and the attempt can be finalized | normal terminal `FAILED` attempt result with native status and diagnostics | creating another attempt follows Run retry policy | not a framework error |
| Required DVC object is absent from both admitted cache and bound storage | `storage.unavailable` with exact object details | `after-change` | `none` for materialization |
| Materialized or produced bytes disagree with their recorded identity | `integrity.digest-mismatch` | `after-change` | `none` before submission; otherwise determined by read-back |
| DVC or stage execution exceeds the frozen deadline | `execution.timeout` | `unknown` until reconciliation; another attempt follows Run policy | determined by reconciliation |
| An admitted cancellation is observed | `execution.cancelled` | `unknown` until reconciliation; another attempt follows Run policy | determined by reconciliation |

An invalid target grammar remains `input.invalid` or `input.path-invalid`; it
does not become a missing-stage error merely because DVC would reject it. A
malformed DVC JSON document or an embedded structured per-revision error is
`capability.unsupported` only when it proves the admitted output contract is
not available; if it contradicts an already recorded exact identity, the
applicable `reference.stale` or `integrity.*` code is used instead.

There is no standalone "partial DVC effect" error code. The semantic cause
remains primary and `effect` reports `partial`, `complete`, or `unknown`.
Every post-submission error includes the attempt/idempotency identity, the last
verified baseline and experiment inventory, any observed experiment revision,
and the exact read-only reconciliation operation. Redelivery reconciles those
facts before it may submit another process.

### Represent validation findings separately

Validation and comparison results use typed findings with stable identifiers,
severity, status, observed value, expected condition, evidence references, and
limitations. Their statuses include at least `passed`, `failed`, and
`unavailable`. These are scientific or verification results, not error codes.

A validation operation that evaluated its contract returns an operation result
even when a finding failed. If the validation process itself could not complete
because an input disappeared, an adapter was unavailable, or a record was
corrupt, it returns the applicable framework error unless the declared
validation schema explicitly permits an `unavailable` finding for that check.
The distinction must be stated in each validator contract; an implementation
cannot silently downgrade infrastructure failure to scientific evidence.

Warnings are also not errors. A successful result may include structured
warnings, but warning presence does not change the default exit status unless
the command exposes an explicit strict or assertion mode. Warnings never hide
failed declared checks.

### Give partial and aggregate operations itemized results

A bulk, cleanup, archive, or multi-backend operation may have mixed results. It
returns one primary framework error with `effect = "partial"` and an ordered
item list containing the stable status, error code where applicable, exact
target, and receipt or diagnostic reference for every attempted item. The
primary code represents the condition that prevented the overall contract from
completing, not merely the first native exception encountered.

Targets not attempted after a failure are marked explicitly. Successful items
remain successful and are not rolled back unless the operation contract
defines and records a compensating action. Retrying uses the original
idempotency key and reconciles completed items rather than repeating them
blindly.

### Map results and errors predictably to the CLI

The CLI uses these exit statuses:

| Exit status | Meaning |
|---:|---|
| `0` | The command completed and no asserted condition was false |
| `2` | Invalid input or invalid target specification |
| `3` | Reference not found, ambiguous, or stale |
| `4` | Conflict, failed precondition, invalid transition, or concurrent state change |
| `5` | Policy denial, missing approval, or policy/resource limit exceeded |
| `6` | Required capability unavailable, incompatible, or unsupported |
| `7` | Integrity verification failed |
| `8` | Storage, materialization, or finalization failed |
| `9` | Execution submission or invocation failed, timed out, was cancelled, or was lost |
| `10` | A command acting as an assertion completed but its declared scientific or verification condition was not satisfied |
| `70` | Unexpected internal framework error |

Exit status `10` is an outcome status, not a `FrameworkError` category. For
example, a validation command returns its complete validation report and exits
`10` when checks fail. An integrity mismatch may similarly be a normal report
from `artifact verify` while mapping to `7`; when the mismatch blocks another
operation it is a framework error with the same exit status.

Inspection and status commands return `0` when retrieval succeeds, even if the
retrieved Run or attempt is failed, cancelled, or lost. Commands that submit
asynchronous work return `0` once the job handle and submission record are
durable; later failure is observed through status. A command that waits for
terminal completion uses the applicable outcome status.

The CLI never returns a child process, DVC, or scheduler exit status directly
as its own framework status. The native value is recorded in the attempt and
safe error details. Interruption of the CLI process itself may use the host
shell's conventional signal status; this is distinct from an observed
`execution.cancelled` result.

Default human output is one concise line on standard error:

```text
error[capability.unavailable]: the requested DVC executor is not available
```

Normal human results use standard output. With `--json`, both results and
errors emit exactly one schema-valid JSON document on standard output and no
human decoration; incidental diagnostics go to standard error. A JSON error
still uses its nonzero exit status. Detailed file lists, cause diagnostics, and
native tool output remain opt-in or referenced by artifact and correlation ID.

### Map application failures to MCP without misusing protocol errors

MCP tool handlers remain thin translations of application results:

- an operation result is returned with `isError` false and typed
  `structuredContent`;
- an expected `FrameworkError` is returned as a tool execution error with
  `isError` true, the error envelope in `structuredContent`, and a concise text
  rendering for clients that do not consume structured content; and
- a tool's output schema accepts the discriminated success and error forms
  appropriate to that tool.

Malformed JSON-RPC, an unknown tool, a request that does not satisfy the MCP
request envelope, an unsupported protocol operation, and an uncaught server
fault use MCP/JSON-RPC protocol errors. Invalid domain values and business-rule
failures detected after a valid tool call reaches its handler are tool
execution errors, not protocol errors. An unexpected handler fault returns
only a generic protocol error and correlation ID; its traceback remains in
protected server diagnostics.

MCP resources do not have the tool-result `isError` channel. A failed resource
read therefore uses the protocol's error mechanism and includes the stable
framework code and safe envelope fields in error data where the negotiated MCP
version permits it. Resource and tool representations of the same underlying
condition retain the same framework code even though their wire envelopes
differ.

A job submission that successfully returns a framework job handle is a normal
tool result. A later failed attempt, failed validation finding, or partially
completed finalization is retrieved as job or Run state; `run_status` does not
become a tool error merely because that state is unfavorable. If native MCP
tasks are added, their protocol status follows the negotiated MCP version and
does not replace framework job, Run, attempt, or error semantics.

### Preserve actionable diagnostics without leaking sensitive data

Public messages and details contain enough information to identify the failed
operation, violated rule, relevant exact references, and safe corrective next
step. They do not include credentials, authorization headers, secret
environment values, unrestricted command output, stack traces, or file content.
Physical paths outside authorized roots follow ADR 0006 and may be redacted or
represented by logical root identifiers.

Every state-changing error is linked to the initiating actor, canonical
request or digest, idempotency key, policy decision, UTC time, and effects in
the audit record. Execution failures additionally preserve stdout, stderr,
scheduler diagnostics, exit status, termination reason, and resource facts in
their declared owners; the error envelope references those records rather than
embedding unbounded logs.

Read-only input mistakes need not become scientific lifecycle events, but they
receive a correlation ID in operational diagnostics. Logging failure must not
replace the primary error or falsely report that a mutation had no effect.

## Consequences

- CLI, MCP, and future Python interfaces share stable semantic codes without
  exposing adapter exception hierarchies as public API.
- Researchers and agents can distinguish correction, approval, waiting,
  reconciliation, safe retry, execution retry, and internal-defect paths.
- A failed process, failed scientific check, failed service call, and failed
  MCP transport remain separate facts.
- Status and validation tools can report unfavorable evidence completely
  instead of converting it to an exception or truncating it at the first
  finding.
- Nonzero CLI statuses remain useful in shell scripts and CI while structured
  output preserves the full scientific or operational result.
- MCP clients receive actionable domain failures as tool execution errors,
  while malformed protocol requests and unexpected server faults remain
  protocol errors.
- Mutating failures state whether effects are absent, partial, complete, or
  unknown, reducing unsafe blind retries.
- Adapters require explicit native-to-framework translation and contract tests
  for missing tools, incompatible versions, dirty state, corrupt artifacts,
  timeouts, cancellation, storage failure, and partial effects.
- Public diagnostics require redaction and bounded detail, while durable logs
  and audit records retain the evidence needed for diagnosis.
- Error codes and envelope fields become versioned public contracts; careless
  renaming is a breaking change.

The following remain deferred:

- localized human messages;
- HTTP status mappings for a future network service;
- telemetry, metrics, tracing propagation, and log-backend selection;
- scheduler-specific subcodes and normalized retry recommendations;
- a public warning-code registry;
- native MCP task behavior beyond preserving framework semantics under the
  negotiated protocol version; and
- process-wide crash reporting and administrator-facing incident workflows.

## References

- [MCP tools, 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
- [MCP tasks, 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)
- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)

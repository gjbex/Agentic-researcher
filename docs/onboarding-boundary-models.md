# Onboarding boundary models and recoverable delivery

- Implementation status: M4 WP2 foundation with WP3-WP8 concrete acceptance
- Date: 2026-09-28
- Governing contracts: [ADR 0012](adr/0012-researcher-onboarding-and-provisioning.md)
  and the [onboarding command matrix](onboarding-command-contracts.md)

M4 WP2 implements the transport-independent contract and delivery foundation
used by every onboarding mutation. WP3 through WP7 now supply concrete
Project/filesystem, Python/uv, local Site, exact-data, and reviewed-specification
operations. WP8 proves their installed whole-workflow composition.

## Public boundary

`agentic_researcher.application.onboarding` provides strict, frozen models for
all ten accepted operations. The seven mutating operation families have typed
preview requests and exact plan bodies. The six plan-bound mutations have
operation-specific execution requests and results. `data.materialize` uses its
single typed request for read-only preview or idempotent execution, preserving
the exact-binding exception accepted by ADR 0012. `project.doctor`,
`environment.verify`, and `site.verify` have typed read-only request/report
pairs.

Every plan body contains:

- the actor and exact Project/destination binding;
- the typed semantic preview request;
- pinned input, tool, and policy identities;
- an ordered closed vocabulary of proposed effects;
- readiness findings and explicit limitations; and
- the operation-specific proposed document, environment, Site, content
  contract, materialization binding, or installed specification projection.

`ProvisioningPlanDocument.plan_digest` is SHA-256 over the canonical
`ar-jcs-v1` representation of the plan body. It does not cover itself.
Plan-bound execution accepts only a matching operation, actor, caller-owned
idempotency key, and approved digest. A denied, blocked, unsupported, modified,
or cross-operation plan cannot validate as an execution request.

All top-level request, plan, execution, result, readiness-report, and manifest
models are registered as deterministic public JSON Schema roots in `schemas/`.
Shared nested identities, effects, findings, policy assertions, document
projections, and selectors remain closed schema definitions inside those
roots.

## Durable delivery

`ProvisioningDeliveryService` composes the existing `DeliveryRepository` and
`IdempotencyRepository` ports:

1. It persists the exact canonical intent, plan, generated manifest identity,
   start time, and planned completion facts in a delivery descriptor before an
   effect can run.
2. It applies effects in plan order and stores each complete typed effect as a
   bounded checkpoint.
3. On cold restart it verifies every recorded effect against its observed
   identity before continuing from the first missing checkpoint.
4. It publishes the immutable `ProvisioningManifest` as the delivery result
   only after all effects have terminal observations.
5. Completed replay re-verifies every recorded effect. It does not turn a
   missing or changed destination into success.

The operation-specific executor is responsible for confined, exclusive
mutation and exact identity verification. WP2 deliberately provides no generic
command or arbitrary write callback in a public request. A concurrent occupied
destination therefore remains a typed conflict, and an effect is not recorded
unless the executor returns a matching terminal observation.

The completed manifest is operational provenance. It is not a Run record,
scientific evidence, a retention root, or authority to repeat an unverified
external effect.

## Current capability boundary

The public types and generic recovery service are usable by application code,
and their schemas are installed with the package. Researchers can now run
`project init`, `project doctor`, `environment prepare`, and
`environment verify`, `site init`, and `site verify` through the installed CLI. Data
registration/materialization, and reviewed Spec installation remain later work
packages; the implemented environment profile is deliberately Python/uv-only.

---
name: audit-experiment-provenance
description: >-
  Audit one Experiment's public provenance inventory without mutation. Use to
  identify exact references, evidence availability, mutable inputs, and gaps;
  do not accept claims, promote, retain, publish, or complete a Study.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Audit experiment provenance

Build a read-only, evidence-backed inventory for one researcher-selected
Experiment. Distinguish an exact reference, a currently valid declaration, an
available payload, a declared scientific check, and a scientifically adequate
result; none implies the others.

## Required context

Require the Project directory, trusted Site profile, Study and Experiment
selectors, audit purpose and time boundary, and either researcher-supplied exact
evidence selections or an explicit statement that none are supplied. Never
select latest evidence or turn current mutable configuration into an exact
historical claim.

## Workflow

1. Use `project.inspect` to record the current exact Project and Study
   specification references, declared owners, admitted capabilities, and
   readiness findings.
2. Use `project.doctor` scoped to the Study and Experiment to inventory current
   input and tool identities plus blocked, unsupported, mutable, missing, or
   stale readiness. Doctor findings describe the present checkout and Site, not
   the historical identity of a Run.
3. Use `study.validate` and `experiment.validate` to record structural validity
   and exact current specification references. Validity is not scientific
   adequacy or evidence acceptance.
4. Use `study.get` with every supplied exact evidence selection. Record declared
   evidence requirements, accepted exact selections, projected Run states, and
   missing findings. With no supplied selections, report the resulting gaps;
   do not discover substitutes.
5. For each supplied selection, use `run.status` on its Run identifier. Preserve
   the exact Run, finalized-attempt, and manifest references from the selection,
   while using status only for lifecycle, selected-snapshot, artifact-payload,
   and integrity findings.
6. Assemble the inventory and classify each requested dimension as exact,
   current-only, mutable, missing, unavailable, invalid, or not exposed. Do not
   fill a public-result gap by reading `.research/`, `results/`, caches, DVC, or
   private code.

Read [the CLI binding](references/cli-binding.md) only when executing the audit.
It owns the literal read-only vectors, repeatable selection handling, result
models, and failure semantics.

## Inventory dimensions

Report, for each evidence selection where applicable:

- exact Project, Study, Experiment, Run, finalized-attempt, and manifest
  references, and whether current validated Spec references match them;
- exact input identity availability and any current doctor-reported mutable,
  missing, checksum, or owner problem;
- resolved parameters and default/value origins;
- seeds and determinism declaration;
- code, executable dependency, runtime environment, Site/tool, and scientifically
  relevant resource identities;
- expected outputs, declared checks, process state, frozen check disposition,
  and artifact payload availability; and
- evidence-requirement coverage, missing evidence, integrity gaps, and limits on
  interpretation.

Version-one audit operations do not inline the frozen Run contract fields for
inputs, parameters/origins, seeds, environment, resources, outputs, or checks.
Their exact owner is the returned Run reference, but their values are **not
exposed** by this binding. Mark each such value `not exposed` unless it is
present in another typed result supplied through an authorized public workflow;
do not infer it from current planning or inspect generated record files. A
reference without its public payload is an inventory item and a visibility gap,
not a verified value.

## Result

Return a table or structured list with dimension, scope, typed source operation,
exact/current status, reference or exposed value, finding, and limitation. Add
an overall audit summary of structural validity, current readiness, exact
evidence supplied, projected lifecycle, artifact/integrity availability,
missing requirements, and not-exposed fields.

State explicitly that the audit is read-only and creates no Run, comparison,
claim disposition, accepted synthesis, promotion, retention root, deletion
eligibility, publication, or Study-completion state. Findings are observations
for researcher review, not authoritative scientific decisions.

## Stop conditions

Stop before invocation when selectors or the evidence-supply decision are
missing. Stop that selection's audit on malformed, stale, corrupt, or
cross-Project references, but retain the typed failure as a gap and continue
with independent read-only checks when safe. Never mutate to repair a finding,
materialize data, execute or reproduce a Run, compare, synthesize, promote,
retain, delete, publish, or declare a Study complete.

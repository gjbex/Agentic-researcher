---
name: compare-experiment-runs
description: >-
  Preview and publish a comparison of two exact Run evidence selections. Use
  for compatibility and observed-difference review; do not use to infer
  causality, statistical significance, or accepted scientific conclusions.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Compare experiment runs

Compare two researcher-selected exact evidence snapshots without substituting
current or latest evidence. Treat compatibility, changed frozen dimensions,
observed numerical differences, scientific checks, and causal interpretation as
separate questions.

## Required decisions

Before invoking an operation, require:

- the Project directory and trusted Site profile;
- two distinct exact `EvidenceSelection` documents, each containing one Run,
  finalized attempt, and evidence manifest reference;
- the research question the comparison is meant to inform;
- the interpretation criteria and known limitations supplied by the researcher;
  and
- the researcher actor, a fresh caller-owned idempotency key, and explicit
  authorization after preview.

Do not discover a "latest" Run, manufacture an evidence selection, silently
swap left and right, or infer an interpretation criterion from observed values.
Left-to-right order matters for reported differences and for idempotency.

## Workflow

1. Use `run.status` for each selected Run identifier to inspect lifecycle and
   available evidence. Current status is contextual discovery only; the exact
   selection documents remain the comparison inputs.
2. Use `run.compare` in preview mode with the two exact selection documents,
   actor, and caller key. Confirm the returned left and right selections match
   byte-for-byte typed intent, then review every exact-evidence, compatibility,
   native-query, policy, capability, and proposed-effect finding.
3. Stop without publication when a finding is invalid, blocked, missing, or
   required-but-unavailable. A preview can exit successfully while reporting
   noncomparability; exit 0 is not permission to ignore the finding.
4. Present the immutable records and successor manifests that would be created,
   then obtain explicit researcher authorization. Execute the same request by
   removing preview; no plan digest is accepted.
5. Preserve the exact Comparison reference, successor manifest references, and
   all returned findings. Repeating the same exact intent and caller key is a
   replay, not a second independent comparison.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns concrete vectors, models, replay semantics, and exit
handling.

## Comparison review

Name each relevant dimension and its typed status:

- Project, Study, Experiment revision, output/check semantics, execution kind,
  and working directory as the required comparison scope;
- parameters, seeds, and exact inputs as potential changed variables;
- code, dependencies, environment, determinism, and scientifically relevant
  resources as frozen compatibility dimensions;
- process outcome and required scientific-check acceptance for each Run;
- output/observation inventory, right-minus-left direction, units, and native
  query availability; and
- missing payloads, unavailable queries, limitations, and researcher-supplied
  interpretation criteria.

Report only values exposed by typed public results. The version-one result
returns compatibility findings plus an exact immutable Comparison reference,
but does not inline its changed-variable or observed-difference records. Name
those dimensions as not exposed when necessary; never probe generated state or
claim values that were not returned.

Agreement is not reproducibility, equivalence, or proof of a hypothesis.
Difference is not causality, significance, improvement, or degradation.
Noncomparability is a result to report, not a reason to weaken the criteria.

## Result

Return:

- both exact input selections and their left/right order;
- every compatibility dimension, finding status, and reference exposed by the
  typed preview/result;
- the immutable Comparison and successor manifest references, or the reason
  publication stopped;
- observed-difference direction and values only when public typed output
  actually exposes them;
- process/scientific-acceptance distinctions for both selections; and
- interpretation criteria, limitations, unavailable dimensions, and why no
  causal or accepted-conclusion claim follows automatically.

## Stop conditions

Stop before preview when either exact selection, research question, criterion,
actor, or key is missing. Stop before publication on missing/stale/corrupt
evidence, incompatible scope, unavailable required comparison capability,
absent writable-owner admission, or missing authorization. Do not repair or
replace evidence, read generated records, execute another Experiment, invoke a
backend, reverse operands, or relax scientific criteria.

---
name: prepare-versioned-inputs
description: >-
  Register or restore exact local regular-file inputs through reviewed portable
  bindings. Use for local-file and Site-bound local DVC workflows; do not use
  for directories, links, devices, network downloads, or credentialed remotes.
metadata:
  skill-contract: ar-skill-v1
  binding-contract: ar-cli-json-v1
---

# Prepare versioned inputs

Prepare one researcher-selected input as an exact, portable binding without
changing its scientific meaning or hiding ownership and access limitations.
Support only local regular files and a locally bound object remote selected by
the Site profile.

## Required decisions

Before invoking an operation, require:

- the Project directory and, when the chosen backend needs it, the trusted Site
  profile;
- one Study dataset or one Experiment input selector;
- whether the input is raw, reference, processed, or generated, with the
  researcher's reason for that classification;
- one absolute, non-linked regular-file source for registration, or one
  already reviewed binding for restoration;
- the portable target, declared storage backend, and explicit metadata path
  when the backend uses versioned object storage;
- the source origin and the known license or access constraints;
- the owner of the source bytes, portable metadata, and stored payload; and
- any preprocessing steps and limitations, including an explicit statement
  when they are unknown, external, or not reproducible here.

Do not infer provenance, license terms, consent, access rights, preprocessing,
or scientific classification from a filename or file contents. Checksum and
size are observations derived from the exact bytes during preview, not values
to guess or transcribe.

## Choose the path

Use registration only for external local bytes that need a proposed portable
binding. Use materialization only when a version-2 Study or Experiment already
contains the exact reviewed binding for that member.

For a filesystem-owned binding, registration copies an exact regular file into
the portable target and later materialization can only verify already-present
exact bytes. For a locally versioned object binding, registration may initialize
local metadata and place the exact payload in the Site-selected local object
remote; materialization may restore it in a fresh checkout. Network locations,
object stores, remote credentials, downloads, and arbitrary URLs are outside
this skill.

## Registration workflow

1. Use `study.validate` or `experiment.validate` for the selected declaration.
   Stop on an invalid document. Structural validity does not establish the
   input's scientific fitness or legal usability.
2. Use `data.register` in preview mode with the explicit source, target,
   backend, member selector, origin, optional known license/access statement,
   actor, and metadata path required by the selected backend.
3. Review the typed plan: exact SHA-256 and size, source identity, owner,
   locator, proposed effects, Site tool identity, readiness findings, and the
   proposed declaration fragment. Reject the plan if any scientific,
   provenance, ownership, access, path, capability, or preprocessing fact is
   missing or wrong.
4. Preserve the complete preview document. Execute only that document using
   the same actor, a caller-owned idempotency key, and approval of its exact
   plan digest. Never reconstruct approval from prose or execute a changed
   source under the old approval.
5. Present the returned declaration fragment for researcher review. Do not edit
   an active Study or Experiment automatically and never overwrite an occupied
   specification. The researcher owns the ordinary edit, review, validation,
   and version-control commit that installs the binding.
6. After the reviewed binding is installed, validate its owning declaration
   and use `project.doctor` to report any remaining Site or restoration gaps.

## Restoration workflow

1. Validate the owning declaration and identify the exact installed member
   binding. Do not materialize from an unreviewed registration result alone.
2. Use `data.materialize` in preview mode. Confirm that the binding identity,
   owner, locator, checksum, size, proposed target, Site tool, and local remote
   are exactly the reviewed values.
3. Execute the same member selection with a caller-owned idempotency key only
   after the researcher accepts the preview. Materialization authority is
   bounded by the immutable installed binding; it has no separate plan-digest
   argument.
4. Report completed, verified, or replayed status exactly as returned. An
   existing exact file may be verified; a differing or unsafe occupied target
   must remain untouched.

Read [the CLI binding](references/cli-binding.md) only when executing these
operations. It owns concrete argument vectors, models, exit handling, and the
dataset/input selector alternatives.

## Result

Return a preparation record that states:

- the raw, reference, processed, or generated classification and who supplied
  it;
- origin, known license/access terms, ownership, and preprocessing limitations,
  with unknown facts still marked unknown;
- the exact logical target, backend, locator, SHA-256, and size reported by the
  typed result;
- whether bytes were only previewed, registered, verified, restored, replayed,
  or blocked;
- which declaration fragment still requires researcher review and installation;
  and
- every readiness, integrity, capability, and unsupported-workflow finding.

Never describe a copied or restored file as scientifically validated merely
because its bytes match.

## Stop conditions

Stop before mutation for a missing classification, selector, source, target,
origin, ownership decision, preprocessing account, Site selection, authority,
or unsupported network/credential requirement. Stop on a symlink in the source
path, directory, special file, stale source, occupied target, unavailable tool,
non-local remote, incompatible binding, or checksum/size mismatch. Preserve the
typed error and unchanged destination. Do not inspect generated state, invoke a
storage backend directly, substitute another backend, follow links, download
bytes, or parse human-readable output.

# Architecture decision records

Architecture decision records (ADRs) capture choices that constrain multiple
implementation milestones or public contracts.

Use sequential names such as `0001-domain-vocabulary.md` with the following
sections:

```markdown
# Title

- Status: proposed, accepted, superseded, or rejected
- Date: YYYY-MM-DD

## Context

## Decision

## Consequences
```

## Decision index

- [ADR 0001: Domain hierarchy and execution identity](0001-domain-vocabulary.md)
  — accepted
- [ADR 0002: Storage and state ownership](0002-storage-and-state-ownership.md)
  — accepted
- [ADR 0003: DVC stage references and direct execution](0003-dvc-stage-and-direct-execution.md)
  — accepted
- [ADR 0004: Identifiers, revisions, and exact references](0004-identifiers-and-revisions.md)
  — accepted
- [ADR 0005: Promotion, retention, and deletion](0005-promotion-retention-and-deletion.md)
  — accepted
- [ADR 0006: Path confinement and symlink handling](0006-path-confinement-and-symlinks.md)
  — accepted
- [ADR 0007: Error taxonomy and interface semantics](0007-error-taxonomy-and-interface-semantics.md)
  — accepted
- [ADR 0008: Python and DVC compatibility policy](0008-python-and-dvc-compatibility.md)
  — accepted
- [ADR 0009: TOML configuration resolution and editing](0009-toml-configuration-and-editing.md)
  — accepted
- [ADR 0010: Dependency management and lockfile policy](0010-dependency-management-and-locking.md)
  — accepted
- [ADR 0011: Application commands, delivery identity, and local workspaces](0011-application-cli-and-local-workspaces.md)
  — accepted; implemented by M3
- [ADR 0012: Researcher onboarding, provisioning, and source ownership](0012-researcher-onboarding-and-provisioning.md)
  — accepted; implemented locally by M4, hosted compatibility pending
- [ADR 0013: Guided skills, public bindings, and distribution ownership](0013-guided-skills-bindings-and-distribution.md)
  — accepted; M5 WP1–WP8 implemented locally, with native-DVC and supplementary
  forward-evaluation closure evidence pending

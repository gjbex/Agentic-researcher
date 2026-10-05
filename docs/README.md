# Documentation

This directory contains the architecture decisions and detailed implementation
plans for Agentic Researcher.

## Document map

- [Architecture decision records](adr/README.md) capture accepted choices that
  constrain public contracts and multiple implementation milestones.
- [Implementation plans](implementation_plans/README.md) translate the roadmap
  into dependency-ordered work packages, explicit scope boundaries, exit
  evidence, and verification commands.
- [Guided-skills installation and workflow](guided-skills.md) explains the
  separate skill-bundle/CLI installation boundary and the supported local flow.

The repository-level [INTENT.md](../INTENT.md) summarizes the architecture and
intended feature set. [PLAN.md](../PLAN.md) defines milestone order and
acceptance criteria, while [CONTRIBUTING.md](../CONTRIBUTING.md) describes the
development workflow.

## Authority and evidence

Accepted architecture decision records are authoritative. `INTENT.md` is their
architectural summary, and `PLAN.md` is the roadmap and acceptance contract.
Implementation plans expand that contract into reviewable delivery steps; they
do not supersede it.

A plan or accepted decision describes intended behavior, not proof that the
behavior is implemented. Use the plan's current status, work-package exit
evidence, and the corresponding tests and generated artifacts when assessing
repository capability.

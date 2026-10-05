# Skills

This directory is the canonical source for researcher-facing skills that
compose stable public application operations into study-design, execution,
validation, comparison, reproduction, and provenance-audit workflows. It is a
separate artifact from the Python wheel and source archive; they distribute the
installed CLI and do not carry a duplicate skill tree.

Scientific workflow guidance is transport-neutral. Initial executable bindings
may use the installed `agentic-researcher` CLI with explicit JSON output. When
available, equivalent typed MCP tools are preferred; an installed-CLI fallback
may remain where it preserves the same operation, schema, effects, and approval
semantics. Binding changes must not require rewriting the scientific workflow.

Skills must not implement safety, lifecycle, or provenance rules that are absent
from the deterministic application services. They must not parse human-readable
CLI output, import internal application or adapter objects, invoke DVC directly,
or claim capabilities that the application layer does not provide.

[ADR 0013](../docs/adr/0013-guided-skills-bindings-and-distribution.md)
assigns workflow, binding, metadata, approval, and distribution ownership. The
normative [skill package and binding contract](../docs/skill-contracts.md)
defines the `ar-skill-v1` package, initial `ar-cli-json-v1` binding, and the 15
public operations admitted for the first eight skills.

M5 WP2 adds `plan-experiment-run`, the repository-owned
`scripts/check_skills.py` validator, and bounded installed-CLI contract
scenarios. M5 WP3 adds `design-computational-study` and
`design-computational-experiment`; both preserve researcher authorship and bind
reviewed drafts to the existing exact preview-and-approval paths. M5 WP4 adds
`prepare-versioned-inputs` for local regular files and Site-bound local DVC
storage, with exact registration approval and reviewed-binding materialization.
M5 WP5 adds `execute-and-monitor-experiment` for synchronous foreground
submission and terminal status inspection, plus `compare-experiment-runs` for
previewed immutable comparison of two exact evidence selections. M5 WP6 adds
`reproduce-result` for exact-source linked reproduction with
explicit bounded environment-change classification, plus
`audit-experiment-provenance` for a read-only inventory of exact references,
current readiness, evidence availability, and public-surface gaps. These are the
eight initial canonical packages. M5 WP7 proves their installed-CLI tiny-study
flow and negative-path stops, and rejects binding-resource escape, undeclared
JSON commands, shell/DVC snippets, private imports, and human-output parsing.
M5 WP8 adds clean-install distribution acceptance for the bundle against both
Python artifacts and the researcher-facing [installation and workflow
guide](../docs/guided-skills.md).

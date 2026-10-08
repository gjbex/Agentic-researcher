# Agentic Researcher

Agentic Researcher is an MCP tool and skill-set project for designing,
executing, validating, comparing, and reproducing computational studies. It is
intended to support direct researcher workflows and bounded autonomous use.

The domain-model milestone is complete. Versioned `ProjectSpec`,
`StudySpec`, `ExperimentSpec`, `RunPlan`, immutable `Run`, and
`ExecutionAttempt` models and schemas, including append-only attempt event
history, are implemented. Immutable Study and Run lifecycle events, evidence
gates, and pure state projectors are also available. Atomic `ArtifactRef`,
`Observation`, `ValidationResult`, and `Comparison` evidence records carry
exact provenance and have generated schemas. Immutable `RunEvidenceManifest`,
researcher-approved `StudySynthesis`, and auditable `PolicyDecision` records are
also implemented. A complete, deterministic schema registry covers every public
Milestone 1 root, including lifecycle event entries and exact-reference
envelopes.

The local walking-skeleton milestone is also complete. A transport-independent
application service now loads strict conventional TOML, resolves and freezes a
Run, applies Project policy, executes an exact argument array through the local
process adapter, captures separate logs and runtime provenance, finalizes
content-addressed artifacts, evaluates structured checks, and persists a
graph-valid `RunEvidenceManifest`. The tiny study proves passing, scientific
failure, process failure, timeout, cancellation, recovery, and idempotent
redelivery through the library path. The narrow offline DVC adapter also passes
clean-Git-clone library acceptance, including exact evidence reload, comparison,
and protected local retention. The installed CLI now exposes inspection,
validation, planning, synchronous submission/status, exact comparison,
explicit linked reproduction, policy-controlled local promotion, and read-only
Study review drafts; there is still no MCP server.

The application API/CLI milestone is complete. Its thirteen work packages
supply accepted [command contracts](docs/application-command-contracts.md),
[ADR 0011](docs/adr/0011-application-cli-and-local-workspaces.md), and a
[native workspace capability spike](docs/dvc-workspace-spike.md). Production
composition is now implemented as a [trusted library bootstrap](docs/production-bootstrap.md).
WP2 implements [typed boundary models, portable file bindings,
historical Spec snapshots and reproduction linkage](docs/application-boundary-models.md),
with explicit v2 contracts and v1 compatibility fixtures. The
`agentic-researcher` entry point implements the complete command grammar and
currently wires `project inspect`, Study inspection/validation/planning,
Experiment validation/planning, synchronous Run submission, Run status, exact
Run comparison, explicit linked reproduction, policy-controlled local
promotion, draft-only Study review assembly, exact `project init`, and read-only
`project doctor`.

The researcher-onboarding and provisioning milestone is also complete locally.
Independent wheel and source-archive installations now start from an absent
Project, create exact environment and Site bindings, register one local input,
install complete reviewed version-two Study and Experiment declarations, reach a
scientifically satisfied first Run, and repeat the workflow in a fresh clone
through framework-mediated materialization, linked reproduction, and comparison.
Researcher steps use installed `agentic-researcher` commands plus explicit Git
review; they require no test-only Site or exact-binding setup and issue no DVC
command directly. This does not imply an MCP server, accepted Study synthesis,
publication, network-remote support, or hosted compatibility beyond observed CI
evidence.

## Command-line interface

Install the package, then inspect command discovery from any directory:

```bash
agentic-researcher --help
```

Commands accept a Project selection and can emit either concise human output or
one public JSON document:

```bash
agentic-researcher --project /path/to/project project inspect
agentic-researcher --json project init --destination /path/to/new-project \
  --template local-dvc-v1 --project-id my-project --title "My project" \
  --owner "Researcher Name" --actor researcher:me --preview \
  > project-init-plan.json
agentic-researcher --json project init --plan project-init-plan.json \
  --approve-plan sha256:<digest-from-plan> --actor researcher:me \
  --idempotency-key initialize-my-project
agentic-researcher --project /path/to/project project doctor
agentic-researcher --project /path/to/project --json environment prepare \
  --profile python-uv-v1 --uv /physical/path/to/uv \
  --python /physical/path/to/python --environment .venv \
  --actor researcher:me --preview > environment-plan.json
agentic-researcher --project /path/to/project --json environment prepare \
  --plan environment-plan.json --approve-plan sha256:<digest-from-plan> \
  --actor researcher:me --idempotency-key prepare-reference-environment
agentic-researcher --project /path/to/project environment verify \
  --environment .venv
agentic-researcher --project /path/to/project --json site init \
  --output /path/to/local/site.toml --profile-id local-research \
  --executable python=/path/to/project/.venv/bin/python \
  --allocation-root /path/to/dvc-workspaces \
  --object-remote-root /path/to/dvc-objects --remote-name local-objects \
  --actor researcher:me --preview > site-plan.json
agentic-researcher --project /path/to/project --json site init \
  --plan site-plan.json --approve-plan sha256:<digest-from-plan> \
  --actor researcher:me --idempotency-key create-local-site
agentic-researcher --project /path/to/project \
  --site-config /path/to/local/site.toml site verify
agentic-researcher --project /path/to/project \
  --site-config /path/to/local/site.toml --json data register \
  --source /path/to/input.csv --target data/input.csv --backend dvc \
  --study my-study --dataset observations --dvc-metadata data/input.csv.dvc \
  --origin "Instrument export" --actor researcher:me --preview \
  > data-registration-plan.json
agentic-researcher --project /path/to/project \
  --site-config /path/to/local/site.toml --json data register \
  --plan data-registration-plan.json --approve-plan sha256:<digest-from-plan> \
  --actor researcher:me --idempotency-key register-observations
agentic-researcher --project /path/to/project \
  --site-config /path/to/local/site.toml data materialize \
  --study my-study --dataset observations \
  --actor researcher:me --idempotency-key restore-observations
agentic-researcher --project /path/to/project --json \
  experiment plan --study my-study --experiment my-experiment --source-traces
agentic-researcher --project /path/to/project --site-config /path/to/site.toml \
  run submit --study my-study --experiment my-experiment \
  --actor researcher:me --idempotency-key experiment-001
agentic-researcher --project /path/to/project run status --run <run-uuid>
agentic-researcher --project /path/to/project --site-config /path/to/site.toml \
  run compare --left left-selection.json --right right-selection.json \
  --actor researcher:me --idempotency-key comparison-001
agentic-researcher --project /path/to/project --site-config /path/to/site.toml \
  run reproduce --source source-selection.json --preview \
  --actor researcher:me --idempotency-key reproduction-001
agentic-researcher --project /path/to/project --site-config /path/to/site.toml \
  run reproduce --source source-selection.json \
  --actor researcher:me --idempotency-key reproduction-001
agentic-researcher --project /path/to/project --site-config /path/to/site.toml \
  study synthesize --study-ref study-ref.json \
  --evidence included-selection.json --exclude excluded-selection.json
```

Global options precede the noun and verb. Each comparison input file contains
the exact `selection` object returned by submission and is resolved relative to
the invocation directory. Submission is synchronous: it returns only after
execution, finalization, and verification, and requires a caller-owned
idempotency key. Comparison preview verifies both exact evidence graphs and
payloads without persisting a Comparison; execution creates one immutable
Comparison and two successor manifests. Reproduction requires a successful
exact source selection and a prepared checkout/configuration matching its
recorded Specs, code, inputs, executable, dependencies, Site profile, and
scientific contract. It does not checkout code or rebuild an environment. A
runtime-environment identity change is blocked unless `--allow-environment-change` is
supplied; the change is then recorded and compared rather than presented as an
exact match. Study review requires an exact Study reference plus explicit exact
Run/manifest/finalized-attempt selections; exclusions carry a reason. Its JSON
and human results preserve candidate positive/negative outcomes, missing or
unavailable evidence, and limitations, but do not interpret narrative
predicates, accept claim dispositions, create a `StudySynthesis`, or complete a
Study. Accepted synthesis and the full claim-evidence graph belong to roadmap
milestone 8. DVC is not a base dependency and is not required for help or
backend-independent inspection, validation, status, local comparison, local
reproduction, or local Study review.

Site configuration is bootstrap data rather than scientific configuration.
Selection precedence is explicit `--site-config`, then
`AGENTIC_RESEARCHER_SITE_CONFIG`, then the conventional per-user
`agentic-researcher/site.toml`; an invalid explicit selection never falls back.
See the [production bootstrap guide](docs/production-bootstrap.md) for the strict
v1 Site-profile shape and exact executable-binding requirements.

The most recently completed milestone is
[researcher onboarding and provisioning](docs/implementation_plans/M4_PLAN.md):
safe Project/spec scaffolding, local Site and locked-environment preparation,
local dataset registration/materialization, readiness diagnosis, and literal
checkout-to-first-run acceptance. WP1 has accepted the
[ownership decision](docs/adr/0012-researcher-onboarding-and-provisioning.md)
and [command contracts](docs/onboarding-command-contracts.md). WP2 now provides
the [typed boundary/effect models and recoverable delivery
foundation](docs/onboarding-boundary-models.md). WP3 adds safe Project
initialization and read-only adoption diagnosis and is now implemented:
initialization creates only exact approved starter bytes, journals before the
Project exists, publishes immutable operational provenance, and never invokes
Git or DVC; doctor reports schema, Git, DVC, input, environment, Site, owner,
and execution readiness without repair. See the
[Project onboarding guide](docs/project-onboarding.md). WP4 adds exact locked
Python/uv preparation and read-only verification without Project install hooks,
ambient executable lookup, or fallback resolution; see the
[environment onboarding guide](docs/environment-onboarding.md). WP5 adds exact
local Site/tool binding creation and read-only verification; see the
[Site onboarding guide](docs/site-onboarding.md). WP6 adds exact local
regular-file registration, standalone DVC pointer/local-remote ownership, and
fresh-checkout restoration of reviewed v2 bindings; see the
[data onboarding guide](docs/data-onboarding.md). WP7 installs complete reviewed
Study and Experiment TOML byte-for-byte through exact approved plans, rejects
unresolved templates and stale bindings, and makes the final selected
`project doctor` gate use the production `experiment plan` admission path; see
the [specification onboarding guide](docs/specification-onboarding.md). WP8 now
proves the installed empty-directory first Run and fresh-clone
materialization/reproduction/comparison workflow for both wheel and source
archive installations; see the
[checkout-to-first-Run guide](docs/checkout-to-first-run.md).
The active milestone is
[guided skills](docs/implementation_plans/M5_PLAN.md). Its WP1
[ownership decision](docs/adr/0013-guided-skills-bindings-and-distribution.md)
and [skill package/binding contract](docs/skill-contracts.md) now define the
canonical repository bundle, transport-neutral workflow ownership, initial CLI
JSON bindings, approval stops, compatibility, and later equivalent MCP
selection. WP2 now supplies the repository validator and the first
`plan-experiment-run` package with six read-only public-operation bindings and
disposable installed-CLI scenarios. All eight initial skills now have a
clean-install wheel/source-archive acceptance path; see the [guided-skills
installation and workflow guide](docs/guided-skills.md). MCP interface,
synthesis, publication, schedulers, network remotes, and bounded autonomy
remain later work.

## Design documents

- [The ADR index](docs/adr/README.md) lists the accepted architectural
  decisions.
- [INTENT.md](INTENT.md) summarizes the architecture and feature set.
- [PLAN.md](PLAN.md) defines the implementation milestones and their exit
  criteria.
- [The implementation-plan index](docs/implementation_plans/README.md) expands
  each roadmap milestone into dependency-ordered work packages and evidence.
- [The guided skill contracts](docs/skill-contracts.md) define the first-party
  package, binding, compatibility, and distribution boundaries.

## Development setup

The architecture targets CPython 3.11 through 3.14 and uses `uv` as its sole
repository Python environment and dependency manager. The machine-readable
compatibility declaration is in `pyproject.toml`; the repository requires uv
0.12.23, and Python 3.11 is the reference local environment.

```bash
uv sync --locked
uv run --locked python scripts/generate_schemas.py --check
uv run --locked python scripts/check_skills.py --root skills
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Build and validate both distribution formats in clean environments with:

```bash
uv build --out-dir dist
uv run --locked --no-group dvc-test python scripts/check_distribution.py \
  --project examples/tiny-study --skills-root skills dist/*.whl dist/*.tar.gz
uv run --locked --no-group dvc-test python scripts/check_distribution.py \
  --project examples/tiny-study --onboarding-fixture examples/tiny-study \
  --dvc "$(realpath .venv/bin/dvc)" dist/*.whl dist/*.tar.gz
uv run --locked --no-group dvc-test python scripts/check_markdown_links.py
```

The distribution check installs each artifact into a separate temporary
environment outside the checkout, confirms DVC is absent from the base package,
compares all installed public schemas with the committed set, exercises command
help and JSON Project inspection, and reports artifact SHA-256 values. With
`--skills-root skills`, it also copies the canonical eight-skill bundle into a
disposable root, rejects generated state/secrets/host paths/caches/results or a
duplicate Python package, and runs the bounded JSON workflow against each
installed artifact. The optional onboarding arguments additionally run the
complete empty-directory and fresh-clone workflow through each installed
artifact. See the [guided-skills guide](docs/guided-skills.md) and [test
guide](tests/README.md) for the complete local and native-DVC acceptance
commands.

The committed `uv.lock` records the development environments. DVC is isolated
in the opt-in `dvc-test` dependency group; it is not a base-package dependency.
The MCP SDK remains deferred to its implementation milestone. The DVC adapter
now supports library-level [file materialization and exact artifact
verification](docs/dvc-artifacts.md), alongside repository inspection and Run
planning. It also supports one synchronous DVC-stage Run through the shared
application evidence path, with exact experiment-revision identity and
restart-safe reconciliation. Exact-attempt scalar metric queries and native
parameter/metric comparisons now feed immutable framework Comparisons and
successor evidence manifests. Scientific sequences remain artifact-owned and
are evaluated by the shared validator. An exact caller-authorized execution
manifest can now be protected by a create-once local DVC retention branch and
an immutable, independently reverified receipt. This is not promotion
orchestration or remote durability by itself; M3 now wires it into the public
promotion command with policy and approval checks. There is no MCP transport.

Run the complete clean-clone workflow without mutating the source fixture:

```bash
uv run --locked --group dvc-test pytest tests/e2e/test_tiny_study_dvc.py -v
```

See [the acceptance guide](docs/dvc-acceptance.md) for exact materialization,
execution, inspection, and verification commands and their scope. CI is
configured for base CPython 3.11–3.14 and native DVC endpoint profiles; configuring
that matrix is not evidence that those hosted jobs have passed.

## Source boundaries

- `src/agentic_researcher/domain/` contains backend-independent scientific
  records and lifecycle rules.
- `src/agentic_researcher/application/` coordinates use cases.
- `src/agentic_researcher/ports/` defines capability interfaces.
- `src/agentic_researcher/adapters/` integrates filesystems, DVC, and execution
  backends.
- `src/agentic_researcher/bootstrap.py` binds trusted production roots, owners,
  executables, and application services.
- `src/agentic_researcher/interfaces/` contains thin CLI and MCP surfaces.
- `src/agentic_researcher/validation/` evaluates declared evidence checks.
- `src/agentic_researcher/policy/` enforces approval and resource policy.
- `tests/` contains tests against the installed package.
- `examples/` contains small versioned research fixtures; the tiny study is
  executable through the library-level end-to-end test.
- `schemas/` contains the generated, reviewable implemented public schema set.
- `skills/` is the canonical separate source for researcher-facing workflow
  skills; M5 WP2 implements `plan-experiment-run` as the first validated package.

Generated runtime state belongs under `.research/` and generated root-level
results under `results/`; both are ignored. In the local tiny study,
the original library acceptance path keeps recoverable journals and attempt
work areas in `.research/`. Production composition instead keeps authoritative
operation/lifecycle state under the Project-UID-scoped durable results owner;
attempt work areas remain in `.research/`. `results/records` and
`results/artifacts` hold durable immutable records and content-addressed files.
DVC owns the DVC fixture's tracked input and stage
outputs; its artifact adapter now registers exact-revision references without
duplicating those payloads in the filesystem artifact store. Offline tests make
that ownership boundary executable in disposable Git/DVC repositories.

Human-authored Project configuration starts at root-level `project.toml`, with
Study and Experiment declarations below `research/studies/<study-id>/`.
Editable rationale and synthesis drafts remain in Git. Accepted syntheses,
finalized attempts, and `RunEvidenceManifest` snapshots are immutable generated
evidence owned by the configured durable backend.

JSON round trips preserve the validated meaning of these records. They do not
preserve comments, ordering, whitespace, quoting, or other presentation from
human-authored TOML; lossless TOML editing is deferred to the configuration
layer.

## License

No project license has been selected yet. A `LICENSE` file should be added
before the project is distributed.

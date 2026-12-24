# Agentic SDD: Native Roles and Command Modules

SDD Workflow exposes **one runtime project Skill** (`sdd-workflow`) and organizes
all professional capabilities into **six native Harness Roles** and **fourteen
on-demand Command modules** (authoritatively declared in `contracts/roles.json`,
installed under `.sdd/roles/` and `.sdd/commands/`, with five `implement` guides
under `.sdd/commands/implement/guides/`). For a guided workflow run, see the
[quickstart](../quickstart.md), [Core overview](../overview/core.md), and
[workflow scenarios](../workflows/scenarios.md).

Users express goals through `sdd-workflow` without picking Roles or vertical
Skills. The Workflow Engine orchestrates eight logical stages (`01` Intent →
`02` Analysis & Candidate Design → `03` Spec Production & Independent QA Review →
`04` Human Confirmation & Authorization → `05–07` Autonomous Planning,
Execution, QA Verification & Exit → `08` Independent Human Acceptance), plus
explicit standalone `ALIGN`, `CLEANUP`, and read-only `AUDIT` branches.

## Native Roles and Command Modules

After `sdd-init`, the Harness registers these six native Roles and maps the
fourteen on-demand Command modules exclusively as follows (retired vertical
Skills including `sdd-tasks` are no longer distributed):

| Command (`speckit.*`) | Owning Role | Controlled Modes | Core Responsibility |
| --- | --- | --- | --- |
| `speckit.specify` | `sdd-analyst` | `CLASSIFY`, `AUTHOR` | Read-only 3-dimension intent/type/domain classification (loading `.sdd/contracts/domain-rules.json` on demand); unified spec, prototype, UAT, author self-check, and post-Clarify artifact sync |
| `speckit.align` | `sdd-analyst` | `ALIGN` | Explicit-only domain terminology alignment and `.sdd/memory/domain.md` DSL maintenance |
| `speckit.clarify` | `sdd-analyst` | `CLARIFY` | Read-only Stage 01 targeted clarification (no Feature required) and Clarify-authorized `contract.json` updates under the unified question budget (Engine schedules `speckit.specify(AUTHOR)` for dependent artifact sync) |
| `speckit.research` | `sdd-analyst` | `INVESTIGATE`, `EVALUATE`, `ARCHIVE` | Source grounding (`SYS/SUB/CMP/MOD`), `TECH` evaluation, experiment/demo specs, and QA-backed conclusions |
| `speckit.bug` | `sdd-analyst` | `TRIAGE` | Append `F-###` findings, reproduction evidence, root/escape causes, and fix packages |
| `speckit.refactor` | `sdd-analyst` | `SPECIFY` | Behavior-invariance & target-property dual baselines and refactor work packages |
| `speckit.constitution` | `sdd-architect` | `PROPOSE`, `APPLY` | Candidate governance amendments (`PROPOSE`) and ratified `.sdd/memory/constitution.md` updates (`APPLY`) |
| `speckit.architect` | `sdd-architect` | `PROPOSE`, `APPLY` | Pre-freeze candidate product/system architecture (`PROPOSE`) and ratified `AGENTS.md`/`user-case.md`/`blueprint.md` sync (`APPLY`) |
| `speckit.tasks` | `sdd-planner` | `PLAN`, `REMEDIATE`, `PREREQUISITES` | Sole owner of the typed `tasks.json` DAG (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`) and deduplicated remediation |
| `speckit.implement` | `sdd-implement` | `EXECUTE` | Sole writer of product code, formal tests, isolated experiments/demos, and controlled `tasks.json` status/evidence fields on non-empty Engine assignments (loads matching guides only) |
| `speckit.checklist` | `sdd-qa` | `DESIGN`, `RECORD_REVIEW` | Unchecked QA quality checklists and version-bound QA review conclusions |
| `speckit.analyze` | `sdd-qa` | `SPEC_REVIEW`, `TASK_REVIEW` | Strictly read-only pre-freeze spec review (zero `tasks.json` required) and post-planning coverage audit |
| `speckit.converge` | `sdd-qa` | `VERIFY`, `AUDIT` | Independent deliverable/baseline verification (`VERIFY`) and strictly read-only convergence audit (`AUDIT`) |
| `speckit.cleanup` | `sdd-cleanup` | `PLAN`, `APPLY` | Explicit-only retired tracked asset deletion from a clean Git tree after human confirmation |

## `speckit.align` (`sdd-analyst`)

Invoke `speckit.align` explicitly through `sdd-workflow` or `sdd-analyst`; it
needs no feature or active run. Align serves two purposes on explicit invocation:

1. **Maintain the repository DSL corpus (`.sdd/memory/domain.md`)**: records
   confirmed, cross-feature reusable domain symbols as structured Markdown
   tables covering `ACT-*` (Actors), `ENT-*` (Entities & States), `OP-*`
   (Actions / Operations), `UI-*` (Surfaces & Controls), Constitution
   `SYS/SUB/CMP` boundary references (by ID only, never duplicating
   Constitution prose), and `Deprecated & Disambiguation` mappings. Supports
   both incremental updates after confirmed alignment and an explicit
   bootstrap/sync pass that drafts candidate entries as `DRAFT` for user review.
2. **Output structured DSL alignment contracts**: uses `align-template.md`
   (overridable under `.sdd/templates/overrides/`) to produce a structured
   **Requirement Alignment Contract** (what the user experiences) and/or
   **Solution Alignment Contract** (how components deliver the same `UseCase`),
   with explicit `[NEW: ...]`, `[CONFLICT: ...]`, `[CANDIDATE]`, and
   `[ASSUMPTION]` markers plus `Status: DRAFT | ALIGNED`.

Align is strictly opt-in and isolated: `.sdd/memory/domain.md` is read and
updated **only** during explicit `speckit.align` execution. Ordinary
conversation and other Commands/Roles do not load or update it, avoiding
intrusion on general-domain descriptions elsewhere. Before saving confirmed
changes, Align creates a missing corpus or rereads and merges into a readable
one. If it cannot determine whether the file exists or cannot read an existing
file, it reports the error without writing. Alignment replies stay in the
conversation (no alignment report file is created) and never advance or approve
the delivery workflow. Non-authoritative research snapshots
(`tests/research/*`), draft proposals, and unresolved conflicts do not
become confirmed DSL entries without explicit user confirmation.

To try both structured contracts in a scratch project, give the Harness a
prototype with a **Return for edits** button and a Constitution or architecture
note naming `CMP-REVIEW` (**Review service**) as the owner of the return
reason:

1. Invoke `speckit.align` (`sdd-analyst`) and ask what “send it back” means for
   the applicant. Expect a `DRAFT` **Requirement Alignment Contract** describing
   `ACT-*`, `OP-*`, `UI-*`, `ENT-*`, `As-Is` vs `To-Be`, and `[NEW: ...]`
   markers — not a list of internal modules. Withhold confirmation: no corpus
   entry should be written.
2. Confirm that “send it back” is the team's alias for `OP-RETURN_FOR_EDITS`
   exposed via **Return for edits**. Expect `Status: ALIGNED` and check that
   the structured DSL entries and alias are saved in `.sdd/memory/domain.md`
   while unrelated existing notes remain untouched.
3. In a fresh conversation invoke `speckit.align` (`sdd-analyst`) to discuss how
   the reason reaches the applicant. Expect a **Solution Alignment Contract**
   anchored to the same `UseCase`, reusing the saved DSL IDs and `CMP-REVIEW`,
   tracing boundary flow to the visible result, and separating verified facts
   from `[ASSUMPTION]`. Without a new shared symbol the corpus should not
   change. Neither invocation should create a feature or alignment report.

## `speckit.research` (`sdd-analyst`)

Run `speckit.research` (`INVESTIGATE`, `EVALUATE`, or `ARCHIVE`) via
`sdd-workflow` or `sdd-analyst` whenever you need factual repository grounding
or cross-boundary technical evaluation before updating the constitution,
planning tasks, or changing existing code. It is governed by
`.sdd/memory/constitution.md` (citing ratified principles, evidence gates, and
`SYS/SUB/CMP` IDs by reference without duplicating Constitution prose),
separates research-phase verified facts from downstream implementation/UAT
evidence obligations, and supports **Brownfield**, **Greenfield**, and
**Hybrid** repositories. Research selects one of five templates through
`resolve_template.py` (honoring `.sdd/templates/overrides/`):

- **L1 (`SYS-*`)** — `research-system-template.md`: repository profile,
  observed system mapping, domain data ownership, external API surfaces,
  cross-system sequence diagrams, global verification/coverage gate inventory,
  and constitution drift.
- **L2 (`SUB-*`)** — `research-subsystem-template.md`: component topology,
  cross-subsystem shared data models, sub-to-sub contracts, collaboration
  sequence diagrams, coupling hotspots, and subsystem verification/coverage
  configuration.
- **L3 (`CMP-*`)** — `research-component-template.md`: fourth-level `MOD-*`
  breakdown, component Data Model, Component API Contracts, feature/component
  sequence diagrams, Requirement-to-Code Delta, reusable modules, and component
  test/coverage baselines and blind spots.
- **L4 (`MOD-*`)** — `research-module-template.md`: source-level verified data
  structures, exact module signatures and side effects, call-chain sequence
  diagrams, reusable helpers, guardrails, and observed pre-change test and
  scoped coverage baselines with untested branch blind spots.
- **`TECH`** — `research-tech-template.md`: orthogonal technical evaluation and
  feasibility research against cited Constitution and hard constraints, with
  dated evidence sources, candidate comparison matrix, reversibility/exit cost,
  and a non-authoritative recommendation.

Research snapshots are non-authoritative evidence written to
`tests/research/` for repository, Feature and Refactor scopes. Explore
experiments and their evidence remain in `tests/explore/`. Research never modifies source code, tests, dependencies,
`.sdd/memory/constitution.md`, or frozen feature contracts, and never advances
the workflow.

## `speckit.constitution` (`sdd-architect`)

Prepares candidate proposals (`PROPOSE`, default, strictly read-only) or applies
ratified updates (`APPLY`, requiring a verified human `GOVERNANCE_DECISION`) to
the project **constitution** — the guiding principles, the repository delivery
phase, and the optional repository-wide architecture boundary map that later
phases honor. Its architecture section is intentionally limited to stable
`SYS-*`, `SUB-*`, and `CMP-*` system/subsystem/component responsibilities and
boundaries. Product behavior, interface contracts, compatibility, failures,
interaction sequences, and invariants remain in feature specifications or
explicit design artifacts. In brownfield repositories, production/main source
code and executable project manifests/configurations are the single source of
truth (SSOT) for observed repository state (`main > test`, with tests and
comments serving only as supporting context and prose docs excluded as fact
evidence), and writing is blocked unless in-scope source-code inspection
coverage meets the required threshold (`>= 80%` main source plus `100%`
top-level entrypoints for full runs; `100%` affected main source and boundary
interfaces for incremental runs). For a first adoption, Constitution supplies
the minimum inspection policy. For amendments, ratified constraints also apply.
The workflow schedules `sdd-analyst` (`speckit.research`) with the
`constitution-sync` scenario when evidence is missing or stale:

```text
sdd-workflow: Run constitution-sync SYS full for the repository, then propose constitution updates
```

Research pairs `tests/research/sys-repository.md` with
`tests/research/evidence/sys-repository.json`. Use matching `sub-*` or
`cmp-*` names for a narrower scope. This profile focuses on responsibilities,
enforced constraints and drift. The read-only project script checks the
working tree, including uncommitted edits:

```sh
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/research_evidence.py sys-repository --json
```

A successful command returns a comparison even when `meets_minimum` is false.
Research classifies new paths, retires deleted anchors and rechecks changed
files and their affected callers. Only verified inspections count. Old Markdown
alone cannot establish coverage. Architect (`speckit.constitution`) checks the
scope, record digest, stricter gates and decisive source anchors before
proposing or (after `GOVERNANCE_DECISION`) applying a boundary update. Test
coverage is measured separately.

### Delivery phase

The owner declares one phase when the constitution is created. Specify and
Tasks apply it, Implement follows the resulting tasks, and Analyze reports
mismatches. An absent or unfilled declaration means `ONLINE_MAINTENANCE`.

| Phase | Strategy | Effect |
| --- | --- | --- |
| `OFFLINE_ITERATION` | In-place upgrade | Only the latest version is supported. No legacy compatibility, migration, dual read/write, rollback, parallel deployment or mixed old/new client work is specified or planned. |
| `ONLINE_MAINTENANCE` | Online compatibility | Behavior released at or after the `Compatibility Baseline` stays supported, and historical data is preserved. |

Changing the phase is a MAJOR amendment. When nothing else changes, it needs
the owner's explicit decision (`GOVERNANCE_DECISION`) before `APPLY` but no
`constitution-sync` snapshot.

## `speckit.specify` (`sdd-analyst`)

Classifies intent (`CLASSIFY`, read-only) and emits a concise human-facing
`requirement_summary` (goal, included/excluded scope, constraints, expected
outcome, open items, version basis) so the user completes **Requirement
Confirmation** (`confirm-requirements`) before any specification or prototype is
authored. After confirmation, `AUTHOR` creates or updates the unified internal
structured JSON requirement contract (`contract.json` v2.0, expectation-only
`uat.json` v1.0) for Agent/Engine verification, plus a self-contained `prototype.html`
for human review whenever UI or interaction changes. Analyst writes the business
requirements, delivery obligations (`OBL-###`), and success criteria in `contract.json`
first. Under `prototype`, declare `"applicability": "REQUIRED"` (with `path` and
`anchors[]`) or `"applicability": "NOT_APPLICABLE"` (with concrete `reason` and
no HTML). `contract.json.content_digests` hashes ONLY external sibling artifacts
(`uat.json` and applicable `prototype.html`), never `contract.json` itself.

Determine the design basis for each affected screen before writing HTML.
An existing backend can have a greenfield UI. A new module that shares an
existing application's layout and components has a brownfield UI.

| Target UI | No supplied design | Supplied design (for example, Figma) |
| --- | --- | --- |
| Greenfield | Design from requirements and project guidance. | Follow the intended aspects of the design and extend its patterns to uncovered states. |
| Brownfield | Preserve existing flows and components outside the requested change. | Apply the design to the specified area and retain existing conventions elsewhere. |

For example, a design for an export dialog does not authorize redesigning
the surrounding order list. Clarify material conflicts or inaccessible
required designs before proceeding. Analyst writes a self-contained
`prototype.html` and adds its exact anchors to `contract.json`. The approved HTML
defines the visuals and behavior Implement must reproduce.

For a feature that preserves the UI and interactions, set
`"applicability": "NOT_APPLICABLE"` with a specific `"reason"` and omit the
prototype HTML. Never infer an exemption from a missing file.

Analyst writes expectation-only `uat.json` last when applicable. Every UAT
captures expectations and references requirements. Use exact prototype anchors
for scenarios exercising the UI contract and `["N/A"]` for all others, including
non-UI scenarios within a mixed feature. Analyst does not execute acceptance or
record evidence.

`speckit.specify` may also maintain `checklists/requirements.md`, the built-in
author self-check checklist that `speckit.specify` creates and
`speckit.clarify` re-evaluates. That lifecycle is separate from independent QA
review checklists generated by `sdd-qa` (`speckit.checklist`).

## `speckit.clarify` (`sdd-analyst`)

Asks up to five targeted questions about underspecified areas of a draft goal or
specification and encodes the confirmed answers into editable draft artifacts
(`contract.json`, and `prototype.html` / `uat.json` as applicable). Never mutates
frozen revisions.

Clarifying before task planning keeps implementation choices from masking
requirement gaps. If `sdd-qa` (`speckit.analyze`) later surfaces contract gaps,
the workflow routes back to `speckit.clarify` or `speckit.specify`.

When `checklists/requirements.md` exists, `speckit.clarify` may update its
evaluated state as part of tightening the spec. This exception applies only to
the built-in requirements checklist, not to independent QA review checklists.

## `speckit.checklist` (`sdd-qa`)

Generates an independent QA requirements-quality checklist (`DESIGN`, unchecked
items only) and records version-bound QA review conclusions (`RECORD_REVIEW`)
after `speckit.analyze(SPEC_REVIEW)`.

Custom checklists generated by this command are QA-owned requirements-quality
review artifacts. `sdd-implement` must never modify them or self-approve them.
In a custom checklist, `[x]` means QA determined the requirements-quality
criterion is satisfied based on verified evidence; it does not mean
implementation work is complete.

## `speckit.tasks` (`sdd-planner`)

Owned exclusively by `sdd-planner` (modes `PLAN`, `REMEDIATE`,
`PREREQUISITES`). Reads only the frozen specification (`contract.json`), applicable
`prototype.html`, `uat.json`, and project constitution/governance references (plus
non-authoritative research evidence citations under
`research_evidence[].planning_citation`). It does not inspect the source tree, an existing
`plan.md`, or other technical design artifacts.

The command writes `tasks.json` (conforming to `contracts/tasks.schema.json` v1.0)
via controlled atomic updates (`sdd core update` / `contract_check.py update-artifact`)
as dependency-ordered work packages that are independently deliverable and expressed
at the requirement level. Coverage totals are derived programmatically rather than
duplicated in a manual table. A package states the intended outcome and the source
contract references it fulfills; it does not select a stack, architecture, framework,
file, module, directory, or implementation path.

Planner guarantees that at least one package maps to every:

- `FR-*` functional requirement
- `SC-*` success criterion
- prototype `data-spec-ref` (when applicable)
- `UAT-*` acceptance scenario (when applicable)

Engineering obligations use five typed tasks (`FEATURE`, `BUGFIX`,
`RESEARCH`, `DEMO`, `REFACTOR`; retired `BUILD` is rejected and never
defaulted to `FEATURE`). Verification is mandatory: each task's `done_when`
names the automated tests that must pass from the project's standard test entry
without an Agent session, and `verification_coverage[]` lists every
objective condition with its layer (`UNIT`, `INTEGRATION`, `DELIVERABLE`) and
responsible task. Subjective judgments stay reserved for human acceptance (`HUMAN`).
Planner never generates `UAT` execution packages.

When the frozen contract contains a conflict or cannot supply one of those
mappings, Planner blocks (`BLOCKED`) or requests clarification
(`NEEDS_CLARIFICATION`). It does not invent a requirement, prototype reference,
UAT case, or technical design.

## `speckit.analyze` (`sdd-qa`)

Owned by context-isolated `sdd-qa`. Performs a **strictly read-only** (zero file
writes) consistency and quality analysis in two modes:

- **`SPEC_REVIEW`**: pre-freeze review across `contract.json`, applicable
  `prototype.html`, `uat.json`, and specialist work packages (`tasks.json` is
  **not** required). Independently identifies applicable vertical domains and
  cross-domain rules from `.sdd/contracts/domain-rules.json` (never passively
  adopting Author's self-declared denominator), flags omitted domains or
  unjustified exemptions, and emits a digest- and `rules_version`-bound
  `qa_coverage_report` checked deterministically by Engine `validate_qa_coverage`.
- **`TASK_REVIEW`**: post-planning audit of obligation traceability, task
  dependencies, gaps, and verification layers across `tasks.json` and frozen
  contracts.

Reports `PASS`, `ISSUES_FOUND`, `CRITICAL_ISSUES`, `NEEDS_CLARIFICATION`, or
`BLOCKED` (with `defect_source: "PLANNING" | "SPEC" | "ARCHITECTURE"` for
routing by the Workflow Engine). Never edits files or asks humans for
in-loop remediation approval.

## `speckit.implement` (`sdd-implement`)

Owned exclusively by `sdd-implement` (`EXECUTE`). Executes ONLY explicitly
assigned, non-empty typed tasks computed by the Workflow Engine from verified
human authorization. Never self-selects tasks, never executes on an empty
assignment, and loads ONLY the matching `.sdd/commands/implement/guides/<type>.md`
file(s) for `assigned_tasks`.

Makes the technical decisions Planner intentionally leaves open, including the
stack, architecture, libraries, file structure, interfaces, and implementation
paths. It reads assigned tasks and referenced contract/UAT entries by ID via
`sdd core read` / `contract_check.py read-artifact`, executes them in dependency
order, updates only `status`/`verified_evidence_refs`/`research_conclusion`/
`research_evidence[].verified_citation` via controlled atomic updates, and owns
the automated tests: it writes them first, wires them into the project's standard
test entry, and makes them run without an Agent session.

Before executing tasks, it reads checklist checkbox state strictly read-only.
Self-check outputs are written only under `evidence/implement/` (never under
`evidence/qa/` or `evidence/analyst/`).

A work package is complete only when its covering tests were discovered and
passed on the current build from the standard test entry. The native test
output is the record, and Implementer leaves expectation-only `uat.json`
and frozen `contract.json` byte-for-byte unchanged. Do not use implementation
discoveries to silently rewrite the frozen contract.

## `speckit.converge` (`sdd-qa`)

Owned by context-isolated `sdd-qa` in two modes:

- **`VERIFY`**: independent deliverable/baseline verification writing isolated
  QA verification evidence ONLY under `evidence/qa/` (never editing code,
  tests, specs, or `tasks.json`).
- **`AUDIT`**: strictly read-only convergence audit and pre-task gap inventory
  (zero file writes).

When gaps remain, `AUDIT` emits a structured `REMEDIATION_SPEC_READY` payload
classifying each item with `recommended_task_type` (`FEATURE`, `BUGFIX`,
`RESEARCH`, `DEMO`, or `REFACTOR`). `sdd-planner` (`speckit.tasks` mode
`REMEDIATE`) deduplicates those items against existing tasks before creating new
typed tasks (preserving prior history and IDs).

Verification is audited per objective condition. Converge treats a missing case
at the required layer, a missing boundary or side-effect assertion, an
Agent-dependent test, a test the standard entry did not discover or that was
skipped, a failed or stale result, and a failed deliverable check as remaining
work. It never proposes a new `[UAT]` task; valid results are reused, and only
affected layers and their downstream results are rechecked.

The possible `AUDIT` outcomes are:

- `REMEDIATION_SPEC_READY`: structured remediation items were emitted with
  `recommended_task_type` for `speckit.tasks(REMEDIATE)` deduplication and
  subsequent `speckit.implement` execution.
- `CONVERGED`: implementation satisfies the frozen contract, Constitution
  authority, and task outcomes; proceed to review or human acceptance without
  another implementation pass.
- `CONTRACT_CONFLICT` / `SCOPE_EXPANSION_REQUIRED` / `BLOCKED`: stop and route
  back to the owning specification or decision authority.

## `speckit.cleanup` (`sdd-cleanup`)

Explicit-only (`explicit_only: true`) via `sdd-workflow` on direct user
cleanup requests; never triggered automatically. Split into two separate
invocations:

- **`PLAN`** (strictly read-only): audits clean Git baseline, delivery phase,
  and protected paths to build a concrete deletion plan (`PLAN_READY`,
  `NOTHING_TO_CLEAN`, or `BLOCKED`).
- **`APPLY`** (requires verified human `CLEANUP_CONFIRMATION` and unchanged
  `base_commit` / `planned_paths`): deletes only tracked, wholly retired items
  inside `planned_paths` after re-verification (`CLEAN`, `PLAN_DRIFTED`, or
  `BLOCKED`).

Cleanup starts only from a clean Git state with a committed `HEAD`, so every
deletion stays recoverable from Git history. It reads only the constitution's
delivery phase (`OFFLINE_ITERATION` / `ONLINE_MAINTENANCE`). It scans other
project memory but never reads or changes `.sdd/memory/domain.md`: deprecated
aliases there are intentional, not residue.

The read-only project script reports the precondition, the effective phase,
broken Markdown links and remaining references to retired tokens:

```sh
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/cleanup_check.py --json --retired specs/003-legacy-import
```

The result is `CLEAN` only when no unexpected change, broken link or
retired reference remains and the project's regression checks pass;
otherwise it is `BLOCKED` with the exact residue.

### Migrating previously recorded Research

The stable asset roots are `tests/research/` and `tests/explore/`. For existing
project snapshots, migrate only known Research-owned files from the old
`.sdd/memory/research/`, `.sdd/memory/engineering/`, Feature `research/`, and
Refactor `research/` directories, using their stable subject and recorded scope.
Preserve bytes, dates and IDs; keep a distinct scope-qualified slug if names
collide, never overwrite. Copy and verify byte hashes before updating
references in their owning non-frozen artifacts; keep the old asset until all
existing references have been reconciled and the owner approves deletion. Do not
modify immutable contracts or previously approved evidence/decision records to
change a hash. If immutable references cannot be retained or verified, stop the
migration for those assets and report the exact conflict; do not claim a new
proof. New research and discovery use the two asset roots only. Core installs and
upgrades never delete user-owned historical evidence.

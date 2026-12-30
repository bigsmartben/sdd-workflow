# Agentic SDD: Logical Roles and Command Modules

SDD Workflow exposes **one shared runtime project Skill** (`sdd-workflow` at
`.agents/skills/sdd-workflow/SKILL.md`) and organizes all professional
capabilities into **five logical Roles** and **nine on-demand Command modules**
(sole authoritative registry declared in `contracts/roles.json` v2.0, installed
under `.sdd/roles/` and `.sdd/commands/`, with five `implement` guides under
`.sdd/commands/implement/guides/`). For a guided workflow run, see the
[quickstart](../quickstart.md), [Core overview](../overview/core.md), and
[workflow scenarios](../workflows/scenarios.md).

Users express goals through `sdd-workflow` without picking Roles or vertical
Skills. The Workflow Engine orchestrates eight logical stages (`01` Intent →
`02` Analysis & Candidate Design → `03` Spec Production & Independent QA Review →
`04` Human Confirmation & Authorization → `05–07` Autonomous Planning,
Execution, QA Verification & Exit → `08` Independent Human Acceptance), plus
explicit standalone `CLEANUP` and read-only `AUDIT` branches.

## Logical Roles and Command Modules

SDD defines the five logical Roles, their permission ceilings, and independent
QA isolation; the active Harness chooses how each Role executes (current
context, separate session, or subagent) and maps the nine on-demand Command
modules exclusively as follows:

| Command (`sdd.*`) | Owning Role | Controlled Modes | Core Responsibility |
| --- | --- | --- | --- |
| `sdd.specify` | `sdd-analyst` | `CLASSIFY`, `CLARIFY`, `AUTHOR` | Read-only 3-dimension intent/type/domain classification anchored to `SYS/SUB/CMP` boundaries (loading `.sdd/contracts/domain-rules.json` on demand); targeted clarification updating draft artifacts atomically in one pass; unified `contract.json`, `prototype.html`, and `uat.json` authoring |
| `sdd.govern` | `sdd-architect` | `PROPOSE`, `APPLY` | Candidate governance and architecture proposals (`PROPOSE`) and ratified `.sdd/governance.json` updates (`APPLY` after `GOVERNANCE_DECISION`) |
| `sdd.research` | `sdd-architect` | `INVESTIGATE`, `EVALUATE` | Parameterized JSON research/experiment packages (`tests/research/<slug>.json`, `tests/explore/<EXP-###>-<slug>/package.json`) covering `SYS/SUB/CMP/MOD/TECH`, and QA-backed conclusions archived directly into `package.json` |
| `sdd.bug` | `sdd-architect` | `TRIAGE` | Structured `bugs/<id>/bug-package.json` (`F-###` findings, reproduction evidence, root/escape causes, and `FIX` vs `CHANGE_REQUEST` separation) |
| `sdd.refactor` | `sdd-architect` | `SPECIFY`, `CLEANUP_PLAN` | Behavior-invariance & target-property dual baselines (`refactors/<REF-###>/<vN>/work-package.json`) and explicit read-only cleanup plans (`CLEANUP_PLAN`) |
| `sdd.tasks` | `sdd-planner` | `PLAN`, `REMEDIATE`, `PREREQUISITES` | Sole owner of the typed `tasks.json` DAG (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`) anchored to `SYS/SUB/CMP` boundaries and deduplicated remediation |
| `sdd.implement` | `sdd-implementer` | `EXECUTE`, `CLEANUP_APPLY` | Sole writer of product code, formal tests, isolated experiments/demos, confirmed retired-asset deletion (`CLEANUP_APPLY`), and controlled `tasks.json` status/evidence fields on non-empty Engine assignments (loads matching guides only) |
| `sdd.analyze` | `sdd-qa` | `SPEC_REVIEW`, `TASK_REVIEW` | Strictly read-only pre-freeze spec/package review (zero `tasks.json` required) emitting structured `qa_coverage_report`, and post-planning coverage/boundary audit |
| `sdd.converge` | `sdd-qa` | `VERIFY`, `AUDIT` | Unified independent deliverable/baseline verification writing only `evidence/qa/EVD-###.json` (`VERIFY`), and strictly zero-write convergence audit (`AUDIT`) |

## `sdd.research` (`sdd-architect`)

Run `sdd.research` (`INVESTIGATE` or `EVALUATE`) via `sdd-workflow` or
`sdd-architect` whenever you need factual repository grounding or cross-boundary
technical evaluation before updating governance, planning tasks, or changing
existing code. It is governed by `.sdd/governance.json` (citing ratified
principles, evidence gates, and `SYS/SUB/CMP` IDs by reference), separates
research-phase verified facts from downstream implementation/UAT evidence
obligations, and supports **Brownfield**, **Greenfield**, and **Hybrid**
repositories. Research uses the parameterized JSON template
`templates/research-template.json` (and `templates/explore-template.json` for
isolated experiments) keyed by `level: SYS | SUB | CMP | MOD | TECH`:

- **L1 (`SYS`)**: repository profile, observed system mapping, domain data
  ownership, external API surfaces, global verification gates, and governance
  drift.
- **L2 (`SUB`)**: component topology, cross-subsystem data models, sub-to-sub
  contracts, coupling hotspots, and subsystem verification baselines.
- **L3 (`CMP`)**: fourth-level `MOD-*` breakdown, component data/API contracts,
  requirement-to-code delta, reusable modules, and component test baselines.
- **L4 (`MOD`)**: source-level structures, exact signatures and side effects,
  reusable helpers, guardrails, and observed pre-change test baselines.
- **`TECH`**: orthogonal technical evaluation and feasibility research against
  cited governance constraints, dated evidence sources, candidate comparison
  matrix, reversibility/exit cost, and non-authoritative recommendation.

Research snapshots are non-authoritative JSON artifacts written to
`tests/research/<slug>.json`. Explore experiments and their archived evaluations
live directly in `tests/explore/<EXP-###>-<slug>/package.json`. Research never
modifies source code, tests, dependencies, `.sdd/governance.json`, or frozen
feature contracts, and never advances the workflow.

## `sdd.govern` (`sdd-architect`)

Prepares candidate proposals (`PROPOSE`, default, strictly read-only) or applies
ratified updates (`APPLY`, requiring a verified human `GOVERNANCE_DECISION`) to
`.sdd/governance.json` — consolidating
guiding principles, the repository delivery phase, and the repository-wide
`SYS-*` / `SUB-*` / `CMP-*` architecture boundary map that later phases honor.
Product behavior, interface contracts, compatibility, failures, interaction
sequences, and invariants remain in feature `contract.json` or explicit design
artifacts. In brownfield repositories, production/main source code and executable
project manifests/configurations are the single source of truth (SSOT) for
observed repository state (`main > test`, with tests and comments serving only
as supporting context and prose docs excluded as fact evidence), and writing is
blocked unless in-scope source-code inspection coverage meets the required
threshold (`>= 80%` main source plus `100%` top-level entrypoints for full runs;
`100%` affected main source and boundary interfaces for incremental runs).

Research pairs `tests/research/sys-repository.json` with
`tests/research/evidence/sys-repository.json`. Use matching `sub-*` or
`cmp-*` names for a narrower scope. Check working-tree coverage with:

```sh
uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/research_evidence.py sys-repository --json
```

`sdd.govern` verifies the scope, record digest, stricter gates, and decisive
source anchors before proposing or (after `GOVERNANCE_DECISION`) applying a
boundary update. Test coverage is measured separately.

### Governance admission

Inspect the project from its root with
`python .sdd/scripts/python/contract_check.py check-engineering-governance --json`.
The result includes `status`, `reasons`, `next_action`, `usable`, `fingerprint`,
and decision references. `valid` describes the requested check. Use
`--require-ratified` for downstream admission and check `usable` before
applying constraints.

| Status | Action |
| --- | --- |
| `MISSING` | Initialize a new project with `sdd-init`. If there is approval history, restore the original charter and verify the records. |
| `UNRATIFIED` | Classify, clarify and inspect evidence. The workflow proposes the initial charter before specifications, planning, delivery or acceptance. |
| `RATIFIED` | Use the approved phase, obligations and constraints. Delivery and acceptance still need their own authorization. |
| `INVALID` | Repair the indicated field or restore the matching charter and decisions. Recheck before resuming the saved run. |

A seed's phase, baseline and version are examples. The initial review
shows the candidate policy and supports approval, revision, deferral and
rejection. Only approval records a `GOVERNANCE_DECISION`. The Engine binds
the candidate digest, target version and pre-change fingerprint. The
`sdd.govern` APPLY request carries the approved proposal and decision path.
`core update` checks both before writing. Core derives `ratified_at` from
the first approval, appends to `approved_decisions` and binds the phase
to the latest full-policy decision. Hashing excludes those generated
fields and `updated_at`. Subsequent amendments retain the first date.

After revalidation the original goal continues, or a governance-only run
ends. A pending request remains recoverable after a missing decision is
restored. A different approved baseline requires upstream reauthorization.
Neither the status nor the policy is copied into `AGENTS.md`.

### Delivery phase

The owner declares one phase in `.sdd/governance.json`. Specify and Tasks
apply it, Implement follows the resulting tasks, and Analyze reports
mismatches. No phase applies before ratification.

| Phase | Strategy | Effect |
| --- | --- | --- |
| `OFFLINE_ITERATION` | In-place upgrade | Only the latest version is supported. No legacy compatibility, migration, dual read/write, rollback, parallel deployment or mixed old/new client work is specified or planned. |
| `ONLINE_MAINTENANCE` | Online compatibility | Behavior released at or after the `Compatibility Baseline` stays supported, and historical data is preserved. |

Changing the phase is a MAJOR amendment. When nothing else changes, it needs
the owner's explicit decision (`GOVERNANCE_DECISION`) before `APPLY` but no
`constitution-sync` snapshot.

## `sdd.specify` (`sdd-analyst`)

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

Analyst writes expectation-only `uat.json` last when applicable. Every UAT
captures expectations and references requirements. Use exact prototype anchors
for scenarios exercising the UI contract and `["N/A"]` for all others, including
non-UI scenarios within a mixed feature. Analyst does not execute acceptance or
record evidence.

In **`CLARIFY`** mode (absorbed into `sdd.specify`), Analyst asks up to five
targeted questions about underspecified areas of a draft goal or specification
and atomically updates editable draft artifacts (`contract.json`,
`prototype.html`, `uat.json`, and external `content_digests`) in one pass
without mutating frozen revisions or requiring a separate sync step.

## `sdd.tasks` (`sdd-planner`)

Owned exclusively by `sdd-planner` (modes `PLAN`, `REMEDIATE`,
`PREREQUISITES`). Reads the frozen specification (`contract.json`), applicable
`prototype.html`, `uat.json`, project constitution/architecture governance
(`SYS/SUB/CMP` boundaries), and read-only repository implementation/test paths
to anchor work packages to existing module boundaries and plan in-place
evolution or consolidation rather than parallel duplicate structures (plus
non-authoritative research evidence citations under
`research_evidence[].planning_citation`).

The command writes `tasks.json` (conforming to `contracts/tasks.schema.json` v1.0)
via controlled atomic updates (`sdd core update` / `contract_check.py update-artifact`)
as dependency-ordered work packages (`PLAN` returns `ALREADY_SATISFIED` when verified
current-build evidence already covers all authorized obligations). Coverage totals are derived programmatically rather than
duplicated in a manual table. A package anchors to `SYS/SUB/CMP` ownership boundaries,
states the intended outcome and the source contract references it fulfills, and
leaves code-level implementation mechanics to `sdd-implementer`.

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

## `sdd.analyze` (`sdd-qa`)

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

## `sdd.implement` (`sdd-implementer`)

Owned exclusively by `sdd-implementer` (`EXECUTE`). Executes ONLY explicitly
assigned, non-empty typed tasks computed by the Workflow Engine from verified
human authorization. Never self-selects tasks, never executes on an empty
assignment, and loads ONLY the matching `.sdd/commands/implement/guides/<type>.md`
file(s) for `assigned_tasks`.

Makes code-level implementation choices within ratified `SYS/SUB/CMP` boundaries
and approved governance baselines, escalating high-impact or irreversible
architecture, cross-boundary, or new external-dependency decisions via
`NEEDS_DECISION` or `SCOPE_EXCEEDED` rather than deciding them unilaterally. It reads assigned tasks and referenced contract/UAT entries by ID via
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

## `sdd.converge` (`sdd-qa`)

Owned by context-isolated `sdd-qa` in two modes:

- **`VERIFY`**: unified independent deliverable/baseline verification and
  convergence evaluation, writing isolated QA verification evidence ONLY under
  `evidence/qa/` (never editing code, tests, specs, or `tasks.json`) and emitting
  `CONVERGED` / `DELIVERABLE_READY` / `REFACTOR_VERIFIED` / `PHASE_COMPLETED` or
  structured `REMEDIATION_SPEC_READY` items when gaps remain.
- **`AUDIT`**: strictly read-only standalone convergence audit (zero file writes).

When gaps remain, `VERIFY` or `AUDIT` emits a structured `REMEDIATION_SPEC_READY` payload
classifying each item with `recommended_task_type` (`FEATURE`, `BUGFIX`,
`RESEARCH`, `DEMO`, or `REFACTOR`). `sdd-planner` (`sdd.tasks` mode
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
  `recommended_task_type` for `sdd.tasks(REMEDIATE)` deduplication and
  subsequent `sdd.implement` execution.
- `CONVERGED`: implementation satisfies the frozen contract, Constitution
  authority, and task outcomes; proceed to review or human acceptance without
  another implementation pass.
- `CONTRACT_CONFLICT` / `SCOPE_EXPANSION_REQUIRED` / `BLOCKED`: stop and route
  back to the owning specification or decision authority.

## `sdd.refactor(CLEANUP_PLAN)` & `sdd.implement(CLEANUP_APPLY)`

Explicit-only cleanup split cleanly across Architect and Implementer (retired
`sdd-cleanup` / `sdd.cleanup` are removed):

- **`CLEANUP_PLAN`** (`sdd-architect`, strictly read-only): audits clean Git
  baseline, delivery phase, and protected paths to emit a JSON cleanup plan
  (`PLAN_READY`, `NOTHING_TO_CLEAN`, or `BLOCKED`).
- **`CLEANUP_APPLY`** (`sdd-implementer`, requires verified human
  `CLEANUP_CONFIRMATION` persisted by Engine and unchanged `base_commit` /
  `planned_paths`): deletes only tracked, wholly retired items inside
  `planned_paths` after deterministic drift verification (`CLEAN`,
  `PLAN_DRIFTED`, or `BLOCKED`).

Cleanup starts only from a clean Git state with a committed `HEAD`, so every
deletion stays recoverable from Git history. It reads the constitution's
delivery phase (`OFFLINE_ITERATION` / `ONLINE_MAINTENANCE`) and scans project
references before deleting tracked retired assets.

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

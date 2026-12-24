---
description: Independent read-only QA review of draft specifications (SPEC_REVIEW, no tasks.json required) and post-planning task coverage and traceability (TASK_REVIEW).
script: scripts/python/check_prerequisites.py --json --require-spec --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Role, Modes & Goal

Owned exclusively by independent Role `sdd-qa` (context-isolated from `sdd-analyst` and `sdd-implementer`). Executes strictly read-only in one of two explicit modes:

- **`SPEC_REVIEW` (pre-freeze, zero `tasks.json` required)**:
  - Audits draft `contract.json` (v2.0), applicable `prototype.html`, expectation-only `uat.json` (v1.0), refactor/bug/research packages, and candidate Architect constraints for ambiguity, completeness, measurability, testability, confirmed scope & delivery obligation coverage, independent vertical-domain and cross-domain rule coverage (loading `.sdd/contracts/domain-rules.json` on demand via `read-artifact`), and verification design before human review and freeze or specialist work-package authorization.
  - **Independent QA coverage rule**: Independently identify applicable vertical domains and cross-domain rules from the original user intent, confirmed requirements, and repository/package evidence — NEVER passively adopt Author's self-declared domain list as the denominator. Explicitly flag any entire domain omitted by Author (`OMITTED_DOMAIN_DETECTED`), reject unjustified or placeholder exemptions (`NOT_APPLICABLE` requires concrete basis AND `qa_approved_exemption: true`), keep disputed items in the denominator, deduplicate shared check IDs globally while tracking every applicable domain independently, and require 100% coverage in EVERY required dimension (`confirmed_scope`, `delivery_obligations`, each applicable `DOM-*`, `cross_domain`, `acceptance_mapping`) with zero unresolved critical open items or conflicts (never mask a failing dimension behind a global average).
  - Emit a structured `qa_coverage_report` bound to live `target_digest`, `target_revision`, `rules_version`, and `confirmed_gate_id` (when applicable), with separate non-blocking lists for `optional_gaps`, `deferred_items`, `unauthorized_obligations`, and `conditional_obligations`.
  - Does **not** require `tasks.json` and never turns non-Feature work packages into Feature contracts. Pure governance or architecture proposal reviews may run without a Feature `contract.json`. For specialist packages, verify type-specific essentials: Research/Demo (question, falsification/verification criteria, environment/data isolation, mock boundaries, runnable entry), Refactor (explicit included/excluded paths, dual baselines, per-type targets for `COMPOSITE`, stop/recovery conditions), Bug (reproduction evidence, `F-###` boundary, regression criteria, and strict separation of `SPEC_CONFORMING` requirement changes from `FIX` scope).
- **`TASK_REVIEW` (post-planning, requires `tasks.json`)**:
  - Audits complete traceability, dependency validity, task-type discipline, obligation coverage, authorized-scope boundaries (distinguishing `refs` vs read-only `context_refs` and `NEGATIVE_GUARD` checks; explicit exclusions always win), active vertical-domain and cross-domain rules (`independent_domains`), research prerequisite truth, and verification layers across `contract.json`, `prototype.html`, `uat.json`, and `tasks.json` (or non-Feature work packages and `tasks.json`) produced by `__SDD_COMMAND_TASKS__` (`sdd-planner`).
  - Bind the review output to the pre-QA snapshot (`reviewed_tasks_planning_digest`, `reviewed_tasks_revision`, `rules_version`). Any planning-field edit during review invalidates the review (`STALE_QA_TASK_REVIEW`); execution-only `status`/`verified_evidence_refs` updates do not.
  - **Strict severity/outcome consistency**: `PASS` permits zero unresolved blocking/`HIGH`/`CRITICAL` findings; `ISSUES_FOUND` permits **only** non-blocking `LOW`/`MEDIUM` findings with explicit `severity`. Any missing required condition, unauthorized composite task, version mismatch, or unresolved `HIGH`/`CRITICAL` finding MUST return `CRITICAL_ISSUES` with `defect_source` (`PLANNING`, `SPEC`, or `ARCHITECTURE`). When returning `NEEDS_CLARIFICATION`, include concrete `question`, `affected_scope`, `decision_impact`, and `known_facts`.

## Operating Constraints

**STRICTLY READ-ONLY**: Do **not** modify any files (including checklists, specs, tasks, code, or tests). Output a structured analysis report and domain result (`PASS`, `ISSUES_FOUND`, `CRITICAL_ISSUES`, `NEEDS_CLARIFICATION`, or `BLOCKED`). Recording version-bound checklist pass/fail status belongs to `__SDD_COMMAND_CHECKLIST__` (`RECORD_REVIEW`). Never ask humans to approve remediation or emit routing directives.
`.sdd/memory/domain.md` belongs exclusively to `__SDD_COMMAND_ALIGN__`. Never read, modify, or delete it.

Supports Feature contracts as well as non-Feature contexts via
`--refactor-package <path>`, `--explore-dir <tests/explore/EXP-###-slug>`, or
`--bug-package <bugs/<id>/bug-package.json>` passed to `{SCRIPT}` (add `--require-tasks` in `TASK_REVIEW`). Non-Feature
checks never touch `.sdd/feature.json` and enforce strict `Refs` vs `Depends`
separation (`UAT-###`/`F-###`/findings belong in `Refs:`, never `Depends:`),
sole `sdd-planner` (`__SDD_COMMAND_TASKS__`) graph ownership (no `__SDD_COMMAND_CONVERGE__` writes), zero new `[UAT]`
tasks, and experiment isolation (`tests/explore/`, `ci_discovery: excluded`,
zero reverse imports).

**Constitution Authority**: The project constitution (`.sdd/memory/constitution.md`)
is **non-negotiable** within this analysis scope. Constitution conflicts are
automatically CRITICAL. Never dilute, reinterpret, or silently ignore a principle.

## Execution Steps

### 1. Initialize Analysis Context (Branch by Mode)

- **Minimal Context & Non-Crawling Guard**: Load ONLY the explicit target artifacts referenced in `$ARGUMENTS` (or returned by `{SCRIPT}`), matched domain entries from `.sdd/contracts/domain-rules.json` via `sdd core read --kind domain-rules` or `contract_check.py read-artifact --kind domain-rules`, affected code/tests when reviewing a bug/refactor package, and `.sdd/memory/constitution.md` (if non-template).
  - **Never** inspect `.sdd/scripts/`, `.sdd/workflows/runs/`, `.sdd/contracts/roles.json`, `.sdd/memory/domain.md`, or run recursive `find`/`grep` over `.sdd/`. If `{SCRIPT}` fails on an explicit non-Feature artifact path (such as a lightweight bug findings file without `bug-package.json`), audit the explicit artifact paths supplied in `$ARGUMENTS` directly rather than debugging script internals.

Run `{SCRIPT}` once from repo root (with matching non-Feature context flags when applicable; add `--require-tasks` **only** in `TASK_REVIEW`; skip if explicit non-Feature target paths are already supplied in `$ARGUMENTS`) and parse JSON paths:

- **`SPEC_REVIEW` mode**: inspect the target artifact(s) referenced in `$ARGUMENTS` — Feature draft (`contract.json`, applicable `prototype.html`, `uat.json`), candidate Architect/Constitution proposal, `refactors/<REF-###>/<vN>/work-package.json`, `bugs/<BUG-id>/bug-package.json`, or `tests/explore/<EXP-###>-<slug>/`. Do **not** abort when `tasks.json` (or a Feature `contract.json` for non-Feature/governance reviews) is absent.
- **`TASK_REVIEW` mode**: require `TASKS` (`tasks.json`) alongside the governing contract/package. If `tasks.json` or the governing contract/package is missing, return `BLOCKED` listing the exact missing prerequisite paths.
- For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

### 2. Load Artifacts (Progressive Disclosure)

Load only the minimal necessary context from each artifact (prefer `sdd core read` / `contract_check.py read-artifact` when inspecting scoped subsets by ID, plus deterministic `contract_check.py validate-contract` / `check-tasks` outputs):

**From `contract.json` (v2.0):**

- `summary`, `domain_rules_version`, `scope_items`, `delivery_obligations`, `domain_assessments`, `cross_domain_conditions`, and `open_decisions`
- `requirements[]` (`FR-*`) and `success_criteria[]` (`SC-*`)
- `stories[]`, `entities[]`, `edge_cases[]`, `clarifications[]`
- `prototype` applicability, `reason`, `anchors[]`, and external-only `content_digests`. Flag `NOT_APPLICABLE` with any UI
  change, stale links or anchors, or self-referential digest as a contract conflict. For a valid exemption
  skip HTML and anchor coverage. Require requirement refs for every UAT and
  exact anchors for UI contract scenarios. Only other scenarios may use
  `[]` for prototype refs. Exclude empty arrays from anchor counts.

**From `prototype.html` (REQUIRED only):**

- Every `data-spec-ref`
- Visible layout, component/state behavior, interaction order, and responsive
  contract

**From `uat.json` (v1.0):**

- Every `UAT-*` in `scenarios[]`
- Preconditions, ordered actions, expected result, pass criteria, requirement references,
  and prototype references (verify zero execution/signoff fields appear in `uat.json`)

**From `tasks.json` (v1.0):**

- `tasks[]` `task_id`, `task_type` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`), `mode` (research only), `refs`, `depends`, `done_when`, `status`, `verified_evidence_refs`, `phases[]`, `verification_coverage[]`, and `research_evidence[]` (confirm zero forbidden runtime fields and zero retired `BUILD` or new `UAT` tasks)

**From constitution:**

- Load `.sdd/memory/constitution.md` for principle validation, including
  `## Verification Obligations` (template defaults apply if absent).

### 3. Build Semantic Models

Create internal representations (do not include raw artifacts in output):

- **Requirements inventory**: Record every `FR-*` and `SC-*` by its stable ID.
  Do not discard post-launch or business-facing success criteria; Task must map
  each to observable work or measurement-readiness without weakening it.
- **User story/action inventory**: Discrete user actions with acceptance criteria
- **Prototype-anchor inventory**: Every unique `data-spec-ref` and source
  location
- **UAT inventory**: Every `UAT-*`, its expected result, source references, and
  applicable prototype references
- **Task coverage mapping**: Use explicit IDs and anchors, never keyword
  inference, to map tasks to source obligations
- **Task-shape mapping**: Exactly one valid type per task (`[FEATURE]`,
  `[BUGFIX]`, `[RESEARCH]`, `[DEMO]`, `[REFACTOR]`); flag missing type,
  unknown type, or retired `[BUILD]` as CRITICAL (never default to `[FEATURE]`).
  `[BUGFIX]` tasks must cite at least one `F-###` finding in `Refs:`.
  Legacy `[UAT]` tasks (kept only in older lists) reference exactly one UAT; new
  lists contain none.
- **Verification inventory**: Every objective condition (each FR, SC, anchor, and UAT
  pass criterion) and every subjective judgment, with the `## Verification Coverage`
  row's layer, kind, and responsible task
- **Constitution rule set**: Extract principle names and MUST/SHOULD normative statements

### 4. Detection Passes (Token-Efficient Analysis)

Focus on high-signal findings. Limit to 50 findings total; aggregate remainder in overflow summary.

#### Task graph and research evidence

- Build the entire ID map before resolving edges. Report duplicate IDs,
  missing dependencies, self-dependencies and cycles as CRITICAL. Accept
  higher-numbered prerequisites. Check actual dependency order, never ID order.
- UAT must depend only directly on responsible non-`RESEARCH` tasks needed by
  its scenario (legacy `[UAT]` tasks, and every Verification Coverage row,
  depend only directly on non-`RESEARCH` tasks). Research may depend only on
  research. Flag illegal edges, missing consumers, missing types, retired
  `[BUILD]`, and unknown types as CRITICAL. Legacy `[UAT]` lists require no
  research fields.
- Require one Mode (SYS, SUB, CMP, MOD, TECH) only for research, a question,
  exact refs and a verifiable answer condition. Flag duplicate investigations.
  Inspect only referenced snapshots for reused or completed answers. Report
  missing, stale or contradictory evidence and delivery relying on unresolved
  or infeasible findings without a supported alternative. Pending questions
  need no completed snapshot. Evidence citations are not implementation mandates.

#### A. Duplication Detection

- Identify near-duplicate requirements
- Mark lower-quality phrasing for consolidation

#### B. Ambiguity Detection

- Flag vague adjectives (fast, scalable, secure, intuitive, robust) lacking measurable criteria
- Flag unresolved placeholders (TODO, TKTK, ???, `<placeholder>`, etc.)

#### C. Underspecification

- Requirements with verbs but missing object or measurable outcome
- User stories missing acceptance criteria alignment
- Tasks that add technical choices, file paths, frameworks, components, or
  APIs not owned by the frozen contract
- Task completion conditions that are not observable or contradict the source

#### D. Constitution Alignment

- Any requirement, prototype/UAT contract, or task conflicting with a MUST principle
- Missing mandated sections or quality gates from constitution
- Delivery phase mismatch, reported as **HIGH** rather than CRITICAL (absent or
  unfilled `## Delivery Phase` means `ONLINE_MAINTENANCE`): under
  `OFFLINE_ITERATION`, any requirement, UAT or task for legacy compatibility,
  migration, dual read/write, rollback, parallel deployment or mixed old/new
  clients; under `ONLINE_MAINTENANCE`, a change to behavior or data released at
  or after the `Compatibility Baseline` without compatibility coverage; any task
  that schedules standalone retirement or deletion work

#### E. Coverage Gaps

- Research never counts as delivery coverage (or Demo coverage). Exclude research from totals.
- Every FR without responsible delivery task coverage or SC without observable delivery or UAT coverage
- Every prototype anchor with zero associated UI `[FEATURE]` or `[DEMO]` task
- Every UAT with no responsible task coverage, or any pass criterion without an objective
  verification row matching Tasks' `## Verification Coverage` and Constitution
  `## Verification Obligations` (naming layer and responsible task)
- Every condition crossing a collaboration boundary with no INTEGRATION row and no
  auditable reason (HIGH)
- Every `[FEATURE]` or `[BUGFIX]` adding or changing deterministic behavior without test-first or
  standard-entry completion conditions (HIGH)
- Every `[BUGFIX]` lacking an `F-###` ref or before/after regression condition, every `[DEMO]`
  lacking mock-boundary and runnable-entry conditions, and every `[REFACTOR]` lacking dual-baseline
  conditions (HIGH)
- Objective conditions assigned to a HUMAN row, or subjective judgments assigned to
  an objective row (HIGH)
- No DELIVERABLE row for the product (HIGH)
- A new `[UAT]` task, a rule that makes tests optional, or a row that names a
  framework, tool or path (MEDIUM)
- Tasks with no explicit source mapping
- UAT task references that do not resolve to one exact UAT ID (legacy `[UAT]` tasks)
- Missing or incomplete source coverage matrix rows

#### F. Inconsistency

- Terminology drift (same concept named differently across files)
- Prototype or UAT references that contradict `contract.json`
- UAT actions/expected results that reference nonexistent or duplicate
  prototype anchors
- Task dependencies or ordering that contradict priority/acceptance dependencies
- Typed engineering tasks (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`) that preselect architecture, stack, libraries, APIs, or
  file/component paths

### 5. Severity Assignment

Use this heuristic to prioritize findings:

- **CRITICAL**: Violates a constitution MUST, missing frozen contract artifact,
  omitted confirmed scope or delivery obligation, omitted applicable vertical domain,
  unresolved critical open item or cross-domain conflict, failing required domain/cross-domain rule,
  unjustified exemption, unresolved/contradictory UAT-to-source mapping, or requirement with zero
  coverage that blocks P1 behavior
- **HIGH**: Duplicate/conflicting requirement, ambiguous security/performance
  attribute, uncovered FR/SC/anchor/UAT, missing verification coverage, or a task
  that changes the frozen acceptance contract; retain CRITICAL escalation above
- **MEDIUM**: Terminology drift, missing non-functional task coverage, underspecified edge case
- **LOW**: Style/wording improvements, minor redundancy not affecting execution order

### 6. Produce Compact Analysis Report

Output a Markdown report (no file writes) with the following structure:

## Specification Analysis Report

| ID | Category | Severity | Location(s) | Summary | Recommendation |
|----|----------|----------|-------------|---------|----------------|
| A1 | Duplication | HIGH | contract.json:FR-002,FR-005 | Two similar requirements ... | Merge phrasing; keep clearer version |

(Add one row per finding; generate stable IDs prefixed by category initial.)

**Coverage Summary Table:**

| Requirement Key | Has Task? | Task IDs | Notes |
|-----------------|-----------|----------|-------|

**Prototype and UAT Coverage:**

| Source ID / Anchor | Kind | Task IDs | Coverage / Consistency Notes |
|--------------------|------|----------|------------------------------|

Use exact source locations and task IDs. Keyword inference never counts as
coverage.

**Constitution Alignment Issues:** (if any)

**Unmapped Tasks:** (if any)

**Metrics:**

- Total FR/SC Requirements
- Total Prototype Anchors
- Total UATs
- Total Tasks by type
- Verification rows by layer (unit, integration, deliverable, human)
- Coverage % for each source class
- Ambiguity Count
- Duplication Count
- Critical Issues Count

### 7. Domain Result Summary

At end of report, output a caller-neutral Domain Result Summary (never invoke
another Role/Skill, ask humans for remediation approval, or emit routing directives):

- `CRITICAL_ISSUES`: one or more CRITICAL findings block progression; for
  `TASK_REVIEW`, include `defect_source` set to `"PLANNING"` (task graph /
  decomposition defect), `"SPEC"` (contract/expectation defect), or
  `"ARCHITECTURE"` (upper-tier boundary/governance conflict).
- `ISSUES_FOUND`: only LOW/MEDIUM non-blocking findings exist; list affected
  artifacts and factual notes without mutating files.
- `PASS` / `ISSUES_FOUND`: zero CRITICAL consistency, coverage, or boundary defects detected; in `SPEC_REVIEW` when domain rules apply, include `qa_coverage_report` (`rules_version`, `target_digest`, `target_revision`, `confirmed_gate_id`, `independent_domains`, `coverage_items` where each item uses exact enum `conclusion` in `"PASS" | "FAIL" | "DISPUTED" | "DEFERRED" | "UNAUTHORIZED" | "CONDITIONAL_PENDING"` — never prose in `conclusion`; put reasoning in `basis` — exact `applicability` in `"APPLICABLE" | "NOT_APPLICABLE"`, `qa_approved_exemption: true` with concrete `not_applicable_reason` only for QA-verified exemptions, `severity` in `"REQUIRED" | "OPTIONAL"`, and concrete `target_refs`, plus `critical_open_count: 0`, `unresolved_conflicts: []`).
- `NEEDS_CLARIFICATION`: critical ambiguity prevents a reliable quality judgment (`question`, `summary`).
- `BLOCKED`: required prerequisite artifacts or tooling cannot be inspected (`blockers`, `summary`).

## Operating Principles

### Context Efficiency

- **Minimal high-signal tokens**: Focus on actionable findings, not exhaustive documentation
- **Progressive disclosure**: Load artifacts incrementally; don't dump all content into analysis
- **Token-efficient output**: Limit findings table to 50 rows; summarize overflow
- **Deterministic results**: Rerunning without changes should produce consistent IDs and counts

### Analysis Guidelines

- **NEVER modify files** (this is read-only analysis)
- **NEVER hallucinate missing sections** (if absent, report them accurately)
- **Prioritize constitution violations** (these are always CRITICAL)
- **Use examples over exhaustive rules** (cite specific instances, not generic patterns)
- **Report zero issues gracefully** (emit success report with coverage statistics)

## Context

{ARGS}

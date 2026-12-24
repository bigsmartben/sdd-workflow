---
description: Translate the frozen Specify contract into traceable, dependency-ordered work packages in tasks.json.
script: scripts/python/setup_tasks.py --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Non-Feature Work Package Profiles

Pass the matching context flag to `{SCRIPT}` as a separate quoted argument.
These profiles NEVER read or modify `.sdd/feature.json` and NEVER fabricate a
Feature contract:

- **`--refactor-package <refactors/REF-###/vN/work-package.json>`**: Use the
  returned `TASKS` path, `AUTHORIZATION`, `BASELINES`, and `CONTRACTS` (0/1/N
  approved contracts). A failed check, insufficient baseline, or scope conflict
  yields `BLOCKED` before writing tasks. Plan `[REFACTOR]` stages (plus any
  explicit `[RESEARCH]` prerequisites) with observable behavior-equivalence and
  target checks, stop conditions, and recoverability criteria under the project
  Delivery Phase.
- **`--explore-dir <tests/explore/EXP-###-slug>`**: Plan isolated `[RESEARCH]`
  and/or runnable `[DEMO]` tasks written exclusively to
  `tests/explore/<EXP-###>-<slug>/tasks.json`. No Feature contract is required.
  One research spec may yield BOTH `[RESEARCH]` and `[DEMO]` tasks in the same
  DAG (judged separately on empirical data credibility vs actual
  experienceability). Tasks must keep experiment code, samples, and evidence
  inside `explore_dir` with `ci_discovery: excluded` and zero product/CI edits.
- **`--bug-package <bugs/<id>/bug-package.json>`** (or Feature-scoped
  `bug-package.json`): Validate the human `FIX_AUTHORIZATION`, target
  `product_version`, `F-###` finding IDs, and optional 0/1 approved contract.
  Plan minimal `[BUGFIX]` fix and regression-verification tasks (plus any
  explicit `[RESEARCH]` prerequisite) in the returned `TASKS` (`tasks.json`) path retaining
  stable `F-###` references in `refs` (never in `depends`).

Apply the shared task ordering, stable IDs, deduplication, and incremental
prerequisite rules below. Write only the returned `TASKS` file. Leave product
code, Feature artifacts, `.sdd/feature.json`, and approvals alone.

### Role, Mode & Remediation Contract

Owned exclusively by Role `sdd-planner` (operation `sdd.tasks`; modes `PLAN`, `REMEDIATE`, `PREREQUISITES`). Planner owns the typed task graph (`phases`, `tasks` planning fields, `verification_coverage`, and planning-stage `research_evidence[].planning_citation`) in `tasks.json` (conforming to `contracts/tasks.schema.json` v1.0), and **never** selects the current execution batch (Engine computes deterministic task assignment), toggles `status` (`PENDING`/`COMPLETED`), overwrites Implementer-verified evidence (`verified_evidence_refs`, `research_conclusion`, `research_evidence[].verified_citation`), or edits contracts/code. Use `sdd core update` or `contract_check.py update-artifact` with role `sdd-planner` and `expected_digest`/`expected_revision` so Planner's write preserves existing execution status/evidence and rejects unauthorized status mutations atomically.

When `$ARGUMENTS` supplies a `REMEDIATION_SPEC_READY` payload from QA (`__SDD_COMMAND_CONVERGE__`, containing `finding_id`, `source_refs`, `gap_type`, `severity`, `recommended_task_type`, `correction_target`, `reverification_conditions`, and `gap_fingerprint`), **match against every existing task in `tasks.json` first**:
- Reuse an existing `PENDING` task whose `task_type`, `refs`, and observable `done_when`
  already cover the gap (return `EXISTING_TASKS_PENDING` without duplicating).
- Only add a new typed task (next ID = max existing ID + 1) classified by
  deviation nature / `recommended_task_type` (`FEATURE`, `BUGFIX`, `RESEARCH`,
  `DEMO`, or `REFACTOR`; never `BUILD`) when no active task covers the
  remediation; preserve all prior `COMPLETED` history and IDs.
- Link obligations and sources in `refs` and task IDs only in `depends`; never add `UAT` tasks or put `UAT-###` / `F-###` / finding IDs inside `depends`.

## Outline

1. **Setup**: Run `{SCRIPT}` from the repository root and parse `FEATURE_DIR`,
   `FEATURE_SPEC` (`contract.json`), `PROTOTYPE`, `UAT` (`uat.json`), `TASKS` (`tasks.json`), `AVAILABLE_DOCS`,
   `TASKS_TEMPLATE_CONTENT` (`tasks-template.json`), and `TASKS_TEMPLATE`. Contract and template paths
   must be absolute when provided. For arguments containing single quotes, use
   safe shell quoting.

2. **Load the frozen Specify contract** (use `sdd core read` / `contract_check.py read-artifact` when reading scoped subsets by ID):
   - **Required**: `contract.json` (v2.0) for user stories, priorities, `FR-*`, `SC-*`,
     acceptance scenarios, scope boundaries, prototype contract, and assumptions
   - **REQUIRED**: read `prototype.html` for its exact
     `data-spec-ref` anchors and binding UI contract. For a justified
     `NOT_APPLICABLE`, omit prototype refs and `proto:` references. The `PROTOTYPE` path alone does not indicate existence.
     Check `AVAILABLE_DOCS` against `contract.json.prototype.applicability`.
   - **Required**: `uat.json` (v1.0) for `UAT-*`, ordered user actions, expected
     results, pass criteria, requirement references, and prototype references
   - **IF EXISTS**: `.sdd/memory/constitution.md` for governing constraints, including
     `## Verification Obligations` (template defaults apply if absent) and
     `## Delivery Phase` (absent or unfilled means `ONLINE_MAINTENANCE`). Under
     `OFFLINE_ITERATION`, schedule no legacy compatibility, migration, dual read/write,
     rollback, parallel deployment or mixed old/new client work. Under `ONLINE_MAINTENANCE`,
     schedule that work only where the frozen contract requires it. A contract obligation that
     contradicts the phase is a blocking conflict for Specify or Constitution; never drop its
     coverage silently. Never schedule standalone retirement or deletion work.
   - Treat `contract.json`, `prototype.html`, and `uat.json` as read-only
     authority. Task may create or update only `tasks.json`; it must never
     "repair" the source contract or alter UAT expectations.
   - Resolve Constitution's approved engineering decision references using the existing contract_check.py check-engineering-governance validator; treat applicable decisions as constraints, not new functional requirements. Report BLOCKED for invalid references or contradictory constraints.
   - Do not read or infer a technical plan from `plan.md`, data-model documents,
     API contracts, the current implementation, or unstated
     repository conventions. Implement owns those decisions.

3. **Validate before generation**:
   - Build source inventories for every user story, `FR-*`, `SC-*`, unique
     `data-spec-ref`, and `UAT-*`.
   - Reject duplicate or malformed source IDs/anchors.
   - Reject NOT_APPLICABLE if any requirement changes UI or interaction.
     Require at least one requirement per UAT and exact anchors for each
     scenario exercising the UI contract. Only other scenarios use `[]`
     for prototype refs, including in mixed features. Never treat empty arrays as anchor IDs.
   - Resolve every prototype and requirement reference used by a UAT to an
     exact source item.
   - Detect contradictions among a UAT's expected result, referenced
     requirement(s), and referenced prototype behavior. Report exact source
     locations.
   - Confirm every user-visible story has at least one UAT and every changed
     UI contract item has a stable prototype anchor.
   - If any source is missing, empty, contradictory, unresolved, or cannot be
     translated into an independently verifiable obligation, **STOP**. Do not
     invent or repair requirements, do not reinterpret the prototype/UAT, and
     do not write a new or partial `tasks.json`. Explain what must return to
     `__SDD_COMMAND_SPECIFY__` or `__SDD_COMMAND_CLARIFY__`.

4. **Derive work packages**:
   - Apply Research planning below after source validation. Read existing
     `tasks.json` before assigning IDs. On reruns match unchanged obligations
     by exact refs and outcome, retaining IDs, status, and verified evidence. When the
     input specifies incremental prerequisite gaps or affected task IDs against
     an existing `tasks.json`, apply incremental prerequisite updates only.
   - Translate user stories and requirements into independently deliverable
     outcomes in priority order.
   - Use the five active typed tasks (`FEATURE`, `BUGFIX`, `RESEARCH`,
     `DEMO`, `REFACTOR`) matching each obligation's nature; **never** emit
     retired `BUILD` tasks or invent a `Delivery Mode` field. One DAG may
     mix multiple types.
     - Necessary engineering preparation belongs to the primary obligation type
       it serves (never a separate prep, test, or `BUILD` task type).
     - Never default an ambiguous obligation to `FEATURE`; when a task's type or observable completion condition is ambiguous,
       return `NEEDS_CLARIFICATION` instead of guessing.
     - Read-only investigation, professional review, and human UAT never
       generate execution tasks.
   - Do not generate new `UAT` tasks: each `UAT-*` becomes verification
     obligations (`verification_coverage` rows), and its subjective
     judgments stay reserved for human acceptance.
   - State requirement-level outcomes, source references (including `OBL-###`
     delivery obligations when declared in `contract.json`),
     dependencies, and observable completion conditions (`done_when`).
   - Never choose or imply a language, framework, library, database, protocol,
     architecture, class/component boundary, API shape, test framework, or
     repository file path.
   - Use frozen terminology for delivery outcomes. Do not copy long source
     passages when a stable ID or exact prototype anchor is sufficient.

5. **Generate dependencies and execution order**:
   - Use minimal direct prerequisites (`[]` for roots). Assign new IDs
     from the maximum existing ID plus one (start at `T001`). Never renumber
     or recycle IDs. A higher-numbered prerequisite is valid.
   - Validate the complete graph before writing. Reject duplicate IDs,
     missing dependencies, self-dependencies and cycles. Derive a topological
     execution order from `depends`, using priority then ID among ready peers.
   - Group shared obligations only when one deliverable can satisfy multiple
     stories without changing the priority/delivery boundary.
   - Every `verification_coverage` row depends only on the typed engineering tasks
     (`FEATURE`, `BUGFIX`, `DEMO`, or `REFACTOR`) that must be
     complete before its condition can be verified. Never add a `UAT` task.

6. **Prove complete coverage before writing**:
   - Research never counts as delivery coverage. Exclude it from all
     fulfillment totals, including SC and Demo coverage, while validating its
     source refs.
   - Every `FR-*` maps to at least one `FEATURE` (or applicable `BUGFIX`/`REFACTOR`/`DEMO`) task.
   - Every `SC-*` maps to at least one task with an observable completion
     condition. When an outcome cannot be fully observed until operation,
     create the requirement-preserving measurement/readiness work package;
     do not weaken or invent the criterion.
   - Every `data-spec-ref` maps to at least one UI `FEATURE` or `DEMO` task.
   - Every `UAT-*` maps to at least one responsible delivery task, and every
     objective condition it states (each Pass Criteria item and each requirement
     it references) has a `verification_coverage` row naming its `layer` and `responsible_task`.
     Its subjective judgments become `HUMAN` rows. Never hand an objective
     condition to a `HUMAN` row.
   - Every task maps to at least one explicit user story, requirement,
     prototype anchor, or UAT source reference.
   - Reconcile every inventory item before writing; any gap is a generation failure.
   - Do **not** maintain a duplicate manual Contract Coverage table in `tasks.json`; Engine derives coverage from task `refs` and `verification_coverage`.
- **Stage 05 domain-aware planning & admission (Issue #93)**:
  - Honor the exact approved contract/package version (`context.contract_revision`), verified authorization (`planning_scope.included` / `excluded`), and live domain catalog (`domain_rules_version`). Explicit exclusions ALWAYS override inclusions.
  - Populate `refs` strictly with authorized implementation targets (every ID in `refs` must be authorized — never combine authorized and unauthorized requirements into one task). Place read-only sibling references in `context_refs` (never counted as delivery coverage).
  - Tag tasks and `verification_coverage` rows with applicable `domain_ids`, `rule_ids` (all `REQUIRED` domain rules and `XDOM-*` cross-domain rules across the 12 vertical domains), `obligation_refs`, and `participating_tasks` on `INTEGRATION` rows. Mark legitimate negative authorization/security checks with `verification_kind: "NEGATIVE_GUARD"` bound to the authorized requirement/rule.
  - For pure governance, pure documentation, non-engineering research, or fully verified existing evidence, record `zero_tasks_reason` (`PURE_GOVERNANCE`, `PURE_DOCUMENTATION`, `NON_ENGINEERING_RESEARCH`, or `ALREADY_SATISFIED_BY_EVIDENCE`) and/or `satisfied_by_evidence[]` bound to live non-empty version-matched evidence rather than fabricating tasks.
  - Never emit `research_conclusions` or unlock tasks depending on `PENDING`/`INFEASIBLE`/`CONDITIONALLY_FEASIBLE` `RESEARCH` prerequisites; record `required_conditions[]` on conditional `RESEARCH` tasks so Engine checks every verified condition independently.
  - When a blocking ambiguity prevents faithful planning (e.g., who is authorized to execute a refund), return `NEEDS_CLARIFICATION` with structured `question`, `affected_scope`, `decision_impact`, `known_facts`, and `defect_source`.

7. **Write `tasks.json` atomically**: Use `TASKS_TEMPLATE_CONTENT` (`tasks-template.json`, schema v1.0) as the structure, and apply updates via `sdd core update` or `contract_check.py update-artifact` with `--kind tasks --role sdd-planner` (passing `expected_digest`/`expected_revision` when updating an existing file). The generated `tasks.json` must contain:
   - `schema_version: "1.0"`, `artifact: "tasks"`, `revision`, and `context` (`kind`, `contract_id`, `contract_revision`, `contract_path`, `uat_path`, `prototype_path`)
   - `phases[]`: one delivery phase per priority-ordered user story plus cross-story phases when required
   - `tasks[]`: structured task entries with `task_id`, `task_type`, `phase_id`, `story_id`, `mode` (only for `RESEARCH`, else `null`), `description`, `refs`, `depends`, `done_when`, `status` (`PENDING` for new tasks), `verified_evidence_refs`, `research_conclusion` — never runtime pointers (`assigned_tasks`, `current_batch`, `run_id`, `cursor`, `resume_from`)
   - `verification_coverage[]`: one row per verifiable objective condition (`UNIT`/`INTEGRATION`/`DELIVERABLE`) and human judgment (`HUMAN`)
   - `research_evidence[]`: planning citations (`planning_citation`, `consumers`) separated from Implementer-owned `verified_citation`

For incremental requests, apply steps 4-7 to the affected work only via controlled partial updates and validate the combined result (`contract_check.py check-tasks`). Do not regenerate unrelated phases or overwrite existing `status` / `verified_evidence_refs`.

## Research planning

1. Match each material unknown to frozen refs and a stable subject (boundary,
   module or decision question). Inspect relevant snapshots in
   `tests/research/` and `tests/explore/` even if absent from
   `AVAILABLE_DOCS`, regardless of producer. Use
   `contract_check.py find-experiment-evidence --target-ref <ref> --json`
   for relevant EXP records (not full-tree reads); compare actual conditions,
   version, question and scope, including falsified findings. Inspect matching
   snapshots by stable subject, not Feature directory. Treat them as
   evidence only. Verify cited anchors, versions, applicable constraints and
   scope against current sources. Read only what is needed for verification.
   Never derive requirements or prescribe implementation from these sources.
2. Record sufficient evidence in `research_evidence[]` (`planning_citation`) of `tasks.json`
   against its consumers. For partial, stale or conflicting evidence isolate
   the disputed or missing facts. A missing snapshot alone does not justify
   new work. Leave routine local checks to Implement.
3. For a material gap add a `RESEARCH` prerequisite in the owning story
   or shared phase. Choose the narrowest sufficient mode (`SYS` system, `SUB`
   subsystem, `CMP` component, `MOD` module). Use `TECH` when alternatives materially
   affect feasibility, boundaries or migration cost and current evidence
   cannot decide. State a neutral question and the evidence needed to answer
   it. Share one prerequisite across consumers with the same question and
   constraints. Link consuming `FEATURE`/`BUGFIX`/`DEMO`/`REFACTOR`
   tasks to it via `depends`. Research may depend on prior research, never on
   delivery/Demo/Bugfix/Refactor.

### Incremental prerequisite updates

When `$ARGUMENTS` specifies incremental evidence gaps or affected task IDs
against an existing `tasks.json` (regardless of caller identity), check the
supplied selection, affected IDs, refs, observed blocker and evidence against
the current file (reading affected IDs via `sdd core read` / `contract_check.py read-artifact`). For a matching pending question reuse the existing ID. For a
completed answer that has gone stale, retain its history and add one refresh
linked to its prior evidence. When a finding leads to TECH, make the evaluation
depend on the investigation and the affected engineering task depend on the evaluation.
Replace only affected pending dependency edges, updating their `research_evidence[]` planning citations. If fresh verified evidence already resolves the gap, record
its citation in `tasks.json` without adding work (`outcome: "EVIDENCE_REUSED"`).
Preserve all other tasks, IDs, `status`, `verified_evidence_refs`, and `verified_citation` fields. Revalidate
the whole graph and coverage before applying the atomic delta. On conflict leave the
file intact and report `outcome: "BLOCKED"`. Never invoke another Skill,
identify a caller, or start or advance a workflow run.

## Domain Result Contract

Produce identical domain results in standalone and workflow invocations (never
include routing directives such as `next_skill`):

- `TASKS_READY`: `tasks.json` was generated or incrementally updated; include
  `changed_tasks`, `updated_edges`, `reused_evidence`, and any pending
  `research_tasks` (`[{id, mode, question, refs, done_when}]`).
- `EVIDENCE_REUSED`: existing verified snapshots resolved the incremental gap
  and were cited in `tasks.json` without adding new `RESEARCH` tasks.
- `EXISTING_TASKS_PENDING`: an existing `PENDING` task already covers the
  remediation or prerequisite gap; `tasks.json` was left unchanged without
  creating a duplicate task (`existing_tasks`).
- `ALREADY_SATISFIED`: every requested condition already has verified,
  non-stale completion evidence; no new tasks required.
- `NEEDS_CLARIFICATION`: one or more engineering obligations have an ambiguous
  task type or unresolvable completion expectation; stop without guessing or
  defaulting to `FEATURE`.
- `BLOCKED`: missing, contradictory, or unresolvable contract/graph state
  prevented writing `tasks.json`; include exact `blockers` and source locations.

## Completion Report

Output path to generated `tasks.json`, domain outcome (`TASKS_READY`,
`EVIDENCE_REUSED`, `EXISTING_TASKS_PENDING`, `NEEDS_CLARIFICATION`, or
`BLOCKED`), and summary:
- Total task count
- Task count by type (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`), with reused evidence and gaps
- Verification rows by layer (`UNIT`, `INTEGRATION`, `DELIVERABLE`) and `HUMAN` judgment rows
- Task count per user story and cross-story work
- Dependency overview (independent root tasks with `depends: []` and cross-phase dependencies)
- Coverage totals derived from `tasks.json` for FR, SC, prototype anchors, and UAT conditions
- Blockers: state "none" only after preflight and coverage validation pass
- Schema & graph validation: confirm `contract_check.py check-tasks` passes cleanly

Context for task generation: {ARGS}

The generated `tasks.json` must be sufficient for Implement to choose the
technical approach without any Plan artifact. It must remain faithful to the
frozen Specify contract and not copy entire source documents into task prose.

## Task Generation Rules

**CRITICAL**: Organize delivery by user story so each priority can produce an
independently verifiable increment.

**Verification is REQUIRED**: Automated verification is a delivery obligation even
when no test is requested. Do not wait for the contract or the user to ask for
tests. Express it as `done_when` conditions and `verification_coverage` rows (see
Verification obligations). Never add a separate task type for tests.

### Structured JSON Task Format (REQUIRED)

Every item in `tasks.json.tasks[]` MUST strictly conform to `contracts/tasks.schema.json`:

```json
{
  "task_id": "T001",
  "task_type": "FEATURE",
  "phase_id": "P1",
  "story_id": "US1",
  "description": "Requirement-level outcome",
  "mode": null,
  "refs": ["FR-001", "proto:page-main", "UAT-001"],
  "depends": [],
  "done_when": "observable condition",
  "status": "PENDING",
  "verified_evidence_refs": [],
  "research_conclusion": null
}
```

**Format Components**:

1. **`task_id`**: Stable numeric ID (`T001`, `T002`, ...) independent of execution order.
2. **`phase_id`**: Matches an entry in `phases[]`.
3. **`story_id`**: REQUIRED (`US1`, `US2`, ...) for user story phase tasks; `null` for cross-story requirements.
4. **`task_type`**: Exactly one of the five active types (never `BUILD` or new `UAT`):
   - `FEATURE` for product capability delivery bound to requirements/prototype/UAT
   - `BUGFIX` for authorized defect repair citing at least one `F-###` finding in `refs`
   - `RESEARCH` for an evidence question or empirical experiment. Set `"mode"` (`SYS`, `SUB`, `CMP`, `MOD`, or `TECH`) ONLY for `RESEARCH` tasks (otherwise `null`).
   - `DEMO` for a runnable experience prototype verifying core path and mock boundaries (isolated in `tests/explore/` for exploratory work)
   - `REFACTOR` for a staged, dual-baseline behavior-preserving refactor
5. **`description`**: Evidence question or clear requirement-level deliverable without implementation choices.
6. **`refs`**: Non-empty unique array of exact IDs/anchors (`FR-001`, `SC-002`, `US1`, `F-001`, `EXP-001`, `REF-001`, `proto:<data-spec-ref>`, or `UAT-003`).
7. **`depends`**: Unique array (`[]` for roots) of minimal direct prerequisite task IDs (`T###` only).
8. **`done_when`**: Observable acceptance condition derived from the frozen contract. A `FEATURE` or `BUGFIX` with deterministic behavior carries the verification obligations defined below and in Constitution `## Verification Obligations`; these completion conditions are not technical instructions. Never modify `uat.json`.
9. **`status` / `verified_evidence_refs` / `research_conclusion`**: Initialized to `"PENDING"` / `[]` / `null` for new tasks and owned by Implementer during execution; Planner preserves existing values on updates.

No task may introduce a framework, library, architecture, protocol, API,
component boundary, or repository file path. If a task needs such a choice,
describe the outcome and leave the technical decision to Implement. Implement
owns the paths and all other realization choices.

**Research example** (omit when evidence suffices):

```json
{
  "task_id": "T008",
  "task_type": "RESEARCH",
  "phase_id": "P1",
  "story_id": "US1",
  "mode": "CMP",
  "description": "Can export meet the memory limit?",
  "refs": ["FR-001", "SC-003"],
  "depends": [],
  "done_when": "a cited baseline establishes whether the limit is met",
  "status": "PENDING",
  "verified_evidence_refs": [],
  "research_conclusion": null
}
```

Record citations separately in `research_evidence[]`. A conclusive negative
answer satisfies the question but blocks delivery until a compliant approach
exists.

**Valid vs Invalid Examples**:

- CORRECT: `task_type: "FEATURE"`, `refs: ["FR-001", "proto:account-form"]`, `depends: []`, `done_when: "the specified account flow and visible states are available"`
- CORRECT: `task_type: "BUGFIX"`, `refs: ["F-001", "FR-002"]`, `depends: []`, `done_when: "reproducible before-fix failing / after-fix passing automated regression test passes on target build"`
- CORRECT: `task_type: "DEMO"`, `refs: ["EXP-001"]`, `depends: []`, `done_when: "demo starts, core path runs with documented mock boundaries and safe samples inside explore_dir"`
- CORRECT: `task_type: "REFACTOR"`, `refs: ["REF-001"]`, `depends: []`, `done_when: "both BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK pass on target build"`
- WRONG: `task_type: "BUILD"` (retired task type is rejected; never default to `FEATURE`)
- WRONG: `description: "Use React and create src/components/Form.tsx"` (technology/path lock-in)
- WRONG: `task_type: "UAT"` (new `UAT` tasks are never generated)
- WRONG: `done_when: "tests are added if time permits"` (verification is mandatory and cannot be optional)

### Task Organization

1. **From User Stories (`contract.json.stories[]`) - PRIMARY ORGANIZATION**:
   - Each user story (P1, P2, P3...) gets its own phase
   - Each phase names its story goal and observable independent outcome
   - Add only the work required for that frozen story boundary
   - Keep story dependencies explicit and minimal; shared work must not blur
     ownership or alter delivery priority

2. **From Functional Requirements (`FR-*`) and Success Criteria (`SC-*`)**:
   - Map every item to at least one `[FEATURE]` (or applicable `[BUGFIX]`/`[REFACTOR]`/`[DEMO]`) or cross-story task
   - Preserve identifiers and measurable outcomes
   - Do not convert a user/business outcome into an assumed implementation
     architecture or monitoring system

3. **From the Prototype (`data-spec-ref`, REQUIRED only)**:
   - Map every stable anchor to at least one UI `[FEATURE]` or `[DEMO]` task
   - Group anchors only when they form one observable contract outcome
   - Never soften the prototype as inspiration or redesign a state in Task

4. **From the UAT baseline (`UAT-*`)**:
   - Map every UAT to the responsible delivery task(s) needed to make its
     objective conditions verifiable
   - Derive one verification row per objective condition (each Pass Criteria
     item and each referenced requirement) and one human row per subjective
     judgment. One scenario may contain both kinds
   - Preserve user/role, preconditions, ordered actions, expected result, and
     exact references in the row's source reference; Implement designs the cases
   - Never change expected results or source references

### Verification obligations

Verification is mandatory for every deliverable, with or without a test request;
follow Constitution `## Verification Obligations` (or its template defaults when
absent) for test-first, repeatability, native evidence, and build-bound reuse.
Tasks defines the layer obligation and Implement chooses cases, tools and files.

- **Test-first and independent**: A `[FEATURE]` or `[BUGFIX]` that adds or
  changes deterministic behavior carries test-first obligations. Its `Done when`
  names the behaviors to cover (normal, error, boundary, state change, affected
  existing behavior) and the collaboration boundaries it crosses, and requires
  passing results from the project's standard test entry without an Agent
  session. UI `[FEATURE]` and `[DEMO]` tasks also require real rendered
  verification against prototype anchors.
- **Rows**: Each `## Verification Coverage` row records the condition (the source
  ID, optionally suffixed `/<detail>` such as `UAT-001/PC1`), its source, kind
  (OBJECTIVE or HUMAN), layer (UNIT, INTEGRATION, DELIVERABLE or HUMAN), the
  responsible task (`T###`), `Depends`, and `Done when`. Unit rows belong to the
  task that owns the behavior.
- **Integration**: An INTEGRATION row is owned by the task that completes the
  chain and depends on every participating task. It requires assertions on
  returned results, related state, persistence, and forbidden side effects, plus
  the failure and recovery risks that actually exist (concurrency, retry after a
  lost response, duplicate submission, permission denial, partial failure, restart).
  Without an applicable collaboration boundary, record an auditable reason.
- **Deliverable**: At least one DELIVERABLE row requires the actual build to start
  in the acceptance environment with its resources, configuration, roles and safe
  sample data available.
- Never name a framework, tool, file or path in any row.

### Phase Structure

- **Phase 1+**: User Stories in priority order (P1, P2, P3...)
  - Typed tasks (`[FEATURE]`, `[BUGFIX]`, `[RESEARCH]`, `[DEMO]`, `[REFACTOR]`)
    needed for each independently verifiable increment
  - Required verification work for each independently verifiable increment (carried in
    `Done when` and Verification Coverage, never a separate test task type)
  - Completion checkpoint expressed as an observable outcome
- **Cross-Story Phase**: Only for explicit requirements shared across stories
- **Verification Coverage**: A section (not a task phase) with a row for every
  objective condition and human judgment
- **No implicit Setup/Foundation phase**: If the contract requires a shared
  prerequisite, identify the actual requirement/SC and task it in a requirement
  phase. Implement creates technical setup as needed.

## Done When

- [ ] `tasks.json` generated from the frozen JSON contract via controlled atomic update
- [ ] Every FR, SC, prototype anchor, and UAT is covered in `tasks[]` and `verification_coverage[]`
- [ ] Every objective condition has a verification row with a layer and a
      responsible typed task; zero retired `BUILD` or new `UAT` tasks exist;
      every deliverable has a `DELIVERABLE` row
- [ ] No framework, architecture, library, API, component, or file-path choice
      was introduced by Task
- [ ] Every missing/conflicting/unresolvable contract condition blocked
      generation instead of being designed around
- [ ] Completion reported with counts, coverage, and blockers

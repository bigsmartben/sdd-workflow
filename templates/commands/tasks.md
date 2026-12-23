---
description: Translate the frozen Specify contract into traceable, dependency-ordered work packages in tasks.md.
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
  `tests/explore/<EXP-###>-<slug>/tasks.md`. No Feature contract is required.
  One research spec may yield BOTH `[RESEARCH]` and `[DEMO]` tasks in the same
  DAG (judged separately on empirical data credibility vs actual
  experienceability). Tasks must keep experiment code, samples, and evidence
  inside `explore_dir` with `ci_discovery: excluded` and zero product/CI edits.
- **`--bug-package <bugs/<id>/bug-package.json>`** (or Feature-scoped
  `bug-package.json`): Validate the human `FIX_AUTHORIZATION`, target
  `product_version`, `F-###` finding IDs, and optional 0/1 approved contract.
  Plan minimal `[BUGFIX]` fix and regression-verification tasks (plus any
  explicit `[RESEARCH]` prerequisite) in the returned `TASKS` path retaining
  stable `F-###` references in `Refs:` (never in `Depends:`).

Apply the shared task ordering, stable IDs, deduplication, and incremental
prerequisite rules below. Write only the returned `TASKS` file. Leave product
code, Feature artifacts, `.sdd/feature.json`, and approvals alone.

### Role, Mode & Remediation Contract

Owned exclusively by Role `sdd-planner` (operation `speckit.tasks`; modes `PLAN`, `REMEDIATE`, `PREREQUISITES`). Planner owns the typed task graph and planning-stage citations (`research_evidence_planning`) in `tasks.md`, and **never** selects the current execution batch (Engine computes deterministic task assignment), toggles `[X]` checkboxes, overwrites Implementer-verified evidence (`research_evidence_verified`), or edits contracts/code.

When `$ARGUMENTS` supplies a `REMEDIATION_SPEC_READY` payload from QA (`__SPECKIT_COMMAND_CONVERGE__`, containing `finding_id`, `source_refs`, `gap_type`, `severity`, `recommended_task_type`, `correction_target`, `reverification_conditions`, and `gap_fingerprint`), **match against every existing task in `tasks.md` first**:
- Reuse an existing unchecked task whose type, refs, and observable `Done when`
  already cover the gap (return `EXISTING_TASKS_PENDING` without duplicating).
- Only add a new typed task (next ID = max existing ID + 1) classified by
  deviation nature / `recommended_task_type` (`FEATURE`, `BUGFIX`, `RESEARCH`,
  `DEMO`, or `REFACTOR`; never `BUILD`) when no active task covers the
  remediation; preserve all prior completed history and IDs.
- Link obligations and sources in `Refs:` and task IDs only in `Depends:`; never add `[UAT]` tasks or put `UAT-###` / `F-###` / finding IDs inside `Depends:`.

## Outline

1. **Setup**: Run `{SCRIPT}` from the repository root and parse `FEATURE_DIR`,
   `FEATURE_SPEC`, `PROTOTYPE`, `UAT`, `AVAILABLE_DOCS`,
   `TASKS_TEMPLATE_CONTENT`, and `TASKS_TEMPLATE`. Contract and template paths
   must be absolute when provided. For arguments containing single quotes, use
   safe shell quoting.

2. **Load the frozen Specify contract**:
   - **Required**: `spec.md` for user stories, priorities, `FR-*`, `SC-*`,
     acceptance scenarios, scope boundaries, and assumptions
   - **REQUIRED** (also the legacy default): read `prototype.html` for its exact
     `data-spec-ref` anchors and binding UI contract. For a justified
     `NOT_APPLICABLE`, omit the prototype link, inventory, coverage rows and
     `proto:` references. The `PROTOTYPE` path alone does not indicate existence.
     Check `AVAILABLE_DOCS` against the specification.
   - **Required**: `uat.md` for `UAT-*`, ordered user actions, expected
     results, pass criteria, requirement references, and prototype references
   - **IF EXISTS**: `.sdd/memory/constitution.md` for governing constraints, including
     `## Verification Obligations` (template defaults apply if absent) and
     `## Delivery Phase` (absent or unfilled means `ONLINE_MAINTENANCE`). Under
     `OFFLINE_ITERATION`, schedule no legacy compatibility, migration, dual read/write,
     rollback, parallel deployment or mixed old/new client work. Under `ONLINE_MAINTENANCE`,
     schedule that work only where the frozen contract requires it. A contract obligation that
     contradicts the phase is a blocking conflict for Specify or Constitution; never drop its
     coverage silently. Never schedule standalone retirement or deletion work.
   - Treat `spec.md`, `prototype.html`, and `uat.md` as read-only
     authority. Task may create or replace only `tasks.md`; it must never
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
     scenario exercising the UI contract. Only other scenarios use `N/A`
     for prototype refs, including in mixed features. Never treat it as an ID.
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
     do not write a new or partial `tasks.md`. Explain what must return to
     `__SPECKIT_COMMAND_SPECIFY__` or `__SPECKIT_COMMAND_CLARIFY__`.

4. **Derive work packages**:
   - Apply Research planning below after source validation. Read existing
     `tasks.md` before assigning IDs. On reruns match unchanged obligations
     by exact refs and outcome, retaining IDs, completion and evidence. When the
     input specifies incremental prerequisite gaps or affected task IDs against
     an existing `tasks.md`, apply incremental prerequisite updates only, even
     when the existing file predates research.
   - Translate user stories and requirements into independently deliverable
     outcomes in priority order.
   - Use the five active typed tasks (`[FEATURE]`, `[BUGFIX]`, `[RESEARCH]`,
     `[DEMO]`, `[REFACTOR]`) matching each obligation's nature; **never** emit
     retired `[BUILD]` tasks or invent a `Delivery Mode` field. One DAG may
     mix multiple types.
     - Necessary engineering preparation belongs to the primary obligation type
       it serves (never a separate prep, test, or `BUILD` task type).
     - On in-place upgrades of an existing `tasks.md` containing retired
       `[BUILD]` tasks, inspect each task's actual `Refs:`, source contract,
       and `Done when:` to reclassify explicitly while preserving IDs,
       checkboxes, `Depends:`, and valid evidence — **never** default `[BUILD]`
       to `[FEATURE]`.
     - When a task's type or observable completion condition is ambiguous,
       return `NEEDS_CLARIFICATION` instead of guessing.
     - Read-only investigation, professional review, and human UAT never
       generate execution tasks.
   - Do not generate new `[UAT]` tasks: each `UAT-*` becomes verification
     obligations (see Verification obligations below), and its subjective
     judgments stay reserved for human acceptance.
   - State requirement-level outcomes, source references (including `OBL-###`
     delivery obligations when declared in the unified specification),
     dependencies, and observable completion conditions.
   - Never choose or imply a language, framework, library, database, protocol,
     architecture, class/component boundary, API shape, test framework, or
     repository file path.
   - Use frozen terminology for delivery outcomes. Do not copy long source
     passages when a stable ID or exact prototype anchor is sufficient.

5. **Generate dependencies and execution order**:
   - Use minimal direct prerequisites (`none` for roots). Assign new IDs
     from the maximum existing ID plus one (start at `T001`). Never renumber
     or recycle IDs. A higher-numbered prerequisite is valid.
   - Validate the complete graph before writing. Reject duplicate IDs,
     missing dependencies, self-dependencies and cycles. Derive a topological
     execution order from `Depends`, using priority then ID among ready peers.
   - Group shared obligations only when one deliverable can satisfy multiple
     stories without changing the priority/delivery boundary.
   - Every verification row depends only on the typed engineering tasks
     (`[FEATURE]`, `[BUGFIX]`, `[DEMO]`, or `[REFACTOR]`) that must be
     complete before its condition can be verified. In an existing `tasks.md`,
     keep legacy `[UAT]` tasks with their IDs, dependencies and state; never add
     a new one.

6. **Prove complete coverage before writing**:
   - Research never counts as delivery coverage. Exclude it from all
     fulfillment totals, including SC and Demo coverage, while validating its
     source refs.
   - Every `FR-*` maps to at least one `[FEATURE]` (or applicable `[BUGFIX]`/`[REFACTOR]`/`[DEMO]`) task.
   - Every `SC-*` maps to at least one task with an observable completion
     condition. When an outcome cannot be fully observed until operation,
     create the requirement-preserving measurement/readiness work package;
     do not weaken or invent the criterion.
   - Every `data-spec-ref` maps to at least one UI `[FEATURE]` or `[DEMO]` task.
   - Every `UAT-*` maps to at least one responsible delivery task, and every
     objective condition it states (each Pass Criteria item and each requirement
     it references) has a verification row naming its layer and responsible
     task. Its subjective judgments become human rows. Never hand an objective
     condition to a human row.
   - Every task maps to at least one explicit user story, requirement,
     prototype anchor, or UAT source reference.
   - Reconcile the generated coverage matrix with the inventories. Any gap is a
     generation failure and must be corrected or reported as a blocking source
     defect before returning.

7. **Write `tasks.md`**: Use `TASKS_TEMPLATE_CONTENT` as the structure. For
   compatibility with older setup scripts that omit that field, read
   `TASKS_TEMPLATE` instead. The generated file must contain:
   - A frozen-contract summary identifying applicable inputs and prototype applicability
   - One delivery phase per priority-ordered user story
   - Cross-story requirement/completion phases when required
   - A `## Verification Coverage` section with one row per verifiable condition
   - Strict checklist items following Task Generation Rules
   - The verification obligations that Implement must realize and Converge must audit
   - A source coverage matrix for every required inventory class
   - Dependencies and execution order expressed at work-package level
   - An incremental delivery strategy based on completed observable outcomes

For incremental requests, apply steps 4-7 to the affected work only and
validate the combined result. Do not regenerate unrelated phases.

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
2. Record sufficient evidence in the Research evidence section of `tasks.md`
   against its consumers. For partial, stale or conflicting evidence isolate
   the disputed or missing facts. A missing snapshot alone does not justify
   new work. Leave routine local checks to Implement.
3. For a material gap add a `[RESEARCH]` prerequisite in the owning story
   or shared phase. Choose the narrowest sufficient mode (SYS system, SUB
   subsystem, CMP component, MOD module). Use TECH when alternatives materially
   affect feasibility, boundaries or migration cost and current evidence
   cannot decide. State a neutral question and the evidence needed to answer
   it. Share one prerequisite across consumers with the same question and
   constraints. Link consuming `[FEATURE]`/`[BUGFIX]`/`[DEMO]`/`[REFACTOR]`
   tasks to it via `Depends`. Research may depend on prior research, never on
   delivery/Demo/Bugfix/Refactor. Keep legacy UAT dependencies non-`RESEARCH`.

### Incremental prerequisite updates

When `$ARGUMENTS` specifies incremental evidence gaps or affected task IDs
against an existing `tasks.md` (regardless of caller identity), check the
supplied selection, affected IDs, refs, observed blocker and evidence against
the current file. For a matching pending question reuse the existing ID. For a
completed answer that has gone stale, retain its history and add one refresh
linked to its prior evidence. When a finding leads to TECH, make the evaluation
depend on the investigation and the affected engineering task depend on the evaluation.
Replace only affected pending dependency edges, updating their evidence links
and order notes. If fresh verified evidence already resolves the gap, record
its citation in `tasks.md` without adding work (`outcome: "EVIDENCE_REUSED"`).
Preserve all other tasks, IDs, checkboxes, legacy UAT records and evidence. Revalidate
the whole graph and coverage before applying the delta. On conflict leave the
file intact and report `outcome: "BLOCKED"`. Never invoke another Skill,
identify a caller, or start or advance a workflow run.

## Domain Result Contract

Produce identical domain results in standalone and workflow invocations (never
include routing directives such as `next_skill`):

- `TASKS_READY`: `tasks.md` was generated or incrementally updated; include
  `changed_tasks`, `updated_edges`, `reused_evidence`, and any pending
  `research_tasks` (`[{id, mode, question, refs, done_when}]`).
- `EVIDENCE_REUSED`: existing verified snapshots resolved the incremental gap
  and were cited in `tasks.md` without adding new `[RESEARCH]` tasks.
- `EXISTING_TASKS_PENDING`: an existing unchecked task already covers the
  remediation or prerequisite gap; `tasks.md` was left unchanged without
  creating a duplicate task (`existing_tasks`).
- `ALREADY_SATISFIED`: every requested condition already has verified,
  non-stale completion evidence; no new tasks required.
- `NEEDS_CLARIFICATION`: one or more engineering obligations have an ambiguous
  task type or unresolvable completion expectation; stop without guessing or
  defaulting to `[FEATURE]`.
- `BLOCKED`: missing, contradictory, or unresolvable contract/graph state
  prevented writing `tasks.md`; include exact `blockers` and source locations.

## Completion Report

Output path to generated tasks.md, domain outcome (`TASKS_READY`,
`EVIDENCE_REUSED`, `EXISTING_TASKS_PENDING`, `NEEDS_CLARIFICATION`, or
`BLOCKED`), and summary:
- Total task count
- Task count by type (`[FEATURE]`, `[BUGFIX]`, `[RESEARCH]`, `[DEMO]`, `[REFACTOR]`, plus preserved legacy `[UAT]`), with reused evidence and gaps
- Verification rows by layer (unit, integration, deliverable) and human judgment rows
- Task count per user story and cross-story work
- Dependency overview (independent root tasks with `Depends: none` and cross-phase dependencies)
- Coverage totals for FR, SC, prototype anchors, and UAT conditions
- Blockers: state "none" only after preflight and coverage validation pass
- Format validation: confirm every task has a checkbox, ID, type, source
  references, dependencies, and an observable completion condition

Context for task generation: {ARGS}

The generated `tasks.md` must be sufficient for Implement to choose the
technical approach without any Plan artifact. It must remain faithful to the
frozen Specify contract and not copy entire source documents into task prose.

## Task Generation Rules

**CRITICAL**: Organize delivery by user story so each priority can produce an
independently verifiable increment.

**Verification is REQUIRED**: Automated verification is a delivery obligation even
when no test is requested. Do not wait for the contract or the user to ask for
tests. Express it as `Done when` conditions and Verification Coverage rows (see
Verification obligations). Never add a separate task type for tests.

### Checklist Format (REQUIRED)

Every task MUST strictly follow this format:

```text
- [ ] T001 [US1] [FEATURE] Requirement-level outcome | Refs: FR-001, proto:page-main, UAT-001 | Depends: none | Done when: observable condition
```

**Format Components**:

1. **Checkbox**: ALWAYS start with `- [ ]` (markdown checkbox)
2. **Task ID**: Stable numeric ID (`T001`, `T002`, ...) independent of execution order.
3. **[Story] label**: REQUIRED for user story phase tasks only
   - Format: [US1], [US2], [US3], etc. (maps to user stories from spec.md)
   - User Story phases: MUST have story label
   - Cross-story requirements: NO story label unless one story owns the work
   - UAT tasks: include the story label when the UAT belongs to one story
4. **Type**: Exactly one of the five active types (never `[BUILD]`):
   - `[FEATURE]` for product capability delivery bound to requirements/prototype/UAT
   - `[BUGFIX]` for authorized defect repair citing at least one `F-###` finding in `Refs:`
   - `[RESEARCH]` for an evidence question or empirical experiment. Insert
     `Mode: <value>` before `Refs` only for this type (`SYS`, `SUB`, `CMP`,
     `MOD`, or `TECH`).
   - `[DEMO]` for a runnable experience prototype verifying core path and mock
     boundaries (isolated in `tests/explore/` for exploratory work)
   - `[REFACTOR]` for a staged, dual-baseline behavior-preserving refactor
   - Legacy `[UAT]` tasks already present in `tasks.md` stay valid. Never generate
     a new one.
5. **Description**: Evidence question or clear requirement-level deliverable without implementation
   choices.
6. **Refs**: One or more exact IDs/anchors, such as `FR-001`, `SC-002`,
   `US1`, `F-001`, `EXP-001`, `REF-001`, `proto:<data-spec-ref>`, or `UAT-003`.
7. **Depends**: `none` or an explicit comma-separated list of minimal direct
   prerequisite task IDs.
8. **Done when**: Observable acceptance condition derived from the frozen
   contract. A `[FEATURE]` or `[BUGFIX]` with deterministic behavior carries the
   verification obligations defined below and in Constitution
   `## Verification Obligations`; these completion conditions are not technical
   instructions. Never modify `uat.md`.

No task may introduce a framework, library, architecture, protocol, API,
component boundary, or repository file path. If a task needs such a choice,
describe the outcome and leave the technical decision to Implement. Implement
owns the paths and all other realization choices.

**Research example** (omit when evidence suffices):

```text
- [ ] T008 [US1] [RESEARCH] Can export meet the memory limit? | Mode: CMP | Refs: FR-001, SC-003 | Depends: none | Done when: a cited baseline establishes whether the limit is met
```

Record citations separately from checklist lines. A conclusive negative
answer satisfies the question but blocks delivery until a compliant approach
exists. Follow the Research evidence format in the template.

**Examples**:

- CORRECT: `- [ ] T001 [US1] [FEATURE] Deliver the account creation outcome | Refs: FR-001, proto:account-form | Depends: none | Done when: the specified account flow and visible states are available`
- CORRECT: `- [ ] T002 [US1] [FEATURE] Deliver account creation with its normal, duplicate-account and invalid-input behavior verified | Refs: FR-001, FR-002, UAT-001, proto:account-form | Depends: T001 | Done when: the covering automated tests, written first, pass from the project's standard test entry without an Agent and the account flow works across the participating components`
- CORRECT: `- [ ] T003 [BUGFIX] Fix wrong-character retry filter | Refs: F-001, FR-002 | Depends: none | Done when: reproducible before-fix failing / after-fix passing automated regression test passes on target build`
- CORRECT: `- [ ] T004 [DEMO] Runnable offline speech demo | Refs: EXP-001 | Depends: none | Done when: demo starts, core path runs with documented mock boundaries and safe samples inside explore_dir`
- CORRECT: `- [ ] T005 [REFACTOR] Align repository storage responsibility | Refs: REF-001 | Depends: none | Done when: both BEHAVIOR_BASELINE and REFACTOR_TARGET_CHECK pass on target build`
- WRONG: `- [ ] T001 [BUILD] Deliver the account creation outcome` (retired task type `[BUILD]` is rejected; never default to `[FEATURE]`)
- WRONG: `- [ ] T001 [FEATURE] Use React and create src/components/Form.tsx` (technology/path lock-in)
- WRONG: `- [ ] T001 Deliver account creation` (missing type, references, dependencies, and completion condition)
- WRONG: `- [ ] T014 [UAT] Execute UAT-001 for account creation | ...` (new `[UAT]` tasks are never generated)
- WRONG: `- [ ] T002 [FEATURE] Deliver account creation | ... | Done when: tests are added if time permits` (verification is mandatory and cannot be optional)

### Task Organization

1. **From User Stories (`spec.md`) - PRIMARY ORGANIZATION**:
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

- [ ] `tasks.md` generated from the frozen contract with all task metadata
- [ ] Every FR, SC, prototype anchor, and UAT appears in the coverage matrix and
      Verification Coverage
- [ ] Every objective condition has a verification row with a layer and a
      responsible typed task; zero retired `[BUILD]` or new `[UAT]` tasks exist;
      every deliverable has a DELIVERABLE row
- [ ] No framework, architecture, library, API, component, or file-path choice
      was introduced by Task
- [ ] Every missing/conflicting/unresolvable contract condition blocked
      generation instead of being designed around
- [ ] Completion reported with counts, coverage, and blockers

---
description: Implement explicitly assigned typed tasks (FEATURE, BUGFIX, RESEARCH, DEMO, REFACTOR) by loading matching internal guides on demand, owning automated verification, and recording verified completion.
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

Select the invocation scope from `$ARGUMENTS` before executing any task:

- **Explicit non-empty task selection is REQUIRED.** Empty task selection
  never defaults to selecting all unchecked tasks. If `$ARGUMENTS` does not
  specify explicit task IDs (`assigned_tasks`), stop immediately and return
  `BLOCKED` with `EMPTY_TASK_SELECTION` without editing any file.
- Execute ONLY the explicitly assigned task IDs (`assigned_tasks`), respecting
  any `excluded_tasks`, `authorized_refs`, and `excluded_refs`. Preserve this
  original selection across runs; never store runtime session-recovery pointers
  in `tasks.md`. On resume, preserve already-completed `[X]` tasks and do not
  re-execute valid completed work.
- **Task types never expand permissions.** Every task's type must match the
  active authorization and context (`EXPERIMENT` allows only `[RESEARCH]` and
  `[DEMO]`; `BUG_FIX` allows only `[BUGFIX]` and `[RESEARCH]`; `REFACTOR`
  allows only `[REFACTOR]` and `[RESEARCH]`). Never override explicit
  exclusions or read-only boundaries.
- Announce and include only necessary transitive `[RESEARCH]` prerequisites
  when explicitly assigned. Never auto-select another task (including any
  legacy `[UAT]` task). An incomplete excluded prerequisite blocks its
  dependents, as does any unfinished task outside the original selection.
- Leave out-of-scope tasks and their UAT entries unchanged.

## Fail-Closed Task Types & On-Demand Professional Guides

Every active task in `tasks.md` MUST declare exactly one of the five supported
types (`[FEATURE]`, `[BUGFIX]`, `[RESEARCH]`, `[DEMO]`, `[REFACTOR]`).

- **Missing task type** (`MISSING_TASK_TYPE`), **retired `[BUILD]`**
  (`RETIRED_TASK_TYPE`), or **unknown type** (`INVALID_TASK_TYPE`): **STOP
  immediately** and return `BLOCKED` without executing or modifying any file.
  **Never** default a missing, unknown, or `[BUILD]` task to `[FEATURE]`.
  Reclassification belongs strictly to `__SPECKIT_COMMAND_TASKS__`.
- **Load ONLY the internal guide(s) matching task types present in
  `assigned_tasks`** under `.sdd/commands/implement/guides/`. Do **not** load
  unused guides. If a required guide file is missing or unreadable, **STOP**
  and return `BLOCKED`.

| Task Type | On-Demand Guide | Core Verification & Evidence Rule |
| --- | --- | --- |
| `[FEATURE]` | `.sdd/commands/implement/guides/feature.md` | Unit, applicable integration, UI (if required), and deliverable evidence bound to current build (`test_reports` or `UAT_EXECUTION`/`REGRESSION_CHECK`). |
| `[BUGFIX]` | `.sdd/commands/implement/guides/bugfix.md` | Stable `F-###` ref plus reproducible before-fix `FAILED` / after-fix `PASSED` automated regression proof (`REGRESSION_CHECK` `before_after` or `BEFORE_FIX`+`AFTER_FIX` JUnit pair). |
| `[RESEARCH]` | `.sdd/commands/implement/guides/research.md` | Reproducible `EXPERIMENT_RUN` (`PASSED` or `FALSIFIED`) or non-experiment `SOURCE_INSPECTION` (`PASSED`). Credible `FALSIFIED` completes research while blocking feasibility-dependent work; env failures are `BLOCKED`. |
| `[DEMO]` | `.sdd/commands/implement/guides/demo.md` | `PASSED` `demo_execution`/`live_product_run` evidence with `demo_runnable: true` and verified artifacts. Research reports alone never complete a Demo. |
| `[REFACTOR]` | `.sdd/commands/implement/guides/refactor.md` | Both passing reproducible `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` records on target build; either failing blocks the stage exit. |

Wrong-type evidence **never** substitutes for a task type's required evidence.

## Non-Feature Work Package Profiles

Pass the matching context flag to `{SCRIPT}` as a separate quoted argument:

- **`--refactor-package <refactors/REF-###/vN/work-package.json>`**: Use the
  validated `TASKS`, `AUTHORIZATION`, `BASELINES`, and `CONTRACTS` (0/1/N)
  instead of resolving a Feature. Never touch `.sdd/feature.json`. Follow
  `.sdd/commands/implement/guides/refactor.md`.
- **`--explore-dir <tests/explore/EXP-###-slug>`**: Execute assigned
  `[RESEARCH]` and `[DEMO]` tasks **strictly inside
  `tests/explore/<EXP-###>-<slug>/`**. Use isolated dependencies and safe
  desensitized samples (`contains_sensitive_data: false`). NEVER modify product
  code, production config, formal contracts, or routine CI suites; keep
  `ci_discovery: excluded` and zero reverse imports. Never touch
  `.sdd/feature.json`.
- **`--bug-package <bugs/<id>/bug-package.json>`** (or Feature-scoped
  `bug-package.json`): Validate the human `FIX_AUTHORIZATION`, `F-###` scope,
  target `product_version`, and optional 0/1 approved contract. Follow
  `.sdd/commands/implement/guides/bugfix.md`. Never fabricate a Feature contract or touch
  `.sdd/feature.json`.

## Outline

1. Run `{SCRIPT}` from repo root (with any matching context flag) and parse
   `FEATURE_DIR` and `AVAILABLE_DOCS` (or non-Feature package paths). All paths
   must be absolute. For single quotes in args like `"I'm Groot"`, use safe
   shell quoting.

2. **Treat checklists as read-only upstream context** (if `FEATURE_DIR/checklists/` exists):
   - Requirement quality checklists (`checklists/requirements.md` author self-check and QA review checklists from `__SPECKIT_COMMAND_CHECKLIST__`) are resolved and confirmed before engineering authorization in Stages 03–04.
   - Implementer (`sdd-implement`) reads checklists strictly read-only and **never** modifies checklist markers or interrupts the authorized engineering loop to ask humans for business decisions.
   - If execution uncovers a genuine frozen contract contradiction, governance drift, or scope expansion beyond active authorization, save real progress, stop affected work, and report `CONTRACT_CONFLICT`, `SCOPE_EXCEEDED`, or `NEEDS_DECISION` with conflicts/evidence and affected tasks.

3. **Load shared context & on-demand guides**:
   - **REQUIRED**: Read `tasks.md` and validate all task types and edges.
   - Load ONLY the `guides/<type>.md` files required by `assigned_tasks`.
   - When Feature-backed: read `spec.md`, applicable `prototype.html`
     (`REQUIRED` or legacy), and read-only `uat.md`. For justified
     `NOT_APPLICABLE`, skip HTML and verify preserved behavior; check
     `AVAILABLE_DOCS` against the spec and preserve `N/A` for non-UI scenarios.
     If an exemption contradicts a UI change or a UI scenario lacks anchors,
     stop and report the contract conflict for `__SPECKIT_COMMAND_SPECIFY__`.
   - **IF EXISTS**: Read `.sdd/memory/constitution.md` for governance
     constraints, `## Verification Obligations`, and `## Delivery Phase`.
   - Resolve Constitution-approved engineering decisions using
     `contract_check.py check-engineering-governance` and compare the initial
     run fingerprint before each selected task or resumed write. Invalid,
     altered, or missing references block affected writes; proposed deviations
     require `NEEDS_DECISION` and explicit governance approval.
   - Do not use `plan.md`, data-model, research, or API-contract artifacts as
     authority. Task owns work decomposition; Implement owns the technical
     design and repository structures required by the assigned tasks.
   - Never write protected paths: `spec.md`, `prototype.html`, `uat.md`,
     `decisions/`, `evidence/qa/`, `.sdd/memory/constitution.md`,
     `.sdd/memory/domain.md`, or `.sdd/workflows/runs/`.
   - Record Implementer self-check outputs strictly under `evidence/implement/`
     (never under `evidence/qa/` or `evidence/analyst/`).

4. **Prepare the selected invocation**:
   - Parse `tasks.md` for task phases, explicit `Depends:` edges, task type
     (`[FEATURE]`, `[BUGFIX]`, `[RESEARCH]`, `[DEMO]`, `[REFACTOR]`, or
     preserved legacy `[UAT]`), exact `Refs:`, `Mode:` for research, and
     `Done when:` conditions.
   - Reject missing/unknown types, retired `[BUILD]`, duplicate IDs, missing
     references, self-links, cycles, malformed research modes, `[RESEARCH]`
     depending on any non-`[RESEARCH]` task, `[BUGFIX]` missing an `F-###` ref,
     and legacy `[UAT]` depending directly on `[RESEARCH]`. Verify selected
     IDs exist and honor higher-numbered prerequisites as declared.
   - Apply Evidence Verification and Prerequisite Reporting below before
     choosing an approach for affected tasks and whenever new evidence
     invalidates it. Skip product setup and ignore-file edits for
     research-only or blocked work.
   - **Choose the technical approach**: Select the architecture, languages,
     libraries, component boundaries, testing mechanisms, and file paths that
     best satisfy the selected work, frozen outcomes, and Constitution.
     Decide autonomously even for high-impact or irreversible choices only
     where no ratified engineering decision constrains that choice. Record
     supporting citations in `## Research evidence` when used.
   - **Assess change impact**: Before editing, identify affected files,
     dependencies, observable contracts, and checks for behavior at risk.
   - Update or create project ignore files (`.gitignore`, `.dockerignore`, etc.)
     only when the selected implementation introduces generated artifacts.

5. **Execute assigned tasks in mixed-DAG dependency order**:
   - **Scope-limited execution**: Execute only `assigned_tasks`. Treat phase
     headings as organization, not permission to run unselected work.
   - **Respect dependencies**: A task is ready only after every task ID in its
     `Depends:` field is complete (and any direct `[RESEARCH]` prerequisite is
     not feasibility-blocked with `INFEASIBLE` / `UNRESOLVED` / `INCONCLUSIVE`).
     Use priority then ID among ready peers. Run tasks touching the same files
     sequentially even when logically independent.
   - **Apply each task's loaded guide**: Follow the exact execution steps,
     evidence contract, and check-off rules in `guides/<type>.md`.
   - **Legacy `[UAT]` tasks** (present only in older `tasks.md` files):
     - Locate the exact `UAT-*` in `uat.md` and treat `uat.md` as strictly
       read-only.
     - Satisfy its objective Pass Criteria through automated tests plus the
       deliverable check; do not rehearse the scenario by hand.
     - Never write `Status`, `Actual Result`, `Evidence`, `Deviation`, or
       human signoffs into `uat.md`, and leave every baseline field verbatim.
     - Never treat `FAILED`, `NOT_RUN`, or `UNVERIFIABLE` as completion.
     - Check off `[X]` only when every objective condition has a passing
       current-build result.

6. **Shared verification & progress rules**:
   - **Tests before code (mandatory)**: Follow Constitution
     `## Verification Obligations` (template defaults if absent) and each
     loaded guide's verification rules. Required tests must run from the
     project's standard test entry without an Agent session; their native
     output is the record.
   - **Cover real collaboration boundaries**: Do not use a test double or
     driver that bypasses the boundary it claims to cover.
   - **Reuse valid results**: Build-bound valid evidence is reused rather than
     re-run; blocked environments leave verification unverified.
   - **Failure isolation**: When a task fails or is blocked, leave it
     unchecked, record the failure or blocker with context, skip any selected
     tasks that directly or transitively depend on it (leaving them unchecked
     and reporting the upstream blocker), and continue executing remaining
     selected tasks whose dependencies are satisfied.
   - **Mark completed tasks `[X]`** in `tasks.md` only after verifying their
     type-specific evidence contract.

7. **Completion validation**:
   - Review actual changes against `assigned_tasks`, loaded guides, frozen
     contracts, and Constitution. Check failure paths, missing evidence,
     ownership boundaries, and unrelated edits.
   - Confirm `uat.md` is byte-for-byte unchanged and out-of-scope tasks remain
     unchanged.
   - Confirm no required test depends on an Agent for operation or judgment.
   - Validate task completion deterministically with
     `contract_check.py check-tasks --mode completion` where applicable.
   - If selected work is incomplete, failed, or blocked, report `PARTIAL`,
     `BLOCKED`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, or
     `SCOPE_EXCEEDED` rather than `COMPLETE`.

Note: This command assumes a valid typed task breakdown exists in `tasks.md`
(owned by `__SPECKIT_COMMAND_TASKS__`). If `tasks.md` is missing or
structurally invalid, report `BLOCKED` without invoking other Skills.

## Evidence Verification and Prerequisite Reporting

Only Task may add tasks or change edges (`__SPECKIT_COMMAND_TASKS__` owns the
task graph and `Depends:` edges; `__SPECKIT_COMMAND_RESEARCH__` or any
compliant producer owns research snapshots under `tests/research/` and Explore
assets under `tests/explore/`). Implement **MUST NOT** directly invoke or
delegate to other Skills, keep a cross-Skill request open, or store
session-recovery pointers in `tasks.md`. On resume with updated artifacts,
reload the original selection from `$ARGUMENTS`, revalidate `tasks.md`, and
recheck saved snapshots.

1. **Verify existing snapshots regardless of producer**: Recheck applicable
   snapshots under `tests/research/` and `tests/explore/` using
   `contract_check.py find-experiment-evidence --target-ref <ref> --json` where
   relevant. Reject stale, narrower-scope, or mismatched snapshots. A checkbox
   alone cannot establish feasibility.
2. **Finish independent ready work first**: Before stopping on a missing
   prerequisite or infeasible research chain, execute any remaining selected
   tasks whose `Depends:` chains, authorization, and evidence are satisfied,
   marking completed tasks `[X]`.
3. **Evaluate ready `[RESEARCH]` prerequisites from saved snapshots**: When a
   matching verified snapshot exists for an unchecked `[RESEARCH]` task in
   scope, cite it under `## Research evidence` in `tasks.md`. Check off (`[X]`)
   the `[RESEARCH]` task only when its finding is conclusive (`FEASIBLE` or
   supported `INFEASIBLE`/`FALSIFIED`):
   - `FEASIBLE`: resume and execute dependent selected work once all
     prerequisites hold.
   - `INFEASIBLE` / `FALSIFIED`: a supported negative answer completes the
     `[RESEARCH]` task and records its conclusion in `research_conclusions`.
     Adopt a verified compliant alternative if already available. If choosing a
     compliant alternative requires a distinct `TECH` investigation not yet
     modeled in `tasks.md`, report `NEEDS_PREREQUISITES` (allows dependent TECH
     evaluation without releasing blocked downstream delivery). With no
     compliant option, leave dependent delivery unchecked and report `BLOCKED`
     with conflicting constraints and sources.
   - `UNRESOLVED` or missing/stale snapshot: keep the `[RESEARCH]` task
     unchecked. If ready and awaiting investigation, report `NEEDS_EVIDENCE`
     with exact task metadata (`id`, `mode`, `question`, `refs`, `done_when`,
     `prior_snapshot`, `gap`).
4. **Report missing task-graph prerequisites without editing the graph**: When a
   new material evidence gap or invalidated assumption requires adding a
   `[RESEARCH]` task or updating `Depends:` edges in `tasks.md`, pause only the
   affected work and report `NEEDS_PREREQUISITES` with `original_selection`,
   `affected_tasks`, `refs`, `questions`, observed facts, prior citations, and
   deterministic `gap_fingerprint`.
5. **Preserve delivery truth**: Report added research IDs separately from the
   original scope, reused evidence, decisions, and blockers. Research never
   counts as delivery or Demo coverage.

## Domain Result Contract

Produce the same domain result for identical inputs and repository artifacts
regardless of caller; never branch on caller identity, start or advance a
workflow run, or emit routing fields (`next_skill`, `next_command`,
`next_step`, `dispatch`, `invoke`, `target_skill`). Always include
`completed_tasks`, `product_version`, `evidence_records`, `test_reports`,
`written_paths`, and `research_conclusions` (when any `[RESEARCH]` task was
evaluated):

- `COMPLETE`: every assigned task satisfies its type-specific guide, `Done when`
  condition, and required evidence contract on the current build.
- `PHASE_COMPLETED`: an intermediate verified `[REFACTOR]` stage completed both
  baselines cleanly with later authorized stages remaining.
- `NEEDS_PREREQUISITES`: one or more assigned tasks require incremental
  `[RESEARCH]` task additions or `Depends:` edge updates in `tasks.md`.
- `NEEDS_EVIDENCE`: one or more ready `[RESEARCH]` tasks in `tasks.md` lack
  valid current snapshot evidence.
- `NEEDS_DECISION`: an explicit human approval or governance/boundary choice
  is required, with `question`, `options` including `reject`, `affected_tasks`,
  and `summary`.
- `CONTRACT_CONFLICT`: frozen contract artifacts or Constitution boundaries
  contradict each other, with `conflicts`, `affected_tasks`, and `summary`.
- `SCOPE_EXCEEDED`: work would exceed authorized findings, refs, or files,
  with `affected_tasks`, `exceeded_refs`, and `summary`.
- `PARTIAL`: some assigned tasks completed while remaining assigned tasks
  failed or remain blocked by unresolved/infeasible upstream dependencies.
- `BLOCKED`: invalid/missing/retired task type, missing guide, empty selection,
  invalid contract/graph, declined gate decision, environment failure, or
  conclusive `INFEASIBLE` constraints without a compliant alternative.

## Done When

- [ ] Explicit non-empty `assigned_tasks` validated; zero missing, unknown, or
      retired `[BUILD]` tasks executed
- [ ] Only the matching `.sdd/commands/implement/guides/<type>.md` files loaded
      on demand; zero unused guides or unauthorized permissions escalated
- [ ] Every completed task marked `[X]` only with type-appropriate current-build
      evidence (`research_evidence_verified` updated under `## Research evidence`
      for verified `[RESEARCH]` tasks; self-check outputs under
      `evidence/implement/`); wrong-type evidence rejected;
      failed/blocked/infeasible-dependent tasks remain unchecked
- [ ] `uat.md`, `evidence/qa/`, and protected governance/contract/decision/engine-state
      paths untouched; exploratory work isolated inside `tests/explore/`
- [ ] Structured domain outcome and evidence summary reported without
      cross-Skill routing directives

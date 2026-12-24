# Implement Guide: `BUGFIX` Tasks

Load this guide on demand when `assigned_tasks` includes one or more `[BUGFIX]` tasks.
This guide never expands permissions beyond the human `FIX_AUTHORIZATION`,
`assigned_tasks`, `excluded_tasks`, and read-only contract/triage files.

## 1. Entry Inputs & Scope Boundaries

- Verify the task cites at least one stable `F-###` finding ID in `Refs:`.
- Load the triage record (`acceptance.md` or `bugs/<id>/bug.md` +
  `bug-package.json`), verified human `FIX_AUTHORIZATION` (`included` and
  `excluded` `F-###` scope), target `product_version`, and any applicable
  approved contract (0 or 1; never substitute a newer draft contract).
- Keep `contract.json`, `prototype.html`, `uat.json`, `decisions/`,
  `.sdd/memory/constitution.md`, `.sdd/memory/domain.md`, and
  `.sdd/workflows/runs/` untouched. Never touch `.sdd/feature.json` or
  fabricate a Feature contract for standalone bugs.
- Do not modify excluded findings or unrelated modules.

## 2. Execution Workflow

1. **Verify defect & root cause**: Confirm the recorded reproduction, root
   cause (`path:line`), and expected behavior against the applicable approved
   contract (or confirmed expectation). If the root cause does not hold or a
   shared cause requires expanding scope beyond authorized `F-###` items or
   files, **stop** the affected fix immediately.
2. **Reproduce before changing product code**: Reproduce the failure on the
   earlier build/state with safe sample data. Manual reproduction is diagnostic
   only.
3. **Establish a failing regression test first**: At the lowest applicable
   layer, write or reuse an agent-independent automated regression test wired
   into the project's standard test entry. Observe and record it **failing**
   on the unfixed build/state (`BEFORE_FIX` / `before_status: "FAILED"`).
4. **Apply the minimal scoped fix**: Fix only the confirmed root cause inside
   the authorized fix boundary without changing unrelated behavior or
   contracts.
5. **Verify impact scope & recovery**: Run the regression test plus affected
   existing tests, collaboration boundaries, UI rendering (if UI-affecting),
   and deliverable usability checks on the fixed build (`AFTER_FIX` /
   `after_status: "PASSED"`).

## 3. Required Evidence & Completion Contract

- Deterministic defects require reproducible **before-fix FAILED / after-fix
  PASSED** regression proof under comparable conditions, linked to `F-###` and
  bound to the fixed `product_version`:
  - Option A: Matching `PASSED` `EVD-###` with `evidence_kind: "REGRESSION_CHECK"`,
    `method.kind: "automated_test"`, `method.reproducible: true`, and
    `actual_result.before_after` containing `before_status: "FAILED"`,
    `after_status: "PASSED"`, `comparable_conditions: true`, non-empty
    `before_product_version != after_product_version`, and
    `after_product_version` matching the target build; OR
  - Option B: Both a `BEFORE_FIX` JUnit XML report (from the earlier build
    showing the bound `test_id` `FAILED`) and an `AFTER_FIX` JUnit XML report
    (from the fixed build showing that same `test_id` `PASSED` with zero
    failures), explicitly bound to the task ID or every cited `F-###` finding
    via `target_tests` (preferred for multi-fix runs) or `target_refs`. Unbound
    JUnit pairs never satisfy a `[BUGFIX]` task.
- Wrong-type evidence **never** satisfies `[BUGFIX]`: `REPRODUCTION` alone,
  manual observation, `EXPERIMENT_RUN`, `SOURCE_INSPECTION`,
  `BEHAVIOR_BASELINE`, `REFACTOR_TARGET_CHECK`, `UAT_EXECUTION`, `AFTER_FIX`
  without `BEFORE_FIX`, `NOT_RUN`, or `UNVERIFIABLE` records do **not**
  complete `[BUGFIX]`.
- Record repair verification links append-only in `acceptance.md` (when
  Feature-backed) without rewriting prior rounds, builds, or human signoffs.

## 4. Check-Off Conditions & Failure Handling

- Mark `status: "COMPLETED"` and append `verified_evidence_refs` in `tasks.json` (via controlled field-level update) **only** when the authorized `F-###` root cause is
  fixed within scope, the before/after regression proof is valid on the fixed
  build, and affected boundaries/checks pass.
- If the root cause is invalidated or fixing requires expanding findings,
  modules, or contract expectations, leave the task unchecked and report
  `SCOPE_EXCEEDED` (or `NEEDS_DECISION` / `BLOCKED` when a new decision or
  clarification is needed).
- If the regression test still fails, cannot reproduce before the fix, or lacks
  environment access, leave the task unchecked, skip dependents, and report
  `PARTIAL` or `BLOCKED` with exact diagnostics.

# Implement Guide: `FEATURE` Tasks

Load this guide on demand when `assigned_tasks` includes one or more `[FEATURE]` tasks.
This guide never expands permissions beyond the active authorization, `assigned_tasks`,
`excluded_tasks`, and read-only contract files.

## 1. Entry Inputs & Scope Boundaries

- Read the assigned task's `refs`, `depends`, and `done_when` by `task_id` from `tasks.json` (using `contract_check.py read-artifact --kind tasks` or `sdd core read`).
- Read the referenced items from frozen `contract.json`, applicable `prototype.html` (`REQUIRED`),
  read-only `uat.json` (by `uat_id`), and Constitution `## Verification Obligations` (template
  defaults apply if absent) plus `## Delivery Phase`.
- Keep `contract.json`, `prototype.html`, `uat.json`, `.sdd/memory/constitution.md`,
  `.sdd/memory/domain.md`, `decisions/`, and `.sdd/workflows/runs/` untouched.
- Never alter frozen requirements, UI anchor contracts, or UAT expectations to
  make failing code or tests pass.
- Under `OFFLINE_ITERATION`, replace obsolete logic in place without adding
  legacy compatibility or migration branches. Under `ONLINE_MAINTENANCE`, keep
  behavior released at or after the `Compatibility Baseline` intact.

## 2. Execution Workflow

1. **Assess change impact**: Before editing, identify affected modules,
   dependencies, observable contracts, collaboration boundaries, and existing
   tests at risk.
2. **Design and write automated tests first**: For every new or changed
   deterministic behavior, write unit and applicable cross-boundary integration
   tests first and observe them fail because the target behavior is missing.
   Wire every required test into the project's standard test entry so it runs
   without an Agent session.
3. **Implement product behavior**: Realize the exact requirement, edge cases,
   error paths, and state transitions. When `prototype.html` is `REQUIRED`
   (or legacy), reproduce its visual styling, layout, component hierarchy,
   interactions, responsive behavior, and states verbatim. For justified
   `NOT_APPLICABLE`, skip HTML and preserve existing non-UI behavior.
4. **Verify real product & boundaries**:
   - **Unit**: normal, error, boundary, state change, recovery, and affected
     existing behavior.
   - **Integration**: real collaboration boundaries with assertions on results,
     related state, persistence, and forbidden side effects (no test double
     that bypasses the boundary under test).
   - **UI**: verify every applicable UI `[FEATURE]` on the real rendered product
     against the approved prototype anchors and fix deviations before exit.
   - **Deliverable**: confirm the actual build starts in the declared acceptance
     environment and reaches the agreed entry, reusing valid current-build
     integration results.

## 3. Required Evidence & Completion Contract

- Bind every result to the current `product_version` (and `contract_id` /
  `contract_revision` when contract-backed).
- Valid evidence:
  - Passing native standard-entry `test_reports` (JUnit XML, digest-checked,
    no DOCTYPE, zero failed cases, not skipped-only), and/or
  - Matching `PASSED` `EVD-###` records with `evidence_kind` in
    `UAT_EXECUTION` or `REGRESSION_CHECK`, `method.kind` in `automated_test`
    or `live_product_run`, and `method.reproducible: true`.
- Wrong-type evidence **never** substitutes for `[FEATURE]` verification:
  `EXPERIMENT_RUN`, `SOURCE_INSPECTION`, `REPRODUCTION`, `BEHAVIOR_BASELINE`,
  `REFACTOR_TARGET_CHECK`, `demo_execution`, `manual_observation`, `FALSIFIED`,
  `NOT_RUN`, and `UNVERIFIABLE` records do **not** satisfy `[FEATURE]`.
- Keep objective conditions automated; subjective judgments stay for human
  acceptance.

## 4. Check-Off Conditions & Failure Handling

- Mark `status: "COMPLETED"` and append `verified_evidence_refs` in `tasks.json` (via controlled field-level update `update-artifact` / `sdd core update`) **only** when:
  - `Done when:` holds on the current build,
  - every required automated test was discovered and passed from the standard
    entry without an Agent session,
  - applicable UI rendering matches the approved prototype anchors, and
  - no required test failed, was skipped, filtered, stale, or bound to another
    build or contract revision.
- On missing prerequisite research, report `NEEDS_PREREQUISITES` or
  `NEEDS_EVIDENCE` without editing the task graph.
- On contract conflict, missing environment/data, or unverified deliverable,
  leave the task unchecked, skip dependents, and report `PARTIAL` or `BLOCKED`
  with exact blockers.
- On scope expansion beyond authorization or `assigned_tasks`, stop affected
  work and report `SCOPE_EXCEEDED`.

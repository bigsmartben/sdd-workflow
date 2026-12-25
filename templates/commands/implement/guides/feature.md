# Implement Guide: `FEATURE` Tasks

Load on demand only when `assigned_tasks` includes `[FEATURE]` tasks.

## Goal

Deliver production feature capabilities in place within owning `SYS/SUB/CMP` modules, strictly matching frozen `contract.json`, `uat.json`, and applicable `prototype.html` with test-first automated verification.

## What

1. **Ground scope & delivery phase**: Read the assigned task (`sdd core read --kind tasks`), referenced `contract.json` / `uat.json` items, applicable `prototype.html` (`REQUIRED`), and `.sdd/memory/constitution.md` (`## Verification Obligations` & `## Delivery Phase`). Under `OFFLINE_ITERATION`, replace obsolete logic in place without legacy compatibility shims; under `ONLINE_MAINTENANCE`, preserve the `Compatibility Baseline`.
2. **Write failing automated tests first**: Write unit and applicable cross-boundary integration tests wired into the standard test entry (running without an Agent session) and observe them fail because the target behavior is missing.
3. **Implement in place**: Reuse existing module abstractions and realize normal, edge, error, and state-transition behavior. When `prototype.html` is `REQUIRED`, reproduce its visual styling, layout, component hierarchy, interactions, responsive behavior, and states verbatim (skip HTML for justified `NOT_APPLICABLE`).
4. **Verify across layers**: Pass Unit, real-boundary Integration (asserting return values, state, persistence, and forbidden side effects without boundary-bypassing doubles), real rendered UI checks against prototype anchors, and Deliverable startup in the acceptance environment.

## What NOT

- Never stack parallel duplicate components alongside existing modules or alter `contract.json`, `prototype.html`, `uat.json`, `decisions/`, or `evidence/qa/`.
- Never substitute exploratory, baseline, or manual-only records for current-build automated `test_reports` (digest-checked JUnit XML, zero failures) or reproducible `PASSED` `UAT_EXECUTION` / `REGRESSION_CHECK` `EVD-###` records.

## How to Verify

- Mark `status: "COMPLETED"` with `verified_evidence_refs` via `sdd core update` only when `done_when` holds on the current `product_version`, standard-entry automated tests pass with zero skips/failures on required cases, rendered UI matches `prototype.html` anchors, and no obsolete local dead paths remain. Otherwise leave `PENDING` and report `PARTIAL`, `NEEDS_PREREQUISITES`, `NEEDS_DECISION`, `SCOPE_EXCEEDED`, or `BLOCKED`.

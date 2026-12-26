# Implement Guide: `REFACTOR` Tasks

Load only when `assigned_tasks` includes `REFACTOR` tasks.

## Goal

Execute staged structural consolidation inside `scope.included` while proving both `BEHAVIOR_BASELINE` invariance and `REFACTOR_TARGET_CHECK` improvement.

## What

1. Load `refactors/<REF-###>/<vN>/work-package.json`, `REFACTOR_AUTHORIZATION`, `.sdd/governance.json` `delivery_phase`, and 0/1/N approved contracts.
2. Add characterization tests where external invariants are under-protected, migrate strictly inside `scope.included` and outside `scope.excluded`, and remove superseded internal dual-track paths (`OFFLINE_ITERATION`) or preserve `compatibility_baseline` (`ONLINE_MAINTENANCE`).
3. Re-run and record both post-stage `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` `EVD-###.json` checks on the target `product_version`.

## What NOT

- Never introduce unapproved behavior changes, edit outside `scope.included`, create a Feature contract, or modify `.sdd/feature.json`, approved contracts, `DEC-###.json`, or `evidence/qa/`.

## How to Verify

- Mark `status: "COMPLETED"` only when both fresh, version-bound `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` `EVD-###.json` records pass with zero unauthorized residue (`PHASE_COMPLETED` for intermediate stage, `COMPLETE` when all pass).

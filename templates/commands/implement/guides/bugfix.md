# Implement Guide: `BUGFIX` Tasks

Load only when `assigned_tasks` includes `BUGFIX` tasks.

## Goal

Fix authorized `F-###` root causes inside owning `SYS/SUB/CMP` modules with reproducible before-fix failing / after-fix passing automated regression proof.

## What

1. Read `F-###` refs in `acceptance.json` or `bugs/<id>/bug-package.json`, human `FIX_AUTHORIZATION`, target `product_version`, and any approved contract.
2. Reproduce safely, add an agent-independent standard-entry regression test at the lowest layer, and record it failing (`BEFORE_FIX` / `FAILED`). Filter the unified entry to the reproducer. Avoid a release build when a lower layer reproduces the defect.
3. Apply minimal root-cause repair inside the authorized owning boundary, re-run regression (`AFTER_FIX` / `PASSED`) and impacted checks on the fixed build, and append verification links to `acceptance.json` (when Feature-backed).

## What NOT

- Never apply caller-side workaround patches or expand beyond authorized `F-###` scope (`SCOPE_EXCEEDED`).
- Never fabricate a Feature contract, touch `.sdd/feature.json` for standalone bugs, or edit contracts, `DEC-###.json`, or `evidence/qa/`.

## How to Verify

- Set `status: "COMPLETED"` with `verified_evidence_refs` only with comparable version-bound `BEFORE_FIX` `FAILED` and `AFTER_FIX` `PASSED` regression proof (`REGRESSION_CHECK` `EVD-###.json` carrying `actual_result.before_after`, or structured `$defs.testReport` objects with the same test IDs) and zero regressions; emit the passing `AFTER_FIX` `REGRESSION_CHECK` path in `evidence_records`.

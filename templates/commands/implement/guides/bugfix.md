# Implement Guide: `BUGFIX` Tasks

Load only when `assigned_tasks` includes `BUGFIX` tasks.

## Goal

Repair authorized `F-###` root causes in the owning `SYS/SUB/CMP` module.

## What

1. Match the finding in `acceptance.json` or the bug package with
   `FIX_AUTHORIZATION`, product version and any applicable approved contract.
2. Reproduce safely with a failing agent-independent test at the lowest
   sufficient layer. Filter the standard entry to the reproducer.
3. Repair the root cause. Rerun the regression and impacted checks on the
   fixed build. Append verification links for Feature-backed findings.

## What NOT

- Never patch callers around the defect or expand beyond the approved finding.
  Keep standalone bugs outside Feature state.

## How to Verify

- Show comparable `BEFORE_FIX` failure and `AFTER_FIX` success for the same
  cases. Return the passing `REGRESSION_CHECK` path in `evidence_records`
  with `actual_result.before_after` citing the failing evidence. Confirm
  the repair introduces no regressions.

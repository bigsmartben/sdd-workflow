# Implementing `BUGFIX` tasks

Load only when `assigned_tasks` includes `BUGFIX` tasks.

## Goal

Diagnose and correct each authorized `F-###` defect in its owning module.

## What

- Match the finding in `acceptance.json` or the bug package to
  `FIX_AUTHORIZATION`, the product version and any applicable approved contract.
- Reproduce the deviation and trace it to the first incorrect decision or
  state change. Explain the cause with source and runtime evidence. Check
  why existing tests missed it and which other callers share the failure.
- Automate the regression at the lowest sufficient layer. Filter the
  standard test entry to that case and confirm the suspected mechanism
  causes the failure before editing the product.
- Repair the defect at its source. Rerun the same case and affected checks
  on the fixed build. Append verification links for Feature-backed findings.

## What NOT

- Revise the diagnosis when evidence contradicts it. If the required repair
  exceeds the authorization, report the gap before editing. Avoid caller
  workarounds. Keep standalone bugs outside Feature state.

## How to Verify

- Show `BEFORE_FIX` failure and `AFTER_FIX` success with the same inputs and
  assertions under comparable conditions. For `REGRESSION_CHECK`, return the
  passing record in `evidence_records` with `actual_result.before_after`
  citing the failure. Report any regressions in affected behavior.

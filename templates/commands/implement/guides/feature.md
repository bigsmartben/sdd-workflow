# Implement Guide: `FEATURE` Tasks

Load only when `assigned_tasks` includes `FEATURE` tasks.

## Goal

Deliver production feature capabilities in place within owning `SYS/SUB/CMP` modules matching frozen `contract.json`, `uat.json`, and applicable `prototype.html` with test-first automated verification.

## What

1. Read assigned task (`sdd core read --kind tasks`), referenced `contract.json` / `uat.json` items, applicable `prototype.html`, and `.sdd/governance.json` (`verification_obligations`, `delivery_phase`).
2. Write failing standard-entry unit and real-boundary integration tests first (agent-independent).
3. Implement in place reusing existing abstractions (no shims under `OFFLINE_ITERATION`; honor `compatibility_baseline` under `ONLINE_MAINTENANCE`). Match the approved `prototype.html` styling, layout, navigation, interactions and states. Replace simulations with real integrations and test persistence, side effects and permissions including direct requests.
4. Map objective UAT conditions to sufficient Unit or Integration results (real boundaries, side effects asserted). Reuse equivalent checks. Verify actual Deliverable startup, applicable rendered UI against anchors and remaining real-product gaps.

## What NOT

- Never add parallel duplicate modules or edit `contract.json`, `prototype.html`, `uat.json`, `DEC-###.json`, or `evidence/qa/`.
- Never substitute manual-only or exploratory records for current-build `test_reports` (native case results) or reproducible `PASSED` `UAT_EXECUTION`/`REGRESSION_CHECK` `EVD-###.json`.

## How to Verify

- For UI tasks compare each linked scenario and viewport under equivalent locale, role and fixture conditions. Record `actual_result.ui_checks` per the evidence schema, citing UAT and `proto:` refs. Bind contract, prototype and UAT in `contract_ref.content_digests`, paired renders and executable assertion reports in `artifacts` and `source_digests`. Fix deviations or return scope changes upstream.
- Set `status: "COMPLETED"` with `verified_evidence_refs` via `sdd core update` only when `done_when` passes on current `product_version` with zero required skips/failures and no obsolete local dead paths.

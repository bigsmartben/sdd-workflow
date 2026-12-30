---
description: Independent QA deliverable, architectural boundary, and convergence verification (VERIFY) plus strictly zero-write gap audit (AUDIT).
script: scripts/python/check_prerequisites.py --json --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as target scope, build/evidence refs, and package paths.

## Goal

Owned exclusively by context-isolated `sdd-qa` (`VERIFY` | `AUDIT`; defaults to `AUDIT`).
Establish independent current-build engineering truth: verify live deliverables, standard-entry automated tests, and `SYS/SUB/CMP` architectural compliance (`VERIFY`, writing only `evidence/qa/EVD-###.json`), or inventory gaps strictly read-only (`AUDIT`, zero writes).

## What

1. Run `{SCRIPT}` (passing `--refactor-package`, `--bug-package`, or `--explore-dir` plus `--authorization <authorization_path>` from args when non-Feature, and `--no-persist` in `AUDIT`). Load frozen contract/work package, optional `tasks.json` (**never trust `status: "COMPLETED"` without live evidence**), and `.sdd/governance.json` (`boundaries`, `allowed_dependencies`, `delivery_phase`, `verification_obligations`). Return `CONTRACT_CONFLICT` if approved artifacts contradict each other or governance.
2. Audit every `FR-###`, `SC-###`, prototype anchor, `UAT-###`, `F-###`, refactor dual baseline, and `SYS/SUB/CMP` boundary against `verification_coverage[]` and live build-bound results (reuse only when `product_version`, environment, contract revision, and `source_digests` match with zero skips/failures). Flag missing layers, boundary-bypassing doubles, agent-dependent tests, stale/conflicting reports, unverified rendered UI, cross-layer dependency violations, parallel duplicate modules, and dead shims under `OFFLINE_ITERATION`.
3. **`VERIFY`**: Keep required subjective judgments pending until the user supplies them. Engineering readiness grants no human signoff. Use the supplied `test_reports` and `evidence_records` with `sdd core verify-evidence`. Inspect raw artifacts, real boundaries, meaningful assertions, negative cases and forbidden side effects independently. Reuse valid results across Roles including live model checks. Supplement only missing, failed, invalidated or affected cases through the standard verification entry (or refactor dual baselines / isolated `tests/explore/` runs). Write isolated `EVD-###.json` strictly under `evidence/qa/`. Report `BLOCKED` or `NEEDS_EVIDENCE` on tooling/env/evidence gaps (never `CONVERGED` or `INFEASIBLE`); emit `CONVERGED`, `DELIVERABLE_READY`, `REFACTOR_VERIFIED`, `PHASE_COMPLETED`, `DEVIATIONS_FOUND`, `REGRESSION_DETECTED`, `TARGET_NOT_MET`, or `REMEDIATION_SPEC_READY` with deduplicated `remediation_items` and deterministic `gap_fingerprint`.
4. **`AUDIT` (zero writes)**: Emit `CONVERGED`, `ALREADY_SATISFIED`, `GAPS_INVENTORIED`, `REMEDIATION_SPEC_READY`, `CONTRACT_CONFLICT`, `SCOPE_EXPANSION_REQUIRED`, or `BLOCKED` with severity-graded findings.

## What NOT

- Never write any file in `AUDIT`, and never write outside `evidence/qa/` in `VERIFY`. While `.sdd/governance.json` is `UNRATIFIED`, read-only `AUDIT` must never apply seed values as approved delivery phase or constraints.
- Never edit `tasks.json`, code, tests, contracts, `uat.json`, `prototype.html`, `.sdd/governance.json`, `acceptance.json`, `DEC-###.json`, or `evidence/implement/` / `evidence/architect/`. Never dispatch other Roles.

## How to Verify

- Confirm zero writes in `AUDIT` (and strictly `evidence/qa/` writes in `VERIFY`), current-build standard-entry evidence backing every passing verdict, zero `SYS/SUB/CMP` violations, and structured `remediation_items` + `gap_fingerprint` for every remaining gap.
- For UI verification independently compare the approved HTML and real build for every authorized UI scenario and viewport with equivalent locale, role, fixture and state. Judge paired renders against `allowed_variation` and executable assertions against observable outcomes, including real integrations outside DEMO mocks. Record `actual_result.ui_checks` per evidence schema with UAT and `proto:` refs, frozen contract, UAT and HTML digests, and report paths in both `artifacts` and `source_digests`. Block unresolved differences. Route intentional changes upstream.
- Emit only declared mode outcomes with `product_version`, `evidence_records` (current-build `evidence/qa/EVD-###.json` paths bound to `product_version` and `contract_id`/`contract_revision` when Feature-backed), `evidence_refs` (`EVD-###` IDs), `required_conditions` (`[{"condition_ref","layer"}]` covering authorized `FR`/`SC`/`UAT`/`F-###`/`proto`), `required_verifications` (`[{"condition_ref","layer","evidence_refs":["EVD-###"]}]` including at least one passing `DELIVERABLE` entry for Feature delivery; for `BUGFIX` `regression: true`, record `actual_result.before_after` on QA's `EVD-###.json` or also include the verified `REGRESSION_CHECK` `EVD-###` ID in `evidence_refs`), `remaining_obligations`, and `summary` (and structured `$defs.testReport` objects in `test_reports` if citing native reports, never bare paths).

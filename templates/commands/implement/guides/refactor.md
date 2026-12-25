# Implement Guide: `REFACTOR` Tasks

Load on demand only when `assigned_tasks` includes `[REFACTOR]` tasks.

## Goal

Execute staged structural consolidation strictly inside authorized `included` boundaries while proving both external behavior invariance (`BEHAVIOR_BASELINE`) and target structural/performance improvement (`REFACTOR_TARGET_CHECK`).

## What

1. **Verify pre-change baselines & delivery phase**: Load `refactors/<REF-###>/<vN>/work-package.json`, `spec.md`, human `REFACTOR_AUTHORIZATION`, and 0/1/N approved contracts. Under `OFFLINE_ITERATION`, consolidate in place and remove obsolete dual-track internal paths; under `ONLINE_MAINTENANCE`, preserve the `Compatibility Baseline` and follow the cutover/recovery plan.
2. **Add protection tests & migrate in bounds**: Strengthen characterization/invariant tests where external behavior, error semantics, ordering, or side effects are under-protected (passing before and after), execute the assigned migration stage strictly inside `included` and outside `excluded` paths, and eliminate residual bypass writes, forbidden dependency edges, or leftover dual-track shims.
3. **Re-verify dual baselines on target build**: Run and record both reproducible post-stage `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` checks on the target `product_version` (using deterministic tooling for write-ledger/digest tracking).

## What NOT

- Never smuggle unapproved external behavior changes into a refactor, edit paths outside `included` (`SCOPE_EXCEEDED`), fabricate a Feature contract, or modify `.sdd/feature.json`, approved contracts, `decisions/`, or `evidence/qa/`.

## How to Verify

- Mark `status: "COMPLETED"` with `verified_evidence_refs` via `sdd core update` only when **both** fresh, version-bound `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` `EVD-###` records pass reproducibly on the target build with zero unauthorized residue; emit `PHASE_COMPLETED` for an intermediate stage or `COMPLETE` when all assigned stages pass (apply the recovery plan and report `PARTIAL` or `BLOCKED` if either baseline fails).

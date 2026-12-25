---
description: Unified independent QA deliverable, architectural boundary, and convergence verification (VERIFY) plus strictly read-only gap audit (AUDIT).
script: scripts/python/check_prerequisites.py --json --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as target scope, build/evidence references, and package paths.

## Goal

Owned exclusively by independent Role `sdd-qa` (`VERIFY` or `AUDIT`, defaulting to `AUDIT`; context-isolated from `sdd-analyst` and `sdd-implementer`).
Provide the final independent engineering truth check: verify that live deliverables pass standard-entry automated tests, fulfill every frozen obligation, obey ratified `SYS/SUB/CMP` architectural boundaries without parallel dead-code bloat, and reach convergence (`VERIFY`, writing only isolated `evidence/qa/` records), or perform a **STRICTLY READ-ONLY** convergence/gap inventory with zero writes (`AUDIT`).

## What

1. **Load minimal authority without crawling `.sdd/`**:
   - Run `{SCRIPT}` from repository root (passing `--refactor-package`, `--bug-package`, or `--explore-dir` for non-Feature packages without touching `.sdd/feature.json`, or use explicit target paths in `$ARGUMENTS`).
   - Load governing authority: frozen `contract.json` v2.0, `prototype.html`, and `uat.json` v1.0 (skipping HTML/anchors for justified `NOT_APPLICABLE`), or specialist work/bug/explore packages, `tasks.json` (optional in pre-task `AUDIT`; **completion claims are not evidence**—audit every task regardless of `status`), and `.sdd/memory/constitution.md` (`## Verification Obligations`, `## Delivery Phase`, and `Repository Architecture` `SYS-*`, `SUB-*`, `CMP-*` boundary map; Do not infer product contracts, interfaces, or invariants from the Constitution).
   - If approved artifacts contradict each other or conflict with Constitution principles, stop affected assessment and return `CONTRACT_CONFLICT`.
2. **Intent inventory** & **Verification map**:
   - Map every applicable `FR-###`, `SC-###`, prototype anchor, `UAT-###` outcome, `F-###` finding, refactor dual baseline, and `SYS/SUB/CMP` boundary against `verification_coverage[]` (`UNIT`, `INTEGRATION`, `DELIVERABLE`) and actual current-build results.
   - Reuse results that are still valid per Constitution's build-bound reuse rule (`product_version`, runtime environment, contract revision, and `source_digests` all match live build with zero failures/skips).
   - **Treat each of the following as remaining work even when the task `status` is `COMPLETED`**:
     - an objective condition with no test case at its required layer;
     - missing assertions on collaboration boundaries, state, persistence, or forbidden side effects;
     - a required test that depends on an Agent to operate or judge;
     - a required test filtered, skipped, or executed zero times from the standard entry;
     - a result that failed, conflicts, or is bound to another build, contract revision, or changed source (stale);
     - a test double or direct driver that bypasses the boundary it claims to cover;
     - a UI `[FEATURE]` or `[DEMO]` without real rendered verification against prototype anchors;
     - **architectural boundary erosion or additive bloat**: cross-layer reverse dependencies violating `SYS/SUB/CMP` / `blueprint.md`, unapproved parallel duplicate modules (`HIGH` / `CRITICAL`), or uncleaned obsolete dual-track paths under `OFFLINE_ITERATION`.
3. **Execute by Mode**:
   - **`VERIFY` (Unified Deliverable Verification, Boundary Check & Convergence Verdict)**:
     - Execute the project's standard verification entry for any missing or stale verification layers / refactor dual baselines (`BEHAVIOR_BASELINE` & `REFACTOR_TARGET_CHECK`) / isolated `tests/explore/` runs, and inspect `written_paths` / diff for architectural boundary compliance and clean in-place evolution.
     - Write isolated QA verification `EVD-###` records **strictly under `evidence/qa/`**.
     - Report `BLOCKED` on missing tools/environment blocks (never `CONVERGED`, `PASS`, or `INFEASIBLE`); otherwise emit unified convergence verdict (`CONVERGED` / `DELIVERABLE_READY` / `REFACTOR_VERIFIED` / `PHASE_COMPLETED`, or `REMEDIATION_SPEC_READY` with deduplicated `remediation_items` and deterministic `gap_fingerprint`).
   - **`AUDIT` (**STRICTLY READ-ONLY** — zero file writes)**:
     - Audit existing code, evidence, and boundaries read-only (`missing`, `partial`, `contradicts`, `unrequested`) and emit `CONVERGED`, `ALREADY_SATISFIED`, `GAPS_INVENTORIED`, `REMEDIATION_SPEC_READY`, `CONTRACT_CONFLICT`, `SCOPE_EXPANSION_REQUIRED`, or `BLOCKED` with a concise severity-graded findings table.

## What NOT

- Never create, modify, append to, renumber, or delete `tasks.json`, and never toggle task `status`.
- Never modify product source code, formal tests, `contract.json`, `prototype.html`, `uat.json` (Never rewrite the UAT baseline in Converge; never rewrite the UAT baseline), `.sdd/feature.json`, `.sdd/memory/constitution.md`, `evidence/implement/`, `evidence/analyst/`, or `decisions/`.
- Never write ANY file in `AUDIT` mode, crawl `.sdd/` internals, invoke other Roles/Commands, or emit routing directives.

## How to Verify

- Confirm zero writes occurred in `AUDIT` mode (and writes in `VERIFY` stayed strictly under `evidence/qa/`), every `CONVERGED` / `DELIVERABLE_READY` / `REFACTOR_VERIFIED` claim is backed by current-build standard-entry evidence and zero `SYS/SUB/CMP` boundary or parallel-bloat violations, and any remaining in-scope gap carries structured `remediation_items` (`finding_id`, `source_refs`, `gap_type`, `severity`, `recommended_task_type`, `correction_target`, `reverification_conditions`) plus `gap_fingerprint`.

## Domain Result Contract

- **`VERIFY` mode**: `CONVERGED` (`product_version`, `required_conditions`, `remaining_obligations`, `evidence_refs`, `summary`), `DELIVERABLE_READY` (`product_version`, `evidence_refs`, `summary`), `REFACTOR_VERIFIED` / `PHASE_COMPLETED`, `REMEDIATION_SPEC_READY` (`findings` / `remediation_items`, `gap_fingerprint`, `summary`), `DEVIATIONS_FOUND` / `REGRESSION_DETECTED` / `TARGET_NOT_MET`, `CONTRACT_CONFLICT`, `SCOPE_EXPANSION_REQUIRED`, `NEEDS_EVIDENCE`, or `BLOCKED`.
- **`AUDIT` mode** (zero writes): `CONVERGED`, `ALREADY_SATISFIED`, `GAPS_INVENTORIED`, `REMEDIATION_SPEC_READY` (`remediation_items`, `gap_fingerprint`, `summary`), `CONTRACT_CONFLICT`, `SCOPE_EXPANSION_REQUIRED`, or `BLOCKED`.

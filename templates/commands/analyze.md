---
description: Independent read-only QA audit of pre-freeze specifications and architectural fit (SPEC_REVIEW) or post-planning task coverage and module evolution (TASK_REVIEW).
script: scripts/python/check_prerequisites.py --json --require-spec --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as review scope, target artifact paths, and snapshot bindings.

## Goal

Owned exclusively by independent Role `sdd-qa` (`SPEC_REVIEW` or `TASK_REVIEW`; context-isolated from `sdd-analyst` and `sdd-implementer`).
Act as the strictly read-only pre-freeze and pre-execution quality & architectural coherence gatekeeper: block ambiguous/untestable specifications, omitted domain rules, and parallel additive feature duplication before freeze (`SPEC_REVIEW`), and block incomplete obligation coverage, broken task DAGs, or boundary-eroding task decomposition before coding (`TASK_REVIEW`).

## What

1. **Load minimal target artifacts without crawling `.sdd/`**:
   - Run `{SCRIPT}` once from repository root (passing `--refactor-package`, `--explore-dir`, or `--bug-package` for non-Feature packages without touching `.sdd/feature.json`; require `tasks.json` only in `TASK_REVIEW`, or inspect explicit target paths supplied in `$ARGUMENTS`).
   - Read `.sdd/memory/constitution.md` (`## Verification Obligations`, `## Delivery Phase`, and `SYS/SUB/CMP` boundaries—Constitution violations are always `CRITICAL`), `blueprint.md`, and matched rules from `.sdd/contracts/domain-rules.json` (`sdd core read --kind domain-rules`).
2. **Mode `SPEC_REVIEW` (Pre-Freeze Specification, Domain & Architectural Fit Audit)**:
   - Audit `contract.json` (v2.0), applicable `prototype.html` (`REQUIRED`; verify justified `NOT_APPLICABLE` has zero UI changes), and expectation-only `uat.json` (v1.0)—or specialist Research/Demo, Refactor (dual baselines, disjoint `included`/`excluded`), Bug (`REPRODUCED` evidence, owning-module fix boundary, `SPEC_CONFORMING` separated from `FIX`), or Architect proposals—without requiring `tasks.json`.
   - **Architectural fit & anti-additive-bloat check**: verify the draft anchors to existing `SYS/SUB/CMP` boundaries and evolves existing capabilities (`REVISE`) rather than introducing duplicate parallel features or unapproved cross-boundary coupling.
   - **Independent domain coverage**: independently determine applicable `DOM-*` and `XDOM-*` rules from user intent and repository evidence (never blindly adopt Author's declared denominator; flag `OMITTED_DOMAIN_DETECTED` and reject unsubstantiated exemptions), require 100% per-dimension coverage (`confirmed_scope`, `delivery_obligations`, each `DOM-*`, `cross_domain`, `acceptance_mapping`) with zero unresolved `CRITICAL` items, and emit `qa_coverage_report` bound to live `target_digest`, `target_revision`, `rules_version`, and `confirmed_gate_id` / `scope_snapshot_digest` (using exact `conclusion` enums `PASS | FAIL | DISPUTED | DEFERRED | UNAUTHORIZED | CONDITIONAL_PENDING` and prose reasoning in `basis`).
3. **Mode `TASK_REVIEW` (Post-Planning Traceability, Verification & Module-Evolution Audit)**:
   - Build exact inventories across `contract.json`, `prototype.html`, `uat.json`, and `tasks.json` (**Requirements inventory**, **Prototype-anchor inventory**, **UAT inventory**, **Verification inventory**; **Keyword inference never counts as coverage**, and **Research never counts as delivery coverage**).
   - Verify DAG & task discipline: build the full ID map before checking edges; flag duplicate IDs, missing dependencies, self-dependencies and cycles as `CRITICAL` (higher-numbered prerequisites are valid); verify `verification_coverage` rows depend only directly on non-`RESEARCH` tasks, `RESEARCH` depends only on `RESEARCH`, delivery does not rely on `INFEASIBLE`/unresolved research without a supported alternative, and `refs` stays strictly inside authorized scope (exclusions win).
   - Flag every uncovered `FR-*`/`SC-*`, **Every prototype anchor with zero associated UI `[FEATURE]` or `[DEMO]` task**, **Every UAT with no responsible task coverage**, missing `INTEGRATION`/`DELIVERABLE` rows, objective conditions assigned to `HUMAN`, or delivery-phase mismatches (`OFFLINE_ITERATION` scheduling legacy shims, or `ONLINE_MAINTENANCE` missing baseline compatibility).
   - **Architectural landing & in-place evolution check**: verify tasks anchor cleanly to ratified `SYS/SUB/CMP` module boundaries and include necessary call-chain consolidation and replacement of superseded paths rather than bolted-on parallel workarounds. Bind output to `reviewed_tasks_planning_digest`, `reviewed_tasks_revision`, and `rules_version`.

## What NOT

- **STRICTLY READ-ONLY**: never create, edit, or delete any file (including specs, checklists, `tasks.json`, code, or tests).
- Never crawl `.sdd/scripts/`, `.sdd/workflows/runs/`, or `.sdd/contracts/roles.json`.
- Never downgrade `HIGH`/`CRITICAL` gaps into `ISSUES_FOUND` (`ISSUES_FOUND` allows strictly non-blocking `LOW`/`MEDIUM` notes only; any blocking/coverage/boundary defect must return `CRITICAL_ISSUES` with `defect_source` in `PLANNING`, `SPEC`, or `ARCHITECTURE`), and never invoke other Roles/Commands or emit routing directives.

## How to Verify

- Output a concise Markdown findings & coverage report (capped at 50 findings) citing exact artifact IDs/anchors and deterministic metrics, confirming 100% required dimension/obligation coverage and zero `CRITICAL`/`HIGH` defects before emitting `PASS` or `ISSUES_FOUND`.

## Domain Result Contract

- `PASS` / `ISSUES_FOUND` (zero `CRITICAL`/`HIGH` findings; includes `qa_coverage_report` in `SPEC_REVIEW`, and snapshot bindings in `TASK_REVIEW`).
- `CRITICAL_ISSUES`: blocking ambiguity, coverage gap, domain omission, or architectural boundary violation (`defect_source` in `PLANNING` / `SPEC` / `ARCHITECTURE`, `findings`, `gap_fingerprint`, `summary`).
- `NEEDS_CLARIFICATION`: critical upstream ambiguity blocks reliable judgment (`question`, `affected_scope`, `decision_impact`, `known_facts`, `summary`).
- `BLOCKED`: missing or unreadable prerequisite artifacts (`blockers`, `summary`).

---
description: Zero-write independent QA audit of pre-freeze contracts/work packages with 12-domain coverage (SPEC_REVIEW) or post-planning task DAGs (TASK_REVIEW).
script: scripts/python/check_prerequisites.py --json --require-spec --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as review scope, target artifact paths, and snapshot bindings.

## Goal

Owned exclusively by context-isolated `sdd-qa` (`SPEC_REVIEW` | `TASK_REVIEW`).
Provide strictly zero-write pre-freeze and pre-execution quality and architectural compliance review—blocking ambiguous specs, omitted `DOM-*`/`XDOM-*` rules, parallel duplicate sprawl, broken task DAGs, and incomplete verification coverage before coding starts.

## What

1. Run `{SCRIPT}` (passing `--refactor-package`, `--explore-dir`, or `--bug-package` when non-Feature; require `tasks.json` only in `TASK_REVIEW`). Read `.sdd/governance.json` (`boundaries`, `allowed_dependencies`, `delivery_phase`, `verification_obligations`) and `.sdd/contracts/domain-rules.json` via `sdd core read --kind domain-rules`.
2. **`SPEC_REVIEW` (pre-freeze, no `tasks.json`)**: Audit `contract.json`, applicable `prototype.html`, and `uat.json`—or JSON `work-package` (`research-snapshot`, `explore-package`, `refactor-package`, `bug-package`) or `sdd.govern` proposal—for clarity, testability, and `SYS/SUB/CMP` fit (blocking duplicate parallel features). Independently derive applicable `DOM-*` and `XDOM-*` rules (never blindly trust Author's denominator; flag `OMITTED_DOMAIN_DETECTED`). Emit structured `qa_coverage_report` bound to live `target_digest`, `target_revision`, `rules_version`, and `confirmed_gate_id` / `scope_snapshot_digest` requiring 100% per-dimension coverage (`confirmed_scope`, `delivery_obligations`, each `DOM-*`, `cross_domain`, `acceptance_mapping`) with exact `conclusion` enums (`PASS | FAIL | DISPUTED | DEFERRED | UNAUTHORIZED | CONDITIONAL_PENDING`).
3. **`TASK_REVIEW` (post-planning)**: Verify exact `FR`/`SC`/`data-spec-ref`/`UAT`/`F-###`/`DOM-*`/`XDOM-*` inventories (no keyword inference; `RESEARCH` never satisfies delivery), full DAG integrity (IDs, cycles, research edges, authorized scope), layered `verification_coverage[]` (`UNIT`/`INTEGRATION`/`DELIVERABLE` vs subjective `HUMAN`), `delivery_phase` alignment, and in-place module consolidation. Bind output to `reviewed_tasks_planning_digest`, `reviewed_tasks_revision`, and `rules_version`.

## What NOT

- **Zero file writes** in both modes. Never create `checklists/*.md` or edit any contract, governance, work package, `tasks.json`, code, or test file.
- Never downgrade `CRITICAL`/`HIGH` defects to `ISSUES_FOUND` (use `CRITICAL_ISSUES` with `defect_source` in `PLANNING | SPEC | ARCHITECTURE`). Never crawl `.sdd/scripts/` or `.sdd/workflows/runs/`. Never dispatch other Roles.

## How to Verify

- Output concise findings (max 50) citing exact IDs/anchors/metrics and confirm zero file modifications and 100% required dimension/obligation coverage before returning `PASS` or `ISSUES_FOUND`.
- Emit `PASS`, `ISSUES_FOUND`, `CRITICAL_ISSUES`, `NEEDS_CLARIFICATION`, or `BLOCKED` with required `qa_coverage_report` (`SPEC_REVIEW`) or snapshot bindings (`TASK_REVIEW`).

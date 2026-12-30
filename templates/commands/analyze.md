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

1. Run `{SCRIPT}` with `--no-persist` (never write `.sdd/feature.json`; for Feature specs set `SDD_FEATURE_DIRECTORY` to the directory of `contract_path` if needed; for non-Feature packages pass `--refactor-package`, `--explore-dir`, or `--bug-package` plus `--pre-authorization` in `SPEC_REVIEW`, or `--require-tasks --authorization <authorization_path>` in `TASK_REVIEW`). Read `.sdd/governance.json` (`boundaries`, `allowed_dependencies`, `delivery_phase`, `verification_obligations`) and `.sdd/contracts/domain-rules.json` via `sdd core read --kind domain-rules`.
2. **`SPEC_REVIEW` (pre-freeze, no `tasks.json`)**: Audit `contract.json`, applicable `prototype.html`, and `uat.json`—or JSON `work-package` (`research-snapshot`, `explore-package`, `refactor-package`, `bug-package`; standalone `bug-package.json` legitimately has `contract: null` when no Feature contract exists) or `sdd.govern` proposal—for clarity, testability, and `SYS/SUB/CMP` fit (blocking duplicate parallel features). Compare the latest scope snapshot with the original request, feedback, exclusions and draft. Check English terms and mandatory rules for consistent meaning, including localized behavior. Reject missing paths or mistranslated permissions even when anchors exist. Independently derive applicable `DOM-*` and `XDOM-*` rules (never blindly trust Author's denominator; flag `OMITTED_DOMAIN_DETECTED`). The historical `confirmed_scope` dimension denotes baseline coverage. For pinned older workflows retain their supplied `confirmed_gate_id`. Emit `qa_coverage_report: {rules_version, target_digest, target_revision, scope_snapshot_digest, independent_domains: [{domain_id, applicability: "APPLICABLE|EXEMPT|OUT_OF_SCOPE", reason, qa_approved_exemption?}], coverage_items: [{item_id, dimension: "confirmed_scope|delivery_obligations|domain_rules|cross_domain|acceptance_mapping", scope_ref, domain_id?, rule_id?, severity: "REQUIRED|OPTIONAL", applicability: "APPLICABLE|NOT_APPLICABLE", qa_approved_exemption?, target_refs: [...], basis, conclusion: "PASS|FAIL|DISPUTED|DEFERRED|UNAUTHORIZED|CONDITIONAL_PENDING"}]}` bound to the live file SHA-256 `target_digest` (`sha256:...`), `target_revision`, `rules_version`, and `confirmed_gate_id` or `scope_snapshot_digest` from args. Cover every `scope_items[]` and `delivery_obligations[]` ID from both the target artifact and `effective_context` in args, resolve every `prior_qa_coverage_gaps` item, evaluate every required rule of every applicable `DOM-*` and `XDOM-*` (`applicability == "NOT_APPLICABLE"` items MUST set `qa_approved_exemption: true` with non-empty `basis`), and cover `acceptance_mapping`. Include a deterministic `gap_fingerprint` when emitting `CRITICAL_ISSUES`.
3. **`TASK_REVIEW` (post-planning)**: Verify exact `FR`/`SC`/`data-spec-ref`/`UAT`/`F-###`/`DOM-*`/`XDOM-*` inventories (no keyword inference; `RESEARCH` never satisfies delivery), full DAG integrity (IDs, cycles, research edges, authorized scope), layered `verification_coverage[]` (`UNIT`/`INTEGRATION` with all `participating_tasks` in `depends[]`/`DELIVERABLE`; never require `kind: "HUMAN"` for objective `FR`/`SC`/`OBL` items or `UAT-###` without `subjective_judgments[]`—`OBJECTIVE_MARKED_AS_HUMAN` forbids it and Stage 08 `ACCEPT` handles routine human signoff), `delivery_phase` alignment, and in-place module consolidation. Check that the lowest sufficient layer covers each condition. Challenge duplicate execution and unjustified new assets. Verify `satisfied_by_evidence` against current inputs with read-only `sdd core verify-evidence`. Bind output to `reviewed_tasks_planning_digest`, `reviewed_tasks_revision`, and `rules_version`.

## What NOT

- **Zero file writes** in both modes. Never create `checklists/*.md` or edit any contract, governance, work package, `tasks.json`, code, or test file.
- Never downgrade `CRITICAL`/`HIGH` defects to `ISSUES_FOUND` (use `CRITICAL_ISSUES` with `defect_source` in `PLANNING | SPEC | ARCHITECTURE`). Never crawl `.sdd/scripts/` or `.sdd/workflows/runs/`. Never dispatch other Roles.

## How to Verify

- For required UI, exercise the resolved HTML in a real browser at every declared viewport. Check visible outcomes against intent, permissions, locale, keyboard and focus, including recovery. Block dead controls, unreachable states, invented behavior, broken assets and clipping even with complete anchors. Return `qa_coverage_report.ui_checks[]` in memory, one row per UI scenario and viewport with `uat_id`, `viewport`, `locale`, `role`, `observed` and separate `visual` and `behavior` verdicts (`PASSED` or `FAILED`).
- Output concise findings (max 50) citing exact IDs/anchors/metrics and confirm zero file modifications and 100% required dimension/obligation coverage before returning `PASS` or `ISSUES_FOUND`.
- Emit `PASS`, `ISSUES_FOUND`, `CRITICAL_ISSUES`, `NEEDS_CLARIFICATION`, or `BLOCKED` with required `qa_coverage_report` (`SPEC_REVIEW`) or snapshot bindings (`TASK_REVIEW`).

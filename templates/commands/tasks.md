---
description: Decompose authorized contracts, governance constraints, and work packages into a module-anchored typed task DAG in tasks.json.
script: scripts/python/setup_tasks.py --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as planning scope, verified authorization, QA remediation, or prerequisite gap data.

## Goal

Owned exclusively by `sdd-planner` (`PLAN` | `REMEDIATE` | `PREREQUISITES`; defaults to `PLAN`).
Bridge frozen contracts/work packages and `.sdd/governance.json` `SYS/SUB/CMP` boundaries into a deterministic, cycle-free typed DAG (`tasks.json` v1.0) favoring in-place consolidation over parallel additive bloat, with complete layered `verification_coverage[]`.

## What

1. Run `{SCRIPT}` (passing `--refactor-package`, `--explore-dir`, or `--bug-package` plus `--authorization <authorization_path>` from args for non-Feature packages without touching `.sdd/feature.json`). Read scoped contract/package/governance items (`sdd core read`) and live source/test baselines read-only. Validate source integrity first (if running `contract_check.py verify-authorization`, pass `--prerequisite decisions/<DEC-id>.json` for each ID listed in `prerequisites[]`); stop on broken IDs/anchors/contradictions without writing partial `tasks.json`.
2. **`PLAN`**: Address any `qa_findings`/`qa_summary`/`stage05_violations` passed in args. In PLAN and REMEDIATE, look up existing tests and fixtures first. Use `sdd core impact` and `sdd core verify-evidence` to select cases and bind valid `satisfied_by_evidence` by source, layers, product version and environment. Rerun stale cases and add tests only for uncovered conditions. If current-build verified evidence already covers every authorized obligation (or scope is non-engineering), record `zero_tasks_reason` and `satisfied_by_evidence[]` and return `ALREADY_SATISFIED`. Otherwise decompose authorized targets (`refs[]`; exclusions win) into phases and active task types (`FEATURE`, `BUGFIX`, `RESEARCH` with `mode` in `SYS|SUB|CMP|MOD|TECH`, `DEMO`, `REFACTOR`), assigning monotonic IDs (`T001`+), minimal `depends[]`, owning `SYS/SUB/CMP` module consolidation language in `description`/`done_when` (when `.sdd/governance.json` `boundaries` is empty, anchor directly to existing live source/test module paths without blocking or inventing governance boundaries; honor `delivery_phase`), and mandatory `verification_coverage[]` (`UNIT`, `INTEGRATION` with every task in `participating_tasks` listed in `depends[]`, `DELIVERABLE`; use `kind: "HUMAN", layer: "HUMAN", responsible_task: null` strictly for `UAT-###` scenarios declaring non-empty `subjective_judgments[]`, never for `FR`/`SC`/`OBL` or objective checks—Stage 08 `ACCEPT` handles human signoff; no test/UAT task types).
3. **`REMEDIATE` & `PREREQUISITES`**: Deduplicate against existing `PENDING` tasks (`EXISTING_TASKS_PENDING`) and valid `tests/research/` or `tests/explore/` snapshots (`EVIDENCE_REUSED` via `research_evidence[].planning_citation`) before appending minimal delta tasks.
4. Assign each objective condition to its owning task at the lowest sufficient layer. One test may prove several mapped conditions, including UAT expectations. Reserve DELIVERABLE for actual startup and remaining real-product checks. Persist atomically via `sdd core update --kind tasks --actor sdd.tasks --role sdd-planner --mode <MODE>` (patch ops: `upsert_tasks`, `set_phases`, `set_verification_coverage`, `set_planning_metadata`, `update_context`, `upsert_research_evidence_planning`), using `finalize: true` on the complete plan patch and preserving existing execution fields (`status`, `verified_evidence_refs`, `research_conclusion`, `verified_conditions`).

## What NOT

- Never expand beyond verified authorization or plan duplicate parallel modules bypassing existing `SYS/SUB/CMP` boundaries.
- Never write `contract.json`, `prototype.html`, `uat.json`, `.sdd/governance.json`, work packages, product code, tests, execution statuses, verified citations, or runtime pointers (`assigned_tasks`, `run_id`, `cursor`). Never dispatch other Roles.

## How to Verify

- For each authorized UI journey, bind the UAT ID and its `proto:<anchor>` refs to a responsible FEATURE or DEMO task. Give its OBJECTIVE DELIVERABLE row an observable `done_when` covering the approved viewports.
- Run `contract_check.py check-tasks` confirming schema validity, cycle-free DAG, 100% authorized `FR`/`SC`/anchor/`UAT`/`F-###`/domain-rule coverage, valid layered `verification_coverage[]`, and clean `SYS/SUB/CMP` targets.
- Emit only declared mode outcomes (`PLAN`: `TASKS_READY | ALREADY_SATISFIED | EVIDENCE_REUSED | EXISTING_TASKS_PENDING | CONTRACT_CONFLICT | SCOPE_EXPANSION_REQUIRED | NEEDS_CLARIFICATION | BLOCKED`; `REMEDIATE`/`PREREQUISITES`: `TASKS_READY | EVIDENCE_REUSED | EXISTING_TASKS_PENDING | NEEDS_CLARIFICATION | BLOCKED`), including `tasks_path` (project-relative path to `tasks.json`, omit if no `tasks.json` was written), `work_kind` (`DELIVER | BUG_FIX | REFACTOR | EXPERIMENT | REMEDIATION`), and `summary`.

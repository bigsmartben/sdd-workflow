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

1. Run `{SCRIPT}` (passing `--refactor-package`, `--explore-dir`, or `--bug-package` for non-Feature packages without touching `.sdd/feature.json`). Read scoped contract/package/governance items (`sdd core read`) and live source/test baselines read-only. Validate source integrity first; stop on broken IDs/anchors/contradictions without writing partial `tasks.json`.
2. **`PLAN`**: If current-build verified evidence already covers every authorized obligation (or scope is non-engineering), record `zero_tasks_reason` and `satisfied_by_evidence[]` and return `ALREADY_SATISFIED`. Otherwise decompose authorized targets (`refs[]`; exclusions win) into phases and active task types (`FEATURE`, `BUGFIX`, `RESEARCH` with `mode` in `SYS|SUB|CMP|MOD|TECH`, `DEMO`, `REFACTOR`), assigning monotonic IDs (`T001`+), minimal `depends[]`, owning `SYS/SUB/CMP` module consolidation language in `description`/`done_when` (honoring `delivery_phase`), and mandatory `verification_coverage[]` (`UNIT`, `INTEGRATION` with `participating_tasks`, `DELIVERABLE`, and `HUMAN` only for subjective cues; no test/UAT task types).
3. **`REMEDIATE` & `PREREQUISITES`**: Deduplicate against existing `PENDING` tasks (`EXISTING_TASKS_PENDING`) and valid `tests/research/` or `tests/explore/` snapshots (`EVIDENCE_REUSED` via `research_evidence[].planning_citation`) before appending minimal delta tasks.
4. Persist atomically via `sdd core update --kind tasks --actor sdd.tasks --role sdd-planner --mode <MODE>`, preserving existing execution fields (`status`, `verified_evidence_refs`, `research_conclusion`, `verified_conditions`).

## What NOT

- Never expand beyond verified authorization or plan duplicate parallel modules bypassing existing `SYS/SUB/CMP` boundaries.
- Never write `contract.json`, `prototype.html`, `uat.json`, `.sdd/governance.json`, work packages, product code, tests, execution statuses, verified citations, or runtime pointers (`assigned_tasks`, `run_id`, `cursor`). Never dispatch other Roles.

## How to Verify

- Run `contract_check.py check-tasks` confirming schema validity, cycle-free DAG, 100% authorized `FR`/`SC`/anchor/`UAT`/`F-###`/domain-rule coverage, valid layered `verification_coverage[]`, and clean `SYS/SUB/CMP` targets.
- Emit only declared mode outcomes (`PLAN`: `TASKS_READY | ALREADY_SATISFIED | EVIDENCE_REUSED | EXISTING_TASKS_PENDING | CONTRACT_CONFLICT | SCOPE_EXPANSION_REQUIRED | NEEDS_CLARIFICATION | BLOCKED`; `REMEDIATE`/`PREREQUISITES`: `TASKS_READY | EVIDENCE_REUSED | EXISTING_TASKS_PENDING | NEEDS_CLARIFICATION | BLOCKED`).

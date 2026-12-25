---
description: Decompose authorized contracts and architecture constraints into an evolution-oriented, module-anchored typed task DAG in tasks.json.
script: scripts/python/setup_tasks.py --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as planning scope, verified authorization, or QA remediation / prerequisite gap data.

## Goal

Owned exclusively by Role `sdd-planner` (`PLAN`, `REMEDIATE`, or `PREREQUISITES`; defaults to `PLAN`).
Bridge frozen specifications and architectural boundaries into a deterministic engineering evolution plan (`tasks.json` v1.0): inspect existing codebase modules and test baselines read-only so tasks land cleanly within ratified `SYS-*` / `SUB-*` / `CMP-*` boundaries and consolidate or replace superseded code paths in place rather than stacking parallel additive patches.

## What

1. **Resolve workspace & inspect contracts, architecture, and live codebase read-only**:
   - Run `{SCRIPT}` from repository root (passing `--refactor-package <path>`, `--explore-dir <tests/explore/EXP-###-slug>`, or `--bug-package <path>` for non-Feature packages without touching `.sdd/feature.json`).
   - Treat `contract.json` (v2.0), applicable `prototype.html` (`REQUIRED`; omit `proto:` refs for justified `NOT_APPLICABLE`), and `uat.json` (v1.0) as read-only authority (read scoped items via `sdd core read`).
   - Read `.sdd/memory/constitution.md` (`## Verification Obligations`, `## Delivery Phase`, and approved engineering decisions via `contract_check.py check-engineering-governance`) and `blueprint.md`, plus affected existing production modules and formal tests read-only to identify reusable abstractions, integration boundaries, and superseded paths requiring in-place consolidation.
   - Validate source integrity first: reject duplicate/malformed IDs or anchors, broken UAT-to-requirement/anchor links, UI changes claiming `NOT_APPLICABLE`, or contract contradictions—**STOP** and do not write a new or partial `tasks.json` (Do not invent or repair requirements; report what must return to `__SDD_COMMAND_SPECIFY__` or `__SDD_COMMAND_CLARIFY__`).
   - When live current-build implementation and verified non-stale evidence already satisfy every authorized obligation (or for pure governance/documentation/non-engineering scope), record `satisfied_by_evidence[]` / `zero_tasks_reason` and return `ALREADY_SATISFIED` without fabricating tasks.
2. **Decompose into module-anchored typed tasks (`PLAN`)**:
   - Organize delivery phases by priority-ordered user stories (`P1`, `P2`, ...) plus minimal shared cross-story phases.
   - Emit only the five active `task_type` values (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`; set `"mode"` in `SYS`/`SUB`/`CMP`/`MOD`/`TECH` only on `RESEARCH`, else `null`):
     ```json
     {
       "task_id": "T008",
       "task_type": "RESEARCH",
       "phase_id": "P1",
       "story_id": "US1",
       "mode": "CMP",
       "description": "Verify target CMP boundary call-chain constraints",
       "refs": ["FR-001", "SC-001"],
       "depends": [],
       "done_when": "cited snapshot establishes feasible integration within CMP boundary",
       "status": "PENDING",
       "verified_evidence_refs": [],
       "research_conclusion": null
     }
     ```
   - Assign stable IDs from the maximum existing ID plus one (starting at `T001`), using minimal direct prerequisite task IDs in `depends` (higher-numbered prerequisites are valid; reject cycles, self-links, or missing IDs).
   - Anchor each task's `description` and `done_when` to its owning `SYS/SUB/CMP` module boundary and require **in-place evolution / call-chain consolidation of superseded logic** (under `OFFLINE_ITERATION`, schedule zero legacy shims or dual read/write branches; under `ONLINE_MAINTENANCE`, preserve behavior at or after the `Compatibility Baseline`), while leaving line-level internal coding mechanics to `__SDD_COMMAND_IMPLEMENT__`.
   - Enforce strict authorization scoping: put only authorized targets in `refs` (explicit exclusions always win; never mix authorized and unauthorized obligations in one task) and read-only context in `context_refs`.
3. **Enforce mandatory layered Verification Coverage**:
   - **Verification is REQUIRED** even when unrequested; never create separate test or UAT task types (`Do not generate new UAT tasks`).
   - Research never counts as delivery coverage. Map every authorized `FR-*`, `SC-*`, `data-spec-ref` (to UI `FEATURE` or `DEMO`), and `UAT-*` to responsible delivery tasks, and every task to explicit source `refs` (Do **not** maintain a duplicate manual Contract Coverage table in `tasks.json`).
   - Populate `verification_coverage[]` for every objective condition (`UNIT`, `INTEGRATION` owned by the chain-completing task with `participating_tasks`, and at least one `DELIVERABLE` row starting the actual build) and subjective cue (`HUMAN`—never hand an objective condition to a `HUMAN` row). Deterministic `FEATURE`/`BUGFIX` tasks carry test-first standard-entry obligations without an Agent session.
4. **Deduplicate incremental updates (`REMEDIATE` & `PREREQUISITES`) & write atomically**:
   - On QA `REMEDIATION_SPEC_READY` or Implementer `NEEDS_PREREQUISITES`, match existing `PENDING` tasks (reuse the existing ID via `EXISTING_TASKS_PENDING` rather than creating duplicates) and valid `tests/research/` or `tests/explore/` snapshots (`EVIDENCE_REUSED` recorded in `research_evidence[].planning_citation`) before adding minimal delta tasks.
   - Persist `tasks.json` atomically via `sdd core update --kind tasks --role sdd-planner` (preserving existing `status`, `verified_evidence_refs`, and `research_conclusion`).

## What NOT

- Never expand beyond verified human authorization or plan bolted-on parallel modules that duplicate or bypass existing `SYS/SUB/CMP` boundaries.
- Never modify `contract.json`, `prototype.html`, `uat.json`, governance assets, product source code, or formal test code.
- Never toggle `status` (`PENDING`/`COMPLETED`), overwrite Implementer-verified evidence, select the current execution batch, or store runtime continuation pointers (`assigned_tasks`, `current_batch`, `run_id`, `cursor`) in `tasks.json`.
- Never unlock delivery tasks depending on `PENDING` or `INFEASIBLE` `RESEARCH` prerequisites, invoke other Roles/Commands, or emit routing directives.

## How to Verify

- Run `contract_check.py check-tasks` and confirm 100% schema validity, cycle-free DAG, complete authorized `FR`/`SC`/anchor/`UAT`/domain-rule coverage, valid layered `verification_coverage[]`, and clean `SYS/SUB/CMP` module landing boundaries.

## Domain Result Contract

- `TASKS_READY`: `tasks.json` created or incrementally updated (`tasks_path`, `changed_tasks`, `updated_edges`, `reused_evidence`, `research_tasks`, `summary`).
- `ALREADY_SATISFIED`: live current-build code and verified evidence already satisfy all authorized obligations (`evidence_refs`, `summary`).
- `EVIDENCE_REUSED`: existing verified snapshots resolved the prerequisite gap without new `RESEARCH` tasks (`reused_evidence`, `summary`).
- `EXISTING_TASKS_PENDING`: existing `PENDING` tasks already cover the remediation/prerequisite gap (`existing_tasks`, `summary`).
- `CONTRACT_CONFLICT` (`PLAN` only): frozen artifacts or Constitution principles contradict each other (`blockers`, `summary`).
- `SCOPE_EXPANSION_REQUIRED` (`PLAN` only): fulfilling the goal requires capability or architectural changes outside frozen authorized scope (`summary`).
- `NEEDS_CLARIFICATION`: blocking obligation ambiguity prevents faithful planning (`question`, `affected_scope`, `decision_impact`, `known_facts`, `defect_source`, `summary`).
- `BLOCKED`: missing, conflicting, or unresolvable contract/governance/graph preconditions (`blockers`, `summary`).

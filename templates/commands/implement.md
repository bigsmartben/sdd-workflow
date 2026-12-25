---
description: Execute explicitly assigned typed tasks in place within verified authorization and ratified architectural boundaries, loading matching guides on demand.
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Select the invocation scope from `$ARGUMENTS` before executing any task (and on resume keep the Engine's original selection of assigned tasks); empty task selection never defaults to all unchecked tasks (`EMPTY_TASK_SELECTION` → `BLOCKED`).

## Goal

Owned exclusively by Role `sdd-implementer` (mode `EXECUTE`).
Deliver deterministic, verified code and automated tests strictly for the Engine's non-empty `assigned_tasks`—working in place within the repository's established tech stack, `SYS-*` / `SUB-*` / `CMP-*` module boundaries, and planned evolution targets so iterations stay coherent without architectural drift or additive bloat.

## What

1. **Load scoped context & matching on-demand guides only**:
   - Run `{SCRIPT}` from repository root (passing `--refactor-package <path>`, `--explore-dir <tests/explore/EXP-###-slug>`, or `--bug-package <path>` for non-Feature packages without touching `.sdd/feature.json`).
   - Read only the assigned tasks and direct prerequisites via `sdd core read --kind tasks` (recording `digest`/`revision`), plus referenced items from `contract.json`, `uat.json`, and applicable `prototype.html` (`REQUIRED`; skip HTML for justified `NOT_APPLICABLE`, or stop and report the contract conflict for `__SDD_COMMAND_SPECIFY__` if an exemption contradicts a UI change).
   - Read `.sdd/memory/constitution.md` (`## Verification Obligations`, `## Delivery Phase`, and `contract_check.py check-engineering-governance` fingerprint) and `blueprint.md`.
   - Load **ONLY** the `guides/<type>.md` files required by `assigned_tasks` under `.sdd/commands/implement/guides/` (`feature.md`, `bugfix.md`, `research.md`, `demo.md`, `refactor.md`). Reject missing/unknown task types (`MISSING_TASK_TYPE`, `INVALID_TASK_TYPE`, `RETIRED_TASK_TYPE`), duplicate IDs, cycles (higher-numbered prerequisites are valid), or missing guides as `BLOCKED`.
2. **Choose the technical approach within architectural boundaries**:
   - **Choose the technical approach** strictly inside the repository's established tech stack, `constitution.md` / `blueprint.md` `SYS/SUB/CMP` module boundaries, and `tasks.json` module landing targets: reuse existing abstractions and conventions first, and replace superseded local logic in place (under `OFFLINE_ITERATION`, leave zero dead compatibility shims; under `ONLINE_MAINTENANCE`, preserve the `Compatibility Baseline`).
   - Whenever realizing a task would require an irreversible architectural shift, cross-layer boundary change, or unapproved external dependency, stop affected work and return `NEEDS_DECISION` or `SCOPE_EXCEEDED` rather than inventing ad-hoc architecture.
3. **Execute assigned tasks in dependency order with mandatory test-first verification**:
   - A task is ready only after every task ID in its `depends` array is `COMPLETED` and no direct `RESEARCH` prerequisite concluded `INFEASIBLE` / `UNRESOLVED`.
   - **Clear `[RESEARCH]` execution split**:
     - *Isolated empirical experiments (`tests/explore/<EXP-###>-<slug>/`)*: implement and run reproducible benchmark/experiment scripts strictly inside `explore_dir` per `guides/research.md`. A credible negative (`INFEASIBLE` / `FALSIFIED`) result completes the `RESEARCH` task while leaving feasibility-dependent delivery `PENDING` (allows dependent `TECH` evaluation of compliant alternatives via `NEEDS_PREREQUISITES`, or `BLOCKED` if none exist).
     - *Read-only codebase/tech snapshots (`tests/research/`)*: verify and cite existing valid snapshots via `research_evidence[].verified_citation`; if a ready `RESEARCH` task lacks a valid snapshot, leave it `PENDING` and return `NEEDS_EVIDENCE` for `__SDD_COMMAND_RESEARCH__` (`sdd-analyst`). Only Task (`__SDD_COMMAND_TASKS__`) may add tasks or change edges (`NEEDS_PREREQUISITES`).
   - **Tests before code (mandatory)** & **Cover real collaboration boundaries**: develop automated checks first wired into the project's standard test entry without an Agent session (no test doubles bypassing real boundaries under test; build-bound valid evidence is reused rather than re-run).
   - **Failure isolation**: when a task fails or blocks, leave its `status` `"PENDING"`, skip any selected tasks that directly or transitively depend on it, and continue executing remaining selected tasks whose dependencies are satisfied.
4. **Record controlled field-level completion**:
   - Update `tasks.json` atomically via `sdd core update --kind tasks --actor sdd.implement --role sdd-implementer --mode EXECUTE` (mutating **only** `status`, `verified_evidence_refs`, `research_conclusion`, and `research_evidence[].verified_citation` for assigned tasks), and write self-check records strictly under `evidence/implement/`.

## What NOT

- Never self-select tasks outside `assigned_tasks`, override `excluded_tasks` / `excluded_refs`, or edit task-graph planning fields (`description`, `refs`, `depends`, `done_when`, `task_type`, `phases`, `verification_coverage`).
- Never stack parallel duplicate abstractions, bypass owning `SYS/SUB/CMP` boundaries, or pull in unapproved third-party dependencies.
- Never modify `contract.json`, `uat.json`, `prototype.html`, `checklists/`, `decisions/`, `evidence/qa/`, `evidence/analyst/`, `.sdd/memory/constitution.md`, or `.sdd/workflows/runs/`, and never leak `tests/explore/` experiments into product code or routine CI.
- Never invoke other Roles/Commands, ask humans for in-loop business decisions, or emit routing directives.

## How to Verify

- Confirm `contract.json`, `uat.json`, and applicable `prototype.html` are byte-for-byte unchanged, `contract_check.py check-tasks --mode completion` passes for completed tasks, all required tests pass from the standard entry without an Agent session, and edited files respect `SYS/SUB/CMP` boundaries with zero leftover dead shims.
- If any assigned work remains incomplete or blocked, report `PARTIAL`, `BLOCKED`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `CONTRACT_CONFLICT`, or `SCOPE_EXCEEDED`—never `COMPLETE`.

## Domain Result Contract

Always include `completed_tasks`, `product_version`, `evidence_records`, `test_reports`, `written_paths`, and `research_conclusions` (when `RESEARCH` tasks were evaluated), with `outcome` in: `COMPLETE`, `PHASE_COMPLETED`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `CONTRACT_CONFLICT`, `SCOPE_EXCEEDED`, `PARTIAL`, or `BLOCKED`.

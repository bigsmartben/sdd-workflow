---
description: Execute explicitly assigned typed tasks in place with matching on-demand guides (EXECUTE) or delete human-confirmed retired tracked assets (CLEANUP_APPLY).
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as Engine task assignment scope or confirmed cleanup plan bindings.

## Goal

Owned exclusively by `sdd-implementer` (`EXECUTE` | `CLEANUP_APPLY`; defaults to `EXECUTE`).
Deliver verified, test-first code and automated tests strictly for non-empty `assigned_tasks` inside ratified `SYS/SUB/CMP` boundaries (`EXECUTE`), or delete human-confirmed wholly retired tracked paths after verifying clean Git `HEAD == base_commit` (`CLEANUP_APPLY`).

## What

- **`EXECUTE`**:
  1. Empty `assigned_tasks` fails immediately (`EMPTY_TASK_SELECTION` → `BLOCKED`). Run `{SCRIPT}` (passing `--refactor-package`, `--explore-dir`, or `--bug-package` plus `--authorization <authorization_path>` from args when non-Feature). Read assigned tasks (`sdd core read --kind tasks`), referenced frozen contract/package items, and `.sdd/governance.json`.
  2. Load **only** the `guides/<type>.md` files under `.sdd/commands/implement/guides/` matching `assigned_tasks` (`feature.md`, `bugfix.md`, `research.md`, `demo.md`, `refactor.md`).
  3. Work in place reusing existing abstractions within ratified `SYS/SUB/CMP` boundaries (or existing live module paths when `.sdd/governance.json` `boundaries` is empty) and `delivery_phase`. Stop and report `NEEDS_DECISION` / `SCOPE_EXCEEDED` before irreversible architectural shifts or new external dependencies.
  4. Execute ready tasks in dependency order (skip dependents of failed/blocked tasks; continue independent work). Reuse controlled test assets and write missing agent-independent tests before code. The single `standard_test_entry` supports full runs, filtering and parallel independent cases using project-appropriate tooling. Promote reusable exploratory tests with `test_asset` provenance before formal use. Keep `scratch/` scripts exploratory. Update only `status`, `verified_evidence_refs`, `research_conclusion`, `verified_conditions`, and `research_evidence[].verified_citation` via `sdd core update --kind tasks --actor sdd.implement --role sdd-implementer --mode EXECUTE` (patch ops: `mark_task_status`, `update_research_evidence_verified`), writing self-check records under `evidence/implement/` and repair verification links in `acceptance.json`.
  5. Use `sdd core impact` and `sdd core verify-evidence` to select affected cases. Preserve original reports. Generate case-bound records with `sdd core collect-evidence` and reference validated results. For necessary live-model checks prefer fast models, low reasoning effort and compact structured output unless evaluating specific model capabilities.
- **`CLEANUP_APPLY`**:
  1. Run `cleanup_check.py --json`; verify `CLEANUP_CONFIRMATION`, clean working tree, `HEAD == base_commit`, and zero protected `.sdd/`/`.git/` paths inside `planned_paths[]`; return `PLAN_DRIFTED` without edits on any drift.
  2. Delete strictly inside `planned_paths[]`, update affected surviving references, re-run `cleanup_check.py --json --retired <token>...`, and run surviving regression tests.

## What NOT

- Never self-select tasks, edit task planning fields, modify frozen contracts, `.sdd/governance.json`, work packages, `DEC-###.json`, `evidence/qa/`, `evidence/architect/`, or checkpoints.
- Never leak `tests/explore/` experiments into product code or routine CI. Never run `git commit` or `push`. Never dispatch other Roles.

## How to Verify

- `EXECUTE`: `contract_check.py check-tasks --mode completion` passes, contracts/governance remain byte-identical, standard-entry automated tests pass on current `product_version`, and edits honor `SYS/SUB/CMP` boundaries. Return `COMPLETE` (or `PHASE_COMPLETED` when completing a phase) only when every assigned task satisfies `done_when`; otherwise emit `PARTIAL`, `NEEDS_PREREQUISITES`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, `SCOPE_EXCEEDED`, `CONTRACT_CONFLICT`, or `BLOCKED`.
- `CLEANUP_APPLY`: `cleanup_check.py --retired ...` reports clean residue, zero broken links, and passing surviving tests (`CLEAN`).
- Emit only declared mode outcomes with `completed_tasks` / `deleted_paths`, `product_version`, `evidence_records` (current-build `PASSED`/`FALSIFIED` `EVD-###.json` paths; for `BUGFIX`, emit the `AFTER_FIX` `PASSED` `REGRESSION_CHECK` whose `actual_result.before_after` cites the `BEFORE_FIX` `FAILED` evidence path), `test_reports` (objects matching `.sdd/contracts/scenario-state.schema.json` `$defs.testReport`, never bare file path strings; use `[]` when `evidence_records` proves completion), `written_paths`, and `summary`.

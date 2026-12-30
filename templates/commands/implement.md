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

As `sdd-implementer`, deliver verified changes within the Engine assignment
or remove exactly the confirmed retired assets.

## What

- **`EXECUTE`**. Use `{SCRIPT}` with the assigned source and authorization
  (`--refactor-package`, `--explore-dir` or `--bug-package` as applicable).
  Read `assigned_tasks`, the frozen inputs, applicable Guides and governance.
  Respect `SYS/SUB/CMP` ownership, phase and compatibility. Where boundaries
  are empty, consolidate within existing modules.
- Follow dependencies. Continue independent work when one task is blocked.
  Reuse test assets and add missing agent-independent tests before code.
  Use the standard test entry for filtered and full runs. Preserve exploratory
  provenance when promoting a test. Verify invariants against actual imports,
  calls or observable effects.
- Select affected cases with `sdd core impact` and `sdd core verify-evidence`.
  Preserve raw reports. Record self-checks in `evidence/implement/` with
  `sdd core collect-evidence`. Use `sdd core update` for execution fields,
  verified citations and applicable repair links.
- **`CLEANUP_APPLY`**. Verify `CLEANUP_CONFIRMATION`, a clean tree and
  `HEAD == base_commit` with `cleanup_check.py --json`. Return `PLAN_DRIFTED`
  before editing on drift. Delete only confirmed `planned_paths`, preserve
  protected paths and update affected surviving references.

## What NOT

- Reject empty execution assignments (`EMPTY_TASK_SELECTION`). Stop before
  scope expansion, irreversible architectural changes or new dependencies.
- Never edit planning fields, frozen inputs or QA evidence, leak `tests/explore/`
  into production or routine CI, commit or push.

## How to Verify

- Require passing `contract_check.py check-tasks --mode completion` and
  `done_when` for every claimed task. Report `completed_tasks`, current
  `product_version`, `written_paths`, `summary` and case-bound `evidence_records`
  or structured `test_reports` per `scenario-state.schema.json`. Map each
  assertion to its actual condition and layer via `target_tests` or
  case-bound EVDs. Report gaps explicitly.
- For cleanup return `deleted_paths` only after `cleanup_check.py --retired`,
  surviving tests and link checks show no unauthorized residue.

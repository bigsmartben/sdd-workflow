---
description: Package dual-baseline refactor specifications (SPECIFY) or audit clean Git baselines for retired-asset cleanup plans (CLEANUP_PLAN) in JSON.
script: scripts/python/resolve_template.py refactor-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as refactoring scope, cleanup request scope, and constraints.

## Goal

As `sdd-architect`, define structural improvements that preserve behavior
or identify wholly retired assets for explicit cleanup approval.

## What

- **`SPECIFY`**. Use `{SCRIPT}` for `refactors/<REF-###>/<vN>/work-package.json`.
  Review governance, approved contracts and affected owners. Define included
  and excluded scope, measurable targets, migration stages, stop conditions
  and recovery. Use `sdd core impact` and `sdd core verify-evidence` to reuse
  valid cases. Capture both pre-change baselines under `evidence/architect/`.
- **`CLEANUP_PLAN`**. Require a clean tracked tree via `cleanup_check.py --json`.
  Record the base commit and eligible paths in `.sdd/cleanup/<plan_id>.json`.
  Consider obsolete shims under OFFLINE_ITERATION and only assets older than
  the compatibility baseline under ONLINE_MAINTENANCE. Separate uncertain
  items and partial contract revisions from deletions.

## What NOT

- Never run migrations, mutate tracked files during cleanup planning, delete
  assets or treat a plan as execution permission.

## How to Verify

- Check `work-package.schema.json`. Require both `BEHAVIOR_BASELINE` and
  `REFACTOR_TARGET_CHECK` records bound to live sources via `check-evidence`.
- For cleanup confirm no protected paths or active dependencies. Report a
  dirty baseline as `BLOCKED` with the affected files.

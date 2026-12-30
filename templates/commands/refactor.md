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
  Use Code Review to trace actual callers against the approved charter and
  contracts. Resolve known facts from source. Clarify only consequential
  ambiguities through the Harness. Record findings and reasons for retained
  differences, exclusions and deferrals in the package.
- Define invariant behaviors, included target IDs, writable paths and each
  criterion's conditions, observation, threshold, layer and proof. Capture
  pre-change results under `evidence/architect/`. Cite planned public interfaces
  in target `interface_refs` and their charter contract paths in `contracts`.
  Bind records and contracts in `content_digests`. Identify necessary staging,
  stopping conditions and recovery within the shared workflow.
- **`CLEANUP_PLAN`**. Require a clean tracked tree via `cleanup_check.py --json`.
  Record the base commit and eligible paths in `.sdd/cleanup/<plan_id>.json`.
  Consider obsolete shims under OFFLINE_ITERATION and only assets older than
  the compatibility baseline under ONLINE_MAINTENANCE. Separate uncertain
  items and partial contract revisions from deletions.

## What NOT

- Findings grant no authority. Route business changes, separate defects and
  charter amendments to their respective owners. Keep pure refactors outside Feature specs.
- Never run migrations, mutate tracked files during cleanup planning, delete
  assets or treat a plan as execution permission.

## How to Verify

- Check `work-package.schema.json`. Require both `BEHAVIOR_BASELINE` and
  `REFACTOR_TARGET_CHECK` records bound to live sources via `check-evidence`.
  A successful measurement can show violations. Cite each `T-###/AC-###`
  in `subject.target_refs` and record its value in `actual_result.metrics`.
- For cleanup confirm no protected paths or active dependencies. Report a
  dirty baseline as `BLOCKED` with the affected files.

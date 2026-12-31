---
description: Record refactor targets and behavior baselines or prepare a retirement plan for user approval.
script: scripts/python/resolve_template.py refactor-template --json
---

## Input

```text
$ARGUMENTS
```

`SPECIFY` uses the goal, scope, ratified charter, contracts, current behavior
and any engineering design or package feedback. `CLEANUP_PLAN` requires an
explicit cleanup request, a clean Git baseline, delivery phase and compatibility
policy. Include available evidence of retirement.

## Goal

Make the scope and evidence for a structural change or retirement explicit.

## What

- In `SPECIFY`, trace actual callers and record the behaviors to preserve.
  Capture target IDs, permitted paths and each criterion's conditions,
  observation, threshold, layer and proof. Document the reasons for retained
  differences, exclusions and deferrals. Include applicable migration
  stages, stopping conditions and recovery from the engineering design.
- In `CLEANUP_PLAN`, trace remaining consumers and record the grounds for
  each retirement recommendation.
  Consider obsolete shims under `OFFLINE_ITERATION` and only assets older
  than the compatibility baseline under `ONLINE_MAINTENANCE`. Separate
  uncertain items and partial contract revisions from eligible deletions.

## Output

- For `WORK_PACKAGE_READY`, use `{SCRIPT}` to prepare
  `refactors/<REF-###>/<vN>/work-package.json`.
  Cite planned public interfaces in `interface_refs` and their charter contract
  paths in `contracts`. Save both pre-change records under `evidence/architect/`.
  Bind records and contracts in `content_digests`. Return `package_path`.
- For `PLAN_READY`, use `retirement-template` to record the eligible paths,
  exclusions, unresolved candidates and actual clean baseline in
  `.sdd/cleanup/<plan_id>.json`. Return `plan_id`, `plan_path`, `base_commit`
  and `planned_paths` for user approval.

## What NOT

- The Implementer owns the concrete refactor design and retirement
  assessment. Under the current binding, `sdd-architect` records the work
  package, baselines or cleanup plan. Keep pure refactors outside Feature specs.
- Leave business changes, defects and charter amendments to their owners.
  Never run migrations, mutate tracked files during cleanup planning,
  delete assets or infer authority to execute from a plan.

## How to Verify

- Check `work-package.schema.json`. For a refactor, use `check-evidence` to
  verify the `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` records against
  live sources before authorization. On recovery, read the approved originals,
  verify current writes against authorization and measure both behavior and
  architecture on the changed product. Match each `T-###/AC-###` in `subject.target_refs` to its
  value in `actual_result.metrics`. A successful measurement can show violations.
- For retirement, require a clean tree via `cleanup_check.py --json` and
  confirm no protected paths or active dependencies. Report a dirty
  baseline as `BLOCKED` with the affected files.

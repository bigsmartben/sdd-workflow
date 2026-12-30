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

Owned by `sdd-architect` (`SPECIFY` | `CLEANUP_PLAN`; defaults to `SPECIFY`).
Enable regression-free structural consolidation via versioned `refactors/<REF-###>/<vN>/work-package.json` with dual pre-change baselines (`SPECIFY`), and read-only retired-asset deletion planning in `.sdd/cleanup/<plan_id>.json` (`CLEANUP_PLAN`).

## What

- **`SPECIFY`**: Resolve `refactor-template` via `{SCRIPT}`. Load `.sdd/governance.json` (`delivery_phase`, `boundaries`, `verification_obligations`) and 0/1/N approved contracts. Define disjoint `scope.included` / `scope.excluded`, measurable `targets`, `refactor_type` (`RESPONSIBILITY_ALIGNMENT | DATA_FLOW_ALIGNMENT | ALGORITHM_OPTIMIZATION | INFRASTRUCTURE_MIGRATION | COMPOSITE`), `migration_stages`, `stop_conditions`, and `recovery_plan`. Use `sdd core impact` and `sdd core verify-evidence` to reuse applicable cases without losing either baseline. Capture and validate (`contract_check.py check-evidence`) both pre-change `EVD-###.json` baselines under `evidence/architect/` bound to live `source_digests`: `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK`. Write `refactors/<REF-###>/<vN>/work-package.json` (zero `spec.md`).
- **`CLEANUP_PLAN` (read-only over tracked repo)**: Run `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/cleanup_check.py --json`. Require `clean: true` (else `BLOCKED` listing `dirty` files). Identify wholly retired tracked assets per `.sdd/governance.json` `delivery_phase` (`OFFLINE_ITERATION`: obsolete compatibility shims/legacy paths; `ONLINE_MAINTENANCE`: strictly older than `compatibility_baseline`). List uncertain items in `undecided[]` and partially retired contracts in `specify_revisions[]`. Write `.sdd/cleanup/<plan_id>.json` (`artifact: "cleanup-plan"`, `base_commit`, `delivery_phase`, `compatibility_baseline`, `planned_paths[]`).

## What NOT

- Never write `refactors/.../spec.md`, `tasks.json`, product code, tests, `.sdd/governance.json`, `contract.json`, `uat.json`, `prototype.html`, or `.sdd/feature.json`.
- Never delete or mutate tracked files in `CLEANUP_PLAN`, never run `git commit`, never execute migration code, and never dispatch other Roles.

## How to Verify

- `SPECIFY`: `work-package.json` validates against `contracts/work-package.schema.json`, `included`/`excluded` are disjoint, and both baseline `EVD-###.json` records pass `check-evidence`.
- `CLEANUP_PLAN`: `cleanup_check.py --json` reports `clean: true` and `cleanup-plan` JSON validates with zero protected `.sdd/` or `.git/` paths inside `planned_paths[]`.
- Emit only declared mode outcomes (`SPECIFY`: `WORK_PACKAGE_READY | ALREADY_SATISFIED | NEEDS_CLARIFICATION | BASELINE_INSUFFICIENT | BLOCKED`; `CLEANUP_PLAN`: `PLAN_READY | NOTHING_TO_CLEAN | BLOCKED`).

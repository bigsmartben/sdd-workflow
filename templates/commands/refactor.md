---
description: Define bounded refactoring scope, pre-change behavior-invariance and target dual baselines, and versioned refactor work packages without editing code or tasks.json.
script: scripts/python/resolve_template.py refactor-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as refactoring intent, clarified scope boundaries, and constraint data.

## Goal

Owned exclusively by Role `sdd-analyst` (mode `SPECIFY`).
Enable deterministic structural evolution without behavioral regression or fake Feature ceremony: lock explicit included/excluded module boundaries, capture reproducible pre-change dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), and package a versioned refactoring contract (`refactors/<REF-###>/<vN>/work-package.json`) ready for human `REFACTOR_AUTHORIZATION`.

## What

1. **Resolve template & align with governance boundaries**:
   - Run `{SCRIPT}` from repository root to obtain `TEMPLATE_CONTENT` (`refactor-template`). Stop and return `BLOCKED` if resolution fails.
   - Read `.sdd/memory/constitution.md` and `blueprint.md` (when present) for ratified `SYS/SUB/CMP` boundaries, `## Verification Obligations`, and `## Delivery Phase` (`ONLINE_MAINTENANCE` default; `OFFLINE_ITERATION` requires clean in-place consolidation with zero leftover compatibility shims), plus matched rules from `.sdd/contracts/domain-rules.json` when applicable.
2. **Bound scope, refactor type, and verifiable targets**:
   - Inspect target modules, call chains, data ownership, existing tests, and **0, 1, or N** applicable approved requirement contracts (never sneak unapproved behavior changes into a refactor).
   - Require explicit project-relative `included` and `excluded` paths, measurable target exit thresholds, and a primary `refactor_type`: `RESPONSIBILITY_ALIGNMENT`, `DATA_FLOW_ALIGNMENT`, `ALGORITHM_OPTIMIZATION`, `INFRASTRUCTURE_MIGRATION`, or `COMPOSITE` (naming each component type).
   - Return `ALREADY_SATISFIED` if live evidence already proves target properties hold; `NEEDS_CLARIFICATION` if scope or targets are ambiguous; `BASELINE_INSUFFICIENT` if critical external behavior lacks observable contracts or characterization baselines.
3. **Capture both pre-change baselines & write the versioned work package**:
   - Record and validate (`contract_check.py check-evidence`) **both** pre-change `EVD-###` JSON records under `evidence/analyst/` bound to the same `REF-###`, `baseline_product_version`, and live `source_digests`:
     1. `BEHAVIOR_BASELINE`: external inputs/outputs, side effects, error/pagination/ordering invariants, and approved contract expectations.
     2. `REFACTOR_TARGET_CHECK`: type-specific structural/performance/data-flow baseline (duplicate logic & forbidden edges, bypass-write scan, benchmark & resource ceilings, or parity/cutover state).
   - Write `refactors/<REF-###>/<vN>/spec.md` (from `TEMPLATE_CONTENT`) and `refactors/<REF-###>/<vN>/work-package.json` (`refactor_id`, `revision`, `refactor_type`, `baseline_product_version`, `baseline_records`, `contracts`, `included`, `excluded`, `obligation_types`, `migration_stages`, `targets`, `stop_conditions`, `recovery_plan`).

## What NOT

- Never modify product source code, formal tests, dependencies, `.sdd/memory/constitution.md`, Feature contracts (`contract.json`, `prototype.html`, `uat.json`), `.sdd/feature.json`, `tasks.json`, or `decisions/`.
- Never fabricate a fake Feature contract for standalone or multi-contract refactoring.
- Never execute migration code or perform post-migration QA verification here (migration execution belongs to `__SDD_COMMAND_IMPLEMENT__`; post-change dual-baseline verification belongs exclusively to `__SDD_COMMAND_CONVERGE__` under `sdd-qa`).
- Never invoke other Roles/Commands, start/advance workflow runs, or emit routing directives.

## How to Verify

- Confirm `included` and `excluded` paths are disjoint and respect ratified `SYS/SUB/CMP` boundaries, both `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` pass `contract_check.py check-evidence` against live `source_digests`, and all writes stay inside `refactors/<REF-###>/<vN>/` and `evidence/analyst/`.

## Domain Result Contract

- `WORK_PACKAGE_READY`: versioned `spec.md`, validated dual baselines, and `work-package.json` ready for QA review and human `REFACTOR_AUTHORIZATION` (`refactor_id`, `work_package`, `baseline_records`, `summary`).
- `ALREADY_SATISFIED`: existing verified evidence already satisfies all target properties (`evidence_refs`, `summary`).
- `NEEDS_CLARIFICATION`: refactoring scope, `refactor_type`, or target thresholds require human clarification (`question`, `summary`).
- `BASELINE_INSUFFICIENT`: external behavior cannot be safely baselined from current contracts/tests (`gaps`, `summary`).
- `BLOCKED`: Constitution conflict, unauthorized scope expansion, or template/tooling failure (`blockers`, `summary`).

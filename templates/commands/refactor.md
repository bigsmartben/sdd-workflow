---
description: "Audit refactoring scope, establish behavior-invariance and target dual baselines, prepare a versioned refactor work package, and verify both baselines after migration without editing code or tasks.json."
script: scripts/python/resolve_template.py refactor-template --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard & Mode Contract

Owned exclusively by Role `sdd-analyst` (mode `SPECIFY`). This Command is a
**read-only upstream specification producer** for refactoring; architecture
impact proposals belong to `__SPECKIT_COMMAND_ARCHITECT__` (`sdd-architect`),
migration execution belongs to `__SPECKIT_COMMAND_IMPLEMENT__` (`sdd-implement`),
and independent post-change dual-baseline verification belongs to
`__SPECKIT_COMMAND_CONVERGE__` (`VERIFY`, `sdd-qa`).

- **Allowed writes**: ONLY the refactor specification (`refactors/<REF-###>/<vN>/spec.md`),
  versioned work package (`refactors/<REF-###>/<vN>/work-package.json`), and
  pre-change dual-baseline evidence records (`BEHAVIOR_BASELINE` and
  `REFACTOR_TARGET_CHECK` JSON files) strictly under `evidence/analyst/` (or
  scoped baseline pointers inside `refactors/<REF-###>/<vN>/`, never
  `evidence/qa/` or `evidence/implement/`).
- **Strictly read-only elsewhere**: You **MUST NOT** create, modify, or delete
  product source code, formal tests, dependencies, `.sdd/memory/constitution.md`,
  any Feature contract (`contract.json`, `prototype.html`, `uat.json`),
  `.sdd/feature.json`, `tasks.json`, or human authorization records.
  `.sdd/memory/domain.md` belongs exclusively to `__SPECKIT_COMMAND_ALIGN__`. Never read, modify, or delete it.
- **No cross-Skill dispatch**: Never invoke another Skill, start or advance a
  workflow run, auto-start `__SPECKIT_COMMAND_SPECIFY__` when baselines are
  insufficient, or emit routing fields (`next_skill`, `next_command`,
  `next_step`, `dispatch`, `invoke`, `target_skill`).
- **No fabricated Feature**: Refactoring supports **0, 1, or N** applicable
  approved requirement contracts. Never create a fake Feature contract or
  modify `.sdd/feature.json`.

## Execution Steps

### 1. Initialize & Resolve Template

Run `{SCRIPT}` from the repository root and parse `TEMPLATE_CONTENT`. Stop and
report the exact error if template resolution fails. Read
`.sdd/memory/constitution.md` (if present) for ratified `SYS/SUB/CMP` boundaries,
`## Verification Obligations`, and `## Delivery Phase` (absent/unfilled means
`ONLINE_MAINTENANCE`).

### 2. Audit Scope, Type, and Targets (Pre-Change Mode)

Inspect the target modules, call chains, data boundaries, existing automated
tests, the latest clarified requirement context and human clarification decisions
from `$ARGUMENTS` (loading matched rules from `.sdd/contracts/domain-rules.json`
on demand when domain boundaries apply; never `.sdd/memory/domain.md`), and **0/1/N**
applicable approved contracts. Never record unapproved new behavior changes inside
`BEHAVIOR_BASELINE` (new behavior requires its own specification contract):

- Require explicit human-specified **included** and **excluded** project-relative
  source paths/directories.
- Require a primary `refactor_type`:
  - `RESPONSIBILITY_ALIGNMENT`
  - `DATA_FLOW_ALIGNMENT`
  - `ALGORITHM_OPTIMIZATION`
  - `INFRASTRUCTURE_MIGRATION`
  - `COMPOSITE` (explicitly naming each combined type)
- Require **verifiable target criteria** with observable exit thresholds.
- Return `NEEDS_CLARIFICATION` on vague requests (e.g. generic cleanup) or
  multiple valid target directions.
- Return `ALREADY_SATISFIED` (no work package or tasks needed) when existing
  evidence already proves the target properties hold.
- Return `BASELINE_INSUFFICIENT` when critical external behavior cannot be
  judged from contracts, tests, or observable behavior (never auto-start
  `__SPECKIT_COMMAND_SPECIFY__`).
- Return `BLOCKED` on unapproved scope expansion or Constitution conflict.

### 3. Establish Dual Baselines (Before Code Changes)

Capture **BOTH** passing baseline records bound to the same `REF-###` and
`baseline_product_version` with live `source_digests`:

1. **`BEHAVIOR_BASELINE`** (invariant external behavior):
   - Inputs, outputs, side effects, error semantics, tie-break sort/pagination,
     and approved contract invariants (characterization tests noted where specs
     are incomplete).
2. **`REFACTOR_TARGET_CHECK`** (type-specific target baseline):
   - `RESPONSIBILITY_ALIGNMENT`: ownership/dependency map, duplicate logic,
     forbidden edges, representative rule-change locality probe.
   - `DATA_FLOW_ALIGNMENT`: authoritative sources, read/write paths,
     bypass-write scan, idempotent retry and failure/concurrency consistency.
   - `ALGORITHM_OPTIMIZATION`: fixed environment, data scale, measurement
     method, latency/throughput baseline, explicit memory/resource ceilings.
   - `INFRASTRUCTURE_MIGRATION`: data parity, transactions, concurrency, error
     semantics, live-path cutover and recovery plan respecting
     `## Delivery Phase`.
   - `COMPOSITE`: `BEHAVIOR_BASELINE` plus one target baseline per authorized
     component type without sneaking unapproved semantic changes.

Validate each baseline JSON with `.sdd/scripts/python/contract_check.py check-evidence`.
If either baseline cannot be established safely, return `BASELINE_INSUFFICIENT`.

### 4. Prepare Versioned Refactor Spec & Work Package

Instantiate `refactors/<REF-###>/<vN>/spec.md` from `TEMPLATE_CONTENT` and write
`refactors/<REF-###>/<vN>/work-package.json` containing:

- `refactor_id` (`REF-###`), `revision` (`vN`), `refactor_type`,
- `baseline_product_version`,
- `baseline_records` (exactly two project-relative JSON paths:
  `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK`),
- `contracts` (0, 1, or N approved contract JSON paths),
- `included` and `excluded` (project-relative path/directory lists),
- `obligation_types` (explicit `REFACTOR` delivery obligations plus any
  `RESEARCH` prerequisites — never task IDs, `tasks.json`, or dependency edges),
- `migration_stages`, `targets`, `stop_conditions`, and `recovery_plan`.

Do NOT write `authorization.json`, `tasks.json`, Feature artifacts, or product
code. Return `WORK_PACKAGE_READY` with `work_package`, live SHA-256 digest, and
review summary so human `REFACTOR_AUTHORIZATION` can be recorded separately.

### 5. Post-Change Dual-Baseline Verification Mode

When invoked after migration with an existing `work-package.json` and target
`product_version`:

- Verify **BOTH** fresh version-bound records:
  1. `BEHAVIOR_BASELINE` — external behavior, tie-break sorting/pagination, and
     approved contracts remain invariant.
  2. `REFACTOR_TARGET_CHECK` — target properties hold (zero bypass writes,
     resource ceilings met, no leftover old-backend live paths, rule-change
     locality, per-type composite breakdown).
- Validate both via `contract_check.py check-evidence` and `check-state`.
- Either baseline failing **blocks** refactor closeout: return
  `REGRESSION_DETECTED` on semantic drift, `TARGET_NOT_MET` if targets fail,
  `PHASE_COMPLETED` for a clean intermediate stage, or `REFACTOR_VERIFIED` only
  when both pass completely.

## Domain Result Contract

Produce identical domain results for identical inputs and repository artifacts
regardless of caller; never emit routing directives:

- `ALREADY_SATISFIED`: target properties already hold with evidence.
- `NEEDS_CLARIFICATION`: scope, `refactor_type`, or target criteria are vague.
- `BASELINE_INSUFFICIENT`: critical behavior cannot be judged without missing
  baseline evidence.
- `WORK_PACKAGE_READY`: versioned spec, dual baselines, and `work-package.json`
  are ready for human `REFACTOR_AUTHORIZATION`.
- `REFACTOR_VERIFIED`: both post-change baselines passed on the target build.
- `PHASE_COMPLETED`: an intermediate migration stage passed both baselines with
  later stages remaining.
- `REGRESSION_DETECTED`: post-change behavior drift detected.
- `TARGET_NOT_MET`: post-change target check failed.
- `BLOCKED`: invalid scope, missing contract/work package, or Constitution
  conflict.
- **Human-facing `summary`**: include concise scope boundaries, verifiable
  targets, constraints, and key risks for human authorization without dumping
  raw `work-package.json` internals (which remain available on demand).

## Done When

- [ ] Explicit included/excluded scope, `refactor_type`, and verifiable targets recorded
- [ ] Both `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` validated against the same `REF-###` and version
- [ ] Versioned spec and `work-package.json` written only under `refactors/<REF-###>/<vN>/`
- [ ] Product code, approved contracts, `.sdd/feature.json`, and `tasks.json` untouched
- [ ] Domain result emitted without routing directives

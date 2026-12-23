---
description: "Read-only upstream review that audits the codebase, test assets, and current-build evidence against the frozen contract, refactor package, bug package, or experiment spec, plus Constitution boundaries, and emits CONVERGED or a structured remediation specification without editing tasks.md or code."
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Goal

Perform an **independent, strictly read-only convergence review** against the
applicable authority:

- a Feature contract (frozen `spec.md`, `prototype.html`, and `uat.md`, plus `tasks.md`),
- a Refactor work package (`--refactor-package <refactors/REF-###/vN/work-package.json>`),
- a Bug repair package (`--bug-package <bugs/<id>/bug-package.json>` or
  Feature-scoped `bug-package.json`), OR
- an isolated Experiment directory (`--explore-dir <tests/explore/EXP-###-slug>`).

Determine whether the current implementation, automated test assets, and
current-build native results satisfy every applicable requirement, boundary,
dual baseline, or finding. Emit either `CONVERGED` or a structured
**remediation specification** (`REMEDIATION_SPEC_READY`) so downstream
`__SPECKIT_COMMAND_TASKS__` can deduplicate and update `tasks.md` and
`__SPECKIT_COMMAND_IMPLEMENT__` can execute the corrective work.

Calling Converge after implementation or standalone on existing results does
not change its permissions: **Converge is an upstream reviewer, never a task
editor or code writer.**

## Operating Constraints

**STRICTLY READ-ONLY**: This command MUST NOT:

- create, modify, append to, renumber, or delete `tasks.md` (no `Phase N: Convergence` writes);
- modify `spec.md`, `prototype.html`, `uat.md`, or any approved contract;
- modify `.sdd/feature.json`, `.sdd/memory/constitution.md`, or `.sdd/memory/domain.md`;
- modify, create, or delete application source code, tests, or dependencies;
- toggle task checkboxes or record human acceptance signoffs;
- rewrite the UAT baseline (Never rewrite the UAT baseline in Converge);
- invoke another Skill, start/advance a workflow run, or emit routing fields
  (`next_skill`, `next_command`, `next_step`, `dispatch`, `invoke`, `target_skill`).

**Constitution Authority**: `.sdd/memory/constitution.md` is non-negotiable for
its governance principles, `## Verification Obligations` (template defaults if
absent), and ratified `Repository Architecture` boundary map (`SYS-*`, `SUB-*`,
`CMP-*`). Feature artifacts may reference boundaries but never redefine them.
Do not infer product contracts, interfaces, or invariants from the Constitution.

If approved artifacts contradict each other or conflict with the Constitution,
stop affected assessment and return `CONTRACT_CONFLICT` without guessing
remediation work.

## Non-Feature Context Profiles

Pass the matching context flag to `{SCRIPT}` as a separate quoted argument:

- **`--refactor-package <project-relative path>`**: audit the authorized
  migration stages against scope, observable behavior invariance, type target
  checks, 0/1/N approved contracts, dual-baseline evidence, and leftover
  dual-track paths. Never touch `.sdd/feature.json`.
- **`--bug-package <project-relative path>`**: audit the authorized `F-###`
  findings against root cause, fix boundary, automated before/after regression
  results on the target build, and affected boundary/UI/deliverable checks.
  Never fabricate a Feature contract or touch `.sdd/feature.json`.
- **`--explore-dir <tests/explore/EXP-###-slug>`**: audit isolation (all writes
  inside `tests/explore/`, zero reverse imports, `ci_discovery: excluded`),
  desensitized samples, and evidence completeness. Never touch `.sdd/feature.json`.

## Execution Steps

### 1. Initialize Review Context

Run `{SCRIPT}` once from repo root (with the matching context flag if non-Feature)
and parse the JSON paths. Load only the minimal required context:

- Feature mode: `spec.md`, applicable `prototype.html` (`REQUIRED` or legacy),
  read-only `uat.md`, `tasks.md`. Under justified `NOT_APPLICABLE` (non-UI
  prototype refs marked `N/A`), skip HTML and anchor checks while preserving
  full FR/SC/UAT coverage.
- Non-Feature modes: the returned package/dir context, `TASKS`, `AUTHORIZATION`,
  `BASELINES`, and `CONTRACTS` (0/1/N).
- Automated test assets and native results of the project's standard test entry
  (`test_reports`, JUnit XML) plus current-version `EVD-###` records.
- Constitution (if not an unfilled template): principles,
  `## Verification Obligations`, `SYS-*` / `SUB-*` / `CMP-*` boundaries, and
  `contract_check.py check-engineering-governance` (comparing the run
  fingerprint when supplied). Research recommendations are never ratified.

On missing/invalid prerequisite files or invalid/changed governance authority,
return `BLOCKED` without altering files.

### 2. Build the Intent Inventory & Verification Map

- **Intent inventory**: one stable key per applicable `FR-###`, `SC-###`,
  acceptance scenario, prototype anchor, UAT outcome (`UAT-###`), `F-###` finding,
  refactor target/baseline, Constitution MUST principle, and ratified
  `SYS/SUB/CMP` boundary.
- **Existing task map**: include **every** existing task regardless of checkbox
  state or prior Convergence phase — **completion claims are not evidence**.
  Record task ID, type, status, exact `Refs`, `Depends`, and observable `Done when`.
- **Verification map**: for every objective condition, resolve its
  `## Verification Coverage` row, required layer (`UNIT`, `INTEGRATION`,
  `DELIVERABLE`), responsible task (e.g., `[FEATURE]`, `[BUGFIX]`, `[DEMO]`, or
  `[REFACTOR]`), concrete test cases, and actual
  results on the current build. Reuse results that are still valid per
  Constitution's build-bound reuse rule; never rewrite the UAT baseline.

### 3. Audit Current Code, Evidence & Boundaries

Produce a finding only where a real gap exists. Classify every finding by
**gap type**:

- **`missing`**: required behavior, check, or evidence is absent.
- **`partial`**: exists but does not fully satisfy the condition or boundary.
- **`contradicts`**: conflicts with stated intent, approved contract,
  Constitution MUST principle, or ratified boundary.
- **`unrequested`**: unrequested addition outside authorized scope (surface
  for review/justification; Converge never deletes code).

Treat each of the following as remaining work even when the task checkbox is
checked or an earlier build passed:

- an objective condition with no test case at its required layer;
- a missing assertion on a collaboration boundary, business result, related
  state, persistence, or forbidden side effect;
- a required test that depends on an Agent to operate, decide, or judge;
- a required test not discovered by the standard entry, or filtered, skipped,
  or executed zero times;
- a required result that failed, conflicts with another run, is absent, or is
  bound to another build, contract revision, or changed source (stale);
- a test double or direct driver that bypasses the boundary it claims to cover;
- a UI `[FEATURE]` or `[DEMO]` without real rendered verification against prototype anchors;
- a deliverable check that failed or was never run.

Check scope boundaries: if resolving a gap requires changing approved
expectations or expanding beyond authorized scope, flag it as
`CONTRACT_CONFLICT` or `SCOPE_EXPANSION_REQUIRED` rather than inventing a
remediation target inside the old scope.

### 4. Assign Severity

- **CRITICAL**: violates a Constitution MUST principle, binding boundary rule,
  or blocks baseline P1 functionality / approved engineering decision.
- **HIGH**: core requirement, dual baseline, regression proof, or verification
  layer gap.
- **MEDIUM**: secondary partial gap or unclear `unrequested` addition.
- **LOW**: minor polish or low-risk `unrequested` addition.

### 5. Present Findings Summary

Output a concise severity-graded table (zero file writes):

## Convergence Findings

| ID | Gap Type | Severity | Source | Evidence | Impact Scope | Correction Target | Re-Verification Condition |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CF-001 | partial | HIGH | FR-003 / UAT-002 | Example: missing boundary assertion | target module | Assert state and forbidden side effect | Standard-entry integration test passes on target build |

Include summary metrics: items checked, verification layers checked,
Constitution principles/boundaries checked (`SYS`/`SUB`/`CMP`), findings by gap
type and severity, and any matched existing task IDs (for downstream
deduplication).

### 6. Domain Result Contract

Produce identical domain results for identical inputs and repository state
regardless of caller; never modify `tasks.md`, code, or contracts, and never
emit routing directives:

- `CONVERGED`: zero remaining gaps against the applicable specification,
  Constitution boundaries, engineering decisions, dual baselines, and layered
  verification results. Include:
  - `required_conditions`: independently audited `[{condition_ref, layer}, ...]`
    (`not_applicable: true` only for justified `INTEGRATION` items).
  - `product_version` / scope summary.
- `REMEDIATION_SPEC_READY`: one or more in-scope gaps remain. Return a
  structured remediation specification (without editing `tasks.md`):
  - `remediation_items`: list of objects, each with:
    `finding_id`, `source_refs`, `gap_type`, `severity`,
    `recommended_task_type` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, or
    `REFACTOR` — matching the deviation nature; never `BUILD`), `evidence`,
    `impact_scope`, `correction_target`, `reverification_conditions`, and
    optional `matched_existing_tasks` (hint for Tasks deduplication).
  - `gap_fingerprint`: deterministic fingerprint of the open gap set.
  - `summary`: concise explanation of remaining gaps.
- `CONTRACT_CONFLICT`: approved artifacts or Constitution contain conflicting
  rules blocking correctness judgment (`conflicts`, `summary`).
- `SCOPE_EXPANSION_REQUIRED`: fixing the gap would modify original expectations
  or exceed authorized scope (`affected_refs`, `required_change`, `summary`).
- `BLOCKED`: prerequisite artifacts, packages, or governance checks are missing
  or invalid (`blockers`, `summary`).

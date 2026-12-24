---
description: "Independent QA verification (VERIFY: run standard tests or re-verify current-version deliverables with isolated evidence) and strictly read-only convergence audit / pre-task gap inventory (AUDIT: zero writes)."
script: scripts/python/check_prerequisites.py --json --include-tasks
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Role, Modes & Goal

Owned exclusively by independent Role `sdd-qa` (context-isolated from `sdd-analyst` and `sdd-implementer`). Executes in one explicit mode (`VERIFY` or `AUDIT`; defaults to `AUDIT` when omitted):

- **`VERIFY` (independent deliverable & baseline verification)**:
  - Runs standard test entries in the authorized environment or re-verifies valid same-version, same-environment, same-scope results; inspects real deliverables, refactor dual baselines (`BEHAVIOR_BASELINE` & `REFACTOR_TARGET_CHECK`), and experiment/demo evidence.
  - Writes **ONLY** isolated QA verification evidence records (`EVD-###`); **never** modifies product source code, formal tests, specs, prototypes, UAT expectations, `tasks.json`, statuses, or human decisions.
  - Environmental blocks or missing runtime dependencies MUST report `BLOCKED` (never `PASS`, `CONVERGED`, or `INFEASIBLE`).
- **`AUDIT` (**STRICTLY READ-ONLY** — zero file writes)**:
  - Performs convergence audit against the applicable authority (frozen `contract.json` v2.0, `prototype.html`, and `uat.json` v1.0, Refactor work package, Bug repair package, or Experiment directory) and Constitution boundaries, OR pre-task gap inventory before `tasks.json` exists (`tasks.json` is optional in pre-delivery inventory).
  - Emits `CONVERGED`, `ALREADY_SATISFIED`, `GAPS_INVENTORIED`, `REMEDIATION_SPEC_READY`, `CONTRACT_CONFLICT`, `SCOPE_EXPANSION_REQUIRED`, or `BLOCKED` with zero writes.

## Operating Constraints

This command MUST NOT:

- create, modify, append to, renumber, or delete `tasks.json` (no `Phase N: Convergence` writes);
- modify `contract.json`, `prototype.html`, `uat.json`, or any approved contract;
- modify `.sdd/feature.json`, `.sdd/memory/constitution.md`, or `.sdd/memory/domain.md`;
- modify, create, or delete application source code, formal tests, or dependencies;
- toggle task status (`PENDING`/`COMPLETED`) or record human acceptance signoffs;
- write ANY file when invoked in `AUDIT` mode;
- rewrite the UAT baseline (Never rewrite the UAT baseline in Converge);
- invoke another Role/Command, start/advance a workflow run, or emit routing fields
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

## Mode `VERIFY` Execution Steps (Isolated QA Evidence Only)

- **Minimal Context & Non-Crawling Guard**: Inspect ONLY the explicit target artifacts supplied in `$ARGUMENTS` (or returned by `{SCRIPT}`), the affected source/test files, and `.sdd/memory/constitution.md` (if non-template). **Never** read `.sdd/scripts/`, `.sdd/workflows/runs/`, `.sdd/contracts/roles.json`, or run recursive `find`/`grep` over `.sdd/`. If `{SCRIPT}` fails on an explicit non-Feature path (such as a lightweight bug findings file without `bug-package.json`), proceed directly against the explicit artifact paths named in `$ARGUMENTS` without inspecting script internals.

1. Run `{SCRIPT}` from repo root (with any matching `--refactor-package`, `--bug-package`, or `--explore-dir` flag) unless explicit target paths are already provided and verified in `$ARGUMENTS`, and locate the governing authority, `tasks.json`, target `product_version`, and Constitution `## Verification Obligations`.
2. Evaluate existing `EVD-###` and `test_reports` records for reuse validity: reuse ONLY when `product_version`, runtime environment, contract/package revision, and covered `source_digests` all match the live target build with zero failures or skipped mandatory checks.
3. For missing or stale verification layers (`UNIT`, `INTEGRATION`, `DELIVERABLE`, dual refactor baselines, or isolated experiment/demo runs), execute the project's standard verification entry in the authorized environment. Never edit product source code, formal tests, specs, prototypes, UAT expectations, `tasks.json`, or task statuses to achieve a pass.
4. Write isolated QA verification evidence records **strictly under `evidence/qa/`** (never overwrite `evidence/implement/` or `evidence/analyst/`). Include exact command, exit code, `product_version`, environment metadata, covered refs, and raw artifact digests.
5. On environment blocks or missing runtime tools, write nothing fabricated and return `BLOCKED` (never `DELIVERABLE_READY`, `PASS`, or `INFEASIBLE`). When required evidence is absent without a tooling block, return `NEEDS_EVIDENCE`. Otherwise report `DELIVERABLE_READY` / `REFACTOR_VERIFIED` / `PHASE_COMPLETED` or `DEVIATIONS_FOUND` / `REGRESSION_DETECTED` / `TARGET_NOT_MET` / `CONTRACT_CONFLICT`.

## Mode `AUDIT` Execution Steps (Strictly Read-Only — Zero Writes)

### 1. Initialize Review Context

- **Minimal Context & Same-Build Reuse Guard**: Load ONLY the minimal artifacts referenced in `$ARGUMENTS` (or returned by `{SCRIPT}`), the affected source/test files, and `.sdd/memory/constitution.md` (if non-template). **Never** inspect `.sdd/scripts/`, `.sdd/workflows/runs/`, `.sdd/contracts/roles.json`, or run recursive `find`/`grep` over `.sdd/`. When `$ARGUMENTS` supplies verified `VERIFY` evidence paths and summary from the same live build, reuse those verified test outputs and digests directly instead of re-running commands or re-reading unchanged artifacts.

Run `{SCRIPT}` once from repo root (with the matching context flag if non-Feature; skip if explicit verified paths are already supplied in `$ARGUMENTS` and no Feature `.sdd/feature.json` is needed)
and parse the JSON paths. Load only the minimal required context:

- Feature mode: `contract.json` (v2.0), applicable `prototype.html` (`REQUIRED`),
  read-only `uat.json` (v1.0), `tasks.json` (v1.0) — using `sdd core read` / `contract_check.py read-artifact` when inspecting scoped subsets by ID. Under justified `NOT_APPLICABLE` (non-UI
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
- **Existing task map**: include **every** existing task regardless of `status`
  — **completion claims are not evidence**.
  Record task `id`, `type`, `status`, exact `refs`, `depends`, and observable `done_when`.
- **Verification map**: for every objective condition, resolve its
  `verification_coverage[]` row, required `layer` (`UNIT`, `INTEGRATION`,
  `DELIVERABLE`), `responsible_task` (e.g., `FEATURE`, `BUGFIX`, `DEMO`, or
  `REFACTOR`), concrete test cases, and actual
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

Treat each of the following as remaining work even when the task `status` is
`COMPLETED` or an earlier build passed:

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
regardless of caller; never modify `tasks.json`, code, tests, or contracts, and never
emit routing directives:

- **`VERIFY` mode** (writes ONLY isolated QA verification evidence records):
  - `DELIVERABLE_READY`: actual deliverable and current-build verification layers pass (`product_version`, `evidence_refs`, `summary`).
  - `REFACTOR_VERIFIED` / `PHASE_COMPLETED`: both `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` pass on target build (all stages vs intermediate stage).
  - `DEVIATIONS_FOUND` / `REGRESSION_DETECTED` / `TARGET_NOT_MET`: independent verification found concrete failures or regressions (`findings`, `evidence_refs`, `summary`).
  - `CONTRACT_CONFLICT` / `NEEDS_EVIDENCE` / `BLOCKED`: conflicting authority, missing evidence, or blocked execution environment (never report environment blocks as `PASS` or `INFEASIBLE`).
- **`AUDIT` mode** (strictly read-only — zero writes):
  - `CONVERGED`: zero remaining gaps against the applicable specification,
    Constitution boundaries, engineering decisions, dual baselines, and layered
    verification results (`required_conditions`, `product_version`, `summary`).
  - `ALREADY_SATISFIED`: pre-task inventory confirms existing implementation and current-build tests already satisfy all frozen obligations without new tasks (`evidence_refs`, `summary`).
  - `GAPS_INVENTORIED`: pre-task inventory (no `tasks.json` required) identified remaining authorized obligations requiring planning (`gaps`, `summary`).
  - `REMEDIATION_SPEC_READY`: one or more in-scope gaps remain (`remediation_items` with `finding_id`, `source_refs`, `gap_type`, `severity`, `recommended_task_type` in `FEATURE`/`BUGFIX`/`RESEARCH`/`DEMO`/`REFACTOR`, `evidence`, `impact_scope`, `correction_target`, `reverification_conditions`, optional `matched_existing_tasks`, plus deterministic `gap_fingerprint` and `summary`).
  - `CONTRACT_CONFLICT`: approved artifacts or Constitution contain conflicting rules blocking correctness judgment (`conflicts`, `summary`).
  - `SCOPE_EXPANSION_REQUIRED`: fixing the gap would modify original expectations or exceed authorized scope (`affected_refs`, `required_change`, `summary`).
  - `BLOCKED`: prerequisite artifacts, packages, or governance checks are missing or invalid (`blockers`, `summary`).

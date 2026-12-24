# Implement Guide: `REFACTOR` Tasks

Load this guide on demand when `assigned_tasks` includes one or more `[REFACTOR]` tasks.
This guide never expands permissions beyond the human `REFACTOR_AUTHORIZATION`,
`assigned_tasks`, `excluded_tasks`, and the versioned refactor work package.

## 1. Entry Inputs & Scope Boundaries

- Load the validated refactor work package (`refactors/<REF-###>/<vN>/work-package.json`),
  `spec.md`, authorized `included` / `excluded` paths, `refactor_type`,
  `migration_stages`, `stop_conditions`, `recovery_plan`, dual-baseline records
  (`BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK`), and **0/1/N** approved
  requirement contracts.
- Keep approved contracts, `decisions/`, `.sdd/memory/constitution.md`,
  `.sdd/memory/domain.md`, `.sdd/feature.json`, and `.sdd/workflows/runs/`
  untouched. Never fabricate a Feature contract.
- Respect Constitution `## Delivery Phase`:
  - Under `OFFLINE_ITERATION`, migrate in place and remove obsolete internal
    paths without adding legacy compatibility or dual read/write shims.
  - Under `ONLINE_MAINTENANCE`, preserve behavior released at or after the
    `Compatibility Baseline` and follow the approved cutover/recovery plan.

## 2. Execution Workflow

1. **Verify both pre-change baselines & live digests**: Confirm both passing
   pre-change baselines (`BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK`) and
   check live SHA-256 digests immediately before every authorized write to a
   path listed in either baseline's `version_binding.source_digests`.
2. **Maintain `migration-writes.json`**: Beside the work package, atomically
   persist:
   - `authorization_digest`: SHA-256 digest of the validated `authorization.json`.
   - `writes`: map keyed by project-relative source path with `before`
     (original approved baseline digest) and `after` (current verified digest,
     or JSON `null` for a verified deletion), using lowercase `sha256:<hex>`.
   - Preserve original `before` digests across writes; remove an entry if a file
     returns to its original digest; keep the file absent while empty.
   - If interrupted before persisting, reconcile only writes whose operation
     and before/after digests are confirmed against the live file; otherwise
     stop and report `BLOCKED`.
3. **Establish protection tests**: Add characterization or invariant tests
   where existing coverage leaves external behavior, error semantics,
   tie-break sorting/pagination, or side effects under-protected. Checks for
   unchanged behavior must pass both before and after the stage.
4. **Execute staged migration**: Execute only the assigned, authorized stage.
   Keep changes strictly inside `included` paths and outside `excluded` paths.
5. **Inspect residual paths & dependencies**: Scan for leftover dual-track
   paths, bypass writes, forbidden dependency edges, or stale references
   contradicting the approved target properties.
6. **Re-verify BOTH baselines after the stage**: Run the behavior-invariance
   checks and type-specific target checks (`RESPONSIBILITY_ALIGNMENT`,
   `DATA_FLOW_ALIGNMENT`, `ALGORITHM_OPTIMIZATION`, `INFRASTRUCTURE_MIGRATION`,
   or per-component `COMPOSITE`) on the target `product_version`.

## 3. Required Evidence & Completion Contract

- **BOTH** passing, reproducible, version-bound records matching the task (or
  its `Refs:`) are mandatory for every `[REFACTOR]` task completion:
  1. `evidence_kind: "BEHAVIOR_BASELINE"` (`execution_status: "PASSED"`,
     `method.reproducible: true`), AND
  2. `evidence_kind: "REFACTOR_TARGET_CHECK"` (`execution_status: "PASSED"`,
     `method.reproducible: true`).
- Failing or missing **either** baseline blocks the stage exit.
- Wrong-type evidence **never** satisfies `[REFACTOR]`: having only one
  baseline, `EXPERIMENT_RUN`, `SOURCE_INSPECTION`, `REGRESSION_CHECK`,
  `UAT_EXECUTION`, `test_reports` alone, `NOT_RUN`, or `UNVERIFIABLE` records
  do **not** complete `[REFACTOR]`.

## 4. Check-Off Conditions & Failure Handling

- Mark `status: "COMPLETED"` and append `verified_evidence_refs` in `tasks.json` **only** when both `BEHAVIOR_BASELINE` and
  `REFACTOR_TARGET_CHECK` pass on the target build, `migration-writes.json`
  matches live digests, and no unauthorized residue or drift remains.
- Report `PHASE_COMPLETED` for a verified intermediate stage with later
  authorized stages remaining, or `COMPLETE` once the full assigned selection
  passes.
- On behavior regression, target-metric failure, or triggered stop condition,
  leave the stage unchecked, apply the documented recovery plan, skip dependent
  stages, and report `PARTIAL` or `BLOCKED` with exact evidence.
- On unexpected external source edits or required scope expansion, stop
  immediately and report `BLOCKED` or `SCOPE_EXCEEDED`. Never record an
  unexplained change as an authorized write.

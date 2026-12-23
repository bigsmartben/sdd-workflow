---
description: "Use only when the user explicitly invokes Cleanup to delete wholly retired, tracked repository content under the constitution's delivery phase, starting from and verifying a clean Git state."
script: scripts/python/cleanup_check.py --json
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Scope Guard & Mode Contract

Owned exclusively by explicit-only Role `sdd-cleanup`. Cleanup applies **only** when explicitly requested by the user; it is never automatically triggered. Executes in one explicit mode (`PLAN` or `APPLY`; defaults to `PLAN`):

- **`PLAN` (strictly read-only — zero deletions or writes)**: runs `{SCRIPT}`, verifies clean committed Git state (`base_commit`), effective delivery phase, protected paths, and retired candidates; outputs a concrete deletion plan with `PLAN_READY`, `NOTHING_TO_CLEAN`, or `BLOCKED`.
- **`APPLY` (post-human-confirmation execution & residue verification)**: re-verifies `base_commit`, clean Git working tree, protected paths, and exact match with the human-confirmed plan before touching any file. Any plan or `base_commit` drift invalidates prior confirmation and returns `PLAN_DRIFTED` without deleting anything. After applying only confirmed deletions and reference repairs, re-runs `{SCRIPT} --retired ...` and regression checks; reports `CLEAN` only if zero unintended residue, zero broken links, zero retired references, and passing regressions hold, otherwise `BLOCKED` listing actual changes and remaining issues.

Cleanup never invokes another Role/Command and never starts, advances, or resumes a workflow run. It reads `.sdd/memory/constitution.md` only for its delivery phase.

- Cleanup is the only operation that deletes retired content. Delete only
  tracked, committed files or text that are **wholly** retired, after the user
  confirms the plan. Git history is the only archive; do not copy deleted
  content elsewhere.
- Do not modify the still-valid part of any specification, prototype,
  UAT baseline or task list. For a partially retired contract, or a scenario
  that mixes retired and valid behavior, report the item and recommend a new
  `__SPECKIT_COMMAND_SPECIFY__` revision instead of rewriting it.
- Never delete or alter untracked or ignored content, real credentials,
  secrets, test fixtures or isolation still used by surviving tests, account or
  permission configuration, data of unknown origin, or Core-managed files under
  `.sdd/` other than project memory.
  Rebuildable data never authorizes deleting project files.
- `.sdd/memory/domain.md` belongs exclusively to `__SPECKIT_COMMAND_ALIGN__`. Never read, modify or
  delete it. Exclude it from inventory, reference repairs and residue checks.
  Continue scanning other project memory.
- Never write new features, refactor surviving behavior, amend the
  constitution, change the delivery phase, commit, push or rewrite Git history.

## Outline

1. **Verify the precondition (fail-closed)**:
   - Run `{SCRIPT}` from the repository root and parse its JSON. On a non-zero
     exit, report the error and stop.
   - Continue only if `clean` is `true`. Otherwise list `dirty` and stop: the
     user must commit, stash or discard those changes first. Do not resolve,
     stash or work around them yourself.
   - Record `base_commit` as the recovery point and the effective `phase`,
     `phase_source` and `compatibility_baseline`. A `default` source means the
     constitution declares no phase, so `ONLINE_MAINTENANCE` applies.

2. **Inventory residue under the phase**:
   - Candidates are tracked items that no current requirement, supported
     behavior or approved constitution obligation needs:
     - feature specification directories whose behavior was wholly replaced or
       withdrawn, with their prototypes, UAT baselines (`uat.md`) and tasks;
     - implementation with no remaining caller or entrypoint, and the tests,
       fixtures and documentation used only by it;
     - duplicated or superseded explanatory documents;
     - tracked logs, screenshots, intermediate files and build products that
       the project does not need to keep;
     - references, index entries and test registrations that point to any of
       the above.
   - `OFFLINE_ITERATION`: legacy compatibility branches, migrations, dual
     read/write paths, rollback paths and tests for older versions are residue.
   - `ONLINE_MAINTENANCE`: interfaces, migration paths, data and tests that
     support releases at or after the `Compatibility Baseline` are retained,
     never residue. Behavior that only serves releases before the baseline is
     a candidate.
   - Establish each candidate from current production code, executable
     configuration and adopted artifacts. Read the decisive source; a name,
     age or prose claim alone is not evidence. When unsure, retain the item
     and list it as undecided.

3. **Present the plan and wait for confirmation**:
   - For each item, show the path or ID, the action (`DELETE` or `RETAIN`),
     the evidence and the references to repair. List partially retired
     contracts under `SPECIFY REVISION` and undecided items separately.
   - Delete nothing until the user confirms the plan. Apply only the items the
     user approves.

4. **Delete and repair references**:
   - Delete the approved items. Update the remaining references, indexes and
     test registrations so that no in-scope file points to deleted content.
     Do not change surviving behavior.

5. **Verify the clean result**:
   - Re-run `{SCRIPT}` with one `--retired <token>` argument for each deleted
     path and each repository-unique retired identifier. Feature-local IDs such
     as `FR-001` repeat across features, so pass the deleted feature path
     instead. `clean` is expected to be `false` now because of your deletions;
     every `dirty` path must belong to the approved plan. Unexpected paths are
     a blocker.
   - Require empty `broken_links` and `retired_references`, except references
     the user approved in the plan as historical records, such as a changelog
     entry. List those exceptions. Git history is not scanned.
   - Run the project's regression checks for the surviving behavior.
   - Report `CLEAN` only when all of these pass. Otherwise report `BLOCKED`
     with each remaining path, line and reason.

## Report

- Result: `CLEAN` or `BLOCKED`.
- Effective phase, its source and the compatibility baseline.
- Recovery point: `base_commit`, with `git show <base_commit>:<path>` as the
  way to recover any deleted file.
- Deleted paths and IDs, repaired references, retained items with reasons,
  `SPECIFY REVISION` items and undecided items.
- Regression checks run and their results.
- A suggested commit message, such as `chore: remove retired <scope>`. The
  user or Harness commits.

## Done When

The user has confirmed the plan, every approved deletion is applied, and the
check reports no broken links and no references to retired items with
passing regression checks, or the report states `BLOCKED` with the exact
residue.

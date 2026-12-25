---
description: Audit and delete wholly retired tracked repository assets under the declared delivery phase starting from a verified clean Git baseline.
script: scripts/python/cleanup_check.py --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as explicit user cleanup scope or confirmed deletion plan bindings.

## Goal

Owned exclusively by explicit-only Role `sdd-cleanup` (`PLAN` or `APPLY`; defaults to `PLAN`).
Prevent long-term repository entropy across iterations by safely removing **wholly retired** tracked specifications, dead code, obsolete pre-baseline compatibility paths, and orphaned tests/references from a clean committed Git baseline (`base_commit`) after explicit human confirmation.

## What

1. **Mode `PLAN` (Strictly Read-Only Inventory)**:
   - Run `{SCRIPT}` from repository root; require `clean: true` (return `BLOCKED` listing `dirty` files if the working tree is not clean) and record `base_commit`, effective `phase` (`ONLINE_MAINTENANCE` default when undeclared), `phase_source`, and `compatibility_baseline`.
   - Identify tracked assets that no active contract, production entrypoint, or Constitution obligation uses:
     - wholly replaced/withdrawn feature directories (`contract.json`, `prototype.html`, `uat.json`, `tasks.json`), dead implementation modules with zero callers, and tests/docs/fixtures used solely by them;
     - under `OFFLINE_ITERATION`: obsolete compatibility branches, migrations, dual read/write paths, and legacy-version tests;
     - under `ONLINE_MAINTENANCE`: only artifacts serving releases strictly older than `Compatibility Baseline` (retain everything supporting the baseline or newer).
   - Ground every `DELETE` candidate in live production code, executable configs, and adopted contracts (retain uncertain items as `undecided`, and list partially retired contracts under `SPECIFY REVISION` for `__SDD_COMMAND_SPECIFY__` rather than editing them). Return `PLAN_READY` (`base_commit`, `planned_paths`, `summary`) or `NOTHING_TO_CLEAN`.
2. **Mode `APPLY` (Post-Confirmation Deletion & Regression Check)**:
   - Re-run `{SCRIPT}` and verify explicit human `CLEANUP_CONFIRMATION`, clean working tree, `HEAD == base_commit`, and zero protected paths (`.sdd/contracts/`, `.sdd/workflows/runs/`, Core-managed `.sdd/` files outside project memory); return `PLAN_DRIFTED` without touching files on any drift.
   - Delete strictly inside confirmed `planned_paths` (Git history is the sole archive; never copy deleted files elsewhere) and repair only approved remaining index/test/doc references.
   - Re-run `{SCRIPT}` passing `--retired <deleted-path-or-repo-unique-id>` for every removed item and run surviving project regression tests.

## What NOT

- Never trigger automatically; never delete or modify anything in `PLAN` mode or when `base_commit` / working tree drifts in `APPLY` mode.
- Never rewrite surviving portions of partially retired contracts/UAT/tasks, refactor active behavior, amend `.sdd/memory/constitution.md`, touch untracked/ignored files or credentials, or run `git commit` / `push` / history rewrites.
- Never invoke other Roles/Commands or start/advance workflow runs.

## How to Verify

- In `PLAN`: zero files modified, `clean: true`, and every `planned_paths` entry is backed by concrete unreferenced/retired evidence.
- In `APPLY`: `{SCRIPT} --retired ...` reports zero unexpected dirty paths, empty `broken_links` and `retired_references`, and surviving regression checks pass (`CLEAN`, or `BLOCKED` listing exact remaining issues).

## Domain Result Contract

- `PLAN` mode: `PLAN_READY` (`base_commit`, `planned_paths`, `summary` including recovery hint `git show <base_commit>:<path>`), `NOTHING_TO_CLEAN`, or `BLOCKED` (`blockers`, `summary`).
- `APPLY` mode: `CLEAN` (`base_commit`, `planned_paths`, `deleted_paths`, `summary` with suggested commit message `chore: remove retired <scope>`), `PLAN_DRIFTED` (`reason`, `summary`), or `BLOCKED` (`actual_changes`, `remaining_issues`, `summary`).

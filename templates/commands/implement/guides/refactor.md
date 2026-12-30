# Implement Guide: `REFACTOR` Tasks

Load only when `assigned_tasks` includes `REFACTOR` tasks.

## Goal

Consolidate structure while preserving behavior and meeting the approved target.

## What

1. Match the work package and `REFACTOR_AUTHORIZATION` to affected owners,
   governance and approved contracts.
2. Characterize under-tested invariants. Migrate within included scope,
   respecting exclusions, stopping conditions and the recovery plan.
   Remove superseded paths in OFFLINE_ITERATION or preserve the applicable
   compatibility baseline in ONLINE_MAINTENANCE.

## What NOT

- Never introduce unapproved behavior changes or create a Feature contract.

## How to Verify

- Compare both `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` with the
  original baselines after each stage. Require current-build results and
  no unauthorized residue. Distinguish an intermediate `PHASE_COMPLETED`
  from completion of all targets.

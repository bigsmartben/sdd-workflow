---
description: Decompose authorized contracts, governance constraints, and work packages into a module-anchored typed task DAG in tasks.json.
script: scripts/python/setup_tasks.py --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as planning scope, verified authorization, QA remediation, or prerequisite gap data.

## Goal

As `sdd-planner`, turn the frozen contract or specialist package into a
typed `tasks.json` DAG. Every authorized obligation needs an owner and proof.

## What

1. Use `{SCRIPT}` with the authorized source and `--authorization` decision
   path. Check `EXPECTED_COVERAGE`, included and excluded IDs,
   prior QA findings and `.sdd/governance.json`. Resolve contradictions before
   writing. Apply phase, compatibility, allowed dependencies and invariants to
   the owning `SYS/SUB/CMP` modules or existing paths if boundaries are empty.
2. **`PLAN`**. Reuse existing modules, tests and fixtures. Use `sdd core impact`
   and `sdd core verify-evidence` to identify valid case results for
   `satisfied_by_evidence`. Assign uncovered conditions to FEATURE, BUGFIX,
   RESEARCH, DEMO or REFACTOR tasks with observable `done_when` criteria.
   Use the approved `rule_decisions` and exclusions. Bind each criterion and
   layer in `verification_coverage[]` by its exact `condition_id`, for example
   `UAT-001/PC2/DELIVERABLE` for the second pass criterion of `UAT-001`.
   Keep integration prerequisites in `depends[]`. One case may prove several
   explicitly mapped conditions. For authorized REFACTOR work only, share
   `.sdd/commands/implement/guides/refactor.md` with Implement. Anchor tasks
   to included targets and keep contextual findings in `context_refs`.
3. **`REMEDIATE` and `PREREQUISITES`**. Reuse pending tasks and verified
   research in `tests/research/` and `tests/explore/`. Add only the necessary delta and cite reusable sources.
4. Publish the complete plan with `sdd core update --kind tasks --actor sdd.tasks --role sdd-planner`
   and `finalize: true`. Keep planning citations separate from verified results.

## What NOT

- Never expand authorization, modify execution fields or replace actual
  delivery proof with research. Exclusions take precedence.
- Leave HUMAN rows unassigned and only for explicit subjective UAT judgments.

## How to Verify

- Reconcile `contract_check.py check-tasks` with `coverage_summary.conditions`.
  Cover startup and remaining product effects at DELIVERABLE. For each
  authorized UI journey link its UAT ID and `proto:<anchor>` refs to a
  FEATURE or DEMO owner with a DELIVERABLE check across approved viewports.
- Return `tasks_path`, `work_kind` and `summary`. Report `ALREADY_SATISFIED`
  only with a valid `zero_tasks_reason` and all applicable evidence bound
  to the current scope, build, revision, environment and layers.

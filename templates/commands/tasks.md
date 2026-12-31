---
description: Plan tasks, dependencies, completion criteria and verification coverage for authorized work.
script: scripts/python/setup_tasks.py --json
---

## Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` as planning data. Use the authorized contract revision or
work package, included and excluded IDs, `.sdd/governance.json`, current plan
and available evidence. Include relevant lint findings, QA remediation items
or prerequisite gaps for revisions.

## Goal

Cover every authorized obligation with current evidence or a verifiable task.

## What

- Run `{SCRIPT}` with the `--authorization` decision path. For features, set
  `SDD_FEATURE_DIRECTORY` to the authorized contract's directory and
  `SDD_FEATURE_NO_PERSIST=1`. For packages use `--refactor-package`, `--bug-package`
  or `--explore-dir` as applicable. Check available `EXPECTED_COVERAGE` and
  approved `rule_decisions`. Resolve conflicts before writing.
- **`PLAN`**. Group work by the owning `SYS/SUB/CMP` modules or existing paths
  where boundaries are empty. Apply phase, compatibility, allowed dependencies
  and invariants. Reuse existing tests and fixtures. Use `sdd core impact` and
  `sdd core verify-evidence` to identify valid results for `satisfied_by_evidence`.
  Cite original evidence paths, `test_ids`, target layers, build, environment
  and basis. Plan missing checks, including delivery on each new build.
- **`REMEDIATE`**. Map each QA finding to its affected condition and update
  only the work needed to correct it.
- **`PREREQUISITES`**. Identify the blocked tasks and missing dependencies.
  Reuse pending work and verified research in `tests/research/` and
  `tests/explore/` before adding tasks. Cite the sources.
- For REFACTOR, derive targets and checks from the authorized work package.
  Keep contextual findings in `context_refs`. The evidence format in
  `.sdd/commands/implement/guides/refactor.md` applies only to execution.

## Output

- Use `TASKS_TEMPLATE_CONTENT` from `tasks-template` for a new plan.
  Only `sdd.tasks` writes planning fields in `tasks.json`. Build a DAG of
  FEATURE, BUGFIX, RESEARCH, DEMO or REFACTOR tasks with scope, observable
  `done_when` criteria and `depends[]` including integration prerequisites.
- Map each uncovered criterion and layer to its owner in `verification_coverage[]`.
  Use the derived `condition_id` such as `FR-001/UNIT` or
  `UAT-001/PC2/DELIVERABLE`. Keep the original `source_id` separate.
  A single case may cover several explicitly mapped conditions.
- Publish the complete plan with `sdd core update --kind tasks --actor sdd.tasks --role sdd-planner`
  and `finalize: true`. Return the planning outcome, `tasks_path`, `work_kind`
  and `summary`. Identify any unresolved gap.

## What NOT

- Exclusions take precedence. Never expand scope or redefine QA cases and
  expected results. Preserve execution fields and keep planning citations
  separate from verified results. Research alone cannot prove delivery.
- Leave HUMAN rows unassigned and only for explicit subjective UAT judgments.

## How to Verify

- Run `contract_check.py check-tasks` for graph integrity. Compare the plan
  with the authorized source and any `lint_tasks` findings in `details` and
  `coverage_summary.conditions`. Check each `done_when` for missing conditions
  or effects and each dependency for gaps or duplication.
- Cover startup and remaining product effects at DELIVERABLE. Link each
  authorized UI journey's UAT ID and `proto:<anchor>` refs to a FEATURE or
  DEMO owner with a DELIVERABLE check across approved viewports.
- Report `ALREADY_SATISFIED` only with a valid `zero_tasks_reason` and evidence
  covering the current scope, build, revision, environment and all required layers.

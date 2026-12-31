---
description: Solve assigned engineering problems and verify the results (EXECUTE) or remove confirmed retired assets (CLEANUP_APPLY).
script: scripts/python/check_prerequisites.py --json --require-contract --require-tasks --include-tasks
---

## Input

```text
$ARGUMENTS
```

- **`EXECUTE`** uses the Engine's `assigned_tasks`, `tasks_path`, authorization,
  frozen requirements or work package, ratified architecture and matching
  Guides. Check existing code, engineering contracts and evidence. Use
  applicable QA cases and Analyzer rule specifications. For DevOps, identify
  the target environment, release policy, health signals and recovery objectives.
- **`CLEANUP_APPLY`** uses the plan, `base_commit`, `planned_paths` and
  `CLEANUP_CONFIRMATION` for that exact revision and scope.

## Goal

Solve the assigned engineering problem and demonstrate the result.

## What

### `EXECUTE`

- Use `{SCRIPT}` with `--authorization`. For specialist work include
  `--refactor-package`, `--explore-dir` or `--bug-package` as applicable.
  Follow dependencies and continue independent tasks when one is blocked.
- **Design.** Investigate uncertainties and trace defects to their cause.
  Use source evidence and, where authorized, bounded experiments. Choose a
  solution within the affected `SYS/SUB/CMP` boundaries. Record local decisions
  and their rationale with the design or research. Account for reuse,
  compatibility and recovery.
- **Engineering contracts.** Define the affected interfaces, data and error
  semantics, side effects and compatibility guarantees. Check each change
  against its provider, callers and architectural constraints.
- **Implementation.** Deliver supporting tests with the product code or
  scripts they exercise. Implement applicable QA cases and fixtures before
  changing behavior. Correct defects in the assigned work and rerun affected
  checks. Preserve exploratory provenance when promoting a test.
- For infrastructure, make provisioning and configuration reproducible.
  In CI/CD, connect existing checks to builds and artifact promotion.
  For operations, implement the agreed health checks, alerts, stop conditions
  and recovery procedures. Apply only the assigned changes.
- For standalone test engineering, build or adapt the suite, fixtures and
  runner around the specified cases.
- For assigned lint work, implement the specified rule in the existing
  linter and automate its positive and negative tests. Check consumers
  before changing or retiring a rule.
- Select affected cases with `sdd core impact` and `sdd core verify-evidence`.
  Support filtered and full runs through the standard test entry without an
  agent. Preserve raw reports. Collect self-checks in `evidence/implement/` with
  `sdd core collect-evidence`. Preserve before-fix failures and link each new
  execution to its predecessor. Declare runtime configuration, generated inputs
  and dependencies used by the actual path. Use `sdd core update` for execution fields,
  verified citations and applicable repair links.

### `CLEANUP_APPLY`

Check the confirmation against the plan. Reassess active consumers, protected
paths and compatibility obligations. Use `cleanup_check.py --json` to verify a
clean tree and `HEAD == base_commit`. Return `PLAN_DRIFTED` before editing on
drift. Delete only confirmed retired paths. Update surviving references only
within the approved scope.

## Output

- If the authorized goal ends at a proposed solution, return the design,
  affected engineering contracts, supporting evidence, open decisions and
  verification approach. Stop before implementation. A proposal cannot
  establish completion of a coding task.
- Resolve applicable scaffolds with `scripts/python/resolve_template.py <name> --json`.
  Use `implement-template` for designs, engineering contracts, product and
  DevOps changes, `implement-rules-template` for lint rules and tests, and
  `cleanup-template` for confirmed removals.
  Use `automate-template`, `experiment-template` or `demo-template` when the
  primary deliverable is test automation, experimental evidence or a runnable
  demo respectively. Adapt the assets to the project's language and layout.
- For implementation work, deliver assigned source, configuration and tests
  in place.
  Include applicable infrastructure definitions, pipelines, deployment
  manifests, monitoring configuration, recovery scripts and runbook.
  Report `completed_tasks`, current `product_version`, `written_paths`,
  `summary` and case-bound `evidence_records` or structured `test_reports`
  per `scenario-state.schema.json`. Identify blocked tasks and unresolved gaps.
- **`CLEANUP_APPLY`** returns `deleted_paths` and the results of residual
  reference and regression checks.

## What NOT

- Reject empty execution assignments (`EMPTY_TASK_SELECTION`). Stop before
  scope expansion, irreversible architectural changes or new dependencies.
- Preserve frozen requirements, the approved HTML prototype, the architecture
  blueprint, repository policy, planning fields, QA expectations and evidence,
  and Analyzer rule specifications. Refer conflicts to their owners.
- Keep protected paths intact during cleanup. Keep `tests/explore/` outside
  production and routine CI. Never commit or push.
- Keep credentials out of files and logs. Do not infer permission to publish,
  deploy or modify live resources from an automation task.

## How to Verify

- Trace design choices to evidence and affected obligations. Check that
  callers can use each contract under both normal and failure conditions.
- For every claimed task require `done_when` and
  `contract_check.py check-tasks --mode completion` to pass. Check invariants
  against imports, calls or effects. Map assertions to the actual condition
  and layer via `target_tests` or case-bound EVDs.
- A lint rule must accept the valid example and flag the violation at the
  specified location with the expected rule ID.
- Check repeat provisioning for infrastructure. For CI/CD, trace a build to
  its source and artifact and show that a failed check blocks promotion.
  For Ops, exercise applicable signals and recovery in an authorized
  environment. Label dry runs and report any behavior they leave unverified.
- For cleanup, match actual deletions to the confirmed list. Require
  `cleanup_check.py --json --retired <token>`, surviving tests and link
  checks to show no broken references or unauthorized changes before `CLEAN`.

# Implement Guide: `RESEARCH` Tasks

Load this guide on demand when `assigned_tasks` includes one or more `[RESEARCH]` tasks.
This guide never expands permissions beyond `assigned_tasks`, `excluded_tasks`,
and the declared context directory (e.g., `tests/explore/<EXP-###>-<slug>/`).

## 1. Entry Inputs & Scope Boundaries

- Confirm the task declares a valid `Mode:` (`SYS`, `SUB`, `CMP`, `MOD`, or
  `TECH`), exact `Refs:`, and an observable `Done when:` answer condition.
- Confirm every entry in `Depends:` is another `[RESEARCH]` task (never a
  delivery or Demo task).
- **For exploratory experiments** (`--explore-dir tests/explore/<EXP-###>-<slug>`
  or `tasks.json` under `tests/explore/`):
  - Write code, samples, benchmarks, logs, and evidence **strictly inside
    `tests/explore/<EXP-###>-<slug>/`**.
  - Use safe, desensitized sample data (`environment.contains_sensitive_data: false`).
  - Keep `test_asset.ci_discovery: "excluded"` and `test_asset.reverse_imports: []`.
  - **NEVER** modify product source code, production config, routine CI suites,
    `.sdd/feature.json`, formal contracts, or `.sdd/memory/domain.md`.
- **For repository snapshot verification**: inspect referenced snapshots under
  `tests/research/` and `tests/explore/` regardless of producer; do not rewrite
  product code or contracts.

## 2. Execution Workflow

1. **Formulate hypothesis & controls**: State the hypothesis under test,
   independent variables, controlled baselines, safe sample dataset,
   measurement method, and explicit pass/falsification thresholds.
2. **Prepare isolated environment & samples**: Set up reproducible scripts and
   desensitized inputs without polluting product dependencies or routine CI.
3. **Run the experiment or verify snapshot**: Execute the bounded measurement
   or inspect source anchors and digests. Capture raw observations, metrics,
   environment metadata, and exact commands.
4. **Record factual findings**: Record reproducible raw results (including
   counterevidence when the hypothesis fails) and update `research_evidence[].verified_citation`
   in `tasks.json` (via controlled field-level update) with snapshot path, anchors, version/date, and finding. Do
   **not** invent requirements or finalize architectural feasibility beyond the
   measured evidence — authoritative feasibility evaluation belongs to
   `__SPECKIT_COMMAND_RESEARCH__` (Role `sdd-analyst`).

## 3. Required Evidence & Completion Contract

- Valid evidence:
  - Empirical experiment (`EXPERIMENT_RUN`): `method.reproducible: true`,
    `execution_status` in `PASSED` or `FALSIFIED`, raw metrics/artifacts, and
    matching `target_refs`. In experiment contexts, `contains_sensitive_data`
    MUST be `false`, `ci_discovery` MUST be `"excluded"`, and
    `reverse_imports` MUST be `[]`.
  - Non-experiment repository inspection (`SOURCE_INSPECTION`):
    `execution_status: "PASSED"` with verified live source digests/anchors.
- Wrong-type evidence **never** satisfies `[RESEARCH]`: `REGRESSION_CHECK`,
  `UAT_EXECUTION`, `BEHAVIOR_BASELINE`, `REFACTOR_TARGET_CHECK`,
  `REPRODUCTION`, `test_reports` alone, `NOT_RUN`, or `UNVERIFIABLE` records
  do **not** complete `[RESEARCH]`.
- Keep task completion and technical feasibility **strictly separate**:
  - A reproducible experiment that returns **credible counterevidence**
    (`execution_status: "FALSIFIED"`) **completes** the `[RESEARCH]` task,
    while recording the conclusion (e.g., `INFEASIBLE`) in
    `research_conclusions` so downstream non-`RESEARCH` tasks requiring a
    viable approach remain **blocked**.
  - A dependent `[RESEARCH]` task (`Mode: TECH`) evaluating compliant
    alternatives may proceed.
  - An **environment failure, missing dependency, or execution crash** that
    prevents running the experiment MUST be reported as `BLOCKED`
    (`UNVERIFIABLE` / `NOT_RUN`), **never** as `FALSIFIED` or `INFEASIBLE`.

## 4. Check-Off Conditions & Failure Handling

- Mark `status: "COMPLETED"` (with `verified_evidence_refs` and `research_conclusion`) in `tasks.json` **only** when the experiment or inspection ran
  reproducibly and produced valid `PASSED` or `FALSIFIED` evidence satisfying
  `Done when:`.
- If a matching verified snapshot already satisfies the task, reuse it, cite it
  under `## Research evidence`, and check off `[X]` without re-running.
- If a ready `[RESEARCH]` task lacks a current snapshot and requires
  investigation, leave it unchecked and report `NEEDS_EVIDENCE`.
- If execution is blocked by environment/permissions/missing samples, leave it
  unchecked and report `BLOCKED` (or `PARTIAL` when independent tasks finished).
- Note: a completed `[RESEARCH]` task **never** satisfies a `[DEMO]` task,
  delivery coverage, or UAT coverage.

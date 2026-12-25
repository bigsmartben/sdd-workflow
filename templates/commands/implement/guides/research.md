# Implement Guide: `RESEARCH` Tasks

Load on demand only when `assigned_tasks` includes `[RESEARCH]` tasks.

## Goal

Produce reproducible empirical benchmark/experiment measurements strictly isolated inside `tests/explore/<EXP-###>-<slug>/` or verify live source-inspection citations without polluting product code or routine CI.

## What

1. **Validate isolation & prerequisites**: Confirm the task declares `mode` (`SYS`, `SUB`, `CMP`, `MOD`, or `TECH`) and depends only on `RESEARCH` tasks. Keep all exploratory scripts, desensitized samples (`contains_sensitive_data: false`), logs, and artifacts strictly inside `tests/explore/<EXP-###>-<slug>/` with `ci_discovery: "excluded"` and `reverse_imports: []`.
2. **Execute or verify**:
   - For empirical experiments: run controlled, reproducible measurements against explicit pass/falsification thresholds and record raw metrics (`EXPERIMENT_RUN` with `PASSED` or `FALSIFIED`).
   - For source snapshots: verify live `path:symbol` digests on existing `tests/research/` snapshots (`SOURCE_INSPECTION`); if missing, leave `PENDING` and return `NEEDS_EVIDENCE` for `sdd-analyst`.
3. **Separate task completion from feasibility**: Credible counterevidence (`FALSIFIED`) completes the `RESEARCH` task and records `research_conclusion` (e.g. `INFEASIBLE`), blocking feasibility-dependent delivery tasks while allowing dependent `TECH` alternative evaluations. Environment or tooling crashes report `BLOCKED`, never `FALSIFIED` or `INFEASIBLE`.

## What NOT

- Never modify product source code, production configuration, formal tests, routine CI discovery, `.sdd/feature.json`, `contract.json`, `uat.json`, or `evidence/qa/`.
- Never count a completed `RESEARCH` task as `[DEMO]`, `[FEATURE]`, or UAT delivery coverage.

## How to Verify

- Mark `status: "COMPLETED"` and update `verified_evidence_refs`, `research_conclusion`, and `research_evidence[].verified_citation` in `tasks.json` via `sdd core update` only when reproducible `EXPERIMENT_RUN` (`PASSED` or `FALSIFIED`) or live `SOURCE_INSPECTION` (`PASSED`) evidence satisfies `done_when` with strict isolation invariants intact.

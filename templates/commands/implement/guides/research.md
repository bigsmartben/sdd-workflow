# Implement Guide: `RESEARCH` Tasks

Load only when `assigned_tasks` includes `RESEARCH` tasks.

## Goal

Produce reproducible isolated experiment measurements under `tests/explore/<EXP-###>-<slug>/` or verify live `tests/research/<slug>.json` source citations without polluting product code or routine CI.

## What

1. Confirm `mode` (`SYS|SUB|CMP|MOD|TECH`) and `RESEARCH`-only dependencies. Keep scripts, desensitized samples (`contains_sensitive_data: false`), logs, and artifacts inside `explore_dir` (`ci_discovery: "excluded"`, `reverse_imports: []`).
2. Run controlled measurements against falsification thresholds (`EXPERIMENT_RUN`: `PASSED` or `FALSIFIED`), or verify live `path:symbol` digests on `tests/research/*.json` snapshots (`SOURCE_INSPECTION`; return `NEEDS_EVIDENCE` if missing).
3. Record `research_conclusion` (credible `FALSIFIED` completes research while blocking dependent delivery; env failures report `BLOCKED`, never `FALSIFIED`).

## What NOT

- Never edit product code, formal tests, CI discovery, `.sdd/feature.json`, contracts, or `evidence/qa/`. Never count `RESEARCH` as `DEMO`/`FEATURE`/`UAT` coverage.

## How to Verify

- Update `status: "COMPLETED"`, `verified_evidence_refs`, `research_conclusion`, and `research_evidence[].verified_citation` via `sdd core update` only with reproducible isolated evidence satisfying `done_when`.

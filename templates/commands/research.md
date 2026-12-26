---
description: Produce parameterized JSON research snapshots or isolated experiment/demo packages (INVESTIGATE) and archive QA-verified evaluations into package.json (EVALUATE).
script: scripts/python/resolve_template.py research-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as investigation scope, constraints, or verified experiment evidence refs.

## Goal

Owned by `sdd-architect` (`INVESTIGATE` | `EVALUATE`; defaults to `INVESTIGATE`).
Establish verifiable codebase and technical truth using parameterized JSON (`level: SYS | SUB | CMP | MOD | TECH`) in `tests/research/<slug>.json` or isolated empirical packages in `tests/explore/<EXP-###>-<slug>/package.json` without creating Markdown reports or READMEs.

## What

- **`INVESTIGATE`**: Read `.sdd/governance.json` and referenced contracts/packages/`tasks.json` (`sdd core read`). Ground `As-Is Verified` claims in primary source code and manifests (`main > test`). Resolve `research-template` via `{SCRIPT}` (or `explore-template` for isolated experiments/demos).
  - Static snapshots: write `tests/research/<slug>.json` (`artifact: "research-snapshot"`, `level` in `SYS|SUB|CMP|MOD|TECH`, `sources[]`, `findings[]`, reusable abstractions, and test/coverage blind spots). For source-SSOT inspections, keep `tests/research/evidence/<scope>.json` valid for `research_evidence.py`.
  - Empirical gaps (`NEEDS_EVIDENCE`): write `tests/explore/<EXP-###>-<slug>/package.json` (`artifact: "explore-package"`, `experiment_spec` with hypothesis, variables, controls, safe samples, measurement method, budget, stop/falsification criteria; optional `demo_spec` with runnable entry, core path, mock boundaries).
- **`EVALUATE`**: Read QA-verified `EVD-###.json` records and isolated artifacts under `tests/explore/<EXP-###>-<slug>/`. Distinguish falsification (`FALSIFIED` → `INFEASIBLE`) from environment failures (`BLOCKED`, never `INFEASIBLE`). Archive `evaluation` (`conclusion`, `verified_conditions`, `conflicting_constraints`, `candidate_alternatives`, `demo_runnable`, `evidence_refs`) directly into `package.json`.

## What NOT

- Never write `research-*.md`, `explore/README.md`, or executable experiment/benchmark code (code executes via `sdd.tasks` → `sdd.implement`).
- Never modify product code, formal tests, dependencies, `.sdd/governance.json`, `contract.json`, `uat.json`, `prototype.html`, `.sdd/feature.json`, or `tasks.json`. Never fabricate human Demo endorsement or dispatch other Roles.

## How to Verify

- Confirm JSON validates against `contracts/work-package.schema.json`, every `As-Is Verified` claim cites live `path:symbol` evidence (and `research_evidence.py` passes when applicable), and writes stay strictly inside `tests/research/` or `tests/explore/<EXP-###>-<slug>/`.
- Emit only declared mode outcomes (`INVESTIGATE`: `FEASIBLE | CONDITIONALLY_FEASIBLE | INFEASIBLE | INCONCLUSIVE | NEEDS_EVIDENCE | NEEDS_DECISION | UNRESOLVED | BLOCKED`; `EVALUATE`: `FEASIBLE | CONDITIONALLY_FEASIBLE | INFEASIBLE | INCONCLUSIVE | NEEDS_EVIDENCE | NEEDS_DECISION | BLOCKED`).

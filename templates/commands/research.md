---
description: Conduct targeted codebase/technical feasibility grounding snapshots or isolated experiment designs (INVESTIGATE) and evaluate/archive QA-verified experiment conclusions (EVALUATE).
script: scripts/python/resolve_template.py research-system-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as investigation scope, clarified constraints, or verified experiment evidence references.

## Goal

Owned exclusively by Role `sdd-analyst` (`INVESTIGATE` or `EVALUATE`; defaults to `INVESTIGATE`).
Establish verifiable codebase and technical truth before architectural, planning, or implementation commitments: ground existing module structure and technical options in primary evidence (`tests/research/`) or define isolated empirical experiments/demos (`tests/explore/<EXP-###>-<slug>/`) in `INVESTIGATE`, and synthesize/archive QA-verified experiment results into actionable feasibility conclusions in `EVALUATE`.

## What

### Mode `INVESTIGATE` (Targeted Grounding & Experiment Design)

1. **Ground context & select appropriate altitude**:
   - Read `.sdd/memory/constitution.md` (citing ratified `SYS/SUB/CMP` boundaries and principles by ID for `__SDD_COMMAND_CONSTITUTION__` / `constitution-sync` or task grounding without copying prose or redefining boundaries) and any referenced contract, refactor package (`--refactor-package`), or `[RESEARCH]` task in `tasks.json` (`sdd core read --kind tasks`; Mode takes precedence over the task ID when both appear).
   - Select the narrowest matching template granularity: `L1-SYS` (`research-system-template`), `L2-SUB` (`research-subsystem-template`), `L3-CMP` (`research-component-template`), `L4-MOD` (`research-module-template`), or `TECH` (`research-tech-template`).
   - Run `{SCRIPT}` from repository root (substituting the selected `research-*-template` name when not `L1-SYS`) and parse `TEMPLATE_CONTENT`. Stop and return `BLOCKED` if template resolution fails.
2. **Collect primary evidence without premature lock-in**:
   - Distinguish `brownfield` (`As-Is Verified` from production code and executable manifests; `main > test`; prose docs never establish current facts), `greenfield` (`Proposed Boundary` grounded in verified runtime/toolchain constraints), and `hybrid`.
   - For `L1–L4`: capture altitude-appropriate Data Models, API/boundary Contracts, Mermaid `sequenceDiagram` interactions, reusable existing abstractions (preventing duplicate parallel implementations), and observed test/coverage blind spots without installing packages or mutating project files.
   - For `TECH`: evaluate irreversible or cross-boundary technical options against hard constraints using dated primary sources, reversibility/exit cost, and boundary impact, emitting a non-authoritative recommendation.
   - Write ordinary snapshots exclusively to `tests/research/<level-or-tech>-<slug>.md` (preserving valid prior findings on refresh).
3. **Define isolated empirical experiments/demos when static evidence cannot decide (`NEEDS_EVIDENCE`)**:
   - Write experiment/demo specifications exclusively inside `tests/explore/<EXP-###>-<slug>/` (`package.json` / notes), declaring hypothesis, variables, controls, safe desensitized samples, measurement method, budget, stop/falsification criteria, and (for `DEMO`) core user path, runnable entry expectation, and explicit mock/simulation boundaries (`RESEARCH` data credibility and `DEMO` experienceability remain independent obligations).

### Mode `EVALUATE` (Post-Experiment Conclusion & Archive)

1. **Evaluate QA-verified experiment/demo evidence**:
   - Read QA-verified `EVD-###` records and isolated artifacts inside `tests/explore/<EXP-###>-<slug>/`.
   - Distinguish hypothesis falsification (`FALSIFIED` evidence proving an approach `INFEASIBLE` under constraints) from environment/tooling blocks (`BLOCKED`, never `INFEASIBLE`).
2. **Archive conclusions in one pass**:
   - Write the consolidated evaluation and archive summary to `tests/explore/<EXP-###>-<slug>/README.md`, recording `FEASIBLE`, `CONDITIONALLY_FEASIBLE` (with explicit verified conditions), `INFEASIBLE` (with conflicting constraints and compliant alternatives), or `INCONCLUSIVE`, while tracking `demo_runnable`, `user_experienced`, and `user_endorsed` separately (the latter two populated strictly from real human feedback when present).

## What NOT

- Never modify product source code, formal tests, dependencies, `.sdd/memory/constitution.md`, `contract.json`, `prototype.html`, `uat.json`, `.sdd/feature.json`, or `tasks.json` (task completion status and `verified_evidence_refs` belong exclusively to `__SDD_COMMAND_IMPLEMENT__`).
- Never write executable experiment/benchmark code in `__SDD_COMMAND_RESEARCH__` (executable experiments inside `tests/explore/` run through `__SDD_COMMAND_TASKS__` → `__SDD_COMMAND_IMPLEMENT__`), and stay STRICTLY READ-ONLY elsewhere outside `tests/research/` and `tests/explore/<EXP-###>-<slug>/`.
- Never fabricate file paths, symbols, coverage metrics, or human Demo endorsement, and never invoke other Roles/Commands or emit routing directives.

## How to Verify

- Every `As-Is Verified` claim cites live `path:symbol` source evidence (for `constitution-sync` evidence records, verify working-tree freshness via `uv run --no-project --python ">=3.11" python -X utf8 scripts/python/research_evidence.py sys-repository --json`); ratified `SYS/SUB/CMP` IDs are referenced accurately without drift; all template placeholders are resolved.
- Returned `outcome` belongs strictly to the active mode's contract in `contracts/roles.json`, and all written paths stay strictly inside `tests/research/` (`INVESTIGATE` snapshots) or `tests/explore/<EXP-###>-<slug>/` (`INVESTIGATE` experiment specs and `EVALUATE` archive).

## Domain Result Contract

- **`INVESTIGATE` mode**: `FEASIBLE`, `CONDITIONALLY_FEASIBLE` (`conditions`, `evidence_refs`), `INFEASIBLE` (`conflicting_constraints`, `candidate_alternatives`), `INCONCLUSIVE` (`remaining_gaps`), `NEEDS_EVIDENCE` (`explore_dir`, `package_path`, experiment/demo obligations), `NEEDS_DECISION` (`question`, `options`), `UNRESOLVED` (`remaining_gaps`), or `BLOCKED` (`blockers`), with `snapshot_path` (when written), `mode`, `as_of`, and concise decision-focused `summary`.
- **`EVALUATE` mode**: `FEASIBLE`, `CONDITIONALLY_FEASIBLE`, `INFEASIBLE`, `INCONCLUSIVE`, `NEEDS_EVIDENCE`, `NEEDS_DECISION`, or `BLOCKED`, with `research_conclusions`, `verified_research_conditions`, `remaining_obligations`, `written_paths`, and `summary`.

---
description: Propose or apply ratified repository governance, delivery phase, verification obligations, and SYS/SUB/CMP architecture boundaries in .sdd/governance.json.
script: scripts/python/resolve_template.py governance-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as governance intent, codebase evidence refs, or verified human `GOVERNANCE_DECISION` bindings.

## Goal

Owned by `sdd-architect` (`PROPOSE` | `APPLY`; defaults to `PROPOSE`).
Keep `.sdd/governance.json` as the sole authority for delivery phase, verification obligations, principles, `SYS/SUB/CMP` boundaries, allowed dependencies, and invariants.

## What

- **`PROPOSE` (read-only)**: Ground the proposal in production source and executable manifests. `{SCRIPT}` supplies a scaffold only. A seed has no approved phase, compatibility baseline, verification obligations or architecture. Clarify missing inputs with `NEEDS_CLARIFICATION`, `NEEDS_DECISION` or `NEEDS_EVIDENCE` and a focused `question`.
- **`PROPOSAL_READY`**: Return `target_version`, the full intended `candidate` matching `governance.schema.json`, a human summary and downstream constraints. Highlight delivery phase, compatibility baseline, obligations, principles, boundaries, dependencies and invariants. Only a ratified policy can yield `NO_ARCHITECTURAL_CHANGE` or `UNCHANGED`. For amendments use MAJOR for a phase change or incompatible removal, MINOR for additions and PATCH for clarifications.
- **`APPLY`**: Use `sdd core update --kind governance --path .sdd/governance.json --actor sdd.govern --mode APPLY` with the pending run/request IDs, live `--expected-digest` and approved `proposal.candidate` as `--patch`. Core validates the gate-bound `GOVERNANCE_DECISION`, preserves first ratification time and records the approval and phase reference atomically.

## What NOT

- Never infer the phase, treat a seed as approved, write during `PROPOSE`, edit `AGENTS.md`, or mirror governance there. Leave missing or invalid baselines intact for recovery.
- Never edit feature artifacts, tasks, source, tests or decision records. Never dispatch other Roles or advance runs.

## How to Verify

- After `APPLY`, `contract_check.py check-engineering-governance --require-ratified --json` must return `RATIFIED` with `usable=true` for the approved decision. Return `RATIFIED` or `APPLIED` only on that result. Report `BLOCKED` for unresolved errors.

---
description: Guard cross-system architecture boundaries, dependency directions, and invariants before spec freeze (PROPOSE) and synchronize upper-tier architecture assets after approval (APPLY).
script: scripts/python/contract_check.py check-engineering-governance --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as confirmed requirement context, draft proposals, or verified human `GOVERNANCE_DECISION` data.

## Goal

Owned exclusively by Role `sdd-architect` (`PROPOSE` or `APPLY`; defaults to `PROPOSE`).
Ensure deterministic landing of architectural constraints across high-frequency iterations: evaluate cross-module impact, dependency directions, data ownership, interface compatibility, and architectural invariants before spec freeze (`PROPOSE`), and keep `AGENTS.md` governance sections, `user-case.md`, and `blueprint.md` mutually consistent after human approval (`APPLY`).

## What

1. **Inspect governance baseline & live codebase boundaries**:
   - Run `{SCRIPT}` from repository root to read the live engineering governance baseline and verified decision bindings.
   - Inspect upper-tier assets (`AGENTS.md`, `.sdd/memory/constitution.md`, and `user-case.md` / `blueprint.md` or project equivalents under `docs/` or `design/`) alongside directly affected production source entrypoints and module boundaries (`main > test`; never trust stale prose over live source code).
2. **Mode `PROPOSE` (Read-Only Architectural Framing & Candidate Design)**:
   - Evaluate whether the requirement affects `SYS-*` / `SUB-*` / `CMP-*` module boundaries, dependency directions, data ownership/persistence invariants, public interface compatibility under `## Delivery Phase`, or cross-cutting quality/security invariants.
   - **When no top-tier governance/blueprint file needs amendment**: return `NO_ARCHITECTURAL_CHANGE` while still stating the **binding existing `SYS/SUB/CMP` module boundaries, reusable abstractions, and forbidden cross-layer edges** that `sdd-analyst`, `sdd-planner`, `sdd-implementer`, and `sdd-qa` must honor so routine iterations stay inside existing boundaries rather than adding parallel structures.
   - **When upper-tier architecture or governance changes are needed**: return `PROPOSAL_READY` with affected upper-tier assets, whether `GOVERNANCE_DECISION` or `__SDD_COMMAND_CONSTITUTION__` amendment is required, candidate boundary/interface/invariant design, trade-offs, rejected alternatives, and mandatory constraints for `sdd-analyst` to embed before spec freeze.
   - Return `NEEDS_EVIDENCE` for missing codebase facts or `NEEDS_DECISION` (with concrete options) when architectural trade-offs require human choice.
3. **Mode `APPLY` (Post-Approval Upper-Tier Synchronization)**:
   - Verify `$ARGUMENTS` supplies an explicit human `GOVERNANCE_DECISION` matching the approved candidate design, scope, and live digests; otherwise stop without writing and return `NEEDS_DECISION` or `BLOCKED`.
   - Apply only the approved delta across `AGENTS.md` (`governance_content` only—preserving `sdd-init` mechanical entry/index sections and unrelated human edits), `user-case.md`, and `blueprint.md` (leaving `.sdd/memory/constitution.md` writes exclusively to `__SDD_COMMAND_CONSTITUTION__` `APPLY`).
   - Re-run `{SCRIPT}` to verify four-asset consistency (`AGENTS.md`, `constitution.md`, `user-case.md`, `blueprint.md`) and updated digests.

## What NOT

- Never write any file in `PROPOSE` mode, and never modify upper-tier assets in `APPLY` mode without matching human `GOVERNANCE_DECISION`.
- Never replace `sdd-analyst` in authoring feature `contract.json`, `prototype.html`, `uat.json`, bug packages, or refactor work packages.
- Never overwrite `sdd-init`-managed index sections in `AGENTS.md`, and never modify `tasks.json`, product source code, formal tests, `decisions/`, or `.sdd/workflows/runs/`.
- Never invoke other Roles/Commands, start/advance workflow runs, or emit routing directives.

## How to Verify

- Confirm `PROPOSE` outputs concrete `SYS/SUB/CMP` landing constraints and dependency rules verifiable by downstream Planner/Implementer/QA, and confirm `APPLY` passes `{SCRIPT}` with zero contradiction against `.sdd/memory/constitution.md`.

## Domain Result Contract

- `PROPOSAL_READY` (`PROPOSE` only, zero writes): candidate architecture design and downstream constraints (`affected_assets`, `requires_governance_decision`, `requires_constitution_amendment`, `constraints`, `summary`).
- `NO_ARCHITECTURAL_CHANGE` (`PROPOSE` only, zero writes): no upper-tier asset edits needed; includes binding existing module constraints (`constraints`, `summary`).
- `APPLIED` / `UNCHANGED` (`APPLY` only): upper-tier architecture assets synchronized or verified already aligned (`updated_assets`, `consistency_verified: true`, `summary`).
- `NEEDS_EVIDENCE` / `NEEDS_CLARIFICATION` / `NEEDS_DECISION` / `BLOCKED`: missing source facts, ambiguity, pending human architectural choice (`question`, `options`), or governance drift (`blockers`, `summary`).

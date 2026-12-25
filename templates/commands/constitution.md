---
description: Propose or apply ratified repository governance principles, delivery phase policy, verification obligations, and SYS/SUB/CMP responsibility boundaries.
script: scripts/python/resolve_template.py constitution-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as governance intent, boundary evidence references, or verified human `GOVERNANCE_DECISION` bindings.

## Goal

Owned exclusively by Role `sdd-architect` (`PROPOSE` or `APPLY`; defaults to `PROPOSE`).
Maintain `.sdd/memory/constitution.md` as the concise, durable repository governance authority—defining non-negotiable engineering principles, `## Delivery Phase` (`OFFLINE_ITERATION` vs `ONLINE_MAINTENANCE`), `## Verification Obligations`, and the high-level `SYS-*` / `SUB-*` / `CMP-*` responsibility boundary map grounded in primary source code—so every downstream specification, task graph, implementation, and QA check operates within one unambiguous boundary baseline.

## What

1. **Resolve scaffold & enforce source-code SSOT**:
   - Run `{SCRIPT}` from repository root and parse `TEMPLATE_CONTENT` as the active template (Resolve the constitution scaffold solely through that script; never invent parallel scaffold templates).
   - For observed repository facts (existing boundaries, entrypoints, and enforced engineering constraints), **production / main source code and executable project manifests and engineering configurations are the single source of truth (SSOT)**; tests and comments / docstrings are supporting evidence only (`main > test`), and natural-language prose documents (READMEs, prior constitutions, historical specs, or unverified prose) **must not be used as evidence of current repository state**.
   - Accept verified codebase evidence regardless of producer (direct primary source inspection of entrypoints/boundaries or snapshots under `tests/research/`). If decisive codebase facts are missing or contradictory, return `NEEDS_EVIDENCE` with concrete `gaps` rather than guessing or silently ratifying drift.
2. **Enforce Delivery Phase, Verification Obligations & Boundary Discipline**:
   - **Delivery Phase**: only an explicit human decision sets or changes `## Delivery Phase` (`OFFLINE_ITERATION` with `Compatibility Baseline: N/A`, or `ONLINE_MAINTENANCE` naming an explicit `Compatibility Baseline` release; undeclared in governed mode defaults to `ONLINE_MAINTENANCE` for consumers but is never guessed into the file). Return `NEEDS_DECISION` (`decision_kind: "delivery_phase"` or `"compatibility_baseline"`) when missing.
   - **Verification Obligations**: preserve the template's `## Verification Obligations` section verbatim (plus any stricter owner additions) in every new constitution and evidence-backed amendment. Never weaken or remove it. Do not add it during a phase-only amendment.
   - **Boundary-Only Architecture Section**: keep `## Repository Architecture` limited to a high-level system/subsystem/component boundary map using unique stable `SYS-*`, `SUB-*`, and `CMP-*` IDs (never renumber or reuse retired IDs). Defer public contracts, component interfaces, data schemas, interaction sequences, architectural invariants, and file-level design details to `blueprint.md` / `user-case.md` (`__SDD_COMMAND_ARCHITECT__`) or feature contracts (`__SDD_COMMAND_SPECIFY__`). Extract any non-governance feature/code requests into `Deferred Intents`.
   - **Semantic Versioning**: bump `CONSTITUTION_VERSION` (`MAJOR` for incompatible principle/boundary removals or any delivery phase change; `MINOR` for new principles or `SYS/SUB/CMP` boundaries; `PATCH` for clarifications), keeping `RATIFICATION_DATE` and updating `LAST_AMENDED_DATE` only on actual changes.
3. **Execute by Mode**:
   - **`PROPOSE` (strictly read-only — zero file writes)**: validate the candidate governance/boundary delta and return `PROPOSAL_READY` (or `UNCHANGED`, `NEEDS_EVIDENCE`, `NEEDS_CLARIFICATION`, `NEEDS_DECISION`, `BLOCKED`) without writing `.sdd/memory/constitution.md`.
   - **`APPLY` (post-approval write only)**: verify explicit human `GOVERNANCE_DECISION` matching the approved delta before writing **only** `.sdd/memory/constitution.md` cleanly with zero unresolved placeholders and zero temporary scratch HTML comments.

## What NOT

- Never write `.sdd/memory/constitution.md` in `PROPOSE` mode or without a matching human `GOVERNANCE_DECISION` in `APPLY` mode.
- Never put capabilities, acceptance paths, sequence diagrams, interface schemas, or source-file task lists into the constitution's `Repository Architecture` boundary map (the architecture section contains no capability or low-level contract schemas; Write only `.sdd/memory/constitution.md`).
- Never modify application source code, tests, `AGENTS.md`, `blueprint.md`, `contract.json`, `tasks.json`, or `.sdd/workflows/runs/`, and never invoke other Roles/Commands or emit routing directives.

## How to Verify

- Confirm `## Delivery Phase` and `## Verification Obligations` satisfy all invariants, every `CMP-*` belongs to one `SUB-*` and `SYS-*` backed by primary source/config SSOT (when `tests/research/evidence/sys-repository.json` is supplied, recheck freshness via `uv run --no-project --python ">=3.11" python -X utf8 scripts/python/research_evidence.py sys-repository --json`), principles do not duplicate component boundary prose, and zero bracket placeholders remain.

## Domain Result Contract

- `PROPOSAL_READY` (`PROPOSE` only, zero writes): candidate amendment ready for human review (`proposed_version`, `amendment_class`, `affected_boundaries`, `deferred_intents`, `summary`).
- `RATIFIED` (`APPLY` only): validated `.sdd/memory/constitution.md` written under verified `GOVERNANCE_DECISION` (`version`, `amendment_class`, `delivery_phase`, `deferred_intents`, `summary`).
- `UNCHANGED`: current constitution already satisfies the mandate (`version`, `delivery_phase`, `summary`).
- `NEEDS_EVIDENCE` (`PROPOSE` only): decisive primary source/boundary facts are missing (`gaps`, `summary`).
- `NEEDS_CLARIFICATION` (`PROPOSE` only): ambiguous policy or boundary scope (`question`, `summary`).
- `NEEDS_DECISION`: explicit human authority required (`decision_kind` in `delivery_phase` / `compatibility_baseline` / `governance`, `question`, `options` including `reject`, `summary`).
- `BLOCKED`: template resolution failure or irreconcilable authority conflict (`blockers`, `summary`).

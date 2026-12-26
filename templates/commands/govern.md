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
Keep `.sdd/governance.json` and the `AGENTS.md` governance section as the concise, source-grounded authority for delivery phase, verification obligations, principles, `SYS/SUB/CMP` boundaries, allowed dependencies, and invariants.

## What

- **Source-code SSOT**: Production source and executable manifests establish current repository facts (`main > test`; prose never proves current state). Use `{SCRIPT}` for scaffold defaults when initializing `.sdd/governance.json`.
- **`PROPOSE` (read-only)**: Evaluate impact on `delivery_phase`, `verification_obligations`, `principles[]`, `boundaries[]` (`SYS-*`/`SUB-*`/`CMP-*` with `owned_paths` and `allowed_dependencies`), and `invariants[]`. Return `NO_ARCHITECTURAL_CHANGE` with binding existing module constraints when no governance edit is needed, `PROPOSAL_READY` with the candidate delta and downstream constraints when an edit is needed, `UNCHANGED` when already satisfied, `NEEDS_EVIDENCE` when decisive source facts are missing, or `NEEDS_DECISION` when human choice is required (e.g., `delivery_phase` or `compatibility_baseline` changes).
- **`APPLY`**: Verify explicit human `GOVERNANCE_DECISION` matching the approved delta and live digests. Atomically update `.sdd/governance.json` (bumping semver: `MAJOR` for phase change or incompatible boundary removal, `MINOR` for additions, `PATCH` for clarifications; preserving `ratified_at`) and only the governance section of `AGENTS.md` (preserving `sdd-init` managed index entries). Record approved `DEC-###` paths in `approved_decisions[]`.

## What NOT

- Zero writes in `PROPOSE`. Never modify `.sdd/governance.json` or `AGENTS.md` governance content in `APPLY` without matching `GOVERNANCE_DECISION`.
- Never infer or silently change `delivery_phase`. Never overwrite `sdd-init` index sections in `AGENTS.md`.
- Never author feature `contract.json`, `prototype.html`, `uat.json`, `tasks.json`, product code, formal tests, or legacy `constitution.md`/`blueprint.md`/`user-case.md`. Never dispatch other Roles or advance runs.

## How to Verify

- Confirm `contract_check.py check-engineering-governance --json` passes against `.sdd/governance.json` (`governance.schema.json`), every `CMP-*` maps to one `SUB-*`/`SYS-*`, and `approved_decisions[]` digests match live `DEC-###.json` files.
- Emit only declared mode outcomes (`PROPOSE`: `PROPOSAL_READY | NO_ARCHITECTURAL_CHANGE | UNCHANGED | NEEDS_EVIDENCE | NEEDS_CLARIFICATION | NEEDS_DECISION | BLOCKED`; `APPLY`: `RATIFIED | APPLIED | UNCHANGED | NEEDS_DECISION | BLOCKED`).

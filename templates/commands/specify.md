---
description: Classify user intent, clarify ambiguities, or author unified JSON requirement contracts, binding HTML prototypes, and expectation-only UAT baselines.
script: scripts/python/resolve_template.py spec-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as user intent, confirmed scope, clarification answers, or revision feedback.

## Goal

Owned by `sdd-analyst` (`CLASSIFY` | `CLARIFY` | `AUTHOR`; defaults to `AUTHOR`).
Anchor intent to existing `SYS/SUB/CMP` boundaries in `.sdd/governance.json` (favoring in-place `REVISE` over parallel features), resolve critical ambiguities cleanly, and author `contract.json` (v2.0), applicable `prototype.html`, and expectation-only `uat.json` (v1.0).

## What

- **`CLASSIFY` (read-only)**: Inspect `AGENTS.md`, `.sdd/governance.json`, `specs/`, `refactors/`, `bugs/`, `tests/explore/`, and `acceptance.json` without creating or editing files. Load `.sdd/contracts/domain-rules.json` via `sdd core read --kind domain-rules`. Classify primary entry (`SPECIFY`, `ARCHITECTURE`, `RESEARCH`, `REFACTOR`, `BUG`, `DELIVER`, `AUDIT`, `ACCEPT`, `CLEANUP`, `NEEDS_CLARIFICATION`, `VERSION_MISMATCH`, `DEFERRED`, `PAUSED`, `BLOCKED`), 7 `requirement_types`, and `DOM-*` (or `DOM-CUSTOM-*`). Emit `requirement_summary`, `scope_included`, `scope_excluded`, `scope_items`, `delivery_obligations`, `matched_domains`, `domain_rules_version`, `prototype_applicability`, `requires_engineering`, and `requires_govern_proposal`.
- **`CLARIFY`**: Exhaust observable repo facts first. If critical gaps remain, emit at most 5 prioritized questions (`Risk x Uncertainty`) with recommended options for Engine Gate presentation (`NEEDS_CLARIFICATION`). On confirmed answers against an editable draft (`DRAFT`/`IN_REVIEW`), atomically record `clarifications[]` (`CLR-###`), resolve `open_decisions[]`, and update affected `contract.json`, `prototype.html`, `uat.json`, and external `content_digests` in one pass via `sdd core update` (`CLARIFIED`, no separate sync step).
- **`AUTHOR`**: Resolve `spec-template`, `uat-template`, and applicable `prototype-template` via `{SCRIPT}`. Apply `.sdd/governance.json` `delivery_phase` (`OFFLINE_ITERATION`: latest version only; `ONLINE_MAINTENANCE`: preserve `compatibility_baseline`). Choose `REVISE` (`v(N+1)` preserving `retired_ids`) over `CREATE` (`v1`) when capability exists. Build self-contained `prototype.html` (zero external deps, `data-spec-ref` in nonvisual attributes, realistic states) when `prototype.applicability == "REQUIRED"`, else set `"NOT_APPLICABLE"` with concrete `reason` and zero HTML. Derive expectation-only `uat.json` (`UAT-###`, `requirement_refs`, `prototype_refs`). Record external-only `content_digests` (never self-hash `contract.json`).

## What NOT

- Zero writes in `CLASSIFY`. Never create a Feature contract or touch `.sdd/feature.json` for pure governance, research, bug, or refactor requests.
- Never set `APPROVED`/`SUPERSEDED`/`ABANDONED`, mutate frozen revisions, write `DEC-###.json`, write execution results into `uat.json`, or write dual `.md` files.
- Never write `.sdd/governance.json`, work packages, `tasks.json`, code, or tests. Never dispatch other Roles or advance workflow runs.

## How to Verify

- Confirm `contract_check.py validate-contract --contract <CONTRACT_FILE> --json` passes with schema validity, bidirectional `FR`/`SC` ↔ `data-spec-ref` ↔ `UAT-###` traceability, matching external `content_digests`, and zero unresolved placeholders.
- Emit only declared mode outcomes (`CLASSIFY`: entry/status code; `CLARIFY`: `CLARIFIED | NEEDS_CLARIFICATION | BLOCKED`; `AUTHOR`: `DRAFT_READY | NEEDS_CLARIFICATION | BLOCKED`) with required paths, scope, and `summary`.

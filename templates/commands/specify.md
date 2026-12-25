---
description: Classify user intent against existing architecture boundaries or author unified requirement contracts, binding HTML prototypes, and expectation-only UAT baselines.
script: scripts/python/resolve_template.py spec-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as user intent, confirmed requirement summary, or revision feedback data.

## Goal

Owned exclusively by Role `sdd-analyst` (`CLASSIFY` or `AUTHOR`; defaults to `AUTHOR`).
Guard orderly multi-iteration continuity at the entry of software delivery: anchor new intent to existing `SYS-*` / `SUB-*` / `CMP-*` architectural boundaries and existing contracts first—favoring in-place contract evolution (`REVISE`) over parallel additive feature sprawl—and translate confirmed scope into unambiguous, testable requirement contracts (`contract.json` v2.0), production-credible interactive prototypes (`prototype.html` when UI/interaction changes apply), and expectation-only UAT baselines (`uat.json` v1.0).

## What

### Mode `CLASSIFY` (Read-Only Intent & Architectural Anchoring)

1. **Inspect existing governance, architecture, and contracts read-only**:
   - Examine `AGENTS.md`, `.sdd/memory/constitution.md`, `user-case.md`, `blueprint.md`, `specs/`, `refactors/`, `bugs/`, `tests/explore/`, `acceptance.md`, and build/version bindings without creating directories or editing any file.
   - Determine which existing `SYS/SUB/CMP` boundaries and adopted contracts already own the affected capability so incremental iterations evolve existing contracts (`REVISE`) rather than creating duplicate parallel features.
2. **Classify across three dimensions** (loading `.sdd/contracts/domain-rules.json` on demand via `sdd core read --kind domain-rules`):
   - **Primary Entry**: `SPECIFY`, `ARCHITECTURE`, `RESEARCH`, `REFACTOR`, `BUG`, `DELIVER`, `AUDIT`, `ACCEPT`, `CLEANUP`, `NEEDS_CLARIFICATION`, `VERSION_MISMATCH`, `DEFERRED`, `PAUSED`, or `BLOCKED`.
   - **Requirement Types** (multi-label): `FEATURE`, `PROTOTYPE`, `ARCHITECTURE/GOVERNANCE`, `BUGFIX`, `REFACTOR`, `RESEARCH`, `DEMO`.
   - **Vertical Domains** (multi-label): match positive and negative/exclusion rules in `.sdd/contracts/domain-rules.json` (`DOM-*`, falling back to `DOM-CUSTOM-*` only when no catalog domain applies).
3. **Emit human-presentable Requirement Summary & Delivery Obligations**:
   - Produce plain-language `requirement_summary` (`background`, `goal`, `current_problem`, `scope_included`, `scope_excluded`, `constraints`, `expected_outcome`, `open_items`, `version_basis`), `scope_items`, `delivery_obligations`, `requires_engineering`, `requires_architect_proposal`, `requires_constitution_amendment`, `prototype_applicability`, and active contract/authorization paths.

### Mode `AUTHOR` (Specification, Prototype & Expectation-Only UAT)

1. **Honor confirmed scope & architectural boundaries**:
   - Consume the human-confirmed Requirement Summary (`confirmed_gate_id`, `confirmed_prompt_digest`, `scope_included`, `scope_excluded`, `delivery_obligations`, `matched_domains`, `version_basis`) and any candidate constraints from `sdd-architect`.
   - Apply Constitution `## Delivery Phase` (`ONLINE_MAINTENANCE` when undeclared): under `OFFLINE_ITERATION`, specify only latest-version behavior with zero legacy compatibility/migration requirements; under `ONLINE_MAINTENANCE`, specify observable compatibility and data preservation from the `Compatibility Baseline`.
   - Choose `REVISE` (`v(N+1)` superseding immutable `APPROVED` `vN` in the same feature directory, preserving `retired_ids`) whenever evolving an existing feature contract; use `CREATE` (`v1` under `specs/<prefix>-<short-name>`, updating `.sdd/feature.json`) only for genuinely new capabilities; use `BASELINE` to reverse-specify unapproved observed behavior for human review.
   - When invoked for post-Clarify synchronization (`sync_targets`), atomically synchronize affected `contract.json` fields, `prototype.html`, `uat.json`, `content_digests`, and set synchronized `clarifications[].sync_status` to `"SYNCED"`.
2. **Resolve templates & author `contract.json` (v2.0)**:
   - Run `{SCRIPT}` from repository root to resolve `spec-template` (and re-run replacing `spec-template` with `uat-template`, plus `prototype-template` when `REQUIRED`). Never bypass the resolver.
   - Inspect the current repository before inferring product behavior; never invent existing screens, fields, or workflows. Make informed defaults only for non-critical details (recorded in `assumptions[]`); record unresolved critical scope, safety, permission, financial, or cross-domain conflicts in `open_decisions[]` (`severity: "CRITICAL"`, `status: "OPEN"`, max 5 prioritized questions per round).
   - Express clear user stories, testable functional requirements (`FR-###`), technology-agnostic measurable success criteria (`SC-###`), entities, edge cases, matched domain rule bindings (`domain_assessments`, `cross_domain_conditions`), and referenced `SYS/SUB/CMP` owning boundaries.
3. **Author `prototype.html` when UI or interaction changes apply (`REQUIRED`)**:
   - Set `prototype.applicability: "REQUIRED"` for any new or changed UI or interaction (or `"NOT_APPLICABLE"` with concrete `prototype.reason` and zero HTML/anchor fields when strictly non-UI).
   - Ground the design basis (`Greenfield` or `Brownfield`, `with` or `without` a reference) in existing repository components/tokens or supplied designs; preserve unaffected Brownfield UI.
   - Build a self-contained standalone HTML prototype (inline CSS and minimal inline JS, zero external network/CDN/framework dependencies) starting from the primary user task screen with clear hierarchy, realistic end-user copy, progressive disclosure, and alternate screen states (`normal`, `empty`, `loading`, `error`, `validation`, `disabled`, `success`).
   - Keep visible content strictly limited to real product UI and user-facing copy: put all traceability (`data-spec-ref`, state markers) in nonvisual attributes, and omit internal IDs, workflow/UAT step navigators, demo/debug/state switchers, or backend/vendor implementation controls unless explicitly required as end-user functionality.
4. **Author expectation-only `uat.json` (v1.0) & atomic digests**:
   - Derive stable `UAT-###` user-observable journeys covering every user-visible story, mapping `requirement_refs` and exact `data-spec-ref` `prototype_refs` (`[]` for non-UI scenarios) plus optional `subjective_judgments` reserved for human acceptance.
   - Persist `contract.json` and `uat.json` via `sdd core update` (`--kind contract` / `--kind uat`) and record external-only SHA-256 `content_digests` (`uat.json` and applicable `prototype.html`; never self-hash `contract.json`).

## What NOT

- Never write or modify files in `CLASSIFY` mode, and never fabricate a Feature contract or touch `.sdd/feature.json` for pure governance, standalone research, bug, or refactor requests.
- Never mutate an `APPROVED` or `SUPERSEDED` contract revision, recycle `retired_ids`, or write dual legacy `spec.md` / `uat.md` files.
- Never write execution status (`PASS`/`FAIL`/`PENDING`), actual results, evidence, deviations, or signoffs into `uat.json`.
- Never prescribe internal code algorithms, private classes, or unapproved cross-boundary architecture inside `contract.json` (escalate cross-boundary structural changes via `requires_architect_proposal: true`), and never freeze `contract.json` to `APPROVED` without verified human Gate 2 approval.
- Never write `tasks.json`, product code, or tests, never invoke other Roles/Commands, and never start/advance workflow runs or emit routing keys.

## How to Verify

- Run `sdd core read` / `contract_check.py validate-contract --contract <CONTRACT_FILE> --json` and confirm 100% schema validity, bidirectional `FR`/`SC` ↔ `prototype.html` `data-spec-ref` ↔ `UAT-###` traceability, matching external `content_digests`, and zero unresolved template placeholders.
- Confirm the draft evolves existing contracts/boundaries cleanly (`REVISE` where capability exists) without introducing duplicate parallel features or contradicting Constitution `## Delivery Phase`.

## Domain Result Contract

- **`CLASSIFY` mode** (zero writes): primary `outcome` in `SPECIFY`, `ARCHITECTURE`, `RESEARCH`, `REFACTOR`, `BUG`, `DELIVER`, `AUDIT`, `ACCEPT`, `CLEANUP`, `NEEDS_CLARIFICATION`, `VERSION_MISMATCH`, `DEFERRED`, `PAUSED`, or `BLOCKED`, with `requirement_summary`, `scope_included`, `scope_excluded`, `scope_items`, `requirement_types`, `matched_domains`, `domain_rules_version`, `delivery_obligations`, `context_kind`, `requires_engineering`, `requires_architect_proposal`, `requires_constitution_amendment`, `prototype_applicability`, and `summary`.
- **`AUTHOR` mode**:
  - `DRAFT_READY`: validated `contract.json`, applicable `prototype.html` (or justified `NOT_APPLICABLE` with `prototype_reason`), and expectation-only `uat.json` ready for independent QA review (`confirmed_gate_id`, `confirmed_prompt_digest`, `contract_path`, `contract_revision`, `uat_path`, `prototype_applicability`, `prototype_path`, `prototype_reason`, `previous_contract_path`, `scope_included`, `scope_excluded`, `requires_architect_proposal`, `requires_engineering`, `summary`). Report artifact paths and review readiness concisely; detail validation errors only on failure.
  - `NEEDS_CLARIFICATION`: critical business ambiguities remain open (`question`, `summary`, `progress`, max 5 merged prioritized questions).
  - `BLOCKED`: Constitution phase conflict, missing required baseline/source, or unresolvable template/prototype conflict (`blockers`, `summary`).

---
description: Classify user intent, clarify ambiguities, or author unified JSON requirement contracts, binding HTML prototypes, and expectation-only UAT baselines.
script: scripts/python/resolve_template.py spec-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as user intent, scope snapshots, clarification answers, or revision feedback.

## Goal

Owned by `sdd-analyst` (`CLASSIFY` | `CLARIFY` | `AUTHOR`; defaults to `AUTHOR`).
Use only `RATIFIED` governance from `.sdd/governance.json` for `SYS/SUB/CMP` constraints (favoring in-place `REVISE` over parallel features), resolve critical ambiguities cleanly, and author `contract.json` (v2.0), applicable `prototype.html`, and expectation-only `uat.json` (v1.0).

## What

- **`CLASSIFY` (read-only)**: Inspect `AGENTS.md`, `.sdd/governance.json`, `specs/`, `refactors/`, `bugs/`, `tests/explore/`, and `acceptance.json` without creating or editing files. Load `.sdd/contracts/domain-rules.json` via `sdd core read --kind domain-rules`. Normalize the request into English before the first snapshot. Preserve original intent and quotes, distinguish assumptions from facts and keep stable scope IDs. Classify primary entry (`SPECIFY`, `ARCHITECTURE`, `RESEARCH`, `REFACTOR`, `BUG`, `DELIVER`, `AUDIT`, `ACCEPT`, `CLEANUP`, `NEEDS_CLARIFICATION`, `VERSION_MISMATCH`, `DEFERRED`, `PAUSED`, `BLOCKED`), 7 `requirement_types`, and `DOM-*` (or `DOM-CUSTOM-*`). Emit `requirement_summary`, `scope_included`, `scope_excluded`, `scope_items` (`[{"scope_id","summary","status"}]`), `delivery_obligations` (`[{"obligation_id","kind":"SPEC|FEATURE|BUGFIX|RESEARCH|DEMO|REFACTOR|GOVERNANCE","status"}]`), `matched_domains`, `domain_rules_version`, string `prototype_applicability` (`"REQUIRED" | "NOT_APPLICABLE"`), `requires_engineering`, and `requires_govern_proposal` (for `DELIVER`, emit `contract_path`, `review_approval_path`, `authorization_path`, and `scope_included: ["ALL"]` or canonical IDs; for `ACCEPT`, emit `engineering_exit_path`, e.g. `evidence/state/deliver-exit.json`, and `contract_path`).
- **`CLARIFY`**: Exhaust observable repo facts first. Show reversible choices in the prototype. Only when a consequential choice blocks a faithful draft, emit at most 5 prioritized questions (`Risk x Uncertainty`) with recommended options for Engine Gate presentation (`NEEDS_CLARIFICATION`). On confirmed answers against an editable draft (`DRAFT`/`IN_REVIEW`), atomically record `clarifications[]` (`CLR-###`), resolve `open_decisions[]`, and update affected `contract.json`, `prototype.html`, `uat.json`, and external `content_digests` in one pass via `sdd core update` (`CLARIFIED`, no separate sync step).
- **`AUTHOR`**: Resolve `spec-template`, `uat-template`, and applicable `prototype-template` via `{SCRIPT}`. Apply `.sdd/governance.json` `delivery_phase` (`OFFLINE_ITERATION`: latest version only; `ONLINE_MAINTENANCE`: preserve `compatibility_baseline`). Anchor to ratified `SYS/SUB/CMP` boundaries when declared; if `.sdd/governance.json` `boundaries` is empty and `sdd.govern` reported `NO_ARCHITECTURAL_CHANGE`/`UNCHANGED`, create the feature directory via `scripts/python/create_new_feature.py --json` without blocking or inventing governance boundaries, and author `contract.json` and `uat.json` directly inside the returned `FEATURE_DIR` (`specs/<NNN>-<slug>/`, replacing the stub in place rather than creating a separate `/v1/` copy). Preserve baseline inclusions, exclusions and stable IDs in `summary` and `scope_items[]`. Interpret raw feedback separately and update the affected contract, prototype, UAT and digests together before fresh QA. Mark removed scope excluded. Include `"HUMAN"` in `verification_layers` only for subjective judgments (never for objective CLI/API checks; Stage 08 signoff requires an explicit human decision). Choose `REVISE` (`v(N+1)` preserving `retired_ids`) over `CREATE` (`v1`) when capability exists. When `prototype.applicability == "REQUIRED"`, declare `prototype.comparison` with product `locale`, target `viewports` in CSS pixels (e.g. `["390x844"]`) and specific `allowed_variation` or "None". Build self-contained `prototype.html` (zero external deps, `data-spec-ref` in nonvisual attributes, realistic states) from the existing design system and scoped inputs. Demonstrate every changed rule and link each anchor to a UAT scenario sharing a requirement. Otherwise set `"NOT_APPLICABLE"` with concrete `reason` and zero HTML. Preserve every user-visible journey in expectation-only `uat.json` (`UAT-###`, `requirement_refs`, `prototype_refs`). Distinguish acceptance conditions from execution layers. Reserve live model calls for behavior requiring a real provider. Prefer fast models, low reasoning effort and compact structured output unless a specific model or capability is under test. Record external-only `content_digests` (never self-hash `contract.json`).

## What NOT

- Zero writes in `CLASSIFY`. While `UNRATIFIED`, classify and clarify from the user goal and repository facts without using seed values. Never create a Feature contract or touch `.sdd/feature.json` for pure governance, research, bug, or refactor requests.
- Never set `APPROVED`/`SUPERSEDED`/`ABANDONED`, mutate frozen revisions, write `DEC-###.json`, write execution results into `uat.json`, or write dual `.md` files.
- Never write `.sdd/governance.json`, work packages, `tasks.json`, code, or tests. Never dispatch other Roles or advance workflow runs.

## How to Verify

- Confirm `contract_check.py validate-contract --contract <CONTRACT_FILE> --json` passes with schema validity, bidirectional `FR`/`SC` ↔ `data-spec-ref` ↔ `UAT-###` traceability, matching external `content_digests`, and zero unresolved placeholders.
- Emit only declared mode outcomes (`CLASSIFY`: entry/status code; `CLARIFY`: `CLARIFIED | NEEDS_CLARIFICATION | BLOCKED`; `AUTHOR`: `DRAFT_READY | NEEDS_CLARIFICATION | BLOCKED`) with required paths, scope, and `summary`.

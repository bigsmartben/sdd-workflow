---
description: Generate a custom checklist for the current feature based on user requirements.
script: scripts/python/check_prerequisites.py --json --template checklist-template
---

## Checklist Purpose: "Unit Tests for English"

Checklists validate the **quality, clarity, completeness, consistency, and measurability of requirements** — NOT whether code/implementation works.

- ❌ NOT "Verify the button clicks correctly" / "Confirm the API returns 200"
- ✅ "Are visual hierarchy requirements defined for all card types? [Completeness]"
- ✅ "Is 'prominent display' quantified with specific sizing/positioning? [Clarity]"

**Role, modes, and checkbox lifecycle**:

- Owned exclusively by independent Role `sdd-qa` (`speckit.checklist`).
- Executes in one explicit mode (`DESIGN` or `RECORD_REVIEW`; defaults to `DESIGN`):
  - **`DESIGN`**: loads `.sdd/contracts/domain-rules.json` on demand (never `.sdd/memory/domain.md`), independently identifies applicable domains and cross-domain rules, and generates or appends unchecked (`[ ]`) QA requirements-quality checklist items (including `scope`, `domain`, `rule_id`, `applicability`, `target_ref`, `basis`, `conclusion` fields), verification scenarios, and evidence criteria separating objective assertions from human subjective judgments. **Generating a checklist NEVER marks items `[x]` and NEVER equals passing review.**
  - **`RECORD_REVIEW`**: records version-, digest-, and `rules_version`-bound, evidence-backed QA review conclusions (citing `speckit.analyze(SPEC_REVIEW)` findings, `qa_coverage_report`, per-dimension unique coverage table, and separate lists for optional/deferred/unauthorized/conditional items) into the existing QA review checklist; only marks items `[x]` when supported by verified review evidence.
- `[x]` means the QA requirements-quality review criterion is satisfied for that contract revision; it does NOT mean implementation work is complete.
- Never modifies `contract.json`, `prototype.html`, `uat.json`, `tasks.json`, product source code, or test code. Never touches `.sdd/memory/domain.md`, `.sdd/scripts/`, or `.sdd/workflows/runs/`.
- `checklists/requirements.md` is a separate built-in author self-check maintained by `__SPECKIT_COMMAND_SPECIFY__` and `__SPECKIT_COMMAND_CLARIFY__` (`sdd-analyst`); author self-checks never substitute for QA review checklists maintained here.

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Execution Steps

### Fast Path — Mode `RECORD_REVIEW` (Skip Full Setup & Repo Scan)

When invoked in **`RECORD_REVIEW`** mode:

1. **Read ONLY the target QA checklist file** (from `$ARGUMENTS` or the feature's `checklists/` directory) and parse the `analyze(SPEC_REVIEW)` result supplied in `$ARGUMENTS`.
2. **Do NOT** run `{SCRIPT}`, resolve `checklist-template`, ask clarifying questions, inspect `.sdd/workflows/runs/`, or re-audit source code or other specs.
3. Update the checklist file in a single edit to record the review date, target contract/package revision, live `target_digest`, `rules_version`, `confirmed_gate_id` (when applicable), review outcome (`PASS`, `ISSUES_FOUND`, `CRITICAL_ISSUES`), per-dimension unique coverage breakdown (never hiding a failing dimension behind a global average), separate non-blocking sections for optional gaps, deferred items, unauthorized obligations, and conditional obligations, and mark verified requirement-quality items `[x]` only where supported by concrete review evidence (leaving failed, disputed, or unverified items `[ ]`).
4. Immediately return `REVIEW_RECORDED` (`checklist_path`, `review_outcome`, `target_digest`, `target_revision`, `rules_version`, `summary`) or `BLOCKED` if the checklist file or review input is missing.

### Mode `DESIGN` Execution Steps

1. **Setup**: Run `{SCRIPT}` from repo root and parse JSON for `FEATURE_DIR`, `AVAILABLE_DOCS`, and `TEMPLATE_CONTENT`. All file paths must be absolute. If template resolution fails or `TEMPLATE_CONTENT` is unavailable, **stop immediately without inventing a substitute from memory** and return `BLOCKED` with the exact resolution error.
2. **IF EXISTS**: Load `.sdd/memory/constitution.md` (when non-template) for project principles and `## Verification Obligations`.
3. **Clarify intent (only if material ambiguity remains)**:
   - Skip clarification when `$ARGUMENTS` and the target artifacts already specify scope and focus.
   - Otherwise ask at most 3 targeted questions (scope, risk priority, depth/boundary exclusions), using sensible defaults (`Standard` depth, top 2 risk clusters) when interaction is unavailable.
4. **Load minimal target context**: Read only relevant sections/IDs of `contract.json` (via `sdd core read` / `contract_check.py read-artifact`), `prototype.html` (if `REQUIRED`), and `uat.json` (or the non-Feature package referenced in `$ARGUMENTS`), plus matched vertical domain & cross-domain rules from `.sdd/contracts/domain-rules.json` via `read-artifact --kind domain-rules`.
   - Independently assess which domains apply from user intent and evidence instead of copying Author's declared domain list alone. Avoid full-repo scans or loading unrelated files, and never inspect or access `.sdd/memory/domain.md`.
5. **Generate checklist from `TEMPLATE_CONTENT`**:
   - Write to `FEATURE_DIR/checklists/<domain>.md` (create starting at `CHK001`, or append continuing from the last `CHK###`; never delete existing items).
   - Leave **every** newly generated item unchecked (`[ ]`).
   - Group items by requirement quality dimensions (`Confirmed Scope & Obligations`, `Vertical Domain Rules`, `Cross-Domain Interactions`, `Completeness`, `Clarity`, `Consistency`, `Acceptance Criteria Quality`, `Scenario & Edge Case Coverage`, `Non-Functional Requirements`, `Dependencies & Assumptions`, `Ambiguities & Conflicts`).
   - Record traceability tags (`scope`, `domain`, `rule_id`, `applicability`, `target_ref`) and deduplicate shared cross-domain check IDs cleanly while preserving all domain associations.
   - Soft cap at 40 items (prioritize by risk/impact and merge near-duplicates); include traceability markers (`[Spec §X.Y]`, `[DOM-*]`, `[XDOM-*]`, `[Gap]`, `[Ambiguity]`, `[Conflict]`, `[Assumption]`) on ≥80% of items.
   - **Prohibited**: items starting with "Verify/Test/Confirm/Check" implementation behavior, UI clicks/rendering execution, test cases/plans, or framework/API details.
   - **Required**: questions evaluating written requirement quality ("Are [requirement] defined/quantified/consistent/measurable for [scenario]?").
6. **Report**: Output `checklist_path`, `item_count`, created vs appended status, and selected focus areas.

## Domain Result Contract

Produce identical domain results for identical inputs and repository state
regardless of caller; never modify specs, prototypes, UAT expectations, tasks,
product code, or tests, and never emit routing directives:

- **`DESIGN` mode**:
  - `CHECKLIST_READY`: unchecked QA checklist generated from the resolved template (`checklist_path`, `item_count`, `summary`).
  - `BLOCKED`: template resolution failed or required source artifacts are missing/unreadable (`blockers`, `summary`).
- **`RECORD_REVIEW` mode**:
  - `REVIEW_RECORDED`: version-bound QA review conclusion recorded into the QA checklist based on `analyze(SPEC_REVIEW)` output (`checklist_path`, `review_outcome`, `summary`).
  - `BLOCKED`: missing checklist/review input or invalid state prevented recording (`blockers`, `summary`).

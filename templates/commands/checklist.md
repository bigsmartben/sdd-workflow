---
description: Generate an independent QA requirements-quality checklist separating testable requirement criteria from implementation mechanics.
script: scripts/python/check_prerequisites.py --json --template checklist-template
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as target artifact scope and risk focus data.

## Goal

Owned exclusively by independent Role `sdd-qa` (mode `DESIGN`, context-isolated from `sdd-analyst` and `sdd-implementer`).
Design concise, traceable requirements-quality checks ("unit tests for written requirements") that test whether a specification or work package is unambiguous, complete, measurable, domain-compliant, and architecturally grounded before engineering begins.

## What

1. **Resolve template & minimal target context**:
   - Run `{SCRIPT}` from repository root to obtain `FEATURE_DIR`, `AVAILABLE_DOCS`, and `TEMPLATE_CONTENT` (`checklist-template`). Stop immediately and return `BLOCKED` if template resolution fails.
   - Read `.sdd/memory/constitution.md` (when non-template), scoped sections of `contract.json`, `uat.json`, and applicable `prototype.html` (or the specialist package in `$ARGUMENTS`), plus independently matched vertical and cross-domain rules from `.sdd/contracts/domain-rules.json` (`sdd core read --kind domain-rules`).
2. **Generate unchecked requirements-quality items (`CHK###`)**:
   - Write or append unchecked (`- [ ]`) items to `FEATURE_DIR/checklists/<domain>.md` from `TEMPLATE_CONTENT` (soft cap 40 high-impact deduplicated items).
   - Evaluate written requirement quality, domain/cross-domain rule coverage, architectural boundary fit (`SYS/SUB/CMP` alignment vs parallel duplication), and clear separation of objective assertions from human subjective judgment—citing traceability tags (`[FR-*]`, `[UAT-*]`, `[DOM-*]`, `[XDOM-*]`, `[Gap]`, `[Ambiguity]`, `[Conflict]`).

## What NOT

- Never mark newly designed checklist items `[x]` (generating a checklist never equals passing QA review), and never write implementation/execution test cases ("Verify API returns 200" or "Click button").
- Never modify `contract.json`, `prototype.html`, `uat.json`, `tasks.json`, product source code, formal tests, `.sdd/scripts/`, or `.sdd/workflows/runs/`, and never invoke other Roles/Commands or emit routing directives.

## How to Verify

- Confirm all generated `CHK###` items are unchecked (`[ ]`), evaluate requirement clarity/completeness/measurability/architectural fit rather than implementation mechanics, and resolve to real target artifacts and catalog domain rules.

## Domain Result Contract

- `CHECKLIST_READY`: unchecked QA requirements-quality checklist written from the resolved template (`checklist_path`, `item_count`, `summary`).
- `BLOCKED`: template resolution failed or target artifacts are missing/unreadable (`blockers`, `summary`).

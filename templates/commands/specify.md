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

As `sdd-analyst`, translate the user's intent into observable behavior inside
ratified `SYS/SUB/CMP` boundaries. Keep design and development authority separate.

## What

- **`CLASSIFY`** is read-only. Inspect existing capabilities, decisions and
  `.sdd/governance.json`. Normalize the requirement into English while retaining
  the original request, quotes, assumptions and stable scope IDs. Use
  `sdd core read --kind domain-rules` to identify requirement types, domains,
  exclusions and obligations. Return the entry outcome, `requirement_summary`,
  `scope_included`, `scope_excluded`, `scope_items`, `delivery_obligations`,
  `matched_domains`, `domain_rules_version`, `prototype_applicability`,
  `requires_engineering` and `requires_govern_proposal`. For existing work
  provide the actual contract, review, authorization or engineering exit paths.
- **`CLARIFY`**. Exhaust observable repo facts first. Demonstrate reversible
  choices in the prototype. Reserve questions for material ambiguity, ordered
  by risk and uncertainty within the catalog budget. Record confirmed answers
  and resolve affected decisions in one editable draft update via
  `sdd core update` with no separate sync step.
- **`AUTHOR`**. Use `{SCRIPT}` and the UAT and applicable prototype templates.
  Favor `REVISE` over `CREATE` for existing behavior. Preserve retired IDs,
  exclusions, phase and compatibility obligations. For new work replace the
  stub in the returned `FEATURE_DIR`. When no boundaries exist, follow the
  existing modules. Keep raw feedback, revise `contract.json`, `uat.json`,
  prototype and external digests together, then return for fresh QA.
- For `prototype.applicability == "REQUIRED"`, declare product locale, target
  viewports and allowed variation before review. Deliver localized, standalone
  `prototype.html` with zero external deps, realistic states and
  `data-spec-ref` in nonvisual attributes. Make permissions, limits, empty,
  loading, validation, failure, recovery and success states reachable when
  applicable. Keep controls operable without live side effects. For `"NOT_APPLICABLE"`, explain why and omit HTML.

## What NOT

- Never infer ratification from seed values, authorize work, change frozen
  revisions, add execution results to UAT or use HUMAN for objective checks.
- Keep pure governance, research, bug and refactor work outside Feature state.

## How to Verify

- Check `contract_check.py validate-contract` and bidirectional `FR`/`SC` ↔ `data-spec-ref` ↔ `UAT-###` traceability.
  Every changed rule needs an observable result, including hidden obligations.
- Return `DRAFT_READY` or `CLARIFIED` only with current paths, revision,
  scope and a concise `summary`. Report any remaining blocking question.

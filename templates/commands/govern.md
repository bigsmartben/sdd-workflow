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

As `sdd-architect`, keep `.sdd/governance.json` authoritative for delivery
phase, compatibility, verification obligations and `SYS/SUB/CMP` constraints.

## What

- **`PROPOSE`** is read-only. Ground the proposal in production sources and
  manifests. `{SCRIPT}` supplies a scaffold only. Ask a focused question for
  missing decisions. Report unchanged policy only against a ratified baseline.
- For `PROPOSAL_READY` return the full `candidate` per `governance.schema.json`,
  `target_version`, downstream constraints and a human summary. Explain
  inherited constraints, owners, allowed dependencies and public interfaces.
  Link each provider to its authoritative contract and consumers. Distinguish
  applicability from checker selection. Use MAJOR
  for phase changes or incompatible removals, MINOR for additions and PATCH
  for clarifications.
- **`APPLY`** submits the exact approved candidate via `sdd core update --kind governance`
  against the pending request and live digest.

## What NOT

- Never infer policy from a seed, product approval or build request. Keep
  `AGENTS.md` static. Leave missing or invalid baselines intact for recovery.

## How to Verify

- Confirm `contract_check.py check-engineering-governance --require-ratified --json`
  returns `RATIFIED` and `usable=true` for the explicit `GOVERNANCE_DECISION`.
  Report unresolved errors as `BLOCKED`.

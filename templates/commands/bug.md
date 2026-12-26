---
description: Triage bugs and acceptance deviations into version-bound 3D F-### findings with reproduction baselines and owning-module fix boundaries in JSON.
script: scripts/python/resolve_template.py bug-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as defect reports, acceptance observations, logs, or `F-###` identifiers.

## Goal

Owned by `sdd-architect` (`TRIAGE`).
Convert defect reports into reproducible, version-bound 3D `F-###` findings stored strictly in `bugs/<BUG-id>/bug-package.json` or appended to `<FEATURE_DIR>/acceptance.json`, separating true defects (`FIX`) from requirement changes (`SPEC_CONFORMING` → `CHANGE_REQUEST`) and locking root-cause fix boundaries to owning `SYS/SUB/CMP` modules.

## What

1. Resolve `bug-template` (or `acceptance-template` when Feature-backed) via `{SCRIPT}`. Bind tested `product_version` to its exact matching `APPROVED` contract revision (when applicable; never substitute an unapproved draft or touch `.sdd/feature.json` for standalone bugs).
2. Reproduce safely with desensitized samples and save baseline reproduction evidence under `evidence/architect/EVD-###.json`.
3. Append new `F-###` records preserving prior history (never allocate `F-###` for passing scenarios), classified independently across `finding_nature` (`MISSING | DEFECT | SPEC_CONFORMING | UNSPECIFIED | CONTRACT_CONFLICT | ENVIRONMENT | PENDING`), `reproduction_evidence` (`REPORTED | REPRODUCED | NOT_REPRODUCED | BLOCKED`), and `disposition` (`FIX | CHANGE_REQUEST | CLARIFY | ENVIRONMENT_ACTION | DEFER | NO_CHANGE`).
4. For every `FIX` candidate, record root cause (`path:line`), escape cause (`unknown` if absent), owning-module `scope.included` / `scope.excluded` boundaries (root-cause fix inside owner, not caller workaround), applicable `domain_assessments[]` from `.sdd/contracts/domain-rules.json` (when modifying observable interfaces/behavior), and lowest-layer agent-independent `BEFORE_FIX`/`AFTER_FIX` regression criteria.

## What NOT

- Never write `bug.md` or `acceptance.md`, never modify product code, tests, `contract.json`, `uat.json`, `prototype.html`, `tasks.json`, `.sdd/governance.json`, `DEC-###.json`, or `evidence/qa/` / `evidence/implement/`.
- Never place `SPEC_CONFORMING` items in `FIX` scope, never skip `sdd.tasks` → `sdd.implement`, and never dispatch other Roles.

## How to Verify

- Confirm `bug-package.json` / `acceptance.json` validates against `.sdd/contracts/work-package.schema.json` / `.sdd/contracts/acceptance-ledger.schema.json` (e.g. via `sdd core read --kind bug`), every `FIX` item cites `REPRODUCED` evidence in `evidence/architect/`, and `scope.included` / `scope.excluded` are disjoint and aligned with `.sdd/governance.json`.
- Emit `FIX_REQUIRED`, `NO_FIX_REQUIRED`, `NEEDS_CLARIFICATION`, or `BLOCKED` with `findings`, `package_path` (when standalone), and concise `summary`.

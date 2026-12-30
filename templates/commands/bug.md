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

As `sdd-architect` in `TRIAGE`, distinguish a reproducible defect from a
change to agreed behavior. Locate the responsible `SYS/SUB/CMP` module.

## What

1. Use `{SCRIPT}` for `bugs/<BUG-id>/bug-package.json` or `acceptance-template` for a Feature's `acceptance.json`. Match the tested
   `product_version` to its approved contract revision when applicable.
2. Reproduce with desensitized samples. Save the baseline in
   `evidence/architect/EVD-###.json`. Append each new `F-###` with independent
   judgments of `finding_nature`, `reproduction_evidence` and `disposition`
   per `scenario-state.schema.json` findings.
3. For `FIX` identify root cause at `path:line`, escape cause if known,
   included and excluded scope, affected domain rules and comparable
   `BEFORE_FIX` and `AFTER_FIX` checks at the lowest sufficient layer.

## What NOT

- Never overwrite prior findings, assign IDs to passing scenarios, include
  `SPEC_CONFORMING` changes in repair scope or propose caller workarounds.
  Keep standalone bugs outside Feature state.

## How to Verify

- Check the work package or acceptance ledger schema. Require `REPRODUCED`
  evidence and disjoint, governance-aligned scope for every repair. Return
  `findings`, the standalone `package_path` when applicable and a concise
  `summary`.

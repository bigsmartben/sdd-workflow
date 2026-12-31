---
description: Record defect diagnoses, reproduction evidence and repair boundaries.
script: scripts/python/resolve_template.py bug-template --json
---

## Input

```text
$ARGUMENTS
```

Use the report or acceptance round, tested `product_version`, applicable
approved contract revision, logs and any diagnosis, prior findings or feedback.

## Goal

Connect each reported deviation to its evidence and repair boundary.

## What

- In `TRIAGE`, compare observed and agreed behavior on the tested version.
  Reproduce with desensitized samples using existing tools. Judge
  `finding_nature`, `reproduction_evidence` and `disposition` independently.
- For each `FIX`, cite the diagnosed root cause at `path:line` in the
  responsible `SYS/SUB/CMP` module. Label unproven causes as hypotheses.
  Explain why the defect escaped detection if known. Record included and
  excluded scope, affected domain rules and comparable `BEFORE_FIX` and
  `AFTER_FIX` observations at the lowest sufficient layer.

## Output

- Save the reproduction baseline in `evidence/architect/EVD-###.json`.
  Record standalone findings in `bugs/<BUG-id>/bug-package.json` using
  `{SCRIPT}`. For acceptance deviations, append only new `F-###` findings
  to the relevant round in `acceptance.json` using `acceptance-template`.
- Return `findings` and a `summary` with the standalone `bug_id` and
  `package_path` or the relevant `acceptance_path`. Flag proposed behavior
  changes separately for the user.

## What NOT

- The Implementer owns the engineering diagnosis and repair. Under the current
  binding, `sdd-architect` records findings and reproduction baselines.
  Keep standalone bugs outside Feature state.
- Never overwrite prior findings, assign IDs to passing scenarios, include
  `SPEC_CONFORMING` changes in repair scope or propose caller workarounds.

## How to Verify

Check findings against `scenario-state.schema.json` and the corresponding
work package or acceptance ledger schema. Require `REPRODUCED` evidence for
each proposed repair on that version. Check that included and excluded scope
are disjoint and respect the ratified boundaries.

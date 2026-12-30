---
description: Produce parameterized JSON research snapshots or isolated experiment/demo packages (INVESTIGATE) and archive QA-verified evaluations into package.json (EVALUATE).
script: scripts/python/resolve_template.py research-template --json
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as investigation scope, constraints, or verified experiment evidence refs.

## Goal

As `sdd-architect`, answer a bounded SYS, SUB, CMP, MOD or TECH question
with primary sources or a falsifiable experiment.

## What

- **`INVESTIGATE`**. Review the relevant contracts, governance and existing
  evidence. Use `{SCRIPT}` for `tests/research/<slug>.json`. Prefer production
  source and manifests over indirect test evidence. Cite reusable abstractions
  and coverage blind spots.
- For empirical gaps use `explore-template` for
  `tests/explore/<EXP-###>-<slug>/package.json`. Specify hypothesis, controls,
  safe samples, measurement, budget, stopping and falsification criteria.
  Define a runnable core path and explicit mock boundaries for requested demos.
- **`EVALUATE`**. Archive the independent QA results in `package.json`.
  Explain verified conditions, conflicting constraints, alternatives and
  reproducibility. Distinguish credible falsification from environment
  failure, which stays `BLOCKED`.

## What NOT

- Never implement experiments, change dependencies, imply product readiness
  or infer a user's endorsement from a runnable demo.

## How to Verify

- Check `work-package.schema.json`. Support each `As-Is Verified` claim with
  live `path:symbol` evidence, using `research_evidence.py` where applicable.
  Link empirical conclusions to reproducible, isolated runs and QA evidence.

---
description: Record engineering research, experiment design and evidence for a feasibility assessment.
script: scripts/python/resolve_template.py research-template --json
---

## Input

```text
$ARGUMENTS
```

`INVESTIGATE` uses the question, scope, contracts, constraints, available
engineering findings and any package feedback. `EVALUATE` requires the
design and independent QA evidence for the same revision.

## Goal

Make a technical conclusion and its supporting evidence reusable.

## What

- In `INVESTIGATE`, trace the SYS, SUB, CMP, MOD or TECH question to
  primary sources. Prefer production code and manifests for current
  behavior. Record reusable mechanisms, alternatives and evidence gaps.
- For an isolated experiment, capture the hypothesis, variables, controls,
  safe samples, measurement method, budget, stopping conditions and
  falsification criteria. For a demo, capture the runnable core path,
  mock boundaries and pass conditions.
- In `EVALUATE`, compare verified observations with the original criteria.
  Identify the evidence supporting or limiting the engineering conclusion.

## Output

- Record source findings and limits in `tests/research/<slug>.json` using `{SCRIPT}`.
- For `NEEDS_EVIDENCE`, use `explore-template` to record the design in
  `tests/explore/<EXP-###>-<slug>/package.json`. Return `experiment_id`,
  `explore_dir` and `package_path`.
- Archive the conclusion and QA references in the package's `evaluation`
  for `EVALUATE`. Return feasibility and `remaining_obligations`.

## What NOT

The Implementer owns the engineering investigation and experiment design.
Under the current binding, `sdd-architect` records the findings and experiment
package. Preserve the design and observations during evaluation. Never
implement experiments, change dependencies or infer product readiness or
user approval from a demo.

## How to Verify

Check `work-package.schema.json`. Support each `As-Is Verified` claim with
live `path:symbol` evidence using `research_evidence.py` where applicable.
Trace empirical conclusions to reproducible isolated runs and QA evidence.
An environment failure is `BLOCKED`. It cannot falsify the hypothesis.

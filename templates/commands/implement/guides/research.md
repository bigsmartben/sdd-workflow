# Implementing `RESEARCH` tasks

Load only when `assigned_tasks` includes `RESEARCH` tasks.

## Goal

Resolve the assigned technical question with reproducible evidence.

## What

- Investigate the SYS, SUB, CMP, MOD or TECH question against primary
  sources. Check dependencies and alternative explanations. Verify each
  cited `path:symbol` and digest against the `tests/research/` snapshot.
- For an assigned experiment, use the approved design. When design is in
  scope, specify the hypothesis, controls, variables, safe samples, method,
  budget, stopping conditions and falsification criteria before measuring.
- For experimental runs, isolate the program, sanitized samples, settings,
  logs and raw measurements under the assigned `tests/explore/` directory.
  Interpret the results against the stated criteria and explain the limits
  of the technical conclusion.

## What NOT

- Preserve approved criteria and raw observations. Keep conclusions
  separate from measurements. Never change production code, formal tests
  or CI discovery during an isolated experiment.

## How to Verify

- Bind `research_conclusion` and verified citations to a reproducible
  `EXPERIMENT_RUN` or eligible `SOURCE_INSPECTION`. Preserve counterexamples
  when a declared threshold falsifies the claim. This closes the research
  task and blocks dependent delivery.
- Report missing sources as `NEEDS_EVIDENCE` and environment failures as
  `BLOCKED`. Record the conditions needed to repeat the run.

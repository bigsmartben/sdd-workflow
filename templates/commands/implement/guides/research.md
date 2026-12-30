# Implement Guide: `RESEARCH` Tasks

Load only when `assigned_tasks` includes `RESEARCH` tasks.

## Goal

Produce reproducible measurements or verify primary source citations.

## What

1. Check the assigned SYS, SUB, CMP, MOD or TECH question and research
   prerequisites. Isolate scripts, desensitized samples, logs and results
   under the assigned `tests/explore/` directory.
2. Measure against the declared controls and falsification thresholds or
   verify cited `path:symbol` digests in `tests/research/` snapshots.
3. Distinguish credible falsification, which closes research and blocks
   dependent delivery, from environment failure, which stays `BLOCKED`.

## What NOT

- Never change production code, formal tests or CI discovery. Research
  results cannot substitute for a demo, Feature delivery or UAT.

## How to Verify

- Bind `research_conclusion` and verified citations to the actual
  `EXPERIMENT_RUN` or `SOURCE_INSPECTION`. Report `NEEDS_EVIDENCE` for
  missing sources and preserve counterexamples for a falsified claim.

# Implement Guide: `DEMO` Tasks

Load only when `assigned_tasks` includes `DEMO` tasks.

## Goal

Deliver a runnable core journey with explicit mock boundaries and safe data.

## What

1. Isolate exploratory demos in the assigned `tests/explore/` directory.
   Keep contract-backed demos in the authorized modules.
2. Launch the documented entry and exercise `demo_spec.core_path` in the target
   runtime. Record startup, mock boundaries and limitations.

## What NOT

- Never count an unlaunched script or research note as a demo. Never infer
  user experience or endorsement from execution.

## How to Verify

- For contract-backed UI compare each assigned journey and viewport. Bind
  UAT and anchor refs, frozen digests, paired renders and assertion reports
  in the `UAT_EXECUTION` evidence. Identify every simulated boundary.
- Require satisfied research prerequisites and reproducible passing
  `EXPERIMENT_RUN` or `UAT_EXECUTION` with `demo_runnable: true`, actual
  execution and existing artifacts.

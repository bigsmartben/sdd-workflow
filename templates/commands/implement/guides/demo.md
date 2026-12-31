# Implementing `DEMO` tasks

Load only when `assigned_tasks` includes `DEMO` tasks.

## Goal

Deliver a runnable demonstration of the agreed journey.

## What

- Design the shortest runnable path that demonstrates the agreed behavior.
  Define the starting state, safe samples, permitted simulations and
  observable outcome within the approved demo scope.
- Build the demo in the authorized modules. Isolate exploratory demos
  under the assigned `tests/explore/` directory.
- Launch the documented entry in the target runtime and exercise
  `demo_spec.core_path`. Record startup instructions, which services and
  effects are simulated, and how to reset the sample state.

## What NOT

- Keep simulated effects out of production. A successful demo cannot
  establish real integration behavior or user acceptance.

## How to Verify

- Verify research prerequisites and show a passing `EXPERIMENT_RUN` or
  `UAT_EXECUTION` with `demo_runnable: true`, reproducible execution and
  accessible artifacts.
- For contract-backed UI, compare each assigned journey and viewport under
  equivalent conditions. Bind UAT and anchor refs, frozen digests, paired
  renders and assertion reports in `UAT_EXECUTION`. Identify each simulation.

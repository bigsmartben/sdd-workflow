# Implement Guide: `DEMO` Tasks

Load on demand only when `assigned_tasks` includes `[DEMO]` tasks.

## Goal

Deliver a genuinely runnable, end-to-end core experience slice with explicit mock boundaries and safe sample data so stakeholders can experience the capability directly.

## What

1. **Enforce isolation & scope**: For exploratory Demos (`--explore-dir`), keep all code, launch scripts, desensitized fixtures (`contains_sensitive_data: false`), notes, and artifacts strictly inside `tests/explore/<EXP-###>-<slug>/` (`ci_discovery: "excluded"`, `reverse_imports: []`). For contract-backed product Demos, stay strictly within authorized modules and read-only contracts.
2. **Build & launch the core path**: Implement a single reproducible startup entry covering the core user journey, launch it in the target runtime, execute the core interactive path end-to-end, and document the startup command, real vs mocked/simulated boundaries, and known limitations.

## What NOT

- Never treat a static research report, benchmark log, or unlaunched script as a completed Demo.
- Never self-approve human experience judgment (`user_experienced` / `user_endorsed` belong strictly to human review; Implementer certifies technical `demo_runnable` only).
- Never modify frozen contracts or leak exploratory Demo code into product modules or routine CI.

## How to Verify

- Mark `status: "COMPLETED"` with `verified_evidence_refs` via `sdd core update` only when backed by a reproducible `PASSED` `EVD-###` record (`EXPERIMENT_RUN` or `UAT_EXECUTION`, `method.kind` in `demo_execution` or `live_product_run`, `actual_result.demo_runnable: true`, and non-empty existing `actual_result.artifacts`) and prerequisite `RESEARCH` tasks are not `INFEASIBLE`.

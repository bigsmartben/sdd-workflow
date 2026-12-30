# Implement Guide: `DEMO` Tasks

Load only when `assigned_tasks` includes `DEMO` tasks.

## Goal

Deliver a genuinely runnable core experience slice with explicit mock boundaries and desensitized sample data.

## What

1. For exploratory Demos, keep all files inside `tests/explore/<EXP-###>-<slug>/` (`ci_discovery: "excluded"`, `reverse_imports: []`); for contract-backed Demos, stay within authorized modules.
2. Build one reproducible startup entry covering `demo_spec.core_path`, launch and run it end-to-end in the target runtime, and record startup command, mock boundaries, and known limitations in `EVD-###.json`.

## What NOT

- Never treat static research notes or unlaunched scripts as a completed Demo, self-approve `user_experienced`/`user_endorsed`, or leak explore code into product modules or routine CI.

## How to Verify

- For contract-backed UI, record `UAT_EXECUTION` with `actual_result.ui_checks` for each assigned journey and viewport. Bind UAT and anchor refs, frozen file digests, paired renders and assertion reports as for FEATURE. Keep declared mock boundaries visible.
- Mark `status: "COMPLETED"` with `verified_evidence_refs` only with reproducible `PASSED` `EVD-###.json` (`EXPERIMENT_RUN` or `UAT_EXECUTION`, `method.kind` in `demo_execution`/`live_product_run`, `demo_runnable: true`, non-empty existing `artifacts`) and non-`INFEASIBLE` research prerequisites.

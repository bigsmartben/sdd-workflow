# Implement Guide: `DEMO` Tasks

Load this guide on demand when `assigned_tasks` includes one or more `[DEMO]` tasks.
This guide never expands permissions beyond `assigned_tasks`, `excluded_tasks`,
and the declared context directory (e.g., `tests/explore/<EXP-###>-<slug>/`).

## 1. Entry Inputs & Scope Boundaries

- Identify the experience goal, core user path, explicit **mock/simulation
  boundaries**, safe sample data, and known limitations declared by the
  specification.
- **For exploratory Demos** (`--explore-dir tests/explore/<EXP-###>-<slug>` or
  `tasks.json` under `tests/explore/`):
  - Write code, launch scripts, sample data, walkthrough docs, and evidence
    **strictly inside `tests/explore/<EXP-###>-<slug>/`**.
  - Use safe, desensitized samples (`environment.contains_sensitive_data: false`).
  - Keep `test_asset.ci_discovery: "excluded"` and `test_asset.reverse_imports: []`.
  - **NEVER** modify product source code, production config, routine CI suites,
    `.sdd/feature.json`, or formal requirement contracts.
- **For contract-backed product Demos**: respect the authorized scope and
  read-only contract boundaries; never alter `contract.json`, `prototype.html`, or
  `uat.json`.

## 2. Execution Workflow

1. **Confirm experience goals & mock boundaries**: Explicitly list what is real
   versus mocked/simulated so reviewers are never misled about readiness.
2. **Prepare safe sample data & runnable entry**: Create a single reproducible
   startup entry with clear configuration and desensitized sample fixtures.
3. **Implement the minimal experience slice**: Build only what is needed to
   demonstrate the core experience path reliably; do not treat the Demo as
   production hardening or rewrite unrelated product modules.
4. **Execute real startup & core experience walkthrough**: Actually launch the
   Demo entry in the target environment and walk through the core interactive
   path end-to-end. Verify it starts cleanly and produces the expected visible
   or observable output.
5. **Document deliverables**: Record the runnable entry command, step-by-step
   experience instructions, mocked/simulated parts, and known limitations
   (for exploratory Demos, inside `tests/explore/<EXP-###>-<slug>/README.md` or
   linked Demo notes).

## 3. Required Evidence & Completion Contract

- Valid evidence requires a matching **`PASSED`** `EVD-###` record with:
  - `evidence_kind` in `EXPERIMENT_RUN` or `UAT_EXECUTION`,
  - `method.kind` in `demo_execution` or `live_product_run`,
  - `method.reproducible: true`,
  - `actual_result.demo_runnable: true`, and
  - non-empty `actual_result.artifacts` pointing to real existing files on disk.
- For exploratory Demos, also enforce `environment.contains_sensitive_data: false`,
  `test_asset.ci_discovery: "excluded"`, and `test_asset.reverse_imports: []`.
- Wrong-type evidence **never** satisfies `[DEMO]`:
  - A **research report**, benchmark, or `SOURCE_INSPECTION` alone **cannot**
    complete `[DEMO]`.
  - `REGRESSION_CHECK`, `BEHAVIOR_BASELINE`, `REFACTOR_TARGET_CHECK`,
    `REPRODUCTION`, `test_reports` alone, `FALSIFIED`, `NOT_RUN`,
    `UNVERIFIABLE`, or `demo_runnable: false` **cannot** complete `[DEMO]`.
- Keep **technical runnability** (`demo_runnable`) separate from **human
  experience judgment** (`user_experienced` / `user_endorsed`). Human
  experience decisions are organized by the workflow gate, never self-approved.

## 4. Check-Off Conditions & Failure Handling

- Mark `status: "COMPLETED"` and append `verified_evidence_refs` in `tasks.json` **only** when the Demo genuinely starts, the core
  experience path was executed and verified, mock boundaries and known
  limitations are documented, and valid `demo_runnable: true` evidence with
  verified artifacts exists.
- If the Demo fails to start, crashes on the core path, lacks a runnable entry,
  or depends on an unavailable environment/device, leave it unchecked, skip
  dependents, and report `PARTIAL` or `BLOCKED` with exact failure details.
- If a prerequisite `[RESEARCH]` task concluded `INFEASIBLE` and the Demo
  depends on it, keep the `[DEMO]` task unchecked and blocked.

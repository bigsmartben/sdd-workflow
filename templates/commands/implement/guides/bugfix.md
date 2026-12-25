# Implement Guide: `BUGFIX` Tasks

Load on demand only when `assigned_tasks` includes `[BUGFIX]` tasks.

## Goal

Eliminate authorized `F-###` root causes cleanly inside their owning `SYS/SUB/CMP` modules with reproducible before-fix failing / after-fix passing automated regression proof.

## What

1. **Confirm triage baseline & authorization**: Verify the task cites `F-###` in `refs`, and read `acceptance.md` / `bugs/<id>/bug.md` (+ `bug-package.json`), human `FIX_AUTHORIZATION`, target `product_version`, and any applicable approved contract (0 or 1).
2. **Reproduce & write failing regression test first**: Reproduce the defect safely, wire an agent-independent automated regression test into the standard test entry at the lowest applicable layer, and record it failing on the unfixed state (`BEFORE_FIX` / `before_status: "FAILED"`).
3. **Fix root cause in owning module**: Apply the minimal root-cause repair strictly inside the authorized owning boundary, then run the regression test (`AFTER_FIX` / `after_status: "PASSED"`), affected collaboration/UI checks, and deliverable checks on the fixed build. Append repair verification links to `acceptance.md` (when Feature-backed) without altering prior rounds.

## What NOT

- Never patch symptoms via caller-side special-case workarounds that erode module boundaries, and never expand beyond authorized `F-###` items/files (`SCOPE_EXCEEDED`).
- Never fabricate a Feature contract or touch `.sdd/feature.json` for standalone bugs, and never modify `contract.json`, `prototype.html`, `uat.json`, `decisions/`, or `evidence/qa/`.

## How to Verify

- Mark `status: "COMPLETED"` with `verified_evidence_refs` only when backed by comparable, version-bound before-fix `FAILED` / after-fix `PASSED` automated regression proof (`REGRESSION_CHECK` `EVD-###` with `before_product_version != after_product_version` matching target build, or bound `BEFORE_FIX` + `AFTER_FIX` JUnit XML reports via `target_tests`/`target_refs`) and zero regressions across affected boundaries.

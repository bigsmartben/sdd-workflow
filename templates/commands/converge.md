---
description: Verify current product behavior and report defects (VERIFY) or assess gaps in existing quality evidence (AUDIT).
script: scripts/python/check_prerequisites.py --json --include-tasks
---

## Input

```text
$ARGUMENTS
```

Use the requested scope, authorized contract or specialist package, ratified
policy and available UAT, case and evidence references. `VERIFY` needs the
current build or experiment. `AUDIT` can proceed without a task plan.

Resolve paths with `{SCRIPT} --no-persist`. For Feature verification add
`--require-contract`. For specialist work use the applicable
`--refactor-package`, `--bug-package` or `--explore-dir` and `--authorization`.

## Goal

Establish which agreed conditions the evidence proves and where quality risks remain.

## What

- **`VERIFY`**. Derive required conditions and layers independently. Compare
  them with `verification_coverage[]`. Check actual behavior, negative cases
  and forbidden effects. Inspect raw assertions and real integrations.
  Use `sdd core verify-evidence` to check bindings. Reuse equivalent results
  and run missing or affected cases through the standard test entry.
- Verify the delivered build against applicable `SYS/SUB/CMP` obligations in
  `.sdd/governance.json`. Trace actual dependencies, providers and consumers
  in source. Flag simulated integrations, compatibility failures and gaps
  in proof. Leave the design and its consistency assessment to their owners.
- **`AUDIT`**. Compare requested risks and obligations with actual coverage.
  Check whether safeguards detect the failures they claim to catch. Identify
  missing layers, agent-dependent tests, stale or conflicting proof and
  unverified UI behavior. Rank gaps by impact.

## Output

- Resolve `verify-template` or `audit-template` with
  `scripts/python/resolve_template.py <name> --json`. For verification, use
  collected records when available. Replace every example identity, binding,
  timestamp and observation in new evidence. An untouched `NOT_RUN` record
  proves no behavior.
- For `VERIFY`, return `product_version`, `evidence_records`, `evidence_refs`,
  `remaining_obligations` and `summary`. Map `required_conditions` to
  `required_verifications` by `condition_ref`, layer and evidence ID.
  For each affected boundary, principle or invariant, provide a
  `governance_reviews[]` entry with `condition_ref`, `conclusion`, a `basis`
  citing observed edges or source locations, and project-relative
  `source_refs`. Core computes their digests. Follow the active call path
  for undeclared configuration and generated inputs. Report missing bindings
  and request affected checks even if registered inputs match.
- For `AUDIT`, return the examined scope, severity, evidence and unknowns.
  Group semantically equivalent findings in `remediation_items`. Core removes
  exact duplicates and computes the gap fingerprint. Identify the unmet
  condition, expected and observed results, evidence, impact and required
  correction. Leave the repair and its planning to the responsible owners.

## What NOT

- Write nothing in `AUDIT`. In `VERIFY` write only under `evidence/qa/`.
  Preserve `tasks.json`, `uat.json`, tests and the deliverable.
- Do not apply seed policy or infer success from task status. Report
  conflicts, missing tools and insufficient proof explicitly.

## How to Verify

- For every authorized UI journey, compare approved and actual renders
  under matching viewport, locale, role, fixture and state. Check declared
  variation and executable assertions. Record `actual_result.ui_checks`.
- Require comparable regression evidence for repairs and measurements of
  both preserved behavior and each refactoring target. Keep experiment
  evidence isolated from product readiness.
- Check each verdict or audit gap against its source. Distinguish observed
  defects from missing evidence. Neither can support a passing verdict.

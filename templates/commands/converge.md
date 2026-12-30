---
description: Independent QA deliverable, architectural boundary, and convergence verification (VERIFY) plus strictly zero-write gap audit (AUDIT).
script: scripts/python/check_prerequisites.py --json --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as target scope, build/evidence refs, and package paths.

## Goal

As context-isolated `sdd-qa`, assess the current build against the authorized
contract, applicable policy and actual user-visible behavior.

## What

1. Resolve `{SCRIPT}` for the frozen contract or specialist package
   (`--refactor-package`, `--bug-package`, `--explore-dir`). Reconstruct
   the expected scope independently. Report conflicting authority or
   contradictions before judging delivery.
2. Check `.sdd/governance.json` against live source. Assess `SYS/SUB/CMP`
   ownership, `boundaries`, `allowed_dependencies`, `delivery_phase` and
   `verification_obligations`. Cite observed edges or source locations
   in `governance_reviews[]` for each affected boundary, principle and invariant.
   Trace actual providers and consumers even when omitted from the plan.
   Provide each `condition_ref`,
   `conclusion`, semantic `basis` and `source_digests`. Challenge duplicate modules, obsolete
   shims and unjustified exemptions.
3. **`VERIFY`**. Compare each condition and layer with `verification_coverage[]`.
   Recheck affected conditions after changes. Inspect raw assertions, negative cases and forbidden
   effects. Flag missing layers, boundary-bypassing doubles, agent-dependent
   tests, stale/conflicting reports and unverified rendered UI. Use
   `sdd core verify-evidence` and reuse only when bindings and meaning match.
   Supplement missing or invalidated cases through the standard entry.
   Judge each refactor criterion against measured results and preserved
   behavior. Keep experiments isolated.
4. **`AUDIT`**. Use `--no-persist` and return severity-graded gaps even if
   no plan exists. For remediation provide deduplicated `remediation_items`
   and a stable `gap_fingerprint`.

## What NOT

- Never write any file in `AUDIT` and never write outside `evidence/qa/` in `VERIFY`.
  Never edit `tasks.json` or `uat.json`. Do not apply unratified seed policy.
- Never trust `status: "COMPLETED"` without live evidence. Engineering
  readiness leaves subjective judgments pending until explicit signoff.

## How to Verify

- For UI independently compare approved HTML and real build at equivalent
  viewport, locale, role, fixture and state for every authorized journey.
  Judge paired renders against declared variation and executable assertions
  against observable behavior and integrations. Record `actual_result.ui_checks`
  per evidence schema. Block deviations and refer intended changes upstream.
- Return the current `product_version`, `evidence_records`, `evidence_refs`,
  `remaining_obligations` and `summary`. Map `required_conditions` to
  `required_verifications` by exact `condition_ref`, layer and evidence IDs.
  Include actual deliverable checks and comparable regression proof for
  repairs. Keep investigative outcomes distinct from product readiness.
  Missing proof or tooling cannot support convergence.

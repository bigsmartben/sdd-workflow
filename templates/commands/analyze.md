---
description: Zero-write independent QA audit of pre-freeze contracts/work packages with 12-domain coverage (SPEC_REVIEW) or post-planning task DAGs (TASK_REVIEW).
script: scripts/python/check_prerequisites.py --json --require-spec --include-tasks
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as review scope, target artifact paths, and snapshot bindings.

## Goal

As context-isolated `sdd-qa`, find missing obligations and untestable claims
before approval or implementation. Review the substance of each decision.

## What

1. Read the scoped inputs with `{SCRIPT}` and `--no-persist`. Use
   `--pre-authorization` for specialist packages before approval. Check
   `.sdd/governance.json`, source ownership and the versioned domain catalog.
2. **`SPEC_REVIEW`**. Compare original intent, feedback, exclusions and the
   latest snapshot against the draft or specialist package in both directions.
   Trace every action, computed result and permission back to a requested
   rule. Flag unsupported capabilities even if all required paths work.
   Challenge terminology, acceptance criteria and architectural fit.
   Independently identify applicable domains and cross-domain rules.
   Flag omissions, severity downgrades, unsupported exemptions and unresolved
   prior findings. Include every scope item and obligation from the target
   and effective context. Cite positive and negative expectations. For each
   exemption identify affected references and the specific exclusion basis.
   Map each refactor criterion by its full `T-###/AC-###` reference.
3. **`TASK_REVIEW`**. Check the authorized conditions and layers against the
   task graph, approved rule decisions and `verification_coverage[]`. Look for
   hidden scope expansion, missing dependencies, unowned invariants or duplicate
   modules. Challenge redundant tests and reliance on research for delivery.
   Verify any reuse with `sdd core verify-evidence`, including zero-task plans.

## What NOT

- Zero file writes in both modes. Never accept an author's inventory as the
  complete scope or downgrade critical or high defects to minor findings.
- Never assign objective checks to a human. Preserve subjective judgments.

## How to Verify

- For required UI, exercise the actual HTML in a browser at every declared
  viewport. Check localized visible outcomes, keyboard and focus, including
  errors and retry. Reject dead controls, mistranslated permissions, invented
  behavior, broken assets and clipping even when every anchor exists.
- Return `qa_coverage_report` in memory per `requirement-contract.schema.json`
  `$defs.qaCoverageReport` for `SPEC_REVIEW`. Bind the live digest, revision,
  rules and scope snapshot or supplied historical gate. The `confirmed_scope`
  dimension means baseline coverage. Include `ui_checks` per scenario and
  viewport when applicable.
- For `TASK_REVIEW` bind `reviewed_tasks_planning_digest`,
  `reviewed_tasks_revision` and `rules_version`. Cite exact IDs and evidence.
  Return `CRITICAL_ISSUES` with `defect_source` and stable `gap_fingerprint`
  for blocking defects. Missing mandatory coverage precludes `PASS`.

# REFACTOR guide for Tasks and Implement

Load only for planning or executing authorized REFACTOR work.

## Goal

Meet each approved improvement while preserving observable behavior.

## What

- Tasks maps target IDs, the package behavior check and applicable constraints
  to owners, interface contracts, dependencies and `done_when`. Implement
  migrates assigned callers within target paths and removes obsolete access
  subject to delivery phase and compatibility requirements.
- Use the 3 × 5 matrix only where helpful. At affected system (SYS),
  subsystem (SUB) or component (CMP) boundaries, select zero to five SOLID
  dimensions — single responsibility, open/closed, Liskov substitution,
  interface segregation and dependency inversion. For example, inventory
  owns release and callers depend on its public contract. A latency change
  may need only characterization tests and a comparable benchmark.
- For durable, statically decidable constraints, reuse project lint, extend
  existing coverage or add a rule for a confirmed gap. Test a legal example
  and a violation reporting source location and rule ID. Check surviving
  references before changing or retiring rules under authorization.

## What NOT

- Paths grant no additional targets. Keep business changes outside the package.
  Skip matrix reports and scores. Avoid size proxies for semantic judgments.

## How to Verify

- Bind both current records to the package and measured files through
  `version_binding.source_digests`. Use `actual_result.metrics` keyed by
  `REF-###` for observed behavior preservation (boolean) and by `T-###/AC-###`
  for each target value. Include the same references in `subject.target_refs`.
- Compare `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` to pre-change
  results under comparable conditions. Map tests to exact conditions and
  layers. Lint cannot establish interface behavior, performance or semantic
  ownership. Leave independent conclusions to QA and remaining work open.

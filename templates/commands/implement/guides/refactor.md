# Implementing `REFACTOR` tasks

Load only for authorized `REFACTOR` work.

## Goal

Meet each approved improvement while preserving observable behavior.

## What

- Verify the package's behavior and target baselines. Design the migration
  around the interfaces that callers use. Specify the guarantees each step
  must preserve and the checks that detect a broken transition.
- Migrate assigned callers through the owning module's public contract.
  Assess remaining consumers and compatibility obligations before removing
  superseded access paths within the approved scope and delivery phase.
- Apply SOLID where it explains a concrete problem at a `SYS/SUB/CMP`
  boundary. Isolate responsibilities that change independently, preserve
  caller expectations across implementations and narrow interfaces to what
  callers use. Introduce an extension point or invert a dependency only for
  an approved need. A latency target may need only characterization tests
  and a comparable benchmark.

## What NOT

- Limit edits to the approved targets and paths. Preserve business behavior,
  measurement criteria and rule definitions. Skip matrix reports and scores.

## How to Verify

- Bind both current records to the package and measured files through
  `version_binding.source_digests`. Use `actual_result.metrics` keyed by
  `REF-###` for observed behavior preservation (boolean) and by `T-###/AC-###`
  for each target value. Include the same references in `subject.target_refs`.
- Compare `BEHAVIOR_BASELINE` and `REFACTOR_TARGET_CHECK` with pre-change
  results under comparable conditions. Require both checks to pass.
  Map tests to exact conditions and layers. Check surviving references
  and run applicable lint. Verify interface behavior and performance
  through execution where required.

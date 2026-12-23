# Core application architecture

The Core package separates installation, deterministic orchestration, and
Harness execution. The [Core-only target](core-workflow-only.md) owns the
scope and the frozen SDD semantics.

- `core/` owns rendering, pinned source resolution, managed-file manifests,
  and install/status/uninstall. It materializes the same assets from either
  an editable checkout or the installed wheel. It does not read or write
  Harness-managed files.
- `workflows/` owns YAML validation, typed inputs, run state (rejecting
  pre-upgrade checkpoints read-only without conversion or continuation),
  deterministic step execution (including the allowlisted read-only `validate`
  step), expression evaluation, generic domain-result validation, bounded loop
  convergence checks, and checkpoint schema enforcement (`checkpoint_schema: 2`).
  Core ships one built-in workflow (`workflows/sdd/workflow.yml`, rendered as
  `sdd-workflow`, `entry_input: goal`) with zero `shell` steps. It contains no
  hardcoded SDD business rules outside explicit `validate` checks delegated to
  the packaged `contract_check.py`. State and saved definitions remain the
  engine's durable authority.
- The CLI is an adapter. Keep semantic operations below Typer and Rich.
  Use explicit project roots and pass typed parameters and outcomes instead
  of coupling private APIs to CLI context.
- The Harness is a client of the CLI and the
  [request/outcome contracts](../contracts/). It owns native permissions,
  prompting cadence, Skill execution, and placement of any local mapping.
  Neither the Harness nor an individual vertical Skill decides cross-Skill
  routing; only saved workflow definitions and the engine do.

Keep queries read-only. Validate every completion against the pending
occurrence and any declared outcome contract before replacing its checkpoint;
reject stale, unknown, or routing-polluted results rather than treating them
as completed. New side effects must respect [scoped file access](file-helper.md)
and write explicit errors on failure.

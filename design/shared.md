# Core application architecture

The Core package separates installation, deterministic orchestration, and
Harness execution. The [Core-only target](core-workflow-only.md) owns the
scope and the frozen SDD semantics.

- `core/` owns Role/Command/Workflow rendering (from the sole authoritative
  `contracts/roles.json` v2.0 registry), pinned source resolution, managed-file
  manifests, and install/status/uninstall. It materializes `.sdd/roles/` (five
  native Role definitions), `.sdd/commands/` (nine Command modules plus five
  on-demand `implement` guides), and the sole runtime project Skill
  `.sdd/skills/sdd-workflow/SKILL.md` identically from either an editable
  checkout or the installed wheel. It does not read or write Harness-managed
  files.
- `workflows/` owns YAML validation, typed inputs, run state (rejecting
  pre-v4 checkpoints read-only without conversion or continuation),
  deterministic step execution (keeping the built-in step types,
  including the allowlisted read-only `validate` step with Engine-native
  declarative state persistence and `command` role/mode resolution),
  expression evaluation, generic domain-result validation, per-step
  `max_attempts`, bounded loop convergence checks, persistent whole-run
  `max_steps` budgets, and checkpoint schema enforcement
  (`checkpoint_schema: 4`, `data_contract_version: 3`). Core ships one
  built-in workflow (`workflows/sdd/workflow.yml`, rendered as `sdd-workflow`,
  `entry_input: goal`) with zero `shell` steps, zero `prompt` steps, and zero
  human business decision gates inside Stages 05–07. It contains no hardcoded
  SDD business rules outside explicit `validate` checks delegated to the
  packaged `contract_check.py`. State and saved definitions remain the engine's
  durable authority.
- The CLI is an adapter. Keep semantic operations below Typer and Rich.
  Use explicit project roots and pass typed parameters and outcomes instead
  of coupling private APIs to CLI context.
- The Harness is a client of the CLI and the
  [request/outcome contracts](../contracts/). It owns native permissions,
  prompting cadence, native Role execution (configured by `sdd-init` from
  `contracts/roles.json`), session reuse/QA isolation, and placement of any
  local mapping. Neither the Harness nor any Role decides cross-Role
  routing; only saved workflow definitions and the engine do.

Keep queries read-only. Validate every completion against the pending
occurrence, expected `role`/`mode`, `request_id`, `outcomes` allowlist,
explicit evidence paths, and absence of routing directives before replacing
its checkpoint; reject wrong-role, wrong-mode, stale, unknown, or
routing-polluted results rather than treating them as completed. New side
effects must respect [scoped file access](file-helper.md) and write explicit
errors on failure.

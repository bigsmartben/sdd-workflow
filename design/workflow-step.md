# Workflow step design

The engine exposes a fixed registry of built-ins. Step modules under
`src/sdd_workflow/workflows/step/` implement `StepBase`, and
`workflows/__init__.py` registers them explicitly. No project files or packages
can register step types or expression functions.

## Execution contract

- `validate(config)` reports authoring errors before a CLI run begins.
- `execute(config, context)` returns a typed `StepResult`. Step objects are
  shared across concurrent workers; keep them stateless and keep run data
  in `StepContext` or the engine's persisted occurrence records.
- `command` and `prompt` return a paused Harness request, never a subprocess.
  No `RoleStep` or extra orchestration layer exists: built-in `sdd.*`
  `command` steps statically validate `command` and `mode` against
  `contracts/roles.json`, emit canonical `operation`, `role`, `mode`, and
  `args` (never legacy `skill` dispatch), and enforce per-step `max_attempts`.
  They settle from a validated Harness outcome carrying execution status
  (`completed` or `failed`), real `--role`, `--mode`, and `--role-evidence`
  from the actual Harness Role invocation (for built-in `command` steps), raw
  `output` text, `evidence` paths, and an optional structured domain `result`
  (`{"outcome": "<CODE>", ...}`). Steps may declare `outcomes` to require a
  specific set of domain outcome codes, and the handoff layer rejects routing
  instructions (including `next_role` / `target_role`) disguised as domain
  results. With `require_evidence` enabled, `evidence_optional_for` can allow
  selected declared outcomes to settle without an artifact. `gate` prompts only
  in interactive mode or reads a declared verdict input / `--gate-response`
  (zero `gate` steps are permitted inside Stages 05–07 of
  `workflows/sdd/workflow.yml`); mandatory gates can declare
  `strict_choice: true` (exact case-sensitive option matching only, incompatible
  with `allow_text: true`), `require_provenance: true` (always pausing rather
  than accepting raw TTY/PTY stdin, requiring a cryptographically signed
  `sdd_gate_attestation` JSON file via `--gate-source` verified via OpenSSH
  `ssh-keygen -Y verify` in namespace `sdd-workflow-gate-v1` against the
  external OS-home `gate-allowed-signers` trust anchor outside `project_root`,
  and persisting `prompt_digest`, `binding`, `binding_digest`, and `provenance`
  in `state.json`), and at most one `--gate-response` per `resume`. `validate`
  executes a fixed allowlist of read-only deterministic checks reusing the
  packaged `contract_check.py` (including `verify_authorization`,
  `stage05_review_snapshot`, `validate_stage05_review`,
  `compute_task_assignment`, `evaluate_cycle`, `validate_contract`,
  `cleanup_plan_check`, `engineering_governance`, `task_assignment`,
  `task_completion`, and exit guards — never arbitrary commands, script paths,
  or dynamic check expressions). It has no external side effects, is safe across
  concurrent workers and retries, and fails explicitly with structured
  `violations` when a gate precondition or exit contract fails. `shell` is
  retired and explicitly rejected on validation, execution, and unfinished-run
  resume (completed historical runs remain readable). Core must not add
  Harness-specific command building, dispatch, or SDD business rules.
- `if`, `switch`, `while`, `do-while`, `fan-out`, `fan-in`, and `workflow`
  use the execution tree for branching, iteration, scoped calls, and replay.
  `switch` supports `on_unmatched: fail` so unexpected outcomes cannot fall
  through silently. `while` and `do-while` support `on_exhausted: fail` and
  persisted `progress_key` checks (using canonical progress fingerprints
  excluding round counters, timestamps, request IDs, and prose) so
  non-converging loops terminate deterministically across interruptions and
  resumes. Workflows may declare a finite whole-run `workflow.max_steps` budget
  persisted in `RunState.budget` so resume never resets execution budgets.
  The engine checkpoints the bound child definition and private inputs
  before executing a call. Imported definitions are not live dependencies
  once bound. Preserve scoped results during resume.
- There is one outstanding Harness request per run. Do not hand off a command
  or prompt from a fan-out occurrence: the engine cannot represent multiple
  pending requests on that run.

When modifying a built-in, verify successful execution, invalid configuration
and inputs, and pause/resume behavior when applicable. See the
[user-facing step reference](../docs/workflow-steps/types.md).

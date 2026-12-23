# Workflow step design

The engine exposes a fixed registry of built-ins. Step modules under
`src/specify_cli/workflows/step/` implement `StepBase`, and
`workflows/__init__.py` registers them explicitly. No project files or packages
can register step types or expression functions.

## Execution contract

- `validate(config)` reports authoring errors before a CLI run begins.
- `execute(config, context)` returns a typed `StepResult`. Step objects are
  shared across concurrent workers; keep them stateless and keep run data
  in `StepContext` or the engine's persisted occurrence records.
- `command` and `prompt` return a paused Harness request, never a subprocess.
  They settle from a validated Harness outcome carrying execution status
  (`completed` or `failed`), raw `output` text, `evidence` paths, and an
  optional structured domain `result` (`{"outcome": "<CODE>", ...}`). Steps
  may declare `outcomes` to require a specific set of domain outcome codes,
  and the handoff layer rejects routing instructions disguised as domain
  results. With `require_evidence` enabled, `evidence_optional_for` can allow
  selected declared outcomes to settle without an artifact. `gate` prompts only in interactive mode or reads a declared verdict
  input; `validate` executes a fixed allowlist of read-only deterministic checks
  reusing the packaged `contract_check.py` (never arbitrary commands, script
  paths, or dynamic check expressions). It has no external side effects, is
  safe across concurrent workers and retries, and fails explicitly with
  structured `violations` when a gate precondition or exit contract fails.
  The unified built-in `workflows/sdd/workflow.yml` uses `validate` for all
  deterministic gates and contains zero `shell` steps. `shell` runs explicitly
  authored shell commands and remains registered temporarily for user-authored
  custom YAML until #78 retires it. Core must not add Harness-specific command
  building, dispatch, or SDD business rules.
- `if`, `switch`, `while`, `do-while`, `fan-out`, `fan-in`, and `workflow`
  use the execution tree for branching, iteration, scoped calls, and replay.
  `switch` supports `on_unmatched: fail` so unexpected outcomes cannot fall
  through silently. `while` and `do-while` support `on_exhausted: fail` and
  persisted `progress_key` checks so non-converging loops terminate
  deterministically across interruptions and resumes.
  The engine checkpoints the bound child definition and private inputs
  before executing a call. Imported definitions are not live dependencies
  once bound. Preserve scoped results during resume.
- There is one outstanding Harness request per run. Do not hand off a command
  or prompt from a fan-out occurrence: the engine cannot represent multiple
  pending requests on that run.

When modifying a built-in, verify successful execution, invalid configuration
and inputs, and pause/resume behavior when applicable. See the
[user-facing step reference](../docs/workflow-steps/types.md).

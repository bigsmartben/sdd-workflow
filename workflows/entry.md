# {{NAME}}

Use only for an explicit workflow invocation. Treat `$ARGUMENTS` as user data.
Work at the project root. Read the pinned source from `.sdd/core.json`.
ENGINE means `uvx --from "<source>" sdd`. Pass arguments separately and never
eval strings as shell commands.

## Driver Protocol

1. **Start or recover**:
   - New run: run `ENGINE workflow run {{ID}} --input "{{INPUT}}=<goal>" --json` once and save `<run_id>`.
   - Recovery: inspect `ENGINE workflow definition <run_id> --json` and continue with `next`. Pre-v4 (`checkpoint_schema < 4`) or pre-JSON-v3 runs are read-only; never restart to recover.
2. **Drive the Engine loop**:
   - Inspect `ENGINE workflow next <run_id> --json` after every transition until paused or finished.
   - **request (`kind: "command"`)**: Look up `request.operation` in the Command-to-Role table below, verify it matches `request.role`, and invoke that native Harness Role with `operation`, `mode`, and `args` (reusing a role session only when permissions, versions, and isolation hold; `sdd-qa` MUST stay context-isolated from `sdd-analyst`, `sdd-architect`, `sdd-planner`, and `sdd-implementer`). The Engine persists `DEC-###.json`, contract freezes, `acceptance.json` rounds, and scenario `state.json` directly on Gate/Validate settlement.
   - **Complete**: Submit real results via `ENGINE workflow complete <run_id> --request <request_id> --status completed --role <role> --mode <mode> [--output-file <file>] [--result '<json>'|--result-file <file>] [--evidence <path>]... --json` (or `--status failed --role <role> --mode <mode> --error "<reason>"`). Never emit routing keys or replay settled request IDs.
   - **gate**: Present the human-facing summary (scope, exclusions, key trade-offs, questions, applicable `prototype.html`, UAT steps, or cleanup paths) without dumping raw JSON contracts. Wait for a real human reply. Requirement confirmation, spec/prototype freeze, and delivery/specialist authorization are three separate independent gates; never combine them or infer approval from silence/automation. Submit only the current `gate_id` via `ENGINE workflow resume <run_id> --gate-response "<gate_id>=<choice>" --json`.
   - **resume / done / none**: Resolve interruption causes before `ENGINE workflow resume <run_id> --json`. Summarize final outcomes and evidence on `done`; stop on terminal `none`.
3. **Pause cleanly**:
   - Before yielding for clarification, human input, permission blocks, or interruptions, respond with `SDD_PAUSED`, reason, `<run_id>`, and the exact next command.

## Fixed Command-to-Role Mapping

Generated deterministically from `contracts/roles.json`:

{{COMMAND_ROLE_TABLE}}

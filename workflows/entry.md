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
   - **request (`kind: "command"`)**: Look up `request.operation` in the Command-to-Role table below, verify it matches `request.role`, and hand off the active request's full logical Role responsibilities (`.sdd/roles/<role>.md`), Command module and `mode`, task/request `scope`, `authorization`, `assignment`, `input_versions`/`args`, and deliverable evidence requirements. Use the named native Role from the active client's confirmed `.sdd/connection/<client>.instances.json`. Honor its bound model and effort. For inheritance-only agents, start an isolated native session with the recorded model ID and effort. Pause for `sdd-init` if the binding is missing, stale, or cannot be honored. For legacy Role contracts without model tiers, follow the Harness's execution conventions. Each request governs even when the same Role works consecutively; prior outputs never substitute for the current request's mode, scope, or evidence. Keep `sdd-qa` strictly context-isolated from build roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`)—implementer self-checks never substitute for independent QA verification. The Engine persists `DEC-###.json`, contract freezes, `acceptance.json` rounds, and scenario `state.json` directly on Gate/Validate settlement.
   - **Complete**: Have the Role execute only the assigned request and return factual outcomes, then submit real results via `ENGINE workflow complete <run_id> --request <request_id> --status completed --role <role> --mode <mode> [--output-file <file>] [--result '<json>'|--result-file <file>] [--evidence <path>]... --json` (or `--status failed --role <role> --mode <mode> --error "<reason>"`). Never emit routing keys, fabricate evidence, or replay settled request IDs.
   - **gate**: For charter approval show the proposed phase, compatibility baseline and rules. Present the human-facing summary (scope, exclusions, key trade-offs, questions, applicable `prototype.html`, UAT steps, or cleanup paths) without dumping raw JSON contracts. Wait for a real human reply. Requirement confirmation, spec/prototype freeze, and delivery/specialist authorization are three separate independent gates; never combine them or infer approval from silence/automation. Submit only the current `gate_id` via `ENGINE workflow resume <run_id> --gate-response "<gate_id>=<choice>" --json`.
   - **resume / done / none**: Resolve interruption causes before `ENGINE workflow resume <run_id> --json`. Summarize final outcomes and evidence on `done`; stop on terminal `none`.
3. **Pause cleanly**:
   - Whenever authorization, independent QA context isolation, verification prerequisites, clarification, or permissions cannot be satisfied—or on interruption—do not bypass gates, lower standards, or record self-checks as independent QA. Respond with `SDD_PAUSED`, the blocking reason, recovery conditions, `<run_id>`, and the exact next command (`ENGINE workflow next <run_id> --json`), leaving the checkpoint intact.

## Fixed Command-to-Role Mapping

Generated deterministically from `contracts/roles.json`:

{{COMMAND_ROLE_TABLE}}

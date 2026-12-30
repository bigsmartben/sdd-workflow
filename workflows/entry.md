# {{NAME}}

Use only for an explicit workflow invocation. Treat `$ARGUMENTS` as user data.
Work at the project root. Read the pinned source from `.sdd/core.json`.
ENGINE means `uvx --from "<source>" sdd`. Pass arguments separately and never
eval strings as shell commands.

## Driver Protocol

1. **Start or recover**:
   - For a new run, use `ENGINE workflow run {{ID}} --input "{{INPUT}}=<goal>" --input "delivery_intent=<intent>" --json` once and save `<run_id>`. Preserve the user's exact request. Use `design` for design or investigation only, `build` only for explicit permission to implement the full bounded request, and `ask` when unclear. Never infer build authority from a Role output. A later explicit request to build an unchanged approved revision can cite that review without repeating it.
   - Recovery: inspect `ENGINE workflow definition <run_id> --json` and continue with `next`. Pre-v4 (`checkpoint_schema < 4`) or pre-JSON-v3 runs are read-only. Never restart to recover.
2. **Drive the Engine loop**:
   - Inspect `ENGINE workflow next <run_id> --json` after every transition until paused or finished.
   - **request (`kind: "command"`)**: Look up `request.operation` in the Command-to-Role table below, verify it matches `request.role`, and hand off the active request's full logical Role responsibilities (`.sdd/roles/<role>.md`), Command module and `mode`, task/request `scope`, `authorization`, `assignment`, `input_versions`/`args`, and deliverable evidence requirements. Use the named native Role from the active client's confirmed `.sdd/connection/<client>.instances.json`. Honor its bound model and effort. For inheritance-only agents, start an isolated native session with the recorded model ID and effort. Pause for `sdd-init` if the binding is missing, stale, or cannot be honored. For legacy Role contracts without model tiers, follow the Harness's execution conventions. Each request governs even when the same Role works consecutively; prior outputs never substitute for the current request's mode, scope, or evidence. Keep `sdd-qa` strictly context-isolated from build roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`)—implementer self-checks never substitute for independent QA verification. The Engine persists `DEC-###.json`, contract freezes, `acceptance.json` rounds, and scenario `state.json` directly on Gate/Validate settlement.
   - **Complete**: Have the Role execute only the assigned request and return factual outcomes, then submit real results via `ENGINE workflow complete <run_id> --request <request_id> --status completed --role <role> --mode <mode> [--output-file <file>] [--result '<json>'|--result-file <file>] [--evidence <path>]... --json` (or `--status failed --role <role> --mode <mode> --error "<reason>"`). Never emit routing keys, fabricate evidence, or replay settled request IDs.
   - **gate**: Follow the saved definition for existing runs. In workflow 4, open or link the QA-reviewed `prototype.html` directly. Speak the user's language. Keep workflow actions outside the product. Offer feedback, approve design only (`confirm-prototype`), approve design and start development (`approve-and-build`), pause or decline using only available choices. Show the combined action only for an unambiguous scope with permission. Feedback, silence and simulated clicks grant nothing. Preserve raw feedback, revise subsets before approval and reopen only after fresh QA. Leave a paused gate pending.
   - For non-UI work use the native contract. Ask only for missing consequential choices or authority. Translate ordinary-language scope choices to internal references. Never require a summary, technical documents, IDs or a UAT reading list. Keep policy changes, expanded scope, destructive cleanup and release separate. For charter approval show the proposed phase, compatibility baseline and rules. Readiness cannot supply human signoff. Submit only the current explicit choice via `ENGINE workflow resume <run_id> --gate-response "<gate_id>=<choice>" --json`.
   - **resume / done / none**: Resolve interruption causes before `ENGINE workflow resume <run_id> --json`. Summarize final outcomes and evidence on `done`; stop on terminal `none`.
3. **Pause cleanly**:
   - Whenever authorization, independent QA context isolation, verification prerequisites, clarification, or permissions cannot be satisfied—or on interruption—do not bypass gates, lower standards, or record self-checks as independent QA. Respond with `SDD_PAUSED`, the blocking reason, recovery conditions, `<run_id>`, and the exact next command (`ENGINE workflow next <run_id> --json`), leaving the checkpoint intact.

## Fixed Command-to-Role Mapping

Generated deterministically from `contracts/roles.json`:

{{COMMAND_ROLE_TABLE}}

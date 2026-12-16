# {{NAME}}

Use only for an explicit workflow invocation. Treat `$ARGUMENTS` as user data.
Work at the project root. Read the reviewed project source from `.sdd/core.json`.
ENGINE means `uvx --from "<source>" sdd`. Pass values as separate quoted
arguments, never evaluate a string as a shell command.

1. For a new run, obtain the user's goal if missing. Run
   `ENGINE workflow run {{ID}} --input "{{INPUT}}=<goal>" --json` once.
   Save the run ID. Never supply gate decisions at startup. For recovery
   use the original ID and verify the workflow ID with
   `ENGINE workflow definition <run_id> --json`. Never restart to recover.
2. If this Harness supplied an SDD session key and a verified connection,
   read the reviewed command prefix from the current host record in
   `.sdd/connection/<host>.json` and use it with `bind <key> <run_id>`. Rebind after
   an explicit restart or human answer. Never infer a key from another session.
   Without a connection report that premature stops need manual recovery.
   The same driver loop works with or without hooks.
3. Read `ENGINE workflow next <run_id> --json` now and immediately after
   every transition. Continue within this turn until blocked or finished.
   Only the saved workflow determines the next action.

   - **request** — Compare the exact ID, args and attempt with existing
     work and evidence. Reconcile any unreported result before acting.
     Perform only outstanding work. For command requests invoke the named
     Skill with its args, for prompt requests follow the resolved prompt.
     Stay within this request even if a Skill suggests another handoff.
     Verify actual outcomes. Supply requested textual results via UTF-8
     `--output-file <file>` and repeat `--evidence <path>` for artifacts. Attach evidence on every successful scenario request.
     Run `ENGINE workflow complete <run_id> --request <request_id> --status completed --json`
     only on verified success. On known failure report `--status failed --error "<reason>"`.
     Read next even on nonzero exit or lost reply. Never replay a stale ID.
   - **gate** — Present the message, evidence and all options. Wait for a
     real human reply. Match step ID and scope in the saved definition to
     its verdict_input and root input mapping. Pass only that answer with
     `ENGINE workflow resume <run_id> --input "<verdict_input>=<choice>" --json`.
     Rebind and immediately inspect next.
   - **resume** — Explain the error or interruption. Retry deliberately
     with `ENGINE workflow resume <run_id> --json` only after resolving it.
   - **done** — Summarize results and evidence. **none** — Stop and report
     actual status, including rejection. Never retry a terminal run.

4. Before yielding for permission, clarification, interruption, unknown results
   or lack of progress, run the guard with `pause <key>` if bound. Respond
   with `SDD_PAUSED`, reason, run ID and the exact next command. Never decide
   for the user, blindly repeat work or loop on a failed operation.

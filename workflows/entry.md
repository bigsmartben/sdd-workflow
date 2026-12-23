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
2. If this Harness supplied a session key and verified automatic continuation
   through sdd-init, follow its local instructions to bind this run. Rebind after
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
     Stay within this request even if a Skill reports a gap or suggests
     another handoff; never invoke another Skill inside this request.
     Verify actual outcomes. Supply requested textual results via UTF-8
     `--output-file <file>`, structured JSON domain results (`{"outcome": ...}`)
     via `--result-file <file>` or `--result '<json>'` when the step or Skill
     produces one, and repeat `--evidence <path>` for available artifacts. For
     a result with no artifact, check the saved step definition. Only omit
     required evidence when the reported outcome is listed in the step's
     `evidence_optional_for` field. Include the reason for the result.
     Run `ENGINE workflow complete <run_id> --request <request_id> --status completed --json`
     when the Skill executed within its boundaries (including when its domain
     outcome reports a gap such as `NEEDS_EVIDENCE` or `INFEASIBLE`). On
     execution, tool, or protocol failure report `--status failed --error "<reason>"`.
     Read next even on nonzero exit or lost reply. Never replay a stale ID.
   - **gate** — Present the message, evidence and all options. Wait for a
     real human reply. When the gate reports `allow_text: true`, collect the text
     requested in its message or the user's named rejection. Pass that text as one
     line without newlines or control characters. Never turn ordinary feedback,
     silence or a passing automated result into an approval or signoff. When one
     human message already states the decision and its exact scope, record that
     decision in the same step instead of asking again. If the gate
     returns a `gate_id`, pass the answer for exactly that occurrence with
     `ENGINE workflow resume <run_id> --gate-response "<gate_id>=<choice>" --json`. Read the current gate again
     before asking or answering a later question. For a gate without `gate_id`,
     match its step ID and scope in the saved definition to the verdict input
     and root mapping, then use `ENGINE workflow resume <run_id> --input "<verdict_input>=<choice>" --json`.
     Rebind and immediately inspect next.
   - **resume** — Explain the error or interruption. Retry deliberately
     with `ENGINE workflow resume <run_id> --json` only after resolving it.
   - **done** — Summarize results and evidence. **none** — Stop and report
     actual status, including rejection. Never retry a terminal run.

4. Before yielding for permission, clarification, interruption, unknown results,
   lack of progress or a human who needs time to test the product and report
   later, release the local binding if active. Respond
   with `SDD_PAUSED`, reason, run ID and the exact next command. Never decide
   for the user, blindly repeat work or loop on a failed operation.

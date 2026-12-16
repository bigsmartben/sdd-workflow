# Workflow CLI and Harness handoff

Every command below runs through `uvx --from <pinned-source> sdd`, where
`<pinned-source>` is the `source` stored in `.sdd/core.json`.

| Command after `sdd` | Purpose |
| --- | --- |
| `workflow list` | List project-local workflow definitions. |
| `workflow info <id>` | Inspect a local definition and step graph. |
| `workflow run <id-or-yaml> --input key=value --json` | Start a new run. Repeat `--input` as needed. |
| `workflow next <run-id> --json` | Read the next action without advancing the run. |
| `workflow complete <run-id> --request <id> --status completed --json` | Record the current Harness result and advance. |
| `workflow resume <run-id> --input key=value --json` | Continue a paused run or retry a failed run. |
| `workflow status [run-id] --json` | Inspect one run or list known runs. |
| `workflow definition <run-id> --json` | Read the saved definition and bound child scopes. |

`next` reports `request`, `gate`, `resume`, `done`, or `none`. For a
command request, invoke the named `skill` with `args`; for a prompt request,
work from `prompt`. Return the exact `request_id`. Optionally attach a UTF-8
`--output-file` and repeat `--evidence <path>` to record evidence paths. The
output file must be a regular UTF-8 file (not a symlink) of at most 1 MiB. A
failed request uses `--status failed` and may include `--error <message>`.
Stale or duplicate request IDs are rejected without advancing the run.

For `review-spec`, ask the user for their decision and resume with
`--input speckit_review_spec_verdict=approve` or
`--input speckit_review_spec_verdict=reject`. Never substitute a Harness
decision for the user. If the Harness restarts, read `next` for the same run
instead of starting over.

## Driver protocol

Keep the run ID and project pin. Read `next --json` immediately after each
transition and on restart. The checkpoint resolves a lost reply. Never
resubmit a result just because the last command timed out.

| Action | Harness responsibility |
| --- | --- |
| `request` | Compare the ID and work with saved artifacts, logs and task evidence. Reconcile an unreported result first. Execute only remaining authorized work and report its real outcome once. Immediately inspect the next action, even after Tasks. |
| `gate` | Show the message, artifacts and every option. Wait for an explicit human choice. Find the matching step's `verdict_input` in the saved `workflow definition` (respect scope). Pass only that answer to `resume`. Never preload verdicts. |
| `resume` | Explain failure or interruption, correct the cause and resume deliberately. A failed attempt can produce a new request ID. |
| `done` | Summarize verified results and remaining limitations. Stop. |
| `none` | Stop. Inspect status and error, including rejection or another active writer. |

Permission denial, clarification, cancellation and missing evidence are
reasons to pause. Preserve the pending ID when the outcome is unknown.
For a known failure, report `--status failed --error <reason>` and inspect
the checkpoint even on nonzero exit. Core stores supplied paths without
certifying their contents. The Harness must verify them before reporting
success. Concurrent writers serialize by run and recheck the pending ID.

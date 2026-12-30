# Workflow CLI and Harness handoff

Every command below runs through `uvx --from <pinned-source> sdd`, where
`<pinned-source>` is the `source` stored in `.sdd/core.json`.

| Command after `sdd` | Purpose |
| --- | --- |
| [`core collect-evidence`](evidence.md) | Record a native test run or import a case report. |
| [`core verify-evidence`](evidence.md) | Check case bindings and explain what needs to run. |
| [`core impact`](evidence.md) | Find affected components from changed paths. |
| `workflow list` | List project-local workflow definitions. |
| `workflow info <id>` | Inspect a local definition and step graph. |
| `workflow run <id-or-yaml> --input key=value --json` | Start a new run. Repeat `--input` as needed. |
| `workflow next <run-id> --json` | Read the next action without advancing the run. |
| `workflow complete <run-id> --request <id> --status completed [--role <role>] [--mode <mode>] --json` | Record the current logical Role result and advance. |
| `workflow resume <run-id> --gate-response "<gate_id>=<choice>" --json` | Continue a paused run (single gate response, or deliberate retry). |
| `workflow status [run-id] --json` | Inspect one run (including persistent `budget`) or list known runs. |
| `workflow definition <run-id> --json` | Read the saved definition and bound child scopes. |

`next` reports `request`, `gate`, `resume`, `done`, or `none`. For a `command`
request, verify `operation`, `role`, and `mode` against the fixed Command-to-Role
mapping in `.agents/skills/sdd-workflow/SKILL.md` (rendered from the sole
`contracts/roles.json` v2.0 registry) and hand off the request's full logical
Role responsibilities, Command module, `mode`, scope, authorization, inputs, and
evidence requirements using the Harness's execution carrier (legacy `skill`
dispatch is retired). The bundled `sdd` workflow uses zero `prompt` and zero
`shell` steps. Return the exact `request_id`. For built-in `sdd.*` command
requests, supply the executed `--role <invoked_role>` and `--mode <invoked_mode>` along with optional
`--output-file`, `--result <json>` / `--result-file <file>`, and repeatable
`--evidence <path>` (every explicit `--evidence` path is verified on disk even
when `require_evidence` is `false`). Output and result files must be regular
UTF-8 files (not symlinks) of at most 1 MiB.

Execution status and domain results are separate:

- `--status completed` means the Role executed normally within its artifact
  and permission boundaries, even when its domain outcome reports an unmet
  prerequisite or negative finding (such as `NEEDS_EVIDENCE`,
  `NEEDS_PREREQUISITES`, `INFEASIBLE`, `UNRESOLVED`, `PARTIAL`, or `BLOCKED`).
  `--status failed` is reserved for execution, tool, or protocol failures and
  may include `--error <message>` (retries increment `attempt` up to `max_attempts`).
- Raw `--output-file` text is always preserved verbatim in
  `steps.<id>.output.output`. A structured domain result
  (`{"outcome": "<CODE>", ...}`) supplied via `--result`, `--result-file`, or a
  JSON `--output-file` object declaring `outcome` is stored at
  `steps.<id>.output.result`.
- Domain results describe domain facts, gaps, or decision needs only. Routing
  directives (`next_skill`, `next_role`, `target_role`, `next_command`,
  `next_step`, `dispatch`, `invoke`, `target_skill`, or `CALL_*` / `INVOKE_*` /
  `GOTO_*` / `RUN_*` outcome codes) are rejected. Wrong-role, wrong-mode,
  nonexistent-evidence, stale, duplicate, mismatched, or undeclared outcomes are
  rejected without advancing the run.
- Optional shared protocol fields on `result` (`scope`, `evidence_refs`,
  `blockers`, `remaining_items`, `recovery_refs`, `progress`, `budget`,
  `side_effects`, `human_decision_state`) are type-checked by the Engine and
  share checkpoint state (`checkpoint_schema: 4`, `data_contract_version: 3`)
  across resumptions; see [Scenario contracts](../reference/scenario-contracts.md).
  Whole-run `workflow.max_steps` budgets persist in `RunState.budget` and never
  reset on resume.

For `review-prototype`, `review-feature-governance`,
`authorize-delivery`, `confirm-partial-auth`, `upstream-reentry-gate`, and
other human gates (all strictly outside Stages 05–07), inspect the `gate`
payload returned by `workflow next --json` (including `gate_id`, `options`,
`strict_choice`, `prompt_digest`, `binding`, and `binding_digest`).

- When `strict_choice: true`, only an exact, case-sensitive option value from
  `options` is accepted; natural-language remarks, empty/silent replies, numeric
  indices, multi-option strings, or pre-filling multiple `--gate-response` flags
  are rejected without mutating `state.json`.
- On gate settlement, the Engine atomically persists declared `persist` actions
  (`decisions/DEC-###.json`, frozen `contract.json` `APPROVED`/`ABANDONED`,
  `acceptance.json` UAT rounds, and parsed partial scope selections) via
  `FileHelper`, eliminating proxy agent `prompt` transcription steps.
- For new runs, `--input delivery_intent=design` limits work to design.
  Supply `delivery_intent=build` only with explicit authority for the unchanged
  scope. The default is `ask`. Only `approve-and-build` at `review-prototype`
  grants both decisions. `confirm-prototype` stops after design approval.
  Never infer either choice from feedback. Custom workflows using `verdict_input` use
  `--input <verdict_input>=<choice>`. If the Harness restarts, read `next` for
  the same run instead of starting over (pre-v4 runs are rejected read-only).

## Driver protocol

Keep the run ID and project pin. Read `next --json` immediately after each
transition and on restart. The checkpoint resolves a lost reply. Never
resubmit a result just because the last command timed out.

| Action | Harness responsibility |
| --- | --- |
| `request` | Compare the ID and work with saved artifacts, logs and task evidence. Reconcile an unreported result first. Execute only remaining authorized work and report its real outcome once. Immediately inspect the next action, even after Tasks. |
| `gate` | Present the concise summary, applicable prototype/artifacts, and every exact option. When `strict_choice: true`, collect an explicit human selection, never infer from natural language or silence, and pass at most one `--gate-response "<gate_id>=<choice>"` to `resume`. When `allow_text: true`, collect plain-language feedback or scope text in the same conversation (one line without control characters; feedback never grants confirmation or authorization). |
| `resume` | Explain failure or interruption, correct the cause and resume deliberately. A failed attempt can produce a new request ID. |
| `done` | Summarize verified results and remaining limitations. Stop. |
| `none` | Stop. Inspect status and error, including rejection or another active writer. |

Permission denial, clarification, cancellation and missing evidence are
reasons to pause. Preserve the pending ID when the outcome is unknown.
For a known failure, report `--status failed --error <reason>` and inspect
the checkpoint even on nonzero exit. Core stores supplied paths without
certifying their contents. The Harness must verify them before reporting
success. Concurrent writers serialize by run and recheck the pending ID.

Reusing an existing or active run ID with `workflow run` is rejected atomically
without modifying the original run; continue that run with `workflow resume`.
If a process exits abnormally and leaves `status: running` without holding the
run lock, `workflow next` and `workflow status <run-id>` report `orphaned: true`
with a recovery classification. Resuming an orphaned run preserves completed
steps and pending request or gate IDs. If an interrupted step could have left
incomplete side effects, `resume` pauses at a recovery verification gate with
`options: ["retry", "abort"]` until `--gate-response <gate_id>=retry|abort` is
provided explicitly.

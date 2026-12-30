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
  The bundled `workflows/sdd/workflow.yml` uses zero `prompt` steps and zero
  `shell` steps. They settle from a validated Harness outcome carrying execution
  status (`completed` or `failed`), matching `--role` and `--mode` (for built-in
  `command` steps), raw `output` text, `evidence` paths (verified on disk
  whenever supplied), and an optional structured domain `result`
  (`{"outcome": "<CODE>", ...}`). Steps may declare `outcomes` to require a
  specific set of domain outcome codes, and the handoff layer rejects routing
  instructions (including `next_role` / `target_role`) disguised as domain
  results. With `require_evidence` enabled, `evidence_optional_for` can allow
  selected declared outcomes to settle without an artifact. `gate` prompts only
  in interactive mode or reads a declared verdict input / `--gate-response`
  (zero `gate` steps are permitted inside Stages 05–07 of
  `workflows/sdd/workflow.yml`); mandatory gates declare `strict_choice: true`
  (exact case-sensitive option matching only, incompatible with
  `allow_text: true`), persist `prompt_digest`, `binding`, and `binding_digest`
  in `state.json`, accept at most one `--gate-response` per `resume`, and
  support declarative `persist` actions (`record_decision`, `freeze_contract`,
  `settle_review`, `record_uat_round`, `parse_scope_selection`) executed atomically by the
  Engine via `FileHelper` upon settlement. `validate` executes a fixed allowlist
  of read-only deterministic checks reusing the packaged `contract_check.py`
  (including `verify_authorization`, `stage05_review_snapshot`,
  `validate_stage05_review`, `compute_task_assignment`, `evaluate_cycle`,
  `validate_contract`, `validate_qa_coverage`, `cleanup_plan_check`,
  `engineering_governance`, `task_assignment`, `task_completion`, and exit
  guards — never arbitrary commands, script paths, or dynamic check
  expressions). Exit checks (`deliver_exit`, `refactor_exit`,
  `accept_repair_exit`, `accept_exit`) also support declarative Engine
  `persist` writes to `evidence/state/*.json` via `FileHelper`. `shell` is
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

## Review settlement in workflows 4 and 5

The Engine retains the original goal and delivery intent on resume. It binds
each review to a versioned scope snapshot, draft digest and external files.
The UI gate records a single explicit choice. For non-UI work a passing
`validate_qa_coverage` can settle independent review. A later explicit build
request may reuse a verified review of the same revision.

Each event under `decisions/events/` reserves its decision records for replay.
The Engine writes the decisions, freezes the contract and atomically marks
the event committed. Verification requires the complete event and the published digest.
A retry can finish an interrupted event without allocating new decisions.
Saved older definitions retain their original persistence actions.

Workflow 5 also binds the admitted governance fingerprint, rule catalog,
independent QA applicability decisions and any proposed charter digest.
Settlement compares the live review context before changing the draft.
A separate governance decision must approve the exact proposed charter
against that baseline. Product approval cannot create a new charter
decision. Previously applied policies and completed records retain their
historical meaning. If a pending legacy freeze lacks a matching draft
digest, repeat independent review before authorizing the current revision.

The receipt reserves decision IDs even if another run starts before
recovery. For non-UI review it records the validated QA result and its
input digest so replay can finish after the frozen file is written and
before the commit marker is durable.

## Product acceptance

Stage 08 binds the contract, UAT and engineering exit digests to the
feedback gate. The Harness preserves ordinary feedback verbatim. It
translates an explicit pass or signoff into a gate action only for the
user's chosen scenarios. Free text and pause preserve existing progress
and deviations. A batch covers the authorized subset minus exclusions.
A request to pass a scenario outside that scope fails before appending
a round. Replaying a gate with the same response resumes its round.
A conflicting response cannot replace it.

A single-pass signoff first records feedback. A separate confirmation
binds the feedback ledger digest. Under the ledger lock, Core validates
the selection, writes the decision bound to the final ledger digest,
then marks the selected scenarios `ACCEPTED` and records the decision
ID in that round. A retry can finish the write with the same decision.
Later passes retain signed items on the same build and contract revision.
A deviation reopens the affected scenario. After repair the
Engine rechecks the authorized fixes and the previous product obligations
on the new build before collecting fresh acceptance. Engineering readiness
alone leaves human judgment pending.

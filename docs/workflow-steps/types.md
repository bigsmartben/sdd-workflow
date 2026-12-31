# Built-in workflow step types

Core has eleven step types. Each step has an `id`; omitting `type` selects
`command`. For YAML layout and invocation, see
[authoring workflows](../workflows/developing.md) and the
[workflow CLI](../workflows/cli.md).

| Type | Main fields | Behavior |
| --- | --- | --- |
| `command` | `command`, `input`, `require_evidence`, `evidence_optional_for`, `outcomes` | Request a logical operation from the Harness |
| `prompt` | `prompt`, `require_evidence`, `evidence_optional_for`, `outcomes` | Request free-form work from the Harness |
| `gate` | `message`, `options`, `verdict_input`, `record_decisions`, `strict_choice`, `binding`, `persist`, `on_reject` | Wait for an operator's decision and atomically persist bound records |
| `validate` | `check`, `inputs`, `persist` | Run an allowlisted read-only deterministic contract check (optional exit state persistence) |
| `if` | `condition`, `then`, `else` | Execute the selected branch |
| `switch` | `expression`, `cases`, `default`, `on_unmatched` | Select a branch by matching the expression's value |
| `while` | `condition`, `steps`, `max_iterations`, `on_exhausted`, `progress_key` | Repeat while a condition holds |
| `do-while` | `condition`, `steps`, `max_iterations`, `on_exhausted`, `progress_key` | Execute once, then evaluate the condition before repeating |
| `fan-out` | `items`, `step`, `max_concurrency` | Run a template once per item |
| `fan-in` | `wait_for`, `output` | Aggregate the outputs of named steps |
| `workflow` | `workflow`, `input` | Call a project-local workflow in the current run |

## Harness steps

```yaml
- id: tasks
  command: sdd.tasks
  outcomes: [TASKS_READY, EVIDENCE_REUSED, BLOCKED]
  input:
    args: "{{ inputs.spec }}"
- id: audit
  type: prompt
  prompt: "Check each work package against the frozen contract."
```

The engine resolves the inputs and checkpoints a request. It does not launch
an agent process. The Harness reads the request with `workflow next --json`
and submits its result with `workflow complete`. Later steps can reference
the submitted text as `steps.<id>.output.output`, any structured domain result
(`{"outcome": "<CODE>", ...}`) as `steps.<id>.output.result`, and the evidence
paths as `steps.<id>.output.evidence`. When `outcomes` is declared, a
`completed` report without one of the listed domain outcome codes is rejected
without advancing the run. There is no integration, model,
or capture configuration; the Harness owns invocation and evidence. Command
and prompt steps cannot appear inside fan-out, even via a child workflow:
there is only one pending Harness request per run.

## Gate steps

Interactive runs can prompt directly. JSON runs never prompt, regardless
of stdin. Without a verdict they pause; an orchestrator should present
the decision to the user and pass it to `workflow resume`.

```yaml
inputs:
  verdict:
    type: string
    enum: ["", approve, reject]
    default: ""
steps:
  - id: review
    type: gate
    message: "Approve the specification?"
    options: [approve, reject]
    verdict_input: verdict
    on_reject: retry
```

Use `workflow resume <run-id> --input verdict=approve --json`. The verdict
must be a declared input. It matches options case-insensitively; invalid or
non-string values fail. `output.choice` preserves the configured option
spelling. An `options` expression can resolve choices from earlier workflow output. The
resolved list must include `reject` or `abort`. Use `allow_text: true` when the message
asks for a free-text response, with a named rejection in `options`. Such a gate
reports `allow_text: true` and records the non-empty single-line response in `output.choice`.
The default `on_reject: abort` stops the run. `skip` proceeds and
`retry` pauses again; a retry consumes a bound rejection by resetting that
input to `""`. If it has an enum, include `""`. Verdict-bound gates cannot run inside fan-out.

Use `record_decisions: true` for a gate that can ask distinct questions in a
loop. It returns a `gate_id` for the pending occurrence. Submit only its
answer with `workflow resume <run-id> --gate-response "<gate_id>=<choice>" --json`.
A stale ID or invalid answer leaves the checkpoint untouched. The gate
keeps accepted choices in `output.decisions` (and latest choice in
`output.last_decision`). These gates cannot use `verdict_input` or execute
inside fan-out.

For mandatory human confirmation or authorization gates, add:

- `strict_choice: true` (incompatible with `allow_text: true`): requires an
  exact, case-sensitive match against `options` (rejecting natural language,
  empty replies, numeric indices, and multi-value strings in both CLI and
  interactive terminal prompts).
- `binding`: optional structured mapping persisted with the gate alongside
  `binding_digest` (`sha256:...`) and folded into `prompt_digest` (`sha256:...`),
  cross-checked by downstream `validate` steps and Engine persistence against
  recorded `DEC-###` decisions.
- `persist`: optional list of declarative Engine-native persistence actions
  (`settle_review`, `record_decision`, `freeze_contract`, `record_uat_round`,
  `parse_scope_selection`) executed atomically via `FileHelper` upon gate
  settlement. At most one `--gate-response` is accepted per `workflow resume`
  call.

## Validate step

`validate` executes a fixed allowlist of read-only deterministic checks
implemented in the packaged Core `contract_check.py`. It never spawns a shell,
reads arbitrary script paths, accepts dynamic `{{ }}` expressions in `check`, or
allows execution fields (`run`, `command`, `script`, `shell`, `eval`, `exec`,
`path`, `code`, `env`).

```yaml
- id: governance-start
  type: validate
  check: engineering_governance
- id: governance-check
  type: validate
  check: engineering_governance
  inputs:
    compare: true
    expected_fingerprint: "{{ steps.governance-start.output.data.fingerprint }}"
```

On success, output records `valid: true`, `check`, `data`, and `violations: []`.
The Engine may persist records after a successful check. In the current workflow,
`lint_spec` with `persist: {review: non_ui}` records successful validation of a non-UI contract. The `package` variant records existing explicit
authority for a standalone experiment, refactor or fix. The `existing`
variant of `verify_authorization` can bind a subsequent build request to
an unchanged reviewed contract. Each returns its persisted references.
Validation failures report violations. If publication is interrupted,
resume the saved run to complete the original event.

## Retired `shell` step

The `shell` step type is retired (#78) and has no registered implementation.
Workflow definitions containing `type: shell` (top-level, nested, or in child
workflows) fail validation and execution explicitly, and unfinished runs
referencing `type: shell` are rejected read-only without mutating checkpoints.
Completed historical runs remain readable via `workflow status`,
`workflow definition`, and `workflow next`. Use `validate` for allowlisted
deterministic contract checks, or delegate commands to the Harness via
`command`/`prompt`.

## Branches, loops, and aggregation

Branch and loop conditions use [expressions](../workflows/expressions.md).
`switch` skips cleanly when no case matches by default; set `on_unmatched: fail`
(without `default`) to fail the run on an unexpected value. Keep loops bounded
with `max_iterations`. Set `on_exhausted: fail` when reaching `max_iterations`
with a still-truthy condition means the loop failed to converge, and supply
`progress_key: "{{ ... }}"` to persist a JSON-serialized progress fingerprint
across iterations and resumes so repeated or oscillating states halt immediately
as `failed`. Fan-out `items` must resolve to
a list. Each `step` receives its current `item`; `max_concurrency` defaults
to one and results stay in item order. Reference the fan-out step by its
declared `id` in `wait_for`, not by a generated item alias. Its results are
available in `steps.<fan-out-id>.output.results`.

## Workflow composition

A `workflow` step calls `.sdd/workflows/<id>/workflow.yml` by its exact
ID:

```yaml
- id: release-notes
  type: workflow
  workflow: draft-notes
  input:
    release: "{{ inputs.release }}"
```

Pass only declared child inputs. The child does not inherit the parent's
inputs, step results, or defaults. Define values that may cross back via the
child's `outputs`, for example `report: {value: "{{ steps.draft.output.data }}"}`.
The parent reads `steps.<call-id>.output.report`; private records and logs
are not returned. Core binds the child definition into the root run so resume
does not require rereading its source. Active call cycles are rejected; the
maximum included depth is 16 with the root at zero.

To supply a verdict for a child gate, map a root-declared input through
each call boundary. Resume the root run; structured status identifies the
gate's scope. `continue_on_error: true` on the call handles a returned child
failure or a call contract error, not an explicit abort, pause, expression
error, or checkpoint failure.

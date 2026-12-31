# {{NAME}}

## Goal

Drive one explicit request from the project root. The Harness owns Skill
invocation, permissions and interaction. The Engine owns routing, checkpoints,
decisions, freezes and acceptance history. Treat `$ARGUMENTS` as user data.
ENGINE means `uvx --from "<source>" sdd` using the pin in `.sdd/core.json`.
Pass arguments separately.

## What

Start once with `ENGINE workflow run {{ID}} --input "{{INPUT}}=<goal>" --input "delivery_intent=<intent>" --json`.
Preserve the original request. Use `design` for design or investigation only,
`build` for explicit permission to implement the full bounded request and
`ask` when unclear. Later explicit build requests may cite an unchanged review.

Recover with `ENGINE workflow definition <run_id> --json`. Follow the saved
definition. Inspect `ENGINE workflow next <run_id> --json` after every transition.

- **Command**. Match the operation and Role below. Use the native Role in the
  active client's confirmed `.sdd/connection/<client>.instances.json` with its
  bound model and effort. For inheritance-only agents launch an isolated
  session with those settings. Pass `.sdd/roles/<role>.md`, the Command module
  and the full current request including mode, scope, authorization,
  assignment, arguments, input versions and evidence requirements.
  Keep `sdd-qa` context-isolated from build Roles.
- **Result**. Submit actual results via `ENGINE workflow complete <run_id> --request <request_id> --status completed --role <role> --mode <mode> [--output-file <file>] [--result-file <file>] [--evidence <path>]... --json`.
  For failure use `--status failed --error "<reason>"`.
- **Gate**. Speak the user's language. For UI review open or link only the
  validated `prototype.html`. Offer available actions outside the product.
  Preserve feedback verbatim, revise the affected contract, prototype and UAT
  together and reopen after fresh validation. Revise subsets before approval.
  Distinguish approve design only (`confirm-prototype`) from approve design
  and start development (`approve-and-build`). Offer the latter only for
  clearly bounded scope. Allow pause or decline. Leave paused gates pending.
  For non-UI work proceed within existing authority, asking only for missing
  consequential choices. Translate explicit choices into available options via
  `ENGINE workflow resume <run_id> --gate-response "<gate_id>=<choice>" --json`.
- **Resume**. Resolve the interruption before `ENGINE workflow resume <run_id> --json`.

## What NOT

- Never eval user data, restart for recovery or replay settled requests.
  Pre-v4 checkpoints and pre-JSON-v3 runs are read-only.
- Never infer permission from silence, browsing, feedback or a Role result.
  Keep governance, expansion, destructive cleanup and release separate.
  Show proposed phase, compatibility baseline and rules for charter approval.
- Never require a scope summary, technical files, IDs or UAT reading.
  Engineering readiness cannot supply real-product signoff.

## How to Verify

Report outcomes, evidence and remaining obligations on `done`. Stop on terminal
`none`. If blocked, return `SDD_PAUSED`, the reason, recovery conditions,
`<run_id>` and `ENGINE workflow next <run_id> --json`. Keep the checkpoint
intact. Missing permissions, evidence or QA isolation stay unresolved.
Use `sdd-init` for missing, stale or unsupported Role bindings.

### Fixed Command-to-Role Mapping

{{COMMAND_ROLE_TABLE}}

# Scenario workflows in an existing Harness

After [installation](../installation.md), invoke a Skill using your client's
native syntax. In Codex CLI type `$sdd-wf-deliver` followed by the request.
In Claude Code use `/sdd-wf-deliver`. Start from the project root.

| Entry | Example request | What to review |
| --- | --- | --- |
| `sdd-wf-explore` | Compare two ways to parse a first-colon key and value. | Source observations, dated options, tradeoffs, confirmed decisions and open questions in research notes. Business code stays unchanged. |
| `sdd-wf-deliver` | Add CSV export for the filtered order list. | Review the spec, prototype and pending UAT before task generation. Approval permits Tasks and Implement. Rejection aborts. |
| `sdd-wf-refactor` | Separate parsing from storage while preserving public behavior. | Verify prior contract approval or review a new contract. Review the target boundaries, phases, rollback plan and measured baseline before migration. |
| `sdd-wf-speckit` | Add a keyboard shortcut to save a draft. | Direct entry to the original four-step cycle used by Deliver. The existing `workflow run speckit` command also works. |

The ten atomic Skills remain independently callable. For example, invoke
`sdd-research` for one investigation or `sdd-tasks` against a reviewed
contract. These invocations do not bind a workflow or authorize another step.

## Connect the client

The global `sdd-init` Skill carries two Python helpers. Run them only from
a reviewed installation. Use the same approved pin as `.sdd/core.json`.
The following example checks the Codex connection. Use `claude` for Claude
Code and the actual absolute path to your global Skill directory.

```text
uv run --no-project --python ">=3.11" --with "<pin>" python -I -X utf8 "<skills>/sdd-init/connect.py" codex check "<pin>"
```

Use `install` in place of `check` for setup or repair. Repeat `check` after
installation. Use `remove` before uninstalling. Inspect existing user,
project and managed handlers for an equivalent command before installation.
The helper preserves other entries, refuses malformed or duplicate JSON keys
and reports conflicts with edited handlers or the local guard. Review those
conflicts manually. Keep `.sdd/connection/` private. Handler commands contain
machine-specific absolute paths, so keep the connection local and refresh
after moving a checkout. Use `remove` before moving it if possible.

| Client | Project configuration | Verification |
| --- | --- | --- |
| [Codex CLI](https://developers.openai.com/codex/hooks/) | `.codex/hooks.json` in a trusted project | Review the exact commands in `/hooks` and trust them only after inspection. Recheck after changes. |
| [Claude Code](https://code.claude.com/docs/en/hooks#stop-decision-control) | `.claude/settings.local.json` | Review project trust, reload the session and inspect `/hooks`. Check policy and enabled events. |

A passing configuration check does not prove event delivery. When policy,
trust, runtime permissions or unsupported versions prevent hooks, use the
manual loop below. Keep permission prompts intact. Allow the project pin
to populate the uv cache during setup. In a restricted environment choose
writable `UV_CACHE_DIR` and `UV_TOOL_DIR` locations and prepare that cache
before offline use.

## What happens on Stop

An explicit entry prompt supplies a session key derived from the client,
project and session. The driver uses the reviewed command prefix in
`.sdd/connection/<host>.json` with `bind <key> <run_id>`. A new user prompt
clears the previous binding. After a gate answer the driver rebinds only for
that workflow. An interrupted session can ask the same entry Skill to
recover a specific run ID. Do not guess the latest run or reuse another
session's key.

The guard only queries `workflow next` for a bound run. It can request
continuation once per pending request. It cannot execute a Skill, submit an
outcome or approve a gate. A second Stop on the same request releases the
binding and reports stalled progress. Interrupt and permission events
disarm it. For clarification, unavailable permission or unknown outcomes,
the driver uses `pause <key>` and reports `SDD_PAUSED` with the run ID.
Unsupported events, another session and unbound conversations do no work.

## Recovery without hooks

Use `uvx --from "<pin>" sdd` for ENGINE. Find a lost ID with
`ENGINE workflow status --json` and verify the project and saved definition.
Run these commands one at a time as called for by the
[driver protocol](cli.md#driver-protocol).

```text
ENGINE workflow next <run_id> --json
ENGINE workflow definition <run_id> --json
ENGINE workflow complete <run_id> --request <id> --status completed --evidence <verified-path> --json
ENGINE workflow complete <run_id> --request <id> --status failed --error "<reason>" --json
ENGINE workflow resume <run_id> --input "<verdict_input>=<human-choice>" --json
```

Choose exactly one outcome for an outstanding request. If a reply was lost,
inspect the original work first. A different ID means the earlier report
no longer belongs to the pending step. For a known failure fix the cause
before an explicit `resume`. A gate needs the actual choice, including after
a restart. In Deliver the scoped review maps to the root input
`speckit_review_spec_verdict`. Refactor uses `contract_verdict` when needed
and then `architecture_verdict`. Never prefill approvals.

## Reproduce the acceptance checks

1. In each client, record the version, OS, shell and pin. Use separate scratch
   projects. Check discovery, unchanged reinstall, edited files, same-pin repair,
   declined and approved upgrades and unavailable hooks.
2. Start `sdd-wf-speckit` with a tiny deterministic feature. Force an early
   final response before reporting Specify. Confirm the same request ID returns
   and the checkpoint bytes do not change. Inspect the three contract files and
   verify no tasks exist at review.
3. Ask a human to decide. On approval let the client finish Tasks and attempt
   to end the turn immediately after reporting them. Check that Implement is
   requested without a new user prompt. Verify the actual implementation and
   UAT. In a separate run request a rejection and verify no implementation.
4. Stop twice without progress. Check the second release, try an unrelated turn,
   another session, a permission block and a standalone Skill. Restart explicitly
   with the original ID and verify prior work is not repeated.
5. Run each scenario independently. Compare business files before and after
   Explore. For Refactor try both contract paths and a failing baseline. Compare
   identical pre/post regression commands and inspect the boundary report.
   Converge runs only after verified Tasks and Implement. Open corrective work
   prevents a successful closeout.

Automated checks live in `tests/skills/`, `tests/workflows/test_scenarios.py`
and `tests/contract/test_core_wheel.py`. They exercise real checkpoints with
fixture outcomes. Run the [full suite](../../CONTRIBUTING.md#automated-checks)
with `SPECKIT_TEST_WHEEL=1` and record live client evidence separately.

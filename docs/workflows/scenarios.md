# Scenario workflows in an existing Harness

After [installation](../installation.md), invoke a Skill using your client's
native syntax. In Codex CLI type `$sdd-wf-deliver` followed by the request.
In Claude Code use `/sdd-wf-deliver`. Start from the project root.

| Entry | Example request | What to review |
| --- | --- | --- |
| `sdd-wf-govern` | Ratify repository boundaries and set delivery phase to `ONLINE_MAINTENANCE` against `v1.4.0`. | Source-evidence coverage across governed roots, any explicit delivery-phase or mandate-scope decision gate, and the temporary Sync Impact Report at the top of `.sdd/memory/constitution.md`. |
| `sdd-wf-explore` | Compare two ways to parse a first-colon key and value. | Source observations, dated options, tradeoffs, confirmed decisions and open questions in research notes. Business code stays unchanged. |
| `sdd-wf-deliver` | Add CSV export for the filtered order list. | Review the spec, applicable prototype and pending UAT before task generation. Approval permits Tasks and Implement. Rejection aborts. |
| `sdd-wf-refactor` | Separate parsing from storage while preserving public behavior. | Verify prior contract approval or review a new contract. Review the target boundaries, phases, rollback plan and measured baseline before migration. |
| `sdd-wf-accept` | During acceptance the export omits archived orders, and the date filter ignores the time zone. | One review of `acceptance.md`: each finding's reproduction, class against the contract (`MISSING`, `DEFECT`, `SPEC_CONFORMING`, `UNSPECIFIED`, `SUSPENDED`), root cause and proposed fix. Approval lets Converge and Implement fix `MISSING` and `DEFECT` findings, then reruns each reproduction. Other findings become new requirement drafts, clarification questions or suspended items. Rejection aborts. |
| `sdd-wf-speckit` | Add a keyboard shortcut to save a draft. | Direct entry to the Specify → review → Tasks → Implement cycle (including on-demand prerequisite and research resolution) used by Deliver. The existing `workflow run speckit` command also works. |

The twelve atomic Skills remain independently callable. For example, invoke
`sdd-research` for one investigation or `sdd-tasks` against a reviewed
contract. These invocations produce domain results against current artifacts
without binding a workflow or authorizing another step.

## Connect the client

Run `sdd-init` in each client. The local Agent inspects the installed
version, trust policy, session identity, native Skill discovery and available
stop mechanisms. It chooses and tests a project-local connection. Preserve
existing handlers, record any additions and their removal procedure, and
keep `.sdd/connection/` private. Never grant trust on behalf of the user.
The following locations are examples. Native equivalents can work as well.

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

## Capability evidence

The global Skill includes a client-neutral verifier and reminder policy.
The Agent supplies the client name and actual version, OS and shell, paths
of the reviewed project configuration and a separate scratch project at the
same pin. From the target root run the following, substituting real values.

```text
uv run --no-project --python ">=3.11" --with "<pin>" python -I -X utf8 "<skills>/sdd-init/verify.py" --client "<name>" --version "<version>" --environment "<OS and shell>" --config "<project-relative file>" --lab "<scratch root>"
```

Repeat `--config` for every local connection file. The first invocation
supplies a fingerprint. Collect observations using the
[HC-001 through HC-010 contract](../../skills/sdd-init/SKILL.md#acceptance-protocol).
The verifier compares normalized, redacted traces with engine checkpoints,
request IDs and actual artifacts. It cannot authenticate who spoke in a
conversation. Keep the original human decision and client logs available
privately for review. A filesystem snapshot alone never proves live execution.

Each report identifies the client, version, environment and per-case
expectation, result, evidence and fallback. Missing or simulated observations
remain unverified. Contradictory live evidence fails. Unsupported mechanisms
are recorded separately. Only passed capabilities are enabled. A changed
version, project pin, configuration or loss of evidence requires revalidation.
Use the manual loop when automatic continuation is unavailable. HC-005 and
HC-006 are separate experiments and never authorize launching a child client.

## What happens on Stop

The Agent maps native events locally. The shared guard takes a client and
native session ID and returns a project-specific opaque key. Bind it only
for an explicit start, recovery or gate response. Release it on fresh user
input, interruption, permissions, clarification or cancellation. Exclude
other roots, subagents and independent Skills. The guard's only engine call
is read-only `workflow next`. It can advise one reminder per request ID.
A repeated stop without progress releases the binding. Never automatically
choose a verdict or submit results from a stop handler.

Use the [connection protocol](../../skills/sdd-init/SKILL.md#session-mapping)
for the helper commands. Probe mode is for disposable labs only. In ordinary
projects the guard recomputes verification before binding or checking.
Remove only the unchanged local additions in the recorded undo procedure.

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
a restart. Govern uses `delivery_phase` for the phase choice, then
`compatibility_baseline` for the release if the user chooses online
maintenance. Other governance choices use `governance_verdict`. In Deliver the scoped review maps to the root input
`speckit_review_spec_verdict` (and `speckit_implement_verdict` if an
implementation checklist gate triggers). Refactor uses `contract_verdict` when needed,
`architecture_verdict`, and `implement_verdict`. Accept uses `triage_verdict`
(and `implement_verdict` when needed). Never prefill approvals.

## Reproduce the acceptance checks

See the [acceptance record](evidence/README.md) for tested versions,
redacted reports, the independent-session experiment and remaining checks.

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

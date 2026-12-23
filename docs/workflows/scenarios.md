# Unified SDD workflow in an existing Harness

After [installation](../installation.md), invoke the single unified entry Skill
using your client's native syntax. In Codex CLI type `$sdd-workflow` followed
by your goal. In Claude Code use `/sdd-workflow`. Start from the project root.

| Goal | Example request | What to review |
| --- | --- | --- |
| Explore / Research | Compare offline speech synthesis vs local wrong-character dictionary storage with a minimal runnable demo. | Read-only research or isolated experiments under `tests/explore/<EXP-###>-<slug>/`, zero edits to product code, formal specs, or `.sdd/feature.json`. |
| Specify | Define the contract for CSV export of filtered orders across pages. | Spec (`spec.md`), applicable `prototype.html`, and expectation-only `uat.md` at `review-spec` without auto-generating tasks or code. Approval freezes `vN` (`CONTRACT_APPROVED`). |
| Deliver | Deliver approved contract `specs/001-wrong-char-retry/v1/spec.md` for scope `错题重练`. | Human `DELIVERY_AUTHORIZATION`, unified `sdd-tasks`/`sdd-implement` loop with explicit task assignment and automated tests, deliverable check, read-only `sdd-converge`, and `READY_FOR_ACCEPTANCE` handoff (`human_decision_state=PENDING`; `uat.md` stays byte-identical). |
| Accept | Run human UAT for approved contract `wrong-char-retry@v1` on build `1.0.1` against its live `READY_FOR_ACCEPTANCE` engineering exit. | Live engineering exit gate (`validate-accept-entry`), journey-grouped `UAT-###` scenarios, deviations triaged by `sdd-bug` into `bugs/<id>/bug-package.json`, fixes through the unified `sdd-tasks`/`sdd-implement` loop, re-acceptance of affected scenarios, and exact three-way human signoff binding (raw choice == `DEC-###` == closeout state). |
| Bug | Triage and fix crash findings `F-001..F-003` without inventing a Feature. | `bugs/<BUG-or-batch-id>/bug-package.json` preserving `F-###` bindings, per-item `FIX_AUTHORIZATION`, regression test proof (fail-before/pass-after), and unified `sdd-tasks`/`sdd-implement` execution. |
| Refactor | Refactor retry scoring responsibility or migrate SQLite store to PostgreSQL across modules. | `refactors/<REF-###>/<vN>/work-package.json` via `refactor-template.md`, explicit scope and refactor type, dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), `REFACTOR_AUTHORIZATION`, and staged verification. |
| Converge | Audit current build evidence read-only against approved contracts and Constitution boundaries. | Strictly read-only `CONVERGED` or `REMEDIATION_SPEC_READY` specification (never writes `tasks.md` or code). |

The thirteen atomic Skills (`sdd-constitution`, `sdd-align`, `sdd-research`,
`sdd-specify`, `sdd-clarify`, `sdd-checklist`, `sdd-refactor`, `sdd-bug`,
`sdd-tasks`, `sdd-analyze`, `sdd-implement`, `sdd-converge`, `sdd-cleanup`)
remain independently callable. Engineering tasks use five typed kinds
(`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`; retired `BUILD` is
rejected), and `sdd-implement` loads its internal guides under
`.sdd/skills/sdd-implement/guides/` on demand without adding extra Skills or
workflows.
For example, invoke `sdd-constitution` to ratify principles or delivery phase,
`sdd-research` for source investigation, or `sdd-tasks` against a reviewed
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
ENGINE workflow complete <run_id> --request <id> --status completed --evidence <verified-path> --result '<json>' --json
ENGINE workflow complete <run_id> --request <id> --status failed --error "<reason>" --json
ENGINE workflow resume <run_id> --gate-response "<gate_id>=<human-choice>" --json
```

Choose exactly one outcome for an outstanding request. If a reply was lost,
inspect the original work first. A different ID means the earlier report
no longer belongs to the pending step. For a known failure fix the cause
before an explicit `resume`. Every built-in gate in `sdd` records structured
decisions and requires `--gate-response "<gate_id>=<human-choice>"` (or user
text when `allow_text` is enabled). Never preload verdicts or approve on the
user's behalf.

## Reproduce the acceptance checks

See the [acceptance record](evidence/README.md) and the
[archived Epic #36 / #43 evidence matrix](evidence/archive/epic-36-acceptance.md) for tested
versions, automated coverage, redacted reports, and remaining live checks.

1. In each client, record the version, OS, shell and pin. Use separate scratch
   projects. Check discovery of strictly the `sdd-workflow` entry and 13 atomic
   Skills, unchanged reinstall, edited files, same-pin repair, in-place upgrade
   removing legacy entries (and read-only rejection of `legacy_runs`), and unavailable hooks.
2. Start `sdd-workflow` with a tiny specify goal. Force an early
   final response before reporting Specify. Confirm the same request ID returns
   and the checkpoint bytes do not change. Inspect `spec.md`, `prototype.html`,
   and expectation-only `uat.md`; verify no tasks exist at review and after
   `CONTRACT_APPROVED`.
3. Start `sdd-workflow` with a delivery goal from that approved contract, authorize delivery, and
   approve. Verify unified Tasks/Implement with explicit task selection and automated tests,
   the deliverable check (leaving `uat.md` byte-identical), read-only Converge
   (`CONVERGED` / `REMEDIATION_SPEC_READY`), and `READY_FOR_ACCEPTANCE` handoff.
   In a separate run decline at a gate and verify clean abort without code
   changes.
4. Stop twice without progress. Check the second release, try an unrelated turn,
   another session, a permission block and a standalone Skill. Restart explicitly
   with the original ID and verify prior work is not repeated.
5. Exercise research/experiment, bug (`sdd-bug`), accept (requiring a live
   current-version `READY_FOR_ACCEPTANCE` engineering exit, pause/resume,
   re-acceptance of affected scenarios, and exact three-way human signoff;
   `uat.md` stays byte-identical), and refactor (`sdd-refactor` + dual baselines).

Automated checks live in `tests/skills/`, `tests/workflows/test_unified_sdd_workflow.py`,
`tests/workflows/test_epic36_e2e.py`, `tests/test_scenario_contracts.py`, and
`tests/contract/test_core_wheel.py`. Run the
[full suite](../../CONTRIBUTING.md#automated-checks) with `SPECKIT_TEST_WHEEL=1`
and record live client / cross-platform evidence separately.

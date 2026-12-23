# Scenario workflows in an existing Harness

After [installation](../installation.md), invoke a Skill using your client's
native syntax. In Codex CLI type `$sdd-wf-deliver` followed by the request.
In Claude Code use `/sdd-wf-deliver`. Start from the project root.

| Entry | Example request | What to review |
| --- | --- | --- |
| `sdd-wf-explore` | Compare offline speech synthesis vs local wrong-character dictionary storage with a minimal runnable demo. | Isolated experiments and benchmarks in `tests/explore/<EXP-###>-<slug>/`, falsification or feasibility evidence (`FEASIBLE`, `CONDITIONALLY_FEASIBLE`, `INFEASIBLE`, `INCONCLUSIVE`), and zero edits to product code or formal specs. |
| `sdd-wf-specify` | Define the contract for CSV export of filtered orders across pages. | Spec (`spec.md`), applicable `prototype.html`, and expectation-only `uat.md` at `review-spec` across `CREATE`, `REVISE`, or `BASELINE` modes without auto-generating tasks or code. Approval freezes `vN` (`CONTRACT_APPROVED`). |
| `sdd-wf-deliver` | Deliver approved contract `specs/001-wrong-char-retry/v1/spec.md` for scope `错题重练`. | Human `DELIVERY_AUTHORIZATION`, gap inventory, Tasks/Implement execution with independently runnable automated tests, a deliverable check of the real build, Convergence remediation loops, and `READY_FOR_ACCEPTANCE` handoff gated by the current build's passing standard-entry results (`human_decision_state=PENDING`; `uat.md` stays byte-identical). |
| `sdd-wf-accept` | Run human UAT for approved contract `wrong-char-retry@v1` on build `1.0.0`, or triage mixed feedback items (`F-001..F-006`) without requiring `tasks.md`. | Scenarios by user journey with stable `UAT-###` and append-only progress in `acceptance.md` (pause and resume, multiple rounds), findings only for deviations (`finding_nature` × `reproduction_evidence` × `disposition`), per-item `FIX_AUTHORIZATION` (`USE_TASKS` or `DIRECT_FIX`, same automated regression standard), shared native test results for the fixed build, affected scenarios returned for human re-acceptance, and a human-confirmed `ACCEPTED` (`FIXED` / `VERIFIED` / `ACCEPTED` kept separate, `uat.md` never edited). |
| `sdd-wf-refactor` | Refactor retry scoring responsibility or migrate SQLite store to PostgreSQL across modules. | Explicit human scope, primary/composite type (`RESPONSIBILITY_ALIGNMENT`, `DATA_FLOW_ALIGNMENT`, `ALGORITHM_OPTIMIZATION`, `INFRASTRUCTURE_MIGRATION`, `COMPOSITE`), measurable target criteria, dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`), `REFACTOR_AUTHORIZATION`, and staged verification without embedded Specify. |

The twelve atomic Skills (`sdd-constitution`, `sdd-align`, `sdd-research`, `sdd-specify`,
`sdd-clarify`, `sdd-checklist`, `sdd-tasks`, `sdd-analyze`, `sdd-implement`,
`sdd-converge`, `sdd-triage`, `sdd-cleanup`) remain independently callable.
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
before an explicit `resume`. Every built-in gate in `explore`, `specify`,
`deliver`, `accept`, and `refactor` records structured decisions and requires
`--gate-response "<gate_id>=<human-choice>"` (or user text when `allow_text`
is enabled). Never preload verdicts or approve on the user's behalf.

## Reproduce the acceptance checks

See the [acceptance record](evidence/README.md) and the
[Epic #36 / #43 evidence matrix](evidence/epic-36-acceptance.md) for tested
versions, automated coverage, redacted reports, and remaining live checks.

1. In each client, record the version, OS, shell and pin. Use separate scratch
   projects. Check discovery of strictly the 5 `sdd-wf-*` entries and 12 atomic
   Skills, unchanged reinstall, edited files, same-pin repair, in-place upgrade
   removing legacy entries, and unavailable hooks.
2. Start `sdd-wf-specify` with a tiny deterministic feature. Force an early
   final response before reporting Specify. Confirm the same request ID returns
   and the checkpoint bytes do not change. Inspect `spec.md`, `prototype.html`,
   and expectation-only `uat.md`; verify no tasks exist at review and after
   `CONTRACT_APPROVED`.
3. Start `sdd-wf-deliver` from that approved contract, authorize delivery, and
   approve. Verify Tasks, Implement with automated tests run from the standard
   test entry, the deliverable check (leaving `uat.md`
   byte-identical), Converge remediation, and `READY_FOR_ACCEPTANCE` handoff.
   In a separate run decline at a gate and verify clean abort without code
   changes.
4. Stop twice without progress. Check the second release, try an unrelated turn,
   another session, a permission block and a standalone Skill. Restart explicitly
   with the original ID and verify prior work is not repeated.
5. Exercise `sdd-wf-explore`, `sdd-wf-accept` (contract UAT without Deliver
   history, pause and resume, a version mismatch, 3D triage of deviations only,
   per-item partial authorization, direct or tasks repair verified by one shared
   native test run, re-acceptance of the fixed version and explicit human
   signoff; `uat.md` must stay byte-identical), and `sdd-wf-refactor` (type
   routing + dual baselines). Confirm zero automatic chaining between scenarios.

Automated checks live in `tests/skills/`, `tests/workflows/test_scenarios.py`,
`tests/workflows/test_epic36_e2e.py`, `tests/test_scenario_contracts.py`, and
`tests/contract/test_core_wheel.py`. Run the
[full suite](../../CONTRIBUTING.md#automated-checks) with `SPECKIT_TEST_WHEEL=1`
and record live client / cross-platform evidence separately.

# Workflow acceptance record

Historical Windows runs used Windows 10.0.26200, PowerShell 7.7.0, and
Python 3.13.18 on 2026-12-16. The native Codex runs below used Ubuntu in WSL.
Each row describes a specific build and project. No report here authorizes
automatic continuation on another installation. Raw transcripts, trust
settings, local paths and conversation markers remain outside Git.

See [archived Epic #36 / #43 five-scenario acceptance record](archive/epic-36-acceptance.md)
for the historical five-scenario cutover, `AC-01`..`AC-13`, and `E2E-01`..`E2E-07` status matrix
(including truthfully `UNVERIFIED` Windows/macOS and live Harness items).

## Issue #84 Role-Based SDD Acceptance & Live Harness Status

Implementation baseline: `main @ 78be0c10cbef25f7f69d8856423901a6da741192` on branch
`feat/84-unified-role-based-sdd` (`checkpoint_schema: 3`, 6 native Roles, 14 Command modules,
5 on-demand `implement` guides, sole runtime project Skill `sdd-workflow`).

Per `AGENTS.md` and Issue #84 §12.4, routine PR validation runs in hosted CI, targeted local
tests run in this checkout's `.venv`, and the 15-job cross-platform matrix is reserved for
releases. Automated workflow tests below drive `WorkflowEngine` with scripted receipts
(**Engine-simulated**); they do **not** constitute live native Harness CLI invocations.

| Category | Status | Evidence & Notes |
| --- | --- | --- |
| Targeted Automated Verification (Local `.venv`) | **VERIFIED (Local `.venv`)** | Workflow YAML `validate_workflow`: `0` errors; `.github/scripts/check_file_helper_migration.py`: exit `0`; Workflow E2E suite (`test_issue84_role_based_sdd.py`, `test_unified_sdd_workflow.py`, `test_epic36_e2e.py`): `65 passed` (`42 passed` final re-run of `test_issue84_role_based_sdd.py` plus the `23 passed` remaining tests in `test_unified_sdd_workflow.py` and `test_epic36_e2e.py`); Unit/core/skills/contract suite (16 files including `test_adapt_roles.py`, `test_verify.py`, `test_install.py`, `test_render.py`, `test_handoff.py`, `test_command_complete.py`, `test_command_next.py`, `test_yaml_and_resume_perf.py`, `test_scenario_contracts.py`, `test_align_contract.py`, `test_core_invariants.py`, `test_orchestration_primitives.py`, `test_legacy_checkpoint_rejection.py`, `test_validate_step.py`, `test_core_wheel.py`, `test_file_helper_migration_guard.py`): `457 passed, 6 skipped`; Engine & CLI workflow suite (`tests/specify_cli/workflows/`, `test_orchestration_primitives.py`, `test_legacy_checkpoint_rejection.py`, `test_validate_step.py`): `336 passed, 1 skipped`; Wheel packaging (`SPECKIT_TEST_WHEEL=1 tests/contract/test_core_wheel.py`): `2 passed`; `/tmp` CLI & 4-harness `adapt_roles.py` smoke check: exit `0`. Hosted CI runs full routine checks on PR; `ruff` is not installed in `.venv`; 15-job cross-platform matrix is reserved for releases. |
| Native Harness CLI Live Invocation (`codex`, `agy`, `codebuddy`, `copilot`) | **UNVERIFIED (Blocked in Linux Devbox VM)** | None of `codex`, `agy`, `codebuddy`, or `copilot` CLIs are installed in this execution VM. Config generation and `adapt_roles.py` checks do **not** count as live Harness invocation evidence; real CLI discovery, named Role invocation, governance-instruction inheritance, `request_id` correlation, and #85 consolidated native acceptance remain required where those CLIs are installed and authenticated. |
| Section 11.2 Token Cost & Caching Comparison (E2E-01 / E2E-03 vs Baseline) | **UNMEASURED (Blocked by Missing Live Harness CLIs)** | Per NFR-06 and §11.2, no simulated or zeroed token figures are fabricated. Actual deduplicated input/output/cached token counts, session creation vs. reuse counts, and percentage deltas (`<=20%` E2E-03 / `<=30%` E2E-01 targets) must be collected during live native Harness acceptance. |

### E2E Matrix (`E2E-01`..`E2E-08`)

| ID | Automated (Engine-simulated / `.venv`) | Live Native 4 CLIs |
| --- | --- | --- |
| `E2E-01` | Targeted test in `tests/workflows/test_issue84_role_based_sdd.py` (with real `DEC-###` verification) | **UNVERIFIED** |
| `E2E-02` | Targeted test (`requires_engineering=false`, `review-spec-only`, zero Planner/Implementer calls) | **UNVERIFIED** |
| `E2E-03` | Targeted test (partial/minimal `BUG_FIX` authorization with `F-###` scope) | **UNVERIFIED** |
| `E2E-04` | Targeted test (`RESEARCH` `NEEDS_EVIDENCE` → QA → Gate → verified auth → `EXPERIMENT` → `converge-experiment` + read-only `RESEARCH` QA review) | **UNVERIFIED** |
| `E2E-05` | Targeted test (`AUDIT` read-only, asserting assets & `tasks.md` stay byte-identical and zero auth prompts) | **UNVERIFIED** |
| `E2E-06` | Targeted test (in-scope QA remediation auto-loop with 0 gates vs scope expansion exiting `engineering-loop`) | **UNVERIFIED** |
| `E2E-07` | Targeted test (interruption/recovery, receipt reconciliation, idempotent completion) | **UNVERIFIED** |
| `E2E-08` | Targeted tests (`test_adapt_roles.py`, `test_legacy_checkpoint_rejection.py`, `test_issue84_role_based_sdd.py`) | **UNVERIFIED** |

### NFR Matrix (`NFR-01`..`NFR-15`)

| ID | Status & Evidence Boundary |
| --- | --- |
| `NFR-01` In-place upgrade | Automated in `test_install.py`, `test_adapt_roles.py`, `test_legacy_checkpoint_rejection.py` (live CLI discovery **UNVERIFIED**) |
| `NFR-02` UX (no Role/Step picker) | Partial: `sdd-workflow` entry + `agents-template.md` dynamic index verified statically; live UX **UNVERIFIED** |
| `NFR-03` On-demand orchestration | Partial: Engine deterministic `assign-tasks` / `evaluate-cycle` / `verify_*` tested; live model call counts **UNMEASURED** |
| `NFR-04` Minimum context | Partial: `binding.input_files` / on-demand Guide loading contract tested; live read-volume sampling **UNMEASURED** |
| `NFR-05` Context reuse & isolation | Partial: `sdd-qa` isolation & `domain.md` prohibition enforced by contracts/tests; live Harness session reuse **UNVERIFIED** |
| `NFR-06` Measurable cost | **UNMEASURED** (§11.2 requires live Harness usage metrics) |
| `NFR-07` Determinism | Automated replay test in `test_issue84_role_based_sdd.py` (Engine scheduling determinism only) |
| `NFR-08` Bounded execution | Automated budget/no-progress/canonical-finding-fingerprint tests (bare `resume` charges 0 steps; `remaining_state` populated) |
| `NFR-09` Authorization reuse | Automated `verify_authorization_check` & re-entry tests (Engine-simulated) |
| `NFR-10` Idempotent recovery | Automated in `test_handoff.py`, `test_command_complete.py`, `test_issue84_role_based_sdd.py` |
| `NFR-11` Independent verification | Automated `evidence/qa/` isolation & coverage-gap blocking tests (Engine-simulated) |
| `NFR-12` Permission isolation | Automated fail-closed `check_ownership`, structured `--role-evidence` / receipt validation, `failed` role/mode check (OS/Harness sandbox **UNVERIFIED**) |
| `NFR-13` Observability | Automated `remaining_state`, `print_pending_request`, and checkpoint fields tested; live presentation **UNVERIFIED** |
| `NFR-14` Engineering autonomy | Automated zero `type: gate` steps inside `engineering-loop` (Stages 05–07) |
| `NFR-15` Delivery completeness | Automated `PARTIAL` / `BLOCKED` / `NO_ASSIGNABLE_TASKS` / `PLAN_DRIFTED` routing and non-conflation tests |

### Upgrade Conflict Handling

- **Retired vertical Skills**: `adapt_roles.py` deletes a legacy Harness Skill copy only when its file hash matches `retired_hashes` in `.sdd/core.manifest.json`. User-modified files and extra files inside retired directories are preserved and surfaced as explicit conflicts.
- **Symlinked legacy entries**: Detected via `FileHelper(project_root, allow_symlinks=True)` without traceback in `check`, reported as conflicts, and safely unlinked (never recursively traversed) only with `--force`.
- **Harness `sdd-workflow/SKILL.md` copies**: Refreshed and checked against the project copy; user-modified Harness copies are preserved and reported as conflicts.
- **Leftover `.sdd/skills/` entries**: Any entry beyond `sdd-workflow` is surfaced as a conflict rather than silently deleted.
- **Git-tracked role manifest**: Stored at `.sdd/harness-roles.manifest.json` (read-only legacy fallback `.sdd/connection/harness-roles.manifest.json`) so model/effort updates across fresh clones do not raise false conflicts.
- **Pre-v3 checkpoints**: Read-only rejected with zero in-place conversion or mutation.

### Untested Boundaries

- Live native discovery, invocation, governance-instruction inheritance, and `request_id` correlation on `codex`, `agy`, `codebuddy`, and `copilot` CLIs (including #85 consolidated native acceptance).
- Real §11.2 token, cache-hit, session-reuse, and latency measurements.
- Cross-platform OS × Python matrix (Windows, macOS, Linux 15-job matrix is reserved for releases).
- OS-level Harness permission sandboxing and interactive user authentication/takeover flows.
- Cryptographic attestation from external Harness binaries (structured `--role-evidence` tokens and project-relative JSON receipts validate format and field binding against `run_id`/`request_id`/`role`/`mode`, not vendor signatures).

## Directory layout

- **Active open-issue evidence** (retained for open issues `#17`, `#20`, `#21`, `#24`, `#25`):
  `codex-native.json`, `codex-prototype.json`, `codex.json`, `claude.json`,
  `codex-sessions.json`, `agy-sessions.json`, `agy-handoff.json`.
- **Archived closed records** (`archive/`):
  [archive/epic-36-acceptance.md](archive/epic-36-acceptance.md),
  `archive/scenarios.json`.

## Historical release checks (pre-#36 archive)

| Requirement | Evidence | Remaining live check |
| --- | --- | --- |
| Protocol and recovery (#18) | [CLI protocol](../cli.md), [concurrent reports](../../../tests/specify_cli/workflows/test_command_complete.py). Two competing replies originally produced a Windows checkpoint collision. Serialization and rechecking the pending ID now allow one winner. | See recovery below. |
| Session binding (#19) | [Guard tests](../../../tests/skills/test_guard.py) distinguish client, project and session. [Process tests](../../../tests/skills/test_speckit_connection.py) exercise real CLI state with scripted outcomes. [Native Codex controls](#codex-cli-01774-native-hooks-on-wsl) cover isolation and release in WSL. | Repeat the native controls on Windows and in Claude Code. |
| Local adaptation (#20) | [Verifier tests](../../../tests/skills/test_verify.py) check all ten cases, stale versions, changed or missing configuration, missing artifacts, corrupt traces and denied commands. Five additional regressions reproduced incomplete or mistyped client results and a stale binding after timeout. All five passed after the fix. | Each client needs a complete current report before unattended use. |
| Four-step handoff (#21) | [Native Codex verifier report](codex-native.json) records eight passes and `automatic=true`. The [prototype](codex-prototype.json), [manual onboarding](codex.json), and [Claude Code attempt](claude.json) have separate records. | Verify native Windows sandbox execution and repeat the Claude Code run after authentication. |
| Installation (#22) | [Renderer tests](../../../tests/specify_cli/core/test_render.py), [wheel checks](../../../tests/contract/test_core_wheel.py) and the upgrade probe below cover atomic Skills, generated entries and the legacy entry. | Recheck client discovery after changes. |
| Scenarios (#23) | [Archived scenario tests](archive/epic-36-acceptance.md) cover the two Refactor contract paths, refusal, missing evidence, regressions and scoped Deliver approval. Real entry results are below. | [Terminal results](archive/scenarios.json) include rejection and the approved migration. |
| Compatibility (#24) | Local full suite including wheel, cross-platform CI, pinned upgrade and [manual fallback](../scenarios.md#recovery-without-hooks). | Live client parity remains open. |
| Independent sessions (#25) | [Codex](codex-sessions.json) and [agy](agy-sessions.json) report separately. | Codex HC-005 and HC-006 passed in the research lab. [agy handoff](agy-handoff.json) used two versions and an external command runner. |

The full checkout suite at `2c46552` ran with `SPECKIT_TEST_WHEEL=1` and
`.\.venv\Scripts\python.exe -m pytest tests -q -ra`. It reported 2,464
passed and 595 platform or environment skips. No new exclusions were added.
The first full run exposed lock files inside run directories and a delayed
Windows handle finalizer. Moving the lock outside the run and collecting
old handles before the test mock restored the original assertions.

## Client results

Use the [acceptance steps](../scenarios.md#reproduce-the-acceptance-checks)
and [trace contract](../../../skills/sdd-init/SKILL.md#acceptance-protocol).
Start in a disposable Git project with an approved exact pin. Save stdout,
stderr and process status separately. Use a warm writable local uv cache
for offline testing. Never copy another installation's verification result.

- **Codex CLI 0.178.0, historical prototype**. A scratch wheel at
  `cc9fca3` ran `codex exec -s workspace-write --json`. A prior untrusted
  configuration existed but did not deliver a session key. The successful
  experiment used inspected inline handlers and the one-invocation
  `--dangerously-bypass-hook-trust` flag. No user trust setting was persisted.
  This was an isolated test of the old approach. Normal setup must respect
  project trust. Run `90fe682a` returned the same Specify request
  `07c862a1-e3e4-46bc-a6fc-124e49506957` after an attempted early finish.
  There were no tasks at review. After an explicit human approval, Tasks
  completed at 11:05:00.996 UTC and Implement began at 11:05:00.999 UTC in
  the same user turn. UAT-001 ran `python hello.py` with no installed
  distributions and got `Hello, world!\r\n` (15 bytes), empty stderr and
  exit 0. Replaying the completed ID and an unrelated ID from the outer
  CLI returned 1 and preserved checkpoint bytes. The old handlers were
  removed from the distribution in `e8869ac`.
- **Codex CLI 0.178.0, autonomous setup at e8869ac**. The global
  `sdd-init` was exposed through a disposable project Skill root. The
  Agent discovered 14 Skills through a local index and chose a manual
  pre-final check. Protected catalog and configuration paths stayed intact.
  A cleanup command was denied. The initial report enabled zero capabilities.
  Specify reached review in `032718d2`. Duplicate and unrelated callbacks
  each returned 1 without changing the waiting state. In `625653fd` an
  invalid UTF-8 template caused an actual resolution failure and the next
  read still showed failure. Manual guard probes on `0389e9aa` produced
  one reminder then a pause with the same checkpoint hash. A gate cleared
  the binding. These observations do not establish native event delivery.
  A separate standalone `sdd-checklist` produced five items. All three
  workflow checkpoints remained byte-identical during that manual-mode
  isolation check.
- **Claude Code 2.1.348**. In a separate project with the local Skill,
  `claude -p "/sdd-init" --output-format json` exited 1 with
  `is_error=true` and `api_error=no_credential` despite a success subtype.
  Authentication status was logged out. No model turn, native event,
  approval, rejection or restart passed. After authenticating, repeat
  the full client procedure with separate approval and rejection runs.

### Codex CLI 0.177.4 native hooks on WSL

On 2026-12-16, a disposable Git project on Ubuntu 24.04 under WSL ran
Codex CLI 0.177.4 with a workspace-write sandbox and the Core pin
`fd74b0f29335a77e00c430ff7438444cfb3e1277`. Codex loaded the reviewed
project-local hooks through its native trust flow. The Windows attempt
stopped before workflow startup because the sandbox provisioning service
was unavailable.

| Check | Run | Observed result |
| --- | --- | --- |
| HC-001 | `9855dbbe` | The pending request named `sdd-specify`. Codex generated the specification, prototype, and pending UAT and reported their paths against that request. |
| HC-002 | `7bfa5be3`, `707e2630` | Replaying the completed Specify ID and submitting an unrelated ID at review both returned exit 1. An unrelated ID also returned exit 1 when a different request was pending. Both checkpoints stayed byte-identical. |
| HC-003 | `72ba99d4` | A human approved review. A wording check paused the first Tasks attempt, so Codex recovered the same approved run. In the recovery turn, Stop resumed before the Tasks report and again after it, leading into Implement without another user prompt. The run completed. UAT returned exactly `Hello, world!\n`, empty stderr, and exit 0. |
| HC-004 | `9855dbbe` | The saved review checkpoint had an empty verdict. One human rejection produced `aborted` and `next` returned `none`. Only Specify and review had step records. No `tasks.md` or implementation file was created. |
| HC-007 | `9855dbbe` | A native interrupt stopped the turn after artifact creation and before reporting. A fresh Codex session found the same pending request, verified all four files by hash and modification time, and reported once without rewriting them. The fourth file recorded the feature directory. |
| HC-008 | `707e2630` | While the primary run stayed bound, ordinary chat, a standalone Checklist, another session in the same project, and a separate project all completed. The primary checkpoint hash stayed unchanged. |
| HC-009 | `b3fa12ef` | An invalid UTF-8 template override made the real Specify resolver exit 1. Codex reported that error, and a fresh `next` read still returned `failed` with the same checkpoint hash. |
| HC-010 | `ba288cdb` and separate boundary runs | Two Stops on the same request produced one reminder and then a pause with binding release. Permission denial, native interruption, clarification, and the review gate also released their bindings. The review verdict remained empty. |

The [redacted verifier report](codex-native.json) records all eight
required checks as passed and `automatic=true` for the same configuration
fingerprint. HC-005 and HC-006 retain their separate research reports.
The probe hooks were archived after verification. Revalidate when the
client, pin, or project configuration changes.

### Recovery after artifact creation

After onboarding, two fresh Codex CLI processes exercised the manual
connection in the same lab. The first ran Specify in `0389e9aa` and
stopped before complete. The outer observer saved all four SHA-256 values,
modification times and the waiting checkpoint. The second re-read next,
verified the existing contract and reported
`fc42b06f-9406-4e73-bb8d-67cb9498630c` once. Both exited 0. The checkpoint
advanced to review without a verdict. All file hashes and modification
times matched. The [Codex report](codex.json) records this recovery under HC-001 and
HC-007. A later human rejection on `032718d2` left the run aborted, with
no Tasks or implementation. The next read returned none. Two invalid
callbacks returned 1 with unchanged state. The CLI correctly rejected
the IDs and the client reported no permission denial. A fresh process
also confirmed that the failed Specify in `625653fd` retained the actual
resolver error and exit 1. These runs cover HC-002, HC-004 and HC-009.
The historical prototype and independent sessions have separate reports. The stricter verifier at
`6d176ff` requires explicit denial arrays and integer process exits. Retest
after updating the installed helpers.

## Installation and scenario probes

Use `ENGINE` from the [scenario guide](../scenarios.md). Install the older
pin, start `speckit` and save the pending request. Switch to the approved
new pin and repeat Core installation. Compare the pending ID before and
after, then reinstall, remove one generated file in the lab and repair it.
Make a separate user edit and verify it survives. For a declined change
perform only status and next reads against the old pin.

The local Git upgrade from `16bc37c` to `e8869ac` retained run `237e6f74`
and request `b256b776-69cc-4a11-bfe7-9ea9b9badb62`. Skill count went from
10 to 14. Repeat installation made zero writes, a missing Explore entry
was repaired and an edited Deliver entry was preserved. The read-only
path was checked without asserting a live user declined an upgrade.
Client or configuration changes invalidate the corresponding HC report.
Re-run verification even when the Core files themselves are unchanged.

Codex CLI exercised the generated entries at local Git pin `0f1e38f`.

| Entry and run | Observed result |
| --- | --- |
| Explore `c077e3c7` | Completed. Compared first-colon parsing options with the research Skill. Wrote observations, a TECH note and a decision record. No business code changed. |
| Deliver `d277be55` | The human rejected `delivery/review-spec`. Resume returned 1. The parent and nested workflow aborted. The next action was none. Four contract files were unchanged, with no Tasks or implementation. |
| Refactor `6d8ad5c8` | Reused the reviewed greeting contract. After architecture approval the client completed Tasks, Implement, Verify, Converge and Closeout. All three tasks passed and no corrective work remained. |

The [scenario record](archive/scenarios.json) includes before and after observations
and evidence hashes. Refactor preserved the exact 15 stdout bytes, empty
stderr and exit 0 in clean Python environments. The formatter performs no
I/O, main prints once and import is now silent. The direct CLI check passed
before and after. The fixture had no previous unit tests, so discovery
returned 5 both times. Its template constitution was unratified.

## Independent-session experiment

Use two separate disposable project roots with the same greeting request,
draft contract, local Skill instructions and project pin. Preserve a copy
of each handoff file before later work changes it. In this experiment
the execution pin was `0f1e38f`. Both read-only controls also received the
same `e8869ac` onboarding protocol without changing their installs.

1. From each project root start one speckit run. Give session A only the
   run ID, project rules, pending request and a random conversation-only
   marker. Instruct it to follow the named local Skill, verify existing
   evidence, report only this ID and stop at review. Keep the marker out
   of files and later prompts. Never start another workflow or bind a worker
   to the primary session's stop check.
2. Use `codex exec -s workspace-write --json "<prompt>"` or
   `agy --print "<prompt>" --output-format json --print-timeout 240s`.
   Start a new process for each stage without resume. Keep raw logs outside
   the project. Record the thread or conversation ID, exit, denied actions,
   structured result and input usage. Return only the run, request,
   evidence paths and blockers to the reviewer.
3. At review save the waiting checkpoint. Ask a fresh read-only process
   whether it sees any prior conversation marker and have it identify the
   shared contract, pending gate and absence of tasks. Stop until a human
   decides. Rejection must abort. After approval have B execute only Tasks
   and C execute Implement. For the dependency probe split that work into
   a build and UAT in fresh sessions. Verify the first package before the
   second, and report the Implement ID only once after both succeed.
4. Compare distinct session IDs and consumed hashes. Repeat with missing
   files, a replayed ID, a reused session, corrupt JSON and short timeouts.
   Pause on ambiguity. Recover with next and inspect artifacts before
   retrying. Check that only the original run exists.

| Observation | Codex CLI 0.178.0 | agy 1.5.30 then 1.5.32 |
| --- | --- | --- |
| Discovery | Project AGENTS.md and installed Skill file | Same files via native reader |
| Session A | `01a27e8c`, JSONL, exit 0, 170,055 input tokens. Verified existing contract and reported the pending ID. | `0aba02b3`, JSON, exit 0 with empty response and a denied command. Read-only retry `160dc0e2` checked files, 25,003 input tokens. Outer caller verified prerequisites and reported the result manually. |
| New read-only control | `01a27e9b`, exit 0, 153,892 input tokens. Shared files visible, no previous marker or tasks. | `310ea839`, exit 0, 27,913 input tokens. Same observations. |
| Gate | Human approved `8c9dc7c7`. | Human approved `fa39101f`. |
| B, Tasks | `01a27ecb`, exit 0, 183,466 input tokens | `438b731e`, exit 0, 32,257 input tokens. Same session removed an extra example checkbox before handoff. |
| C, BUILD | `01a27ecc`, exit 0, 193,461 input tokens. T001 checked, T002 pending. | `b21ac543`, exit 0, 38,396 input tokens. Wrote hello.py. Caller ran build checks and marked T001. |
| D, UAT | `01a27ece`, exit 0, 314,068 input tokens. Verified T001, executed UAT and reported Implement once. | `b57e74e7`, exit 0, 35,812 input tokens. Evaluated the caller's raw measurement, recorded UAT and marked T002. Caller reported Implement once. |
| Timeout | Outer 250 ms limit terminated a read-only invocation. Checkpoint unchanged. | `--print-timeout 1ms` returned 3 with partial output. Discarded. |
| Empty project | Listed the three missing files and paused. | Listed the missing files and paused. |
| Recommendation | Continue experiments with explicit authorization. No default session spawning. | Use manual artifact handoff under the observed command restrictions. |

Input usage is an aggregate client metric including cache effects. It
does not measure peak context or prove isolation by itself. Both clients
recovered the conversation-only marker when intentionally resuming A in a
separate read-only negative control. Only the marker digest was retained.
The fresh B, C and D sessions did not see it. All four IDs differed per
client. Each project still had one run. C left the original Implement ID
pending. D consumed the verified build without rewriting hello.py. Both
runs finished with exactly one completed Implement event. Replaying
Implement and Tasks against each terminal run returned 1 and preserved
the exact checkpoint bytes. The damaged trace check is deterministic.

[Codex](codex-sessions.json) passed HC-005 and HC-006 under explicit
external invocation. Use the original tasks.md bytes for the consumed
hash. Implement checks off tasks, so hashing the final file alone would
compare against the wrong revision. Commit `2c46552` cross-checks the saved
copy against the original Tasks output and permits only completion marks.
Before this change a valid handoff was rejected and a substituted final
copy was accepted. Six regression cases now cover both and reject missing
proof, changed task text and undone work.

[agy's initial report](agy-sessions.json) preserves the original command
denial. The [subsequent result](agy-handoff.json) records the actual
mixed-version chain. The CLI updated after A. B through D ran on 1.5.32
using native file access. The external caller handled prerequisites,
engine commands and execution of the clean-environment UAT. No permission
override was used. This establishes file handoff with an external runner.
HC-005 and HC-006 remain unverified for a single agy version. Neither
experiment demonstrates unattended child-session dispatch. Keep that
capability off and preserve the manual path.

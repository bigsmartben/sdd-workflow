# Workflow acceptance record

Windows 10.0.26200, PowerShell 7.7.0, Python 3.13.18, 2026-12-16.
Each row describes a specific build and project. No report here authorizes
automatic continuation on another installation. Raw transcripts, trust
settings, local paths and conversation markers remain outside Git.

## Release checks

| Requirement | Evidence | Remaining live check |
| --- | --- | --- |
| Protocol and recovery (#18) | [CLI protocol](../cli.md), [concurrent reports](../../../tests/specify_cli/workflows/test_command_complete.py). Two competing replies originally produced a Windows checkpoint collision. Serialization and rechecking the pending ID now allow one winner. | See recovery below. |
| Session binding (#19) | [Guard tests](../../../tests/skills/test_guard.py) distinguish client, project and session. [Process test](../../../tests/skills/test_speckit_connection.py) checks before and after reports, idle release, approval and rejection against real CLI state with scripted outcomes. | Native chat, permission, clarification, interruption and independent Skill controls on both clients. |
| Local adaptation (#20) | [Verifier tests](../../../tests/skills/test_verify.py) check all ten cases, stale versions, changed or missing configuration, missing artifacts, corrupt traces and denied commands. Five additional regressions reproduced incomplete or mistyped client results and a stale binding after timeout. All five passed after the fix. | Each client needs a complete current report before unattended use. |
| Four-step handoff (#21) | [Historical Codex report](codex-prototype.json), [Codex onboarding](codex.json), [Claude Code attempt](claude.json). See client results below. | Repeat automatic approval-to-implementation handoff on the final Codex connection. Claude Code remains blocked. |
| Installation (#22) | [Renderer tests](../../../tests/specify_cli/core/test_render.py), [wheel checks](../../../tests/contract/test_core_wheel.py) and the upgrade probe below cover atomic Skills, generated entries and the legacy entry. | Recheck client discovery after changes. |
| Scenarios (#23) | [Scenario tests](../../../tests/workflows/test_scenarios.py) cover the two Refactor contract paths, refusal, missing evidence, regressions and scoped Deliver approval. Real entry results are below. | [Terminal results](scenarios.json) include rejection and the approved migration. |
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
  workflow checkpoints remained byte-identical while the client used
  manual mode. Isolation during active native binding is still unverified.
- **Claude Code 2.1.348**. In a separate project with the local Skill,
  `claude -p "/sdd-init" --output-format json` exited 1 with
  `is_error=true` and `api_error=no_credential` despite a success subtype.
  Authentication status was logged out. No model turn, native event,
  approval, rejection or restart passed. After authenticating, repeat
  the full client procedure with separate approval and rejection runs.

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

The [scenario record](scenarios.json) includes before and after observations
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

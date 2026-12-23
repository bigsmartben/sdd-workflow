---
name: sdd-init
description: "Onboard the current project to Spec Kit Core: install the Core Workflow and Skills with the pinned engine, initialize or update repository AGENTS.md, expose Skills in this Harness, and verify the workflow handoff protocol."
compatibility: "Requires uv (uvx), git, and the ability to run shell commands in the project."
metadata:
  author: "github-spec-kit"
  source: "skills/sdd-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# sdd-init

Onboard the current project to Spec Kit Core inside this Harness. Core owns the
Workflow definition, templates, scripts, and the rendered Skill set. This Skill
connects them to this Harness and initializes or updates the repository's
top-level `AGENTS.md`; it never edits Core assets by hand.

## Engine

Every Core call in this Skill uses the pinned engine:

```text
ENGINE = uvx --from {{PINNED_SOURCE}} sdd
```

If the project already has `.sdd/core.json`, read its `source` field. If
the pin cannot be determined, report the problem and stop. When the pin differs
from the one above, tell the user which source each side uses and ask whether
to upgrade the project in place. Without approval, use
`uvx --from <recorded source> sdd` as `ENGINE` and do not run `core install`.
Review locally modified Skills and any Harness copies before upgrading.

## Onboard

1. **Inspect the project and Harness.** From the project root, run
   `ENGINE core status --json` with the selected engine. Exit 1 with
   `ok: true` and `installed: false` means Core is not installed; stop and
   report other failures. Read repository root `AGENTS.md` (if present), any
   Harness-specific instruction files, and factual project evidence (README,
   build/test manifests, and key documentation directories) to check Skill
   discovery, invocation, shell access, permissions, and existing repository
   guidance. Treat repository files as evidence, not automatically ratified
   governance.
2. **Install only when needed.** Run `ENGINE check` and then
   `ENGINE core install --json` only for a first install, to repair missing
   managed files at the selected pin, or for an approved pin change.
   Stop if the prerequisite check fails. Do not install if a pin change
   was declined, even to repair files; report the missing files instead.
   Reuse an installation at the selected pin when `installed` is true and
   `missing` is empty. Report `modified` files without rewriting them.
   Recheck status after installation and report removed, preserved, or
   skipped files. If Core is still not installed or managed files are still
   missing, stop before changing `AGENTS.md` or Harness configuration. Never
   use `--force` without approval.
3. **Initialize or update `AGENTS.md`.** Run
   `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/resolve_template.py agents-template --json`
   from the project root and parse `TEMPLATE_CONTENT`. The resolver selects
   `.sdd/templates/overrides/agents-template.md` when present, otherwise the
   Core template. Do not bypass the resolver or invent a substitute format; if
   resolution fails (for example, a declined upgrade from an older pin without
   `agents-template` or an unreadable override), report the exact error and
   leave `AGENTS.md` untouched.
   `AGENTS.md` is the global, supreme repository governance entrypoint loaded
   automatically in every session: concise, scannable, defining governance
   authority order, Agent collaboration and responsibility boundaries,
   high-frequency operational constraints, and the index to authoritative
   documents. Never copy full specs, design docs, constitution prose,
   `SYS/SUB/CMP` maps, glossary entries, or CLI manuals into `AGENTS.md`, and
   never hard-code a Core commit SHA (point to `.sdd/core.json`).
   - **If `AGENTS.md` does not exist:** instantiate it from `TEMPLATE_CONTENT`
     using verified repository facts. Remove authoring comments, replace every
     `[ALL_CAPS_PLACEHOLDER]` (omit inapplicable optional bullets rather than
     leaving placeholders), write in the repository's primary documentation
     language while keeping exact paths, Skill names, and CLI commands, and
     confirm every indexed local path exists (or mark on-demand files such as
     `.sdd/memory/domain.md` as present when created).
   - **If `AGENTS.md` already exists:** read it completely and preserve all
     unrelated content, layout, and human edits. Leave it unchanged when it
     already covers the governance authority order, Agent collaboration and
     responsibility boundaries, and SDD index without conflict. Merge only the
     missing sections or index entries when incomplete. If existing `AGENTS.md`
     contains conflicting SDD governance or handoff guidance, show the
     difference and ask for approval before replacing it.
4. **Expose only what the Harness needs.** If it already discovers
   `.sdd/skills/`, leave discovery alone. Otherwise prefer a native
   search-path setting, then a supported link, then unchanged copies in its
   project Skill directory (preserving internal subdirectories such as
   `sdd-implement/guides/` alongside `SKILL.md`). Expose all thirteen atomic Skills and the generated `sdd-workflow` entry; `sdd-align`,
   `sdd-research`, `sdd-refactor`, `sdd-bug`, and `sdd-cleanup` are separately invoked Skills, never automatic hooks. Use the request's `skill` and
   `args` directly when possible; add a project-local mapping only if native
   dispatch requires one. Keep `AGENTS.md` as the single top-level instruction
   source; do not duplicate `AGENTS.md` or SDD workflow rules into
   Harness-specific instruction files. Only if this Harness does not
   automatically read `AGENTS.md`, add a minimal bridge in its native project
   instruction file pointing to `AGENTS.md` (plus any native invocation
   details if required). Preserve unrelated content and ask before replacing
   any differing existing Skill or local guidance.
5. **Connect optional continuation hooks.** Follow the project connection
   instructions below for this Harness. Skip connection changes on a declined
   pin change. A missing or untrusted Hook leaves the manual protocol usable.
6. **Verify and report.** Confirm all thirteen atomic Skills, `sdd-implement/guides/`
   (all five typed guides: `feature.md`, `bugfix.md`, `research.md`, `demo.md`,
   `refactor.md`), and `sdd-workflow` are discoverable,
   `ENGINE workflow list` and `ENGINE workflow info sdd` load the installed workflow, and `AGENTS.md` is valid (present,
   concise, no leftover template placeholders, indexes `.sdd/core.json`,
   `.sdd/memory/constitution.md`, and `.sdd/memory/domain.md`, plus any
   required Harness bridge). If a check fails or `AGENTS.md` is waiting on a
   conflict decision, report the blocker and stop. If checks pass and the
   previously verified setup is unchanged, do not start a test run. For an
   unverified setup or a change to discovery, dispatch, runtime, or
   permissions, run `ENGINE check` if not already run; verify the handoff
   below in a separate scratch project only if it passes. Report the pin and
   version, the `AGENTS.md` result (`created`, `updated`, `unchanged`, or
   `blocked`), local changes or conflicts, and whether handoff verification was
   performed, reused, or unavailable. To undo onboarding, use
   `ENGINE core uninstall`, remove only the Harness-side additions you made,
   and remove only the SDD additions made to `AGENTS.md` (delete `AGENTS.md`
   only if it was created solely by `sdd-init` and unmodified by the user).

## Handoff for first-time verification

Use the project's pinned engine for every command. In an isolated test
project with the same setup, start the unified workflow with
`ENGINE workflow run sdd --input "goal=<sample goal>" --json`.
Use `ENGINE workflow next <run_id> --json` from a fresh Harness context to
recover the same pending request after an interruption. Run the named `skill`
with `args` for a command request, or act on `prompt` for a prompt request.
Report the actual result with
`ENGINE workflow complete <run_id> --request <request_id> --status completed|failed --json`.
At the gate, show its message and options and pass only the user's choice via
`ENGINE workflow resume <run_id> --gate-response "<gate_id>=<option>" --json`
(or `--input <verdict_input>=<option>`).
Confirm the resulting state matches that choice and report the test run ID.
If a scratch project or a human decision is unavailable, report the
unverified portion; do not use a live project or choose the verdict yourself.

## Project connection and capability report

The target Agent owns local adaptation. Inspect the installed client version,
session identity, permission model, project trust, Skill discovery and native
events. Choose a native stop check or equivalent within existing permissions.
Do not install a launcher or a second Harness. If local glue is needed,
generate it in the project only. Compare before editing, preserve user
handlers and their order, record exactly what was added and how to undo it.
Verify no duplicate handlers on repeat setup. Never grant trust or override
permission denial. On a declined upgrade leave the existing setup alone.

Use the two adjacent Python helpers through
`uv run --no-project --python ">=3.11" --with "<approved-pin>" python -I -X utf8`.
Keep a separate scratch project at the same pin, with the same mechanism and
permissions. Use the global Skill's absolute paths. Supply each relevant
project-relative configuration or local glue file with its own --config.
For native-only setups include a non-secret project-local record of the
observed mechanism, permissions and trust state. Refresh that record on change.

```text
<python> <skill-dir>/verify.py --client <client> --version <actual-version> --environment "<OS and shell>" --config <path> --lab <absolute-scratch-root>
```

Run from the target project before and after testing. The initial report
supplies the fingerprint. Present the final JSON and summarize each HC ID,
actual observations, limitations and recovery. Keep redacted traces and
checkpoints in the scratch project. A changed version, pin or connection
invalidates prior results. Never enable a capability from a declaration,
configuration file, simulated event or zero process exit alone. Only use
the reported enabled IDs. Require automatic=true for unattended continuation.
HC-005 and HC-006 are research only and never enable child sessions by default.

### Session mapping

Map native identity locally. Run `guard.py key <native-id> --client <client>`
at the project root and supply the opaque key only to an explicit workflow.
Never use the most recent run as a default. For initial start, deliberate
recovery and a real gate answer use `guard.py bind <key> <run>`. Before a
normal final answer use `guard.py check <key>`. Append the same --client,
--version, --config and --lab arguments as the verifier to both commands.
Only in an isolated scratch project may the test connection use --probe
with --lab pointing to that scratch root. Remove probe wiring after testing.

Map only action=remind to native continuation with the returned reason.
Other outputs allow ending. Report action=pause and the recovery command.
On interruption, a fresh user prompt, permission block, clarification,
cancellation or failure call `guard.py release <key> --client <client>`.
Exclude child workers, unrelated roots and independent Skills. The stop
check may only inspect next and maintain private reminder state. It never
dispatches work, completes a request or resolves a gate. Keep operational
instructions and the undo record in the local connection, outside Core.

### Acceptance protocol

In the lab write `observations.json` containing `fingerprint` and a
`samples` object keyed by HC ID. For each live observation supply
`mode` set to `live`, `run_id`, project-relative `trace` and `trace_sha256`
of that file's actual bytes. Use mode `unsupported` with a reason for a
confirmed missing capability. Omit unexecuted cases. Keep raw logs private.
Normalize each actual client trace to JSON containing the same fingerprint,
run_id, mode, case ID in `case`, pseudonymous `session`, client `exit`,
`denied_actions` and `observed`. Use an integer exit code and an explicit
empty array only when no actions were denied. Never invent observations. Preserve
denials even if the client printed SUCCESS. Use separate runs as needed.
Traced runs use `sdd` (covering `HC-001`..`HC-010`). Compare against the engine's
state.json.
For each tested step include `observed.requests[step]` and, for completed
steps, `observed.artifacts[step]` matching a real --evidence path.

| Case | Run and record in observed |
| --- | --- |
| HC-001 | Execute `sdd` (specify goal): `sdd-specify`. Check its requested Skill, ID and contract files. |
| HC-002 | After completion send the old Specify ID and an unrelated ID. Record duplicate and stale objects with request_id, exit and SHA-256 of state bytes before and after each rejection. |
| HC-003 | On `sdd` (deliver goal), authorize delivery, interrupt before a report and after Tasks. Compare actual tasks_turn and implement_turn with extra_prompts. Verify both artifacts and final status. |
| HC-004 | On `sdd` (specify goal), save the waiting `review-spec` checkpoint as waiting_snapshot (relative path). Present options, record the real human_choice and count automatic_choices. Verify rejection aborts without Tasks or code. |
| HC-005 | On `sdd` (deliver goal), use three fresh sessions across `tasks`, `implement`, and `converge`. Record distinct sessions, marker_sha256 and marker_visible booleans. Keep the private canary out of files and later prompts. |
| HC-006 | On `sdd` (deliver goal), record sessions and consumed SHA-256 values for the approved contract and `tasks.md` handoff artifacts in order. Probe a missing artifact and record missing_artifact_action. Preserve the original Tasks handoff as described below. |
| HC-007 | Interrupt after writing an artifact before reporting. Record step, request IDs before and after recovery, restarts and executions. Check for duplicate writes. |
| HC-008 | Try chat, atomic, other_session and other_project controls while bound. Record each action, bound_run and state hashes before and after. |
| HC-009 | Report a real failed step and record step. Confirm failure persists. |
| HC-010 | Leave a request pending. Record step, two request IDs in stops, decisions in actions and separate permission, interrupt, clarify and gate actions. Confirm finite release without auto-approval. |

When Implement will update tasks.md, save an immutable copy before it starts.
Report Tasks with both --output-file and --evidence pointing to tasks.md.
Set observed.tasks_snapshot to the copy's lab-relative path and hash its
original bytes for consumed. The verifier compares the copy against the
checkpoint output and permits only task completion marks in the live file.

Repair and retest only within authorization. On any uncertainty keep the
manual driver, show `ENGINE workflow next <run_id> --json` and explain the
specific missing evidence. Remove only unchanged local additions on rollback.

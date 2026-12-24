---
name: sdd-init
description: "Onboard the current project to Spec Kit Core: install Core assets (6 Roles, 14 Commands, 5 Guides, single sdd-workflow Skill), mechanically initialize or update repository AGENTS.md entry/index, configure Harness-native Roles and retire legacy vertical Skills, and verify Role discovery and workflow handoff."
compatibility: "Requires uv (uvx), git, and the ability to run shell commands in the project."
metadata:
  author: "github-spec-kit"
  source: "skills/sdd-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# sdd-init

Onboard the current project to Spec Kit Core inside this Harness. Core owns the
Workflow definition, contracts (including `.sdd/contracts/roles.json`), templates,
scripts, Harness-neutral Role definitions (`.sdd/roles/*.md`), Command modules and
Guides (`.sdd/commands/`), and the single runtime Skill (`.sdd/skills/sdd-workflow/`).
This Skill connects them to this Harness and performs **mechanical** initialization
or incremental maintenance of `AGENTS.md` entry/index sections; it never edits Core
assets by hand and never assumes Architect's content-governance authority.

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
Review locally modified files, legacy vertical Skill copies, and pre-upgrade
runs before upgrading.

## Onboard

1. **Inspect the project and Harness.** From the project root, run
   `ENGINE core status --json` with the selected engine. Exit 1 with
   `ok: true` and `installed: false` means Core is not installed; stop and
   report other failures. Read repository root `AGENTS.md` (if present), any
   Harness-specific instruction/agent directories, and factual project evidence
   (README, build/test manifests, and key documentation directories) to check
   Skill discovery, native subagent/Role discovery, shell access, permissions,
   and existing repository guidance. Treat repository files as evidence, not
   automatically ratified governance.
2. **Install Core only when needed.** Run `ENGINE check` and then
   `ENGINE core install --json` only for a first install, to repair missing
   managed files at the selected pin, or for an approved in-place upgrade.
   Stop if the prerequisite check fails. Do not install if a pin change
   was declined, even to repair files; report the missing files instead.
   Reuse an installation at the selected pin when `installed` is true and
   `missing` is empty. Report `modified`, `removed`, `preserved`,
   `stale_preserved`, `skipped`, `legacy_runs`, and `compatibility_issues`
   (pre-upgrade unfinished runs, incompatible legacy `.md` template overrides,
   or mixed legacy/JSON active directories block install before writes;
   completed pre-upgrade runs remain read-only and cannot be resumed; never
   convert, replay, or edit them).
   If Core is still not installed or managed files are still missing, stop
   before changing `AGENTS.md` or Harness configuration. Never use `--force`
   without explicit approval.
3. **Mechanically initialize or update `AGENTS.md` entry/index.** Run
   `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/resolve_template.py agents-template --json`
   from the project root and parse `TEMPLATE_CONTENT`. The resolver selects
   `.sdd/templates/overrides/agents-template.md` when present, otherwise the
   Core template. Do not bypass the resolver or invent a substitute format; if
   resolution fails, report the exact error and leave `AGENTS.md` untouched.
   `sdd-init` owns only mechanical entry/index setup (governance index paths,
   Role/Command registry pointers, and `.sdd/core.json` reference); authoritative
   product/system governance content belongs to `sdd-architect` (`speckit.architect`
   / `speckit.constitution`) after human approval. Never copy full specs, design
   docs, constitution prose, `SYS/SUB/CMP` maps, glossary entries, or CLI manuals
   into `AGENTS.md`, and never hard-code a Core commit SHA.
   - **If `AGENTS.md` does not exist:** instantiate it from `TEMPLATE_CONTENT`
     using verified repository facts. Remove authoring comments, replace every
     `[ALL_CAPS_PLACEHOLDER]` (omit inapplicable optional bullets), write in the
     repository's primary documentation language while keeping exact paths, Role
     names, operation IDs, and CLI commands, and confirm every indexed local path
     exists (marking on-demand files like `.sdd/memory/domain.md` accordingly).
   - **If `AGENTS.md` already exists:** read it completely and preserve all
     unrelated content, layout, and human/Architect edits. Leave it unchanged when
     it already covers the governance index, 6 native Roles, single `sdd-workflow`
     entry, and Core pointers without conflict. Merge only missing managed index
     entries when incomplete. If existing `AGENTS.md` has conflicting SDD
     guidance, show the exact difference and ask for approval before replacing it.
4. **Expose ONLY `sdd-workflow` Skill and configure the 6 native Roles.**
   - **Single runtime Skill**: Expose **only** `.sdd/skills/sdd-workflow/` to
     this Harness (via native search path, supported link, or unchanged copy).
     Do **not** expose any retired vertical Skill listed under
     `retired_vertical_skills` in `.sdd/contracts/roles.json`.
   - **Native Roles from `.sdd/contracts/roles.json`**: Run the bundled helper
     `<python> <skill-dir>/adapt_roles.py apply --harness <codex|agy|codebuddy|copilot>`
     (using `uv run --no-project --python ">=3.11" --with "<approved-pin>" python -I -X utf8`)
     to generate or refresh project-level native Role configurations idempotently
     (tracked in git-friendly `.sdd/harness-roles.manifest.json`), sync any
     Harness-side `sdd-workflow/SKILL.md` copy against `.sdd/skills/sdd-workflow/SKILL.md`,
     and safely retire only hash-verified unmodified copies of retired vertical Skills
     across all applicable Harness skill directories (preserving user edits, extra files,
     and symlinks as conflicts):
     - **Codex**: `.codex/agents/sdd-*.toml` (model and optional supported `model_reasoning_effort`; checks `.codex/skills` and `.agents/skills`)
     - **AGY**: `.agents/agents/sdd-*.md` (optional coarse model tier only: `inherit`, `pro`, `flash`, `flash_lite` — raw model IDs are rejected because AGY CLI silently drops invalid tiers; NEVER fabricate unsupported reasoning effort fields; emits a warning if `--effort` is passed)
     - **CodeBuddy**: `.codebuddy/agents/sdd-*.md` (optional model / effort)
     - **GitHub Copilot CLI**: `.github/agents/sdd-*.md` (optional model / `reasoning-effort`, `include-custom-instructions: true`, and `user-invocable: true` — retired `infer:` and unsupported `reasoningEffort:` are never emitted; checks `.github/skills` and `.agents/skills`)
   - Pass per-role overrides with repeatable `--role-model <role>=<model>` and
     `--role-effort <role>=<effort>` when supported by this Harness; never silently
     downgrade critical capability.
   - Every native Role file keeps ONLY identity, boundaries, and the operation
     index pointing to `.sdd/roles/<role>.md` and `.sdd/commands/<cmd>.md`
     (never concatenating Command or Guide bodies).
   - **Preserve user assets & report conflicts**: Never delete or overwrite
     user-modified managed files, custom YAML workflows, custom Skills, or custom
     Roles. If `adapt_roles.py` reports `conflicts` (including modified retired
     Skill copies, symlinks, extra files, stale `.sdd/skills/` entries, or
     user-edited Harness `sdd-workflow` copies), stop, show exact paths, and
     require explicit user resolution before claiming upgrade completion.
   - Keep `AGENTS.md` as the single top-level instruction source; add a minimal
     Harness bridge pointing to `AGENTS.md` only if this Harness does not
     automatically inherit `AGENTS.md`.
5. **Connect optional continuation hooks.** Follow the project connection
   instructions below for this Harness. Skip connection changes on a declined
   pin change. A missing or untrusted Hook leaves the manual protocol usable.
6. **Verify and report.**
   - Run `<python> <skill-dir>/adapt_roles.py check --harness <harness>` and
     confirm all native Roles declared in `.sdd/contracts/roles.json`, all Command
     modules under `.sdd/commands/`, all Implement Guides declared in `roles.json`,
     and strictly the single up-to-date Skill `sdd-workflow` are present with zero
     retired vertical Skills remaining.
   - Confirm `ENGINE workflow list` and `ENGINE workflow info sdd` load the
     installed workflow and `AGENTS.md` is valid (no leftover placeholders,
     indexes `.sdd/core.json`, `.sdd/contracts/roles.json`,
     `.sdd/memory/constitution.md`, and `.sdd/memory/domain.md`).
   - Confirm native Role discovery, named invocation, and `AGENTS.md` inheritance
     in this Harness. If native Role loading requires a client restart or native
     Role invocation is unavailable, report the concrete blocker and stop —
     **never** self-report success or fall back to retired vertical Skills.
   - Confirm repeat onboarding is idempotent (zero duplicate Role or hook
     registrations).
   - For an unverified setup or a change to discovery, dispatch, runtime, or
     permissions, run `ENGINE check` and verify the handoff below in a separate
     scratch project. Report the pin and version, `AGENTS.md` status (`created`,
     `updated`, `unchanged`, or `blocked`), native Role check results, conflicts,
     `legacy_runs`, and whether handoff verification was performed, reused, or
     unavailable. To undo onboarding, run `ENGINE core uninstall`, remove only
     unchanged Harness-side Role/Skill/hook additions made by `sdd-init`, and
     remove only `sdd-init` additions to `AGENTS.md` (delete `AGENTS.md` only if
     created solely by `sdd-init` and unmodified by the user).

## Handoff for first-time verification

Use the project's pinned engine for every command. In an isolated test
project with the same setup, start the unified workflow with
`ENGINE workflow run sdd --input "goal=<sample goal>" --json`.
Use `ENGINE workflow next <run_id> --json` from a fresh Harness context to
recover the same pending request after an interruption. For a `command` request,
invoke the mapped native `role` (`sdd-analyst`, `sdd-architect`, `sdd-planner`,
`sdd-implement`, `sdd-qa`, or `sdd-cleanup`) passing `operation`, `mode`, and
`args`. For a `prompt` request, follow the resolved `prompt`.
Report the actual result with
`ENGINE workflow complete <run_id> --request <request_id> --status completed|failed --role <invoked_role> [--mode <invoked_mode>] --role-evidence "<harness-invocation-ref>" --json`.
At a gate, show its message and options and pass only the user's real choice via
`ENGINE workflow resume <run_id> --gate-response "<gate_id>=<option>" [--gate-source "<provenance>"] --json`
(supplying `--gate-source` whenever `require_provenance` is true; never synthesize
an option code from natural-language feedback or combine mandatory gates).
Confirm the resulting state matches that choice and report the test run ID.
If a scratch project or human decision is unavailable, report the unverified
portion; do not use a live project or choose the verdict yourself.

## Project connection and capability report

The target Agent owns local adaptation. Inspect the installed client version,
session identity, permission model, project trust, Skill/Role discovery and native
events. Choose a native stop check or equivalent within existing permissions.
Do not install a launcher or a second Harness. If local glue is needed,
generate it in the project only. Compare before editing, preserve user
handlers and their order, record exactly what was added and how to undo it.
Verify no duplicate handlers on repeat setup. Never grant trust or override
permission denial. On a declined upgrade leave the existing setup alone.

Use the adjacent Python helpers through
`uv run --no-project --python ">=3.11" --with "<approved-pin>" python -I -X utf8`.
Keep a separate scratch project at the same pin, with the same mechanism and
permissions. Use the global Skill's absolute paths. Supply each relevant
project-relative configuration or local glue file with its own `--config`.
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
the reported enabled IDs. Require `automatic=true` for unattended continuation.
HC-005 and HC-006 verify context isolation (including QA isolation from Analyst
and Implementer) and artifact handoff order.

### Session mapping

Map native identity locally. Run `guard.py key <native-id> --client <client>`
at the project root and supply the opaque key only to an explicit workflow.
Never use the most recent run as a default. For initial start, deliberate
recovery and a real gate answer use `guard.py bind <key> <run>`. Before a
normal final answer use `guard.py check <key>`. Append the same `--client`,
`--version`, `--config` and `--lab` arguments as the verifier to both commands.
Only in an isolated scratch project may the test connection use `--probe`
with `--lab` pointing to that scratch root. Remove probe wiring after testing.

Map only `action=remind` to native continuation with the returned reason.
Other outputs allow ending. Report `action=pause` and the recovery command.
On interruption, a fresh user prompt, permission block, clarification,
cancellation or failure call `guard.py release <key> --client <client>`.
Exclude child workers, unrelated roots and independent invocations. The stop
check may only inspect `next` and maintain private reminder state. It never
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
`state.json`.
For each tested step include `observed.requests[step]`, `observed.roles[step]`
(the actual invoked native Role), and for completed steps `observed.artifacts[step]`
matching a real `--evidence` path.

| Case | Run and record in observed |
| --- | --- |
| HC-001 | Execute `sdd` (specify goal): `sdd-analyst` via `speckit.specify`. Check requested `operation`, `role`, ID, and contract files. |
| HC-002 | After completion send the old Specify ID and an unrelated ID. Record `duplicate` and `stale` objects with `request_id`, `exit`, and SHA-256 of state bytes before and after each rejection. |
| HC-003 | On `sdd` (deliver goal), authorize delivery (`authorize-delivery`), run Planner (`sdd-planner` / `speckit.tasks`) and Implementer (`sdd-implement` / `speckit.implement`) in one uninterrupted user turn. Verify both artifacts, `tasks_turn == implement_turn`, `extra_prompts == 0`, and final status. |
| HC-004 | On `sdd` (specify goal), save the waiting `review-prototype` (or `review-spec-summary`) checkpoint as `waiting_snapshot` (relative path). Present options, record real `human_choice` and `automatic_choices == 0`. Verify rejection aborts without Tasks or code. |
| HC-005 | On `sdd` (deliver goal), use three distinct sessions across `tasks` (`sdd-planner`), `implement` (`sdd-implement`), and `converge` (`sdd-qa`). Record distinct sessions, `marker_sha256`, and `marker_visible == [True, False, False]` proving QA context isolation. |
| HC-006 | On `sdd` (deliver goal), record sessions and consumed SHA-256 values for the approved contract and `tasks.json` handoff artifacts in order. Probe a missing artifact and record `missing_artifact_action`. Preserve the original Tasks handoff as described below. |
| HC-007 | Interrupt after writing an artifact before reporting. Record `step`, request IDs `before` and `after` recovery, `restarts`, and `executions == 1`. Check for zero duplicate writes. |
| HC-008 | Try `chat`, `atomic`, `other_session`, and `other_project` controls while bound. Record each action, `bound_run`, and state hashes before and after. |
| HC-009 | Report a real failed step and record `step`. Confirm failure persists. |
| HC-010 | Leave a request pending. Record `step`, two request IDs in `stops`, decisions in `actions`, and separate `permission`, `interrupt`, `clarify`, and `gate` actions. Confirm finite release without auto-approval. |

When Implementer will update `tasks.json`, save an immutable copy before it starts.
Report Tasks with both `--output-file` and `--evidence` pointing to `tasks.json`.
Set `observed.tasks_snapshot` to the copy's lab-relative path and hash its
original bytes for `consumed`. The verifier compares the copy against the
checkpoint output and permits only task completion status and verified evidence
updates in the live file.

Repair and retest only within authorization. On any uncertainty keep the
manual driver, show `ENGINE workflow next <run_id> --json` and explain the
specific missing evidence. Remove only unchanged local additions on rollback.

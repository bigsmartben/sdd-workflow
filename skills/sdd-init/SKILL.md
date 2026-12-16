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
   project Skill directory. Expose all ten atomic Skills and every generated `sdd-wf-*` entry; `sdd-align` and
   `sdd-research` are separately invoked Skills, never automatic hooks. Use the request's `skill` and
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
6. **Verify and report.** Confirm all ten atomic Skills and all generated entries are discoverable,
   `ENGINE workflow list` and `ENGINE workflow info <id>` load each installed workflow, and `AGENTS.md` is valid (present,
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
project with the same setup, start with
`ENGINE workflow run speckit --input spec="<sample feature>" --json`.
Use `ENGINE workflow next <run_id> --json` from a fresh Harness context to
recover the same pending request after an interruption. Run the named `skill`
with `args` for a command request, or act on `prompt` for a prompt request.
Report the actual result with
`ENGINE workflow complete <run_id> --request <request_id> --status completed|failed --json`.
At the gate, show its message and options and pass only the user's choice via
`ENGINE workflow resume <run_id> --input <verdict_input>=<option> --json`.
Confirm the resulting state matches that choice and report the test run ID.
If a scratch project or a human decision is unavailable, report the
unverified portion; do not use a live project or choose the verdict yourself.


## Project connection

For Codex CLI use host `codex`, for Claude Code use `claude`. Work at the
trusted project root. Inspect existing project and user hooks first. Never
override policy, auto-trust a hook or duplicate an equivalent inline handler.
Use the reviewed pin from this Skill and its adjacent `connect.py` and
`guard.py`. Run the following with real arguments, quoting paths as data.

```text
uv run --no-project --python ">=3.11" --with "<pin>" python -I -X utf8 "<skill-dir>/connect.py" <host> check "<pin>"
```

For a new or approved changed connection replace `check` with `install`,
then repeat `check`. It merges only SDD entries in `.codex/hooks.json` or
`.claude/settings.local.json`. Keep `.sdd/connection/` private and ignored.
Review conflicts with the user. Reload and ask the user to review/trust
the commands in `/hooks`. Check registration and a real Stop in a scratch
project. A configuration check alone cannot verify trust or event delivery.
When disabled, unsupported, untrusted or failing, report the limitation
and use the manual next loop. To disconnect, run `remove` before uninstall.
Keep shared connection files while another client uses them.

---
name: sdd-init
description: "Onboard the current project to Spec Kit Core: install the Core Workflow and Skills with the pinned engine, expose them in this Harness, and verify the workflow handoff protocol."
compatibility: "Requires uv (uvx), git, and the ability to run shell commands in the project."
metadata:
  author: "github-spec-kit"
  source: "skills/sdd-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# sdd-init

Onboard the current project to Spec Kit Core inside this Harness. Core owns the
Workflow definition, templates, scripts, and the rendered Skill set. This Skill
only connects them to this Harness; it never edits Core assets by hand.

## Engine

Every Core call in this Skill uses the pinned engine:

```text
ENGINE = uvx --from {{PINNED_SOURCE}} speckit
```

If the project already has `.specify/core.json`, read its `source` field. If
the pin cannot be determined, report the problem and stop. When the pin differs
from the one above, tell the user which version each side uses and ask whether
to upgrade the project. Without approval, use the project's recorded source
as `ENGINE` and keep its existing runtime
requirements; do not run `core install`. Before upgrading a legacy project,
review modified Skills and any Harness copies that still call the old scripts.
Ask how to migrate those customizations before removing their dependencies.
Before upgrading from `speckit-` Skill names, finish active runs with their
existing engine: pending requests retain their original Skill names. Review
preserved or untracked project Skills and any old global or Harness-side
copies separately; Core does not remove those copies.

## Onboard

1. **Inspect the project and Harness.** From the project root, run
   `ENGINE core status --json` with the selected engine. Exit 1 with
   `ok: true` and `installed: false` means Core is not installed; stop and
   report other failures. Read existing agent instructions and use the
   Harness's native configuration to check Skill discovery, invocation,
   shell access, and permissions.
2. **Install only when needed.** Run `ENGINE check` and then
   `ENGINE core install --json` only for a first install, to repair missing
   managed files at the selected pin, or for an approved pin change.
   Stop if the prerequisite check fails. Do not install if a pin change
   was declined, even to repair files; report the missing files instead.
   Reuse an installation at the selected pin when `installed` is true and
   `missing` is empty. Report `modified` files without rewriting them.
   Recheck status after installation and report removed, preserved, or
   skipped files. If Core is still not installed or managed files are still
   missing, stop before changing Harness configuration. Never use `--force`
   without approval.
3. **Expose only what the Harness needs.** If it already discovers
   `.specify/skills/`, leave discovery alone. Otherwise prefer a native
   search-path setting, then a supported link, then unchanged copies in its
   project Skill directory. Expose all nine Skills; `sdd-align` is
   explicitly invoked only, never a hook. Use the request's `skill` and
   `args` directly when possible; add a project-local mapping only if native
   dispatch requires one. If persistent instructions are needed, add a
   short reference to the handoff guide in `docs/workflows/cli.md` at the
   pinned source, plus any native invocation details. Keep these additions
   in the project's Harness configuration. Preserve unrelated content and
   ask before replacing any differing existing Skill or local guidance.
4. **Verify and report.** Confirm all nine Skills are discoverable and
   `ENGINE workflow info speckit` loads. If either check fails, report the
   blocker and stop. If both pass and the previously verified setup is
   unchanged, do not start a test run. For an unverified setup or a change to
   discovery, dispatch, runtime, or permissions, run `ENGINE check` if not
   already run; verify the handoff below in a separate scratch project only
   if it passes. Report the pin and version, local changes or conflicts, and
   whether handoff verification was performed, reused, or unavailable. To
   undo onboarding, use `ENGINE core uninstall` and remove only the
   Harness-side additions you made.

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

---
name: speckit-init
description: "Onboard the current project to Spec Kit Core: install the Core Workflow and Skills with the pinned engine, expose them in this Harness, and verify the workflow handoff protocol."
compatibility: "Requires uv (uvx), git, and the ability to run shell commands in the project."
metadata:
  author: "github-spec-kit"
  source: "skills/speckit-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# speckit-init

Onboard the current project to Spec Kit Core inside this Harness. Core owns the
Workflow definition, templates, scripts, and the rendered Skill set. This Skill
only connects them to this Harness; it never edits Core assets by hand.

## Engine

Every Core call in this Skill uses the pinned engine:

```text
ENGINE = uvx --from {{PINNED_SOURCE}} speckit
```

If the project already has `.specify/core.json`, read its `source` field. When
it differs from the pinned source above, tell the user which version each side
uses and ask whether to upgrade the project. Without approval, use the
project's recorded source as `ENGINE` and keep its existing runtime
requirements; do not run `core install`. Before upgrading a legacy project,
review modified Skills and any Harness copies that still call the old scripts.
Ask how to migrate those customizations before removing their dependencies.

## Onboard

1. **Check the project and Harness.** Read existing agent instructions and
   confirm native project Skill discovery, invocation, shell access, and
   permissions from the Harness's own configuration or documentation.
   Run `ENGINE check` from the project root. Stop if it fails. Core Skills
   use Python through `uv`, independently of the host project environment.
2. **Install Core in the project root** unless a pin change was declined.
   Only `ENGINE core install --json` materializes the managed files and
   all nine Skills in `.specify/skills/`. Report removed legacy scripts and
   any preserved or skipped files; never use `--force` without approval.
3. **Expose only what the Harness needs.** If it already discovers
   `.specify/skills/`, leave discovery alone. Otherwise prefer a native
   search-path setting, then a supported link, then unchanged copies in its
   project Skill directory. Expose all nine Skills; `speckit-align` is
   explicitly invoked only, never a hook. Use the request's `skill` and
   `args` directly when possible; add a project-local mapping only if native
   dispatch requires one. If persistent instructions are needed, add a
   short reference to the handoff guide in `docs/workflows/cli.md` at the
   pinned source, plus any native invocation details. Keep these additions
   in the project's Harness configuration. Preserve unrelated content and
   ask before replacing any differing existing Skill or local guidance.
4. **Verify and report.** Confirm all nine Skills are discoverable,
   `ENGINE core status --json` reports an installed Core with no missing
   files, and `ENGINE workflow info speckit` loads. For a new or changed
   discovery, dispatch, runtime, or permissions setup not already verified, also
   exercise the handoff below in a separate scratch project. Do not start a
   test run for a previously verified, unchanged setup. Report the pin and
   version, local changes or conflicts, and whether the handoff was verified,
   reused, or could not be verified. To undo onboarding, use
   `ENGINE core uninstall` and remove only the Harness-side additions you made.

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

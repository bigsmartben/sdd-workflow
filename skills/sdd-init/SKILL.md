---
name: sdd-init
description: "Onboard the current project to SDD Workflow Core: install pinned Core assets (5 Roles, 9 Commands, 5 Guides, and the shared .agents/skills/sdd-workflow/SKILL.md entry), bind native Role models, maintain the mechanical AGENTS.md index, and optionally configure continuation hooks."
compatibility: "Requires uv (uvx), git, and shell command execution."
metadata:
  author: "sdd-workflow"
  source: "skills/sdd-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# sdd-init

## Goal

Initialize or refresh SDD Workflow Core in the target project so compatible Harnesses share the single project Skill `.agents/skills/sdd-workflow/SKILL.md` alongside `.sdd/` Core assets (`.sdd/contracts/roles.json`, `.sdd/governance.json` seed, `.sdd/roles/*.md`, `.sdd/commands/*.md`, and 5 Implement Guides) and a valid mechanical `AGENTS.md` index.

## What

1. **Inspect & pin**: Read `.sdd/core.json` (if present) and ask before changing an existing pin. Check status via `ENGINE core status --json` using:

   ```text
   ENGINE = uvx --from {{PINNED_SOURCE}} sdd
   ```

2. **Install Core when needed**: Run `ENGINE check` and `ENGINE core install --json` for a first install, missing managed files at the same pin, or an approved upgrade. Stop and report conflicts or preflight compatibility errors (for example, an unmanaged or locally modified `.agents/skills/sdd-workflow/SKILL.md`, unfinished legacy runs, incompatible `.md` overrides, or mixed legacy/JSON directories) without passing `--force`.
3. **Maintain `AGENTS.md` index**: Resolve `agents-template` via `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/resolve_template.py agents-template --json`. Run `ENGINE core sync-index --json` to create or refresh only marked static pointers. Report `review_lines` for maintainers to compare with `.sdd/governance.json`. Preserve project prose and legacy summaries. A seed is unratified. If approval history exists and the charter is missing, restore the approved file and verify its decisions before retrying. Never hard-code commit SHAs or copy specs or governance JSON.
4. **Bind this Harness**: Use the bundled helper from the project root with the approved pin. CLIENT is the active `codex`, `agy`, or `copilot`. Resolve SCRIPT to this Skill's sibling `instances.py`.

   ```text
   uv run --no-project --python ">=3.11" --with "{{PINNED_SOURCE}}" python -I -X utf8 SCRIPT ACTION --client CLIENT
   ```

   - `discover` returns the installed requirements, current choices and local capabilities. Codex uses its visible model cache, agy groups `agy models` by effort suffix. For Copilot, or incomplete discovery, inspect the active model picker and supply `--inventory -` with JSON on stdin for each action, e.g. `{"model-id":["high","xhigh"]}`. Use observed IDs and supported levels only. A legacy contract lacking model tiers keeps logical handoff until an approved upgrade. For agy use the ID stem before the effort suffix.
   - Recommend the newest available flagship, standard and fast choices from the local descriptions and picker. Identify uncertain classifications. Present one editable proposal including any capability gaps. Fast is optional while unused. Reuse unchanged verified choices. Obtain one confirmation for new or changed mappings and any explicit exceptions.
   - Preview with `plan --tier flagship=ID --tier standard=ID [--tier fast=ID]`. Resolve unsupported levels with the user via a different mapping or explicit `--effort ROLE=LEVEL`. Run `apply` with exactly the confirmed arguments, then `check` without selections. Refresh only this client's instances on model or contract changes.
5. **Optional continuation hook**: Project initialization and hook activation are independent; workflows run normally through `.agents/skills/sdd-workflow/SKILL.md` when hooks are disabled or unsupported. Only when the user requests local stop-check continuation, use bundled `guard.py` and `verify.py` (`--client`, `--version`, `--config`, `--lab`).
   - The Harness owns native events and session identity. On reopen or fresh user input, keep historical bindings out of `check` until intent is known. Release stale bindings before checking Stop for ordinary input. Bind only an explicit start or recovery to its confirmed Run. Preserve the binding and reminder count during internal continuation.
   - Release only the affected session on interruption, cancellation, or session end. If intent or event ordering is unreliable, disable automatic continuation and explain manual recovery via `ENGINE workflow next <run_id> --json`.

## What NOT

- Keep one shared Skill. Never guess an unavailable model, silently reduce effort, or edit another client’s instances.
- Never expose retired vertical Skills (`retired_vertical_skills` in `.sdd/contracts/roles.json`) or overwrite user-modified files and custom workflows without explicit confirmation.
- Never auto-approve human gates, dispatch Roles from hooks, replay pre-v4 checkpoints, or pass retired `--gate-source` / `--role-evidence` flags.
- Never infer permission to continue from a saved binding, reused session ID, or pending request alone.

## How to Verify

- Confirm `ENGINE core status --json` reports `installed: true` with no missing entry Skill, `.agents/skills/sdd-workflow/SKILL.md` exists without conflict, and all 5 logical Roles (`.sdd/roles/*.md`), 9 Commands (`.sdd/commands/*.md`), and 5 Guides are present.
- Confirm `ENGINE workflow list` and `ENGINE workflow info sdd` succeed, and `AGENTS.md` indexes `.sdd/core.json`, `.sdd/contracts/roles.json`, and `.sdd/governance.json` with no unresolved placeholders.
- Before enabling continuation, require `automatic=true` from `verify.py` for the actual configuration. In an isolated scratch project, capture HC-010 normal interruption and an exit without cleanup. Leave the stale binding in place for new chat and same-session reopen. Verify ordinary input proceeds without reminders or work, parallel sessions stay intact, and explicit recovery returns the same pending request. Record the normalized `observed.lifecycle` snapshots checked by `check_interruption` in `verify.py`.
- Verify all five named instances are discoverable by the client and report any unverified model or isolation behavior. Verify agy inherits the saved selection via `agy --agent ROLE --model MODEL_ID --effort LEVEL`. A file check alone verifies configuration only.
- Report base onboarding independently. To undo, run `remove` for each connected client before `ENGINE core uninstall` plus reverting only unchanged `sdd-init` index additions.

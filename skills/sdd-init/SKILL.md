---
name: sdd-init
description: "Onboard the current project to SDD Workflow Core: install pinned Core assets (5 Roles, 9 Commands, 5 Guides, and the shared .agents/skills/sdd-workflow/SKILL.md entry), maintain the mechanical AGENTS.md index, and optionally configure continuation hooks."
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
3. **Maintain `AGENTS.md` index**: Resolve `agents-template` via `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/resolve_template.py agents-template --json`. Create a concise `AGENTS.md` if absent, or merge only missing mechanical index pointers while preserving human and `sdd-architect` content. Never hard-code commit SHAs or copy specs or governance JSON.
4. **Optional continuation hook**: Project initialization and hook activation are independent; workflows run normally through `.agents/skills/sdd-workflow/SKILL.md` when hooks are disabled or unsupported. Only when the user requests local stop-check continuation, use bundled `guard.py` and `verify.py` (`--client`, `--version`, `--config`, `--lab`).

## What NOT

- Never generate CLI-specific Skill copies, per-Harness Role or Agent config files, host takeover declarations, or role execution-mode settings.
- Never expose retired vertical Skills (`retired_vertical_skills` in `.sdd/contracts/roles.json`) or overwrite user-modified files and custom workflows without explicit confirmation.
- Never auto-approve human gates, dispatch Roles from hooks, replay pre-v4 checkpoints, or pass retired `--gate-source` / `--role-evidence` flags.

## How to Verify

- Confirm `ENGINE core status --json` reports `installed: true` with no missing entry Skill, `.agents/skills/sdd-workflow/SKILL.md` exists without conflict, and all 5 logical Roles (`.sdd/roles/*.md`), 9 Commands (`.sdd/commands/*.md`), and 5 Guides are present.
- Confirm `ENGINE workflow list` and `ENGINE workflow info sdd` succeed, and `AGENTS.md` indexes `.sdd/core.json`, `.sdd/contracts/roles.json`, and `.sdd/governance.json` with no unresolved placeholders.
- When optional continuation hooks are enabled for a new or changed setup, verify them in an isolated scratch project with `verify.py`; otherwise report base onboarding ready without requiring hook setup. Undo onboarding via `ENGINE core uninstall` plus reverting only unchanged `sdd-init` index additions.

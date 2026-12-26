---
name: sdd-init
description: "Onboard the current project to SDD Workflow Core: install Core assets (5 Roles, 9 Commands, 5 Guides, single sdd-workflow Skill), mechanically maintain AGENTS.md index, configure Harness-native Roles, retire legacy Skills/Roles, and verify handoff."
compatibility: "Requires uv (uvx), git, and shell command execution."
metadata:
  author: "sdd-workflow"
  source: "skills/sdd-init/SKILL.md"
  pinned-source: "{{PINNED_SOURCE}}"
---

# sdd-init

## Goal

Connect SDD Workflow Core to the active Harness without editing Core assets by hand: install pinned Core assets (`.sdd/contracts/roles.json`, `.sdd/governance.json` seed, `.sdd/roles/*.md`, `.sdd/commands/*.md`, 5 Guides, sole runtime Skill `sdd-workflow`), maintain the mechanical `AGENTS.md` index, and configure native Harness Roles.

## What

1. **Inspect & pin**: Read `.sdd/core.json` (if present); ask before changing pins. Run `ENGINE core status --json` using:

   ```text
   ENGINE = uvx --from {{PINNED_SOURCE}} sdd
   ```

2. **Install Core when needed**: Run `ENGINE check` and `ENGINE core install --json` for first install, missing files at the same pin, or approved upgrade. Stop on compatibility issues (unfinished legacy runs, incompatible `.md` overrides, or mixed legacy/JSON directories) without `--force`.
3. **Maintain `AGENTS.md` index**: Resolve `agents-template` via `uv run --no-project --python ">=3.11" python -X utf8 .sdd/scripts/python/resolve_template.py agents-template --json`. Create concise `AGENTS.md` if absent, or merge only missing mechanical index pointers while preserving human/`sdd-architect` content. Never hard-code commit SHAs or copy specs/governance JSON.
4. **Expose sole `sdd-workflow` Skill & 5 native Roles**: Ensure `.sdd/skills/sdd-workflow/SKILL.md` is copied into the active Harness skill directory (e.g. `.codex/skills/sdd-workflow/SKILL.md`) when absent, then run `adapt_roles.py apply --harness <codex|agy|codebuddy|copilot>` via `uv run --no-project --python ">=3.11" --with "<approved-pin>" python -I -X utf8` to generate/refresh the 5 native Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`, `sdd-qa`), sync `sdd-workflow/SKILL.md`, and retire unmodified legacy Skills and Roles (including `sdd-cleanup`). Report any `conflicts` for explicit user resolution.
   - **Codex**: `.codex/agents/sdd-*.toml` (optional model / `model_reasoning_effort`).
   - **AGY**: `.agents/agents/sdd-*.md` (coarse tier only: `inherit | pro | flash | flash_lite`; no reasoning effort field).
   - **CodeBuddy**: `.codebuddy/agents/sdd-*.md` (optional model / `effort`).
   - **GitHub Copilot CLI**: `.github/agents/sdd-*.md` (optional model / `reasoning-effort`, `include-custom-instructions: true`, `user-invocable: true`).
5. **Optional continuation hook**: Use bundled `guard.py` and `verify.py` (`--client`, `--version`, `--config`, `--lab`) when enabling local stop-check continuation; never auto-approve gates or dispatch Roles from hooks.

## What NOT

- Never expose retired vertical Skills (`retired_vertical_skills` in `.sdd/contracts/roles.json`), keep `sdd-cleanup`, or overwrite user-modified files/custom workflows.
- Never synthesize gate choices, replay pre-v4 checkpoints, or pass `--gate-source` / `--role-evidence` (retired in protocol v4).

## How to Verify

- Run `adapt_roles.py check --harness <harness>`, confirm all 5 native Roles, 9 Commands, 5 Guides, and sole `sdd-workflow` Skill pass with zero retired Roles/Skills remaining.
- Confirm `ENGINE workflow list` and `ENGINE workflow info sdd` succeed, and `AGENTS.md` indexes `.sdd/core.json`, `.sdd/contracts/roles.json`, and `.sdd/governance.json` without leftover placeholders.
- For new or changed setups, verify one real handoff in an isolated scratch project (`workflow run sdd` → `next` → `complete --role <r> --mode <m>` → `resume --gate-response "<gate_id>=<choice>"`) and confirm Engine persists `DEC-###.json` and state directly. Undo onboarding via `ENGINE core uninstall` plus removing only unchanged `sdd-init` additions.

# Install SDD Workflow Core

Use a Harness that supports project Skills, custom native Roles/subagents, and
command execution, plus Git and [uv](https://docs.astral.sh/uv/). See the
[supported operating systems](../SUPPORT.md#operating-system-support). Choose a
tested SHA or tag from `bigsmartben/sdd-workflow` in the command below. The
unqualified PyPI package belongs to a different repository.

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

This single `uvx` command installs ONLY the global `sdd-init` onboarding Skill
and its helper scripts (`adapt_roles.py`, `guard.py`, `verify.py`) to
`~/.agents/skills/sdd-init/` (pass `--dest <directory>` if your Harness reads
global Skills elsewhere). No global CLI command is added to `PATH`. The
installer embeds the reviewed Git URL and resolved commit so project commands
remain tied to the intended engine.

Open the target project in your Harness and invoke `sdd-init`. It:

1. Installs Core into `.sdd/`: `.sdd/roles/` (five native Role definitions),
   `.sdd/commands/` (nine Command modules + five `implement` guides),
   `.sdd/contracts/` (including the sole `roles.json` v2.0 registry plus
   `governance.schema.json`, `work-package.schema.json`, and
   `acceptance-ledger.schema.json`), `.sdd/scripts/python/`, `.sdd/templates/`
   (versioned JSON templates alongside `agents-template.md` and
   `prototype-template.md`), `.sdd/workflows/sdd/workflow.yml`, and the **sole
   project runtime Skill** `.sdd/skills/sdd-workflow/SKILL.md`. At the same pin
   with no missing managed files, the installation is reused without overwriting
   locally modified files.
2. Resolves `agents-template` (respecting `.sdd/templates/overrides/agents-template.md`)
   to mechanically initialize or update the managed SDD entrypoint block in
   root `AGENTS.md`, preserving existing content. Ongoing product/system
   governance content belongs to `sdd-architect` (`sdd.govern`, persisting
   `.sdd/governance.json` and the governance section of `AGENTS.md`).
3. Runs `adapt_roles.py` to generate native project Role definitions for the
   target Harness directly from `.sdd/contracts/roles.json`, retires unmodified
   legacy vertical Skill copies (including `sdd-tasks`) and retired `sdd-cleanup`
   agent files, preserves custom user Skills/Roles/YAML, and verifies discovery
   and handoff (`--role`, `--mode`, `request_id`, and `outcomes` allowlist).

The project stores its pin and engine invocation (`uvx --from <pinned-source> sdd`)
in `.sdd/core.json`. Project scripts run Python 3.11+ via `uv run --no-project`,
without modifying the host project's Python environment.

## Supported Harnesses & Native Role Paths

| Harness | Project-level native Role path | Adapter notes |
| --- | --- | --- |
| Codex CLI | `.codex/agents/<role>.toml` | TOML Role definitions with optional model/reasoning settings |
| AGY | `.agents/agents/<role>.md` | Markdown Role definitions; never fabricates unsupported reasoning-effort fields |
| CodeBuddy | `.codebuddy/agents/<role>.md` | Markdown Role definitions with tool/permission boundaries |
| GitHub Copilot CLI | `.github/agents/<role>.md` | Markdown Role definitions with `include-custom-instructions: true`, `user-invocable: true`, and `reasoning-effort` |

Run `sdd-init` separately for each Harness used on the repository. Re-running
`sdd-init` is idempotent and produces zero duplicate registrations. See
[scenarios, review gates, and recovery](workflows/scenarios.md) for optional
session continuation and manual fallback.

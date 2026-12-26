# Install SDD Workflow Core

Use a Harness that supports project Skills under `.agents/skills/` and command
execution (such as Codex CLI, agy CLI, or GitHub Copilot CLI), plus Git and
[uv](https://docs.astral.sh/uv/). See the
[supported operating systems](../SUPPORT.md#operating-system-support). Choose a
tested SHA or tag from `bigsmartben/sdd-workflow` in the command below. The
unqualified PyPI package belongs to a different repository.

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

This single `uvx` command installs ONLY the global `sdd-init` onboarding Skill
and its optional continuation helpers (`guard.py`, `verify.py`) to
`~/.agents/skills/sdd-init/` (pass `--dest <directory>` if your Harness reads
global Skills elsewhere). No global CLI command is added to `PATH`. The
installer embeds the reviewed Git URL and resolved commit so project commands
remain tied to the intended engine.

Open the target project in your Harness and invoke `sdd-init` once. It:

1. Installs Core assets into `.sdd/`: `.sdd/roles/` (five logical Role
   definitions), `.sdd/commands/` (nine Command modules + five `implement`
   guides), `.sdd/contracts/` (including the sole `roles.json` v2.0 registry
   plus `governance.schema.json`, `work-package.schema.json`, and
   `acceptance-ledger.schema.json`), `.sdd/scripts/python/`, `.sdd/templates/`
   (versioned JSON templates alongside `agents-template.md` and
   `prototype-template.md`), and `.sdd/workflows/sdd/workflow.yml`.
2. Installs the **sole shared project runtime Skill** directly at
   `.agents/skills/sdd-workflow/SKILL.md`, tracked by SHA-256 and ownership in
   `.sdd/core.manifest.json`. At the same pin with no missing managed files, the
   installation is reused without duplicating Skills or generating per-CLI Role
   files. If an unmanaged or locally modified
   `.agents/skills/sdd-workflow/SKILL.md` already exists, `sdd core install`
   blocks with an explicit conflict error (unless `--force` is passed) rather
   than overwriting user files or misreporting success.
3. Resolves `agents-template` (respecting `.sdd/templates/overrides/agents-template.md`)
   to mechanically initialize or update the managed SDD entrypoint block in
   root `AGENTS.md`, preserving existing content. Ongoing product/system
   governance content belongs to `sdd-architect` (`sdd.govern`, persisting
   `.sdd/governance.json` and the governance section of `AGENTS.md`).

The project stores its pin and engine invocation (`uvx --from <pinned-source> sdd`)
in `.sdd/core.json`. Project scripts run Python 3.11+ via `uv run --no-project`,
without modifying the host project's Python environment.

## Shared Entry Across Harnesses

| Harness | Shared project Skill discovery | Role execution & boundaries |
| --- | --- | --- |
| Codex CLI | `.agents/skills/sdd-workflow/SKILL.md` | Harness chooses execution carrier (current context, session, or subagent) while honoring `.sdd/roles/*.md` boundaries and independent `sdd-qa` isolation |
| agy CLI | `.agents/skills/sdd-workflow/SKILL.md` | Same shared entry and logical Role handoff without per-CLI agent config files |
| GitHub Copilot CLI | `.agents/skills/sdd-workflow/SKILL.md` | Same shared entry and logical Role handoff without per-CLI agent config files |

Initialize once from any of the supported CLIs and switch freely between them
without re-running `sdd-init`. Re-running `sdd-init` repairs missing managed
files idempotently and preserves user-owned CLI configurations. Uninstalling via
`sdd core uninstall` removes unmodified managed files while protecting sibling
Skills, user-modified files, and the shared `.agents/` and `.agents/skills/`
directories. See [scenarios, review gates, and recovery](workflows/scenarios.md)
for optional session continuation hooks (`guard.py` / `verify.py`) and manual
fallback.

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
with `instances.py` and optional continuation helpers (`guard.py`, `verify.py`) to
`~/.agents/skills/sdd-init/` (pass `--dest <directory>` if your Harness reads
global Skills elsewhere). No global CLI command is added to `PATH`. The
installer embeds the reviewed Git URL and resolved commit so project commands
remain tied to the intended engine.

Open the target project in your Harness and invoke `sdd-init` once per client. It:

1. Installs Core assets into `.sdd/`: `.sdd/roles/` (five logical Role
   definitions), `.sdd/commands/` (eight Command modules + five `implement`
   guides), `.sdd/contracts/` (including the sole `roles.json` v2.0 registry
   plus `governance.schema.json`, `work-package.schema.json`, and
   `acceptance-ledger.schema.json`), `.sdd/scripts/python/`, `.sdd/templates/`
   (versioned JSON templates alongside `agents-template.md` and
   `prototype-template.md`), and `.sdd/workflows/sdd/workflow.yml`.
2. Installs the **sole shared project runtime Skill** directly at
   `.agents/skills/sdd-workflow/SKILL.md`, tracked by SHA-256 and ownership in
   `.sdd/core.manifest.json`. At the same pin with no missing managed files, the
   Core installation is reused. If an unmanaged or locally modified
   `.agents/skills/sdd-workflow/SKILL.md` already exists, `sdd core install`
   blocks with an explicit conflict error (unless `--force` is passed) rather
   than overwriting user files or misreporting success.
3. Runs `sdd core sync-index --json` (reading `.sdd/templates/agents-template.md`
   and any `.sdd/templates/overrides/agents-template.md`) to mechanically
   initialize or update the managed SDD entrypoint block in root `AGENTS.md`.
   The command updates only lines ending in `<!-- sdd:index:KEY -->` and fills
   missing pointers. A template override can supply marked replacements. Review
   `review_lines` against `.sdd/governance.json` before manually retiring
   historical summaries. Project instructions remain owned by maintainers.

4. Proposes flagship, standard and fast model mappings from the local picker.
   Confirm or edit them together. Fast is optional until a Role requires it.
   Unsupported effort requires an explicit exception or a different model.

The project stores its pin and engine invocation (`uvx --from <pinned-source> sdd`)
in `.sdd/core.json`. Project scripts run Python 3.11+ via `uv run --no-project`,
without modifying the host project's Python environment.

## Shared Entry Across Harnesses

| Harness | Shared project Skill discovery | Role execution & boundaries |
| --- | --- | --- |
| Codex CLI | `.agents/skills/sdd-workflow/SKILL.md` | `.codex/agents/<role>.toml` binds `model` and `model_reasoning_effort` |
| agy CLI | `.agents/skills/sdd-workflow/SKILL.md` | `.agents/agents/<role>.md` inherits the model of the dedicated `agy --agent` session launched with saved model and effort arguments |
| GitHub Copilot CLI | `.agents/skills/sdd-workflow/SKILL.md` | `.github/agents/<role>.agent.md` binds `model` and `reasoning-effort` |

The onboarding Skill uses Codex's visible model cache or groups the output of
`agy models` by effort suffix. For Copilot it supplies the IDs and levels
observed in `/model` as an inventory. When discovery is incomplete, inspect
the active picker. Confirm the proposed tiers based on available models.
Changing the main chat model does not refresh a saved binding.

The bundled helper runs from the project root with the pinned package.
For example, set `PIN` to the approved package source and `SCRIPT` to the
installed `sdd-init/instances.py`. Preview a Codex mapping with local IDs:

```bash
uv run --no-project --python ">=3.11" --with "$PIN" python -I "$SCRIPT" discover --client codex
uv run --no-project --python ">=3.11" --with "$PIN" python -I "$SCRIPT" plan --client codex --tier flagship="$LARGE" --tier standard="$MAIN"
```

Use `apply` in place of `plan` after confirmation, then `check --client codex`.
For a user-approved exception, include e.g. `--effort sdd-qa=high` in both
plan and apply. For picker inventory use `--inventory -` with a JSON object
such as `{"local-id":["high","xhigh"]}` on stdin. Confirm actual discovery of
all five agents in the client. Preserve independent QA isolation.

Re-run `sdd-init` after model or contract upgrades. Each client's local
choices and file digests live under `.sdd/connection/<client>.instances.json`.
Use `remove --client <client>` for each binding before Core uninstall.
Modified and unmanaged files block replacement and removal. Uninstalling via
`sdd core uninstall` removes unmodified managed files while protecting sibling
Skills, user-modified files, and the shared `.agents/` and `.agents/skills/`
directories. See [scenarios, review gates, and recovery](workflows/scenarios.md)
for optional session continuation hooks (`guard.py` / `verify.py`) and manual
fallback.

# Install Spec Kit Core

Use a Harness that can expose project Skills and run commands, plus Git and
[uv](https://docs.astral.sh/uv/). See the
[supported operating systems](../SUPPORT.md#operating-system-support). Choose a
tested SHA or tag from `bigsmartben/sdd-workflow` in the command below. The
unqualified PyPI package belongs to a different repository.

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

This one `uvx` command writes `sdd-init/SKILL.md` and its Python connection helpers to `~/.agents/skills/`;
you do not need to install a global CLI first. Supply
`--dest <directory>` to choose the global Skills location for your Harness.
Only this Skill is installed globally. The installer embeds the Git URL and
resolved commit so project commands remain tied to the intended engine.

Open the target project in the Harness and run `sdd-init`. It installs
Core, twelve atomic Skills and five generated workflow entries under `.sdd/` when Core is absent,
managed files are missing, or you approve a pin change. At the same pin,
an installation with no missing managed files is reused without rerunning
the installer; locally modified files are reported, not overwritten.
Next, `sdd-init` resolves `agents-template` (including any project override
in `.sdd/templates/overrides/agents-template.md`) to initialize or merge
the repository's top-level `AGENTS.md` as the global governance entrypoint
and index, preserving existing content and asking before replacing
conflicting guidance. If the Harness already discovers `.sdd/skills/` and
invokes Skills by name, no duplicate Skills or dispatch mapping is needed.
Otherwise, `sdd-init` uses the smallest native project configuration
necessary, adding only a minimal bridge to `AGENTS.md` if the Harness does
not read `AGENTS.md` automatically.

For an unchanged, previously verified setup, only Core status, workflow
loading, `AGENTS.md`, and Skill discovery are checked. A new or changed
Harness connection also checks prerequisites and verifies [one handoff, a
human gate decision, and checkpoint recovery](workflows/cli.md) in a
separate scratch project.

The project stores its pin and engine invocation in `.sdd/core.json`.
For a new installation, the engine is `uvx --from <pinned-source> sdd`.
`sdd check` checks for `uv`, `uvx`, and Git. Project Skills run Python 3.11
or newer through `uv run --no-project`, without using or changing the host
project's Python environment. Core does not require Bash or PowerShell.
The first invocation may download an interpreter or tool environment;
Spec Kit does not install a command on `PATH`.

## Client setup

Use the default global Skill directory for Codex or pass
`--dest ~/.claude/skills` for Claude Code. On Windows use the expanded
absolute directory for the selected client. Run `sdd-init` separately in
each client. Verify all five workflows with `workflow list` and
`workflow info <id>`. Check the twelve standalone Skills independently.
The optional [project connection](workflows/scenarios.md#connect-the-client)
covers registration, approval, a real Stop test and the manual fallback.

# Install Spec Kit Core

Use a Harness that can expose project Skills and run commands, plus Git and
[uv](https://docs.astral.sh/uv/). See the
[supported operating systems](../SUPPORT.md#operating-system-support). Choose a
tested SHA or tag from `bigsmartben/sdd-workflow` in the command below. The
unqualified PyPI package belongs to a different repository.

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' speckit-install
```

The installer writes `speckit-init/SKILL.md` to `~/.agents/skills/`. Supply
`--dest <directory>` to choose the global Skills location for your Harness.
Only this Skill is installed globally. The installer embeds the Git URL and
resolved commit so project commands remain tied to the intended engine.

Open the target project in the Harness and run `speckit-init`. The Skill
checks prerequisites and installs Core and its nine project Skills under
`.specify/`. If the Harness can discover `.specify/skills/` and invoke Skills
by name, no duplicate Skills or dispatch mapping is needed. Otherwise,
`speckit-init` uses the smallest native project configuration necessary.
Review any conflicts before approving replacements.

Routine onboarding checks Core status, workflow loading, and Skill discovery.
Verify a new or changed Harness connection in a separate scratch project
through [one handoff and recovery](workflows/cli.md); an unchanged, previously
verified connection does not need another test run.

The project stores its pin in `.specify/core.json`. Invoke the engine as
`uvx --from <pinned-source> speckit`, substituting that recorded source.
`speckit check` checks for `uv`, `uvx`, and Git. Project Skills run Python 3.11
or newer through `uv run --no-project`, without using or changing the host
project's Python environment. Core does not require Bash or PowerShell.
The first invocation may download an interpreter or tool environment;
Spec Kit does not install a command on `PATH`.

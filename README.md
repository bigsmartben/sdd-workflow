# SDD Workflow

SDD Workflow ships nine Skills and a resumable workflow for
[Spec-Driven Development](spec-driven.md). The workflow engine checkpoints
deterministic progress; your coding agent (the **Harness**) runs the Skills
and reports their results. Core does not install or start an agent.

## Get started

With `uv` and Git available, install the global onboarding Skill from a
tested commit or release tag in this repository:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' speckit-install
```

Open the project in your Harness and invoke `speckit-init`. It installs the
project's Core files under `.specify/`, exposes the Skills using the Harness's
own conventions, and verifies the handoff. Use `--dest <directory>` at
bootstrap if your Harness does not read Skills from `~/.agents/skills/`.
The installer does not add a command to `PATH`.

## The workflow

1. **Specify** freezes requirements, prototype behavior, and UAT in
   `spec.md`, `prototype.html`, and `quickstart.md`. A human reviews the contract.
2. **Task** derives traceable work packages in `tasks.md` without choosing an
   implementation.
3. **Implement** chooses the technical approach, executes the work and UAT,
   and records evidence without rewriting the frozen contract.

Invoke `speckit-align` separately to discuss a requirement or solution in the
project's language and remember confirmed terms in `.specify/memory/domain.md`.
`speckit-constitution`, `speckit-clarify`, `speckit-checklist`,
`speckit-analyze`, and `speckit-converge` are also available as individual Skills.

See [installation](docs/installation.md), the [quickstart](docs/quickstart.md),
the [workflow CLI](docs/workflows/cli.md), and [upgrading Core](docs/upgrade.md).
For repository changes, see [CONTRIBUTING.md](CONTRIBUTING.md).
See [NOTICE.md](NOTICE.md) for attribution and [LICENSE](LICENSE) for the MIT terms.

[简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# SDD Workflow

SDD Workflow ships ten Skills and a resumable workflow for
[Spec-Driven Development](spec-driven.md). The workflow engine checkpoints
deterministic progress; your coding agent (the **Harness**) runs the Skills
and reports their results. Core does not install or start an agent.

## Get started

With `uv` and Git available, install the global onboarding Skill from a
tested commit or release tag in this repository. No global CLI install is needed:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

Open the project in your Harness and invoke `sdd-init`. It installs the
project's Core files under `.sdd/`, initializes or updates the repository's
top-level `AGENTS.md`, exposes the Skills using the Harness's own
conventions, and verifies the handoff. Use `--dest <directory>` at
bootstrap if your Harness does not read Skills from `~/.agents/skills/`.
The installer does not add a command to `PATH`.

## The workflow

1. **Specify** freezes requirements, prototype behavior, and UAT in
   `spec.md`, `prototype.html`, and `quickstart.md`. A human reviews the contract.
2. **Task** derives traceable work packages in `tasks.md` without choosing an
   implementation.
3. **Implement** chooses the technical approach, executes the work and UAT,
   and records evidence without rewriting the frozen contract.

Invoke `sdd-align` separately to discuss a requirement or solution in the
project's language and remember confirmed terms in `.sdd/memory/domain.md`.
Invoke `sdd-research` separately for Constitution-governed repository grounding
(`SYS/SUB/CMP/MOD`: Data Models, API Contracts, Interface Sequence Diagrams,
and coverage blind spots) or technical option evaluation (`TECH`) across
Greenfield, Brownfield, or Hybrid repositories.
`sdd-constitution`, `sdd-clarify`, `sdd-checklist`,
`sdd-analyze`, and `sdd-converge` are also available as individual Skills.

See the [documentation index](docs/README.md) for installation, the quickstart,
the workflow CLI, and upgrades.
For repository changes, see [CONTRIBUTING.md](CONTRIBUTING.md).
See [NOTICE.md](NOTICE.md) for attribution and [LICENSE](LICENSE) for the MIT terms.

[简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

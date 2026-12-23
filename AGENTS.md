# AGENTS.md

SDD Workflow ships the SDD Skills (including opt-in Align), project assets, and a resumable
workflow engine. The Harness owns Skill invocation, permissions, and human
interaction. Read [the Core design](design/core-workflow-only.md) before
changing this boundary or the frozen Specify, Task, and Implement roles.

- CLI commands: read [shared architecture](design/shared.md) and
  [CLI architecture](design/cli.md). Keep commands in `command_<name>.py`,
  test them at their mirrored paths, and keep domain behavior below Typer.
- Workflow changes: read [workflow step design](design/workflow-step.md).
  Keep the built-in registry explicit and the Harness handoff durable.
- Managed files: follow [FileHelper](design/file-helper.md). Separate trusted
  project, source, and destination roots.
- Deterministic behavior: follow [CONTRIBUTING.md](CONTRIBUTING.md#testing-deterministic-behavior)
  for positive, negative, and before/after regression evidence. Test in
  this checkout's own `.venv`, not another editable install.
- Routine PR validation runs in hosted CI. Do not repeat tests across both
  local Windows and WSL environments; run only necessary targeted local tests
  and native manual acceptance. Cross-platform compatibility validation (the
  15-job hosted matrix) is reserved for releases.
- Core ships Python project scripts only. Keep their CLI and JSON contracts
  stable across supported desktop systems.
- Branches and releases: follow the
  [repository guide](docs/agent-guides/repository.md) and the
  [agent-authorship rules](CONTRIBUTING.md#agent-authored-git-and-review-activity).

# AGENTS.md

SDD Workflow ships the SDD Skills, project assets, and a resumable
workflow engine. The Harness owns Skill invocation, permissions, and human
interaction. Read [the Core design](design/core-workflow-only.md) before
changing this boundary or the frozen Specify, Task, and Implement roles.

- Apply the [engineering acceptance principles](CONTRIBUTING.md#engineering-acceptance-principles)
  when planning, implementing, and reviewing changes. Enforce invariants
  that can be decided from repository files with lint first. Derive checks
  from the authorized scope and report evidence and gaps before claiming success.
- CLI commands: read [shared architecture](design/shared.md) and
  [CLI architecture](design/cli.md). Keep commands in `command_<name>.py`,
  test them at their mirrored paths, and keep domain behavior below Typer.
- Workflow changes: read [workflow step design](design/workflow-step.md).
  Keep the built-in registry explicit and the Harness handoff durable.
- Role boundaries and core prompts: follow the
  [role and prompt review rules](docs/agent-guides/role-prompt-review.md).
  Keep prompts focused on Goal, What, What NOT, and How to Verify; avoid
  security-theater gates, additive prompt bloat, and procedural micro-"how".
- Managed files: follow [FileHelper](design/file-helper.md). Separate trusted
  project, source, and destination roots.
- Deterministic behavior: follow [CONTRIBUTING.md](CONTRIBUTING.md#testing-deterministic-behavior)
  for positive, negative, and before/after regression evidence. Test in
  this checkout's own `.venv`, not another editable install.
- Run [local CI](CONTRIBUTING.md#recommended-validation-flow) once per PR
  candidate in a clean checkout. Fetch the base, then run
  `uv run --extra test python scripts/ci.py`. Record both SHAs, results and
  skips. Use one native environment, without repeating Windows tests in WSL.
- When explicitly authorized, squash merge the verified PR after local CI
  passes. Recheck the base and head before merging. Retest changed candidates
  and respect required checks. Keep CodeQL and scheduled audits hosted.
  Reserve the 15-job compatibility matrix for releases.
- Core ships Python project scripts only. Keep their CLI and JSON contracts
  stable across supported desktop systems.
- Branches and releases: follow the
  [repository guide](docs/agent-guides/repository.md) and the
  [agent-authorship rules](CONTRIBUTING.md#agent-authored-git-and-review-activity).

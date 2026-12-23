# Upgrade Core

Core uses `sdd-init` and a pinned engine. Existing specs, constitutions,
and UAT evidence remain project files. Review `.sdd/` and your Harness
configuration before changing the pin.

Core uses `.sdd/` as its only project directory. It does not discover,
migrate, or remove a previous `.specify/` installation.

To upgrade, follow [installation](installation.md) with the new commit or
tag and approve the project upgrade when prompted. This updates the project
pin; otherwise the project keeps running its recorded engine without
reinstalling, even if managed files are missing. To remove Core-managed
files, use the recorded engine's `core uninstall` and remove the Harness-local
onboarding files separately.

An approved upgrade refreshes unmodified managed files. Review anything
reported as preserved or skipped instead of forcing replacement. Put
template customizations in `.sdd/templates/overrides/` and verify your
Harness discovers the updated Skills.

The package exports only `sdd`. Run `uvx --from <new-source> sdd install`
to refresh the global `sdd-init` Skill in place, then invoke it in the
target project's Harness to update the existing Core installation.

## In-place upgrade to the unified `sdd` workflow (`checkpoint_schema: 2`)

This release upgrades Core in place to **one** built-in workflow (`sdd`,
rendered as `sdd-workflow`, entry input `goal`), **five** upstream spec
producers (`sdd-specify`, `sdd-research`, `sdd-refactor`, `sdd-bug`, and
read-only `sdd-converge`), **one** `sdd-tasks`, and **one** `sdd-implement`.
No legacy compatibility shim is shipped.

On an approved upgrade:

1. Run `core status --json` to inspect modified files and any pre-upgrade
   `legacy_runs`.
2. Run `core install --json` (or invoke `sdd-init`). Unmodified managed copies
   of the retired bundled workflows (`explore`, `specify`, `deliver`, `accept`,
   `refactor`), retired launcher Skills (`sdd-wf-*`), and `sdd-triage` are
   removed automatically. User-modified files, `.sdd/memory/`, `specs/`,
   `bugs/`, `refactors/`, and `tests/explore/` are preserved untouched.
3. Verify `workflow list` contains `sdd` and `.sdd/skills/` exposes the
   thirteen atomic Skills, `sdd-implement/guides/{feature,bugfix,research,demo,refactor}.md`,
   and `sdd-workflow`.
4. Existing `tasks.md` files containing retired `[BUILD]` tasks are rejected
   (`RETIRED_TASK_TYPE`) until explicitly reclassified via `sdd-tasks` to
   `FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, or `REFACTOR` (never defaulted to
   `FEATURE`). Pre-upgrade workflow runs (both Shell and non-Shell runs missing
   `checkpoint_schema: 2` or referencing a retired bundled workflow ID) are
   surfaced under `legacy_runs` and rejected read-only by `workflow next`,
   `workflow resume`, and `workflow complete` without modifying a single byte
   on disk. Start new work with `sdd workflow run sdd --input "goal=..."`.

Repeat [connection setup](workflows/scenarios.md#connect-the-client) for
each installed client after a pin or path change. Recheck hook trust.
If you decline the upgrade keep the old pin, Skills and configuration.
For a same-pin repair, `sdd-init` restores missing managed assets.
To roll back, disconnect new handlers first, restore the previous reviewed
pin and matching Skill copies, and keep run directories and user evidence.
Do not assume an older engine understands newer workflow definitions.

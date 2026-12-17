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
Workflow IDs and operation names are unchanged.

## Upgrade a single-workflow project

Keep the previous pin and pending run IDs. On an approved upgrade check
`core status --json`, then verify `workflow list` contains `speckit`,
`explore`, `deliver`, `refactor` and `accept`. Refresh unchanged Harness copies of
the twelve atomic Skills and five generated entries. Compare preserved local
edits with the matching YAML before starting new runs. Existing runs
continue from their saved definitions and pending IDs.

Repeat [connection setup](workflows/scenarios.md#connect-the-client) for
each installed client after a pin or path change. Recheck hook trust.
If you decline the upgrade keep the old pin, Skills and configuration.
For a same-pin repair, `sdd-init` restores missing managed assets.
To roll back, disconnect new handlers first, restore the previous reviewed
pin and matching Skill copies, and keep run directories and user evidence.
Do not assume an older engine understands newer workflow definitions.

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

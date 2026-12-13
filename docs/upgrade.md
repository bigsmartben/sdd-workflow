# Upgrade Core

Core uses `speckit-init` and a pinned engine. Existing specs, constitutions,
and UAT evidence remain project files. Review `.specify/` and your Harness
configuration before changing the pin.

To upgrade, follow [installation](installation.md) with the new commit or
tag and approve the project upgrade when prompted. This updates the project
pin; otherwise the project keeps running its recorded engine without
reinstalling, even if managed files are missing. To remove Core-managed
files, use the recorded engine's `core uninstall` and remove the Harness-local
onboarding files separately.

An approved upgrade refreshes unmodified managed files. Review anything
reported as preserved or skipped instead of forcing replacement. Put
template customizations in `.specify/templates/overrides/` and verify your
Harness discovers the updated Skills.

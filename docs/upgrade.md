# Upgrade Core

Core uses `sdd-init` and a pinned engine. Existing specs, constitutions,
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

Skill names now use the `sdd-` prefix; CLI commands and workflow operation
names are unchanged. Finish active workflow runs with their existing engine
before upgrading: a pending request retains its original Skill name and ID.
On upgrade, unmodified managed `speckit-` project Skills are removed, while
modified or untracked files are preserved for review. The global installer
writes `sdd-init` but does not remove an existing `speckit-init` or any
Harness-managed copies; review and remove those separately when appropriate.

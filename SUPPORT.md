# Support

## How to get help

Please search the [SDD Workflow issues](https://github.com/bigsmartben/sdd-workflow/issues) before opening an issue.

- Review the [README](./README.md) for getting started instructions and troubleshooting tips
- Check the [documentation index](./docs/README.md) for installation, unified workflow scenarios, contracts, and upgrades
- Open an [SDD Workflow issue](https://github.com/bigsmartben/sdd-workflow/issues/new) for bug reports and feature requests.

## Project Status

SDD Workflow is independently maintained. Support is best-effort.

## Operating system support

SDD Workflow targets the two most recent generally available desktop OS
generations per platform: Windows 11 and Windows 10, and the two most recent
major releases of macOS. Preview releases and other operating systems are
outside the user-facing support scope.

Core ships only Python project scripts and runs them through `uv`. Bash and
PowerShell are not required to install or use Core.

The CI matrix below describes automated coverage, not the support scope.
GitHub-hosted Windows runners use Windows Server, so passing CI does not by
itself verify Windows 10 or 11. `macos-latest` covers one runner image, and
Linux checks do not imply Linux support. For a release, record the exact
desktop OS versions exercised for installation, Skill discovery, one handoff,
and checkpoint recovery. Mark any target without such evidence as unverified.

## Python version support

Python compatibility, CI coverage, and regression fixes are maintained on a
best-effort basis, subject to maintainer availability. This policy does not
guarantee compatibility, a fix, or a response or resolution timeline.

The minimum Python version is declared by `requires-python` in
[`pyproject.toml`](./pyproject.toml). Support does not mean every supported
Python and operating system combination is tested on every change:

| Validation | Python versions | Platforms |
| --- | --- | --- |
| [Local PR checks](CONTRIBUTING.md#recommended-validation-flow) | One supported interpreter | Contributor's native platform |
| Weekly dependency audit | 3.11–3.15 | Linux, Windows |
| Manual pytest | 3.11–3.15 | Linux |
| Manual release regression | 3.11–3.15 | Linux, Windows, macOS |

CodeQL runs on PRs targeting `main` and pushes to `main`. Repository lint runs
for PRs targeting `main` and on demand. Hosted pytest runs on demand. Maintainers enable `release_compatibility`
for the 15-job release matrix. Regressions on older
supported versions are addressed as needed when discovered through CI or user
reports, rather than through proactive fixes for hypothetical problems.
The exact versions tested are configured in the
[Test Python workflow](./.github/workflows/test.yml).

The [Python Developer's Guide version status](https://devguide.python.org/versions/)
provides the current upstream lifecycle status for each version. For branches
in security-only support, the core Python project no longer publishes new
binary releases, although source-only security releases may still be issued.
This does not make those versions unsupported or mean that third-party
distributors cannot provide binaries.

When the minimum supported Python version reaches upstream end of life,
advance both the touchstone and the minimum requirement to the next
supported version, removing the end-of-life version from the full matrix.

## GitHub Support Policy

Support for this project is limited to the resources listed above.

# Repository Agent Guide

This guide defines the development, publishing, and installation workflow
for `bigsmartben/sdd-workflow`. It does not replace task-specific approval.

## Repository Roles

`origin` targets `bigsmartben/sdd-workflow`. Development and releases do not
require any other remote. Verify the destination before any remote write:

```powershell
git remote -v
git remote get-url origin
```

## Development Workflow

1. Preserve the user's existing commits, staged changes, and working tree.
2. Use a `feat/`, `fix/`, `docs/`, or `chore/` branch in the
   project repository. Include an issue number when one exists.
3. Read the relevant architecture and testing guidance indexed by `AGENTS.md`
   and `CONTRIBUTING.md` before changing implementation or behavior.
4. Make one focused change, add required positive/negative and regression
   coverage, and run the smallest relevant validation first.
5. Commit only the intended files. Agent-authored commits must include the
   `Assisted-by:` trailer required by `CONTRIBUTING.md`, and tool-generated
   `Co-authored-by:` trailers must be retained.
6. When requested, push the feature branch to `origin`.
7. Merge into `main` only when explicitly requested and safe. Use pull
   requests in `bigsmartben/sdd-workflow` for the project's review trail.

Do not reset, force-push, replace `main`, or rewrite shared
history. If the local and remote histories have diverged, inspect and preserve
both lines before choosing a merge or a new integration branch.

## Validation

Use this checkout's own environment:

```powershell
uv sync --extra test
.\.venv\Scripts\sdd.exe --help
.\.venv\Scripts\python.exe -m pytest <affected-test-paths> -n auto -q
```

Use `-n auto` when running multi-file or full-suite test commands; omit `-n auto`
(or pass `-n 0`) for single-test `-k` runs or `--pdb` debugging.

After focused checks, run [local CI](../../CONTRIBUTING.md#recommended-validation-flow)
on the clean PR candidate in one native environment. Include manual acceptance
for Skill or Harness changes. Record the tested base, head and any skips.
With explicit merge authorization, verify both SHAs again and squash merge
using `gh pr merge <number> --squash --match-head-commit <verified-head>`.
Respect branch protections. A change to either SHA requires fresh validation.

## Tags and Installation

For reproducible installation, prefer a commit SHA:

```powershell
uvx --from "git+https://github.com/bigsmartben/sdd-workflow@<commit-sha>" sdd install
```

When explicitly authorized to release, follow the
[release process](../../.github/workflows/RELEASE-PROCESS.md), then bootstrap
from the validated `v<version>` tag:

```powershell
uvx --from "git+https://github.com/bigsmartben/sdd-workflow@v<version>" sdd install
```

Invoke `sdd-init` inside the Harness. Project engine calls use the
resolved commit pin. This is a public repository; do not commit
credentials or confidential team data.

## Automation Boundary

This document and `AGENTS.md` guide coding agents. GitHub Actions does not read
or infer execution from them. Automation must be defined explicitly in
`.github/workflows/` only when a repeatable CI, build, or release task needs it.

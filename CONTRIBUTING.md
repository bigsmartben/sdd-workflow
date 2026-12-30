# Contributing to SDD Workflow

Contributions to SDD Workflow are [released](https://help.github.com/articles/github-terms-of-service/#6-contributions-under-repository-license) under the [MIT license](LICENSE).

## Prerequisites for running and testing code

These are one time installations required to be able to test your changes locally as part of the pull request (PR) submission process.

1. Install [Python 3.11+](https://www.python.org/downloads/)
1. Install [uv](https://docs.astral.sh/uv/) for package management
1. Install [Git](https://git-scm.com/downloads)
1. For manual Skill tests, use a Harness that supports [Core onboarding](docs/installation.md).

## Submitting a pull request

> [!NOTE]
> If your pull request introduces a large change that materially impacts the work of the CLI or the rest of the repository (e.g., you're introducing new templates, arguments, or otherwise major changes), make sure that it was **discussed and agreed upon** by the project maintainers. Pull requests with large changes that did not have a prior conversation and agreement will be closed.

1. Clone `bigsmartben/sdd-workflow`, using your own fork if you need a writable copy
1. Set up this checkout's `.venv` using the [local development guide](docs/how-to/local-development.md)
1. Make sure the CLI works: `.venv/bin/sdd --help` (Windows PowerShell: `.\.venv\Scripts\sdd.exe --help`)
1. Create a new branch (see [Branch naming](#branch-naming) below)
1. Make your change, add tests, and make sure everything still works
1. Test the CLI functionality with a sample project if relevant
1. Push your branch and submit a pull request to `bigsmartben/sdd-workflow`
1. Wait for your pull request to be reviewed and merged.

Use a separate `.venv` per checkout or worktree and run the CLI and tests through
that environment's explicit executable paths. Follow [Testing setup](#testing-setup)
before running manual Skill tests.

Here are a few things you can do that will increase the likelihood of your pull request being accepted:

- Follow the project's coding conventions.
- Write tests for new functionality.
- Update documentation (`README.md`, `docs/`) if your changes affect user-facing features.
- Keep your change as focused as possible. If there are multiple changes you would like to make that are not dependent upon each other, consider submitting them as separate pull requests.
- Write a [good commit message](http://tbaggery.com/2008/04/19/a-note-about-git-commit-messages.html).
- Test your changes with the Spec-Driven Development workflow to ensure compatibility.

Accounts with three open pull requests may continue submitting changes, but additional submissions may be placed behind contributions from other authors in the review queue. Coding agents must follow the [agent-authored PR rules](#agent-authored-git-and-review-activity) before opening another pull request.

The [Core design](design/core-workflow-only.md) defines scope. Do not add
community distribution or Harness-specific adapters. Changes to the Harness
protocol must keep schemas, CLI behavior, and cross-process tests aligned.

### Engineering acceptance principles

> **Contracts define obligations. Rules define acceptance. Evidence demonstrates compliance.**

These principles apply to changes in this repository and to the acceptance
logic we ship. For repository work, the contract is the agreed request or issue
and the applicable project constraints. A reference to those sources is enough.

1. **Keep delivery within the contract.** Trace each deliverable to an authorized
   obligation. Obtain agreement on a scope change before adding a new obligation.
2. **Define acceptance for every mandatory obligation.** State when each rule
   applies, what to observe, and what outcome satisfies it. Resolve missing
   criteria before declaring the obligation met.
3. **Support every applicable rule with evidence.** Link each rule to a
   reproducible result or recorded observation for the revision under review.
   Identify what was checked and the actual outcome. A status label alone
   provides no evidence.
4. **Determine scope independently.** Reviewers and validators must derive the
   full set of expected checks from the contract and applicable policy. Never
   let the party under review, its implementation, or the observed results
   define that set. Justify exclusions against the rule's applicability conditions.
5. **Gate every success state.** Each path to success, including retries and
   resumes, must evaluate the rules for that state. Missing, stale, or failing
   evidence for a required check blocks success. Passing an earlier stage
   proves only that stage.
6. **Reassess evidence after changes.** When a contract or applicable rule
   changes, recompute coverage and revisit affected verdicts. Explain why
   previous evidence still proves the revised criteria or collect fresh
   evidence before restoring success.

In a PR, identify the source of scope and connect each obligation to its rules,
evidence, and verdict. Flag gaps and any evidence reused after a change.
Reviewers check that the rules capture the intent and the observations support
the verdict. For documentation changes, a direct comparison with the request
can supply that evidence.

#### Lint first

**Static analysis is the primary enforcement mechanism for repository governance.**
When a rule can be decided from versioned files, enforce it in lint. Extend
an existing check where possible. Derive expected coverage from the authoritative
contract, identify the offending field or ID, and fail CI on violations.
Cover each check with valid and invalid inputs.

The repository [linter](linter/README.md) checks the versioned product,
workflow and engineering configuration. Its migration map lists the former
checks and the behavior that still needs testing. It runs for PRs to main.

| Principle | What lint checks | What still needs verification |
| --- | --- | --- |
| 1. Scope | Obligation kinds, template references, partial authorization, assignment and resume bindings | The actual change stays within authorized scope |
| 2. Rules | Required criteria, positive and negative checks, deliverable references and consistent verification layers | The criteria capture the intended behavior |
| 3. Evidence | Evidence schema, required evidence on successful handoffs, completion inputs and exit bindings | The evidence exists and demonstrates the claimed result |
| 4. Independence | QA write isolation, expectation-only UAT, source of scope and mandatory coverage reports | The reviewer considered every applicable obligation |
| 5. Success | Approval choices, required predicates, task review, completion checks and persisted exit validators | Actual execution and recovery paths reach the right verdict |
| 6. Changes | Catalog version against the Git base, template versions, review snapshots, digests and governance fingerprints | Reassess affected evidence against the new baseline |

Run `python -m linter` from the root with this checkout's virtual environment
active. With uv, run `uv run python -m linter`. The default compares tracked
changes against `HEAD`. To include all PR changes on a clean candidate, fetch
the base and run `uv run python -m linter --base origin/main --head HEAD`.

Diagnostics include a rule ID, asset, field or step, reason and repair hint.
Use SDD101–601 for scope, criteria, proof, independence, exits and freshness.
ARCH101–104 cover imports, FileHelper, packaging and names. PROMPT101–102
cover structure and boundaries. CI101–104 cover pins, prerequisites, matrices
and documentation globs. Follow the reported binding back to its source.
Reproduce with the same base SHA as the PR and run
`python -m pytest tests/linter -n auto -q` after changing a rule.
When changing catalog policy, advance `rules_version` and update template
bindings. Formatting changes alone need no version change.

The workflow checks inspect the declared steps and parse their conditions.
When revising a guarded path, update its lint rule and include a negative
case that would bypass the decision, such as adding `or true` to the guard.

Lint establishes which checks are defined. Execution supplies observations.
When changing an acceptance decision, [test](#testing-deterministic-behavior)
both a valid success and attempts to reach it with missing, failing, or stale
evidence. For example, the [QA coverage tests](tests/test_issue91_domain_rules_and_coverage.py)
verify that a complete report passes. Removing required obligation checks from
the same report must produce `GAPS_FOUND` even when it still claims `PASS`.

### Evidence gate

This gate sets review priority. Final acceptance follows the
[engineering acceptance principles](#engineering-acceptance-principles).

A contribution is evaluated on the evidence it carries, not on how plausible its reasoning sounds. The same bar applies to everyone — human and AI-assisted contributions are judged identically.

A valid, in-scope change that arrives without evidence is not rejected outright. It may be labeled [`triage-can-wait`](#triage-and-author-labels) and held behind proven work until evidence is added, at which point it can be reprioritized.

What counts as evidence:

- **A reproduction or a linked real-world report** — a failing case, a stack trace, or a link to an issue where the problem actually occurred. "This could theoretically fail" reasoning on its own does not clear the gate.
- **A regression test that fails on `main` and passes with your change** — this proves both that the problem is real and that your change fixes it.
- **Scope discipline** — one concern per pull request. Split unrelated changes into separate PRs (see the [focused-change guidance](#submitting-a-pull-request) above); sprawling batch diffs are hard to review and slow to land.
- **Disclosed AI assistance** — if any AI tooling was involved, disclose it and its extent per [AI contributions in SDD Workflow](#ai-contributions-in-sdd-workflow).

Speculative hardening is welcome, but it sits behind proven, evidence-backed work. If you can attach a reproduction and a failing test, your change moves to the front; if you can't yet, say so, and it will be queued rather than closed.

### Review rubric

Triaged items are weighed across seven dimensions, each scored `0`–`2` (`0` absent, `1` partial, `2` clearly demonstrated), for a maximum of 14. The score guides **prioritization**. The [evidence gate](#evidence-gate) gives lower priority to theoretical changes without evidence.

| Dimension | What it measures |
|---|---|
| D1 — Real-world evidence | A reproduction or linked report, versus theory alone |
| D2 — Reachability / severity | Whether the issue can actually be hit, and how bad it is |
| D3 — Scope discipline | One focused concern per PR, no unrelated changes |
| D4 — Test evidence | A regression test that fails on `main` and passes with the change |
| D5 — Disclosure / understanding | AI use disclosed, and the author understands the change |
| D6 — Cost vs. benefit | Value delivered against added complexity and maintenance cost |
| D7 — Roadmap alignment | Fit with SDD Workflow's goals and direction |

### Triage and author labels

Every triaged item receives one **verdict** label recording where it stands. **Author** labels signal the specific action needed to move an item forward.

Verdict (one per item):

| Label | Meaning |
|---|---|
| `triage-must-have` | Verdict: high-value, important work for SDD Workflow — do first |
| `triage-nice-to-have` | Verdict: evidence-backed fix or greenlit feature — land after review |
| `triage-can-wait` | Verdict: valid and in-scope but deprioritized; held behind the evidence gate |
| `triage-out-of-scope` | Verdict: won't land in Core — invalid, duplicate, or outside the Core scope |

Author actions:

| Label | Meaning |
|---|---|
| `author-needs-proof` | The problem isn't demonstrated yet — supply a reproduction or a test that fails on `main` and passes with the change |
| `author-needs-tests` | Real change but missing a regression test — add one that fails before / passes after |
| `author-needs-rescope` | Sprawling or batched diff — split into one focused, single-concern PR |
| `author-needs-disclosure` | AI assistance not disclosed — disclose AI use per CONTRIBUTING |
| `author-needs-info` | Missing detail needed to assess — supply requested info |
| `author-needs-rebase` | Branch conflicts with `main` — rebase and resolve before it can be merged |
| `author-over-cap` | Over the 3-open-PR cap or repetitive batch submissions — please consolidate |
| `author-awaiting` | Waiting on author response (handed off to the existing stale workflow) |

Some pull requests are closed as `triage-out-of-scope` rather than merged, for
example when an existing feature already covers the request or the change belongs
in a Harness rather than Core. A close includes an explanation.

For further reading on the thinking behind this gate, see [one maintainer's perspective on AI-sourced contributions](https://blog.manorrock.com/blog/2026/09/08/spec_kit_ai_source.html). That piece is a personal viewpoint, not project policy — the policy is what's documented here.

### Branch naming

When an issue exists, name the branch `<type>/<issue-number>-<short-slug>`.
For PR-only changes without an issue, use `<type>/<short-slug>` instead.
Choose the prefix from:

| Prefix | When to use | Example |
|---|---|---|
| `feat/` | New features | `feat/2342-workflow-cli-alignment` |
| `fix/` | Bug fixes | `fix/2653-paths-only-validation` |
| `docs/` | Documentation changes | `docs/2677-branch-naming-convention` |
| `chore/` | Maintenance, tooling, CI | `chore/2366-editorconfig` |

Put an existing issue number immediately after the prefix to make the branch
traceable; do not add a PR number later for PR-only changes. Keep the slug
short, descriptive, and kebab-case.

## Development workflow

### Does SDD Workflow use SDD Workflow?

Test substantial workflow changes through the Core Skills in a separate
scratch project. Small fixes can use the normal issue, pull request, review,
and test process. Keep generated local Harness configuration, `.sdd/`,
and scratch `specs/` out of repository history.

### Workflow expectations

When working on SDD Workflow:

1. Test affected Skills and project templates through the Harness.
2. Check the affected Python project scripts and their actual `uv` invocations.
3. Keep `specify → review-spec → tasks → implement` and the frozen artifact
   boundaries intact.

### Testing deterministic behavior

Behavioral changes to repository-maintained code or configuration that runs or
controls execution without an LLM require tests for both intended behavior
(positive cases) and relevant invalid inputs, failures, or prevented behavior
(negative cases). This includes the CLI, Python project scripts and tooling,
workflow step types, and execution wiring such as workflow shell steps and CI `run:`
steps. Existing tests count when they cover the changed behavior.

Bug fixes also need a regression test that fails before the fix and passes
afterward. If a baseline or an execution path cannot be tested automatically,
explain the limitation and provide reproducible evidence for the affected
success and failure paths. Prompt-only and other non-behavioral edits do not
require invented tests.

### Recommended validation flow

Start with focused tests. Before merging, run local CI on the clean candidate
in one native environment. Use Git, uv, Python 3.11+ and Node.js with npx.
ShellCheck is needed only when the checkout tracks shell scripts.

```bash
git fetch origin main
uv run --extra test python scripts/ci.py
```

The default base is `origin/main`. For another target, pass `--base <fetched-sha>`.
If the base has advanced beyond the branch, test the PR merge commit in a
separate checkout. Verify its parents match the current base and PR head.
Run only reviewed code locally. Record the SHAs, platform, test counts and
skips in the PR. Repeat validation if the candidate changes. A failing command
stops the run. Include [manual testing](#manual-testing) for Skill and workflow
changes. One native run suffices across Windows and WSL.

The [local runner](scripts/ci.py) checks the complete diff, acceptance rules,
FileHelper boundaries, dependencies, Ruff, documentation and shell scripts.
It also checks the CLI, builds a wheel and runs the full suite against this
checkout with wheel tests enabled. CodeQL stays on GitHub. Maintainers can
squash merge a verified PR without manually dispatching pytest, subject
to repository rules and merge authorization.

### Automated checks

#### Wheel contents and Harness handoff

```bash
SDD_TEST_WHEEL=1 .venv/bin/python -m pytest tests/contract/test_core_wheel.py -q
```

On Windows PowerShell, set `$env:SDD_TEST_WHEEL = '1'` and use
`.\.venv\Scripts\python.exe`. Run this when changing packaging, Core
installation, or the workflow handoff. It does not replace real Harness UAT.

#### Running the full test suite

Complete the [local environment setup](docs/how-to/local-development.md),
then run `pytest` through this checkout's interpreter:

```bash
.venv/bin/python -m pytest tests -n auto -q
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -n auto -q
```

Explicit environment paths prevent tests from importing another checkout's
editable install. Start with the affected test files (omit `-n auto` for
single-test `-k` runs); run the full suite with `-n auto` when the change
requires broader regression coverage.

See [Python version support](SUPPORT.md#python-version-support) for the routine
and release CI matrices, compatibility policy, and minimum-version
lifecycle.

#### Security checks

```bash
uvx --from pip-audit==2.10.0 pip-audit --disable-pip --require-hashes -r .github/security-audit-requirements.txt --progress-spinner off
```

This command audits the committed hashed requirements snapshot. Local, PR and
manual CI runs use the same snapshot so their results stay
deterministic. If dependency metadata changes, refresh and commit the snapshot
before auditing it:

```bash
uv pip compile pyproject.toml --extra test --universal --upgrade --generate-hashes --quiet --no-header --output-file .github/security-audit-requirements.txt
```

The scheduled CI audit resolves the runtime and `test` extra dependency set
across the supported Python and OS matrix to catch newly published advisories.
Upstream package releases drift over time, so even an unrelated PR touching
`pyproject.toml` can fail the `Lint & dependency audit` check until the committed file
is regenerated with the command above and re-committed.

The `lint.yml` job compares the PR merge commit with its target base SHA.
Manual runs compare the selected commit with its first parent.
It runs [acceptance lint](#lint-first), the FileHelper
boundary check, Ruff, documentation lint, shell checks, and the committed
dependency audit in one job with shared checkout and tool setup.
Independent checks still run after another check fails, and any failure fails
the job. The scheduled dependency-audit matrix runs separately.

#### Shell scripts

```bash
git ls-files -z -- '*.sh' | xargs -0 shellcheck --severity=error
```

The CI `lint.yml` ShellCheck step currently reports and blocks only
error-severity findings. Warnings such as SC2155 are intentionally outside this
check until a follow-up cleanup tightens the threshold.

### Manual testing

#### Testing setup

Build and test the current checkout's wheel first. For end-to-end onboarding
use [the install guide](docs/installation.md) in a separate project, with a
Git source pinned to the revision under test. `sdd-init` discovers the
Harness's local paths; do not substitute another checkout's editable install.

#### Manual testing process

Run each affected Skill in the Harness and verify the files it owns. For the
canonical workflow, start with Specify, record a human review verdict, then
run Tasks and Implement. Verify evidence without changing the frozen contract.

For onboarding changes, verify that a Harness with native discovery and
dispatch needs no redundant Skill copies or mapping. Check that a Harness
requiring local configuration gets only the necessary connection. A new or
changed setup must exercise one real handoff, a human gate decision, and
checkpoint recovery in a scratch project; a verified, unchanged setup must
reuse the installation without reinstalling or starting another test run.
Check that missing managed files can be repaired at the same pin, but that
declining a pin change leaves the installation untouched. Record the exact
OS and shell versions.

#### Reporting results

Paste this into your PR:

```markdown
## Manual test results

**Harness**: [...] | **OS/Shell**: [...] | **Source pin**: [...]

| Skill or workflow | Result and evidence |
|----------------|-------|
| `sdd-specify` | |
```

#### Determining which tests to run

| Surface | Relevant tests |
| --- | --- |
| Command or artifact templates | Render and run each Skill that owns or consumes them, including prerequisites |
| Python project scripts | Test affected script contracts and every direct or transitive Skill caller |
| Installer, renderer, packaging | Check the built wheel and run `sdd-init` in a clean project |
| Workflow engine or handoff | Test affected commands, pauses and resumes, and the full `sdd` workflow |

## AI contributions in SDD Workflow

> [!IMPORTANT]
>
> If you are using **any kind of AI assistance** to contribute to SDD Workflow,
> it must be disclosed in the pull request or issue.

We welcome and encourage the use of AI tools to help improve SDD Workflow! Many valuable contributions have been enhanced with AI assistance for code generation, issue detection, and feature definition.

That being said, if you are using any kind of AI assistance (e.g., agents, ChatGPT) while contributing to SDD Workflow,
**this must be disclosed in the pull request or issue**. When AI assistance was used, the disclosure must name:

- **The agent/tool** — e.g., GitHub Copilot, Claude Code, ChatGPT.
- **The model(s)** — e.g., Claude Opus 4.x, GPT-5.
- **The settings/mode** — e.g., reasoning effort, and whether it ran autonomously or under human supervision.
- **The extent** — e.g., documentation comments vs. code generation.

If your PR responses or comments are being generated by an AI, disclose that as well, naming the same agent, model(s), settings/mode, and extent.

As an exception, trivial spacing or typo fixes don't need to be disclosed, so
long as the changes are limited to small parts of the code or short phrases.
The trivial-fix exception does not waive the disclosures below for agents acting
on behalf of a contributor.

An example disclosure:

> Implemented with GitHub Copilot using Claude Opus 4.x in agent/autonomous mode; code generation.

Or a more detailed disclosure:

> I consulted ChatGPT (GPT-5, default settings, human-supervised) to understand the codebase, but the solution
> was fully authored manually by myself.

Failure to disclose this is first and foremost rude to the human operators on the other end of the pull request.

To be clear, this disclosure does not change the level of scrutiny a contribution receives — the same evidence bar applies to
everyone, human and AI-assisted alike. It simply gives maintainers visibility into which models and settings are being used and to
what extent, which in turn helps us judge whether our [`AGENTS.md`](./AGENTS.md) guidance needs refinement over time.

In a perfect world, AI assistance would produce equal or higher quality work than any human. That isn't the world we live in today, and in most cases
where human supervision or expertise is not in the loop, it's generating code that cannot be reasonably maintained or evolved.

### Agent-authored Git and review activity

For an agent acting on behalf of a contributor, disclosure is continuous: the
PR body, each agent-authored commit, and each AI-generated PR comment or reply
must independently identify the agent's involvement. A PR-body disclosure does
not cover later commits or review rounds.

- **Before opening a PR:** Check whether the filing account already has three
  open PRs in this repository. If so, explain that another submission may
  receive lower review priority and obtain the filer's explicit permission.
  Without it, including during autonomous operation, leave the work on a branch
  and report that confirmation is required.
- **For every agent-authored commit:** Include an `Assisted-by:` trailer naming
  the actual agent and model and whether it acted `autonomous` or `supervised`,
  for example, `Assisted-by: GitHub Copilot (model: Claude Opus 4.8, autonomous)`.
  Use `model: unknown` only if the model genuinely cannot be determined. Use
  `supervised` only if a human authored or line-by-line reviewed the change
  before commit. Do not hide agent authorship behind the operator's git
  identity or remove tool-generated `Co-authored-by:` trailers.
- **For each AI-generated PR comment:** Identify the contributor on whose
  behalf it is posted, the agent, model, settings/mode, and extent of AI
  involvement. Restate this in every review-round summary, not just the PR
  body. Post one top-level summary per round with the changes and commit SHA;
  reply inline only for disagreement, deferral, or a non-obvious fix, and keep
  those replies brief. Do not resolve conversations on a reviewer's behalf.
  Avoid emoji, celebratory framing, checklist mirroring, and restating the
  reviewer's comments. Re-request review once, after all feedback is addressed.

Fast responses do not replace disclosure: do not post an unexplained "Done" or
push an undisclosed fix moments after review. Do not claim personal human review
or testing for an automated change; describe the automation truthfully.

### What we're looking for

When submitting AI-assisted contributions, please ensure they include:

- **Clear disclosure of AI use** - You are transparent about AI use, naming the agent/tool, model(s), settings/mode, and the degree to which you're using it for the contribution
- **Human understanding and testing** - You've personally tested the changes and understand what they do
- **Clear rationale** - You can explain why the change is needed and how it fits within SDD Workflow's goals
- **Concrete evidence** - Include test cases, scenarios, or examples that demonstrate the improvement
- **Your own analysis** - Share your thoughts on the end-to-end developer experience

### What we'll close

We reserve the right to close contributions that appear to be:

- Untested changes submitted without verification
- Generic suggestions that don't address specific SDD Workflow needs
- Bulk submissions that show no human review or understanding

### Guidelines for success

The key is demonstrating that you understand and have validated your proposed changes. If a maintainer can easily tell that a contribution was generated entirely by AI without human input or testing, it likely needs more work before submission.

Contributors who consistently submit low-effort AI-generated changes may be restricted from further contributions at the maintainers' discretion.

Please be respectful to maintainers and disclose AI assistance.

## Resources

- [Documentation Index](./docs/README.md)
- [Unified SDD Workflow Scenarios](./docs/workflows/scenarios.md)
- [How to Contribute to Open Source](https://opensource.guide/how-to-contribute/)
- [Using Pull Requests](https://help.github.com/articles/about-pull-requests/)
- [GitHub Help](https://help.github.com)

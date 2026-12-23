# SDD Workflow

Run the unified [SDD Workflow](docs/overview/core.md) from a feature request, or pick one Skill to clarify a requirement, investigate existing code, or audit gaps in a delivery. See [artifact contracts](docs/reference/scenario-contracts.md) and [Skills reference](docs/reference/agentic-sdd.md).

[Set up the project](#installation-and-setup) first. The prompts below follow one feature, exporting filtered orders. Select a Skill using your coding agent’s own syntax and paste the prompt, substituting your feature details.

## Choose a scenario

Use the unified `sdd-workflow` entry (`workflow run sdd --input "goal=..."`) to
route any goal through five upstream spec producers (`sdd-specify`,
`sdd-research`, `sdd-refactor`, `sdd-bug`, and read-only `sdd-converge`), one
unified `sdd-tasks` planner, one unified `sdd-implement` executor, and
structured human acceptance with exact version/scope signoff binding. All
thirteen atomic Skills remain available on their own (including
`sdd-constitution` for principles and delivery phase). See
[client setup, review and recovery](docs/workflows/scenarios.md).

Every feature contract needs `spec.md` and expectation-only `uat.md`. Any UI or
interaction change also requires a standalone `prototype.html`. Review it as
the exact UI to deliver. For work that preserves the interface and interactions,
such as an internal refactor, Specify records `NOT_APPLICABLE` and the reason
in `spec.md` and omits HTML. Execution evidence and human decisions live in
separate `EVD-###` and `DEC-###` records rather than mutating `uat.md`.

## Run the workflow

Send this prompt to your coding agent to define and freeze a contract with `sdd-workflow`:

```text
Start the specify workflow. Support agents need a CSV of all orders matching
the current filters, across all pages. Include only order ID, order date
and time, and amount. Show me spec.md, interactive prototype.html, and
expectation-only uat.md for review without starting development yet.
```

During review, approve (`CONTRACT_APPROVED`) or request changes. Once approved,
invoke `sdd-workflow` with a delivery goal to authorize delivery and execute `sdd-tasks`,
`sdd-implement`, the deliverable check, and `sdd-converge`.

## Pick a Skill by situation

### Explore the request

**`sdd-align` · Align a requirement using the repository DSL corpus**

```text
Use the orders screen and existing use cases to output a structured Requirement
Alignment Contract distinguishing exporting the current page, selected rows,
and all matching orders. Once I confirm, record the agreed DSL symbols in
.sdd/memory/domain.md.
```

**`sdd-align` · Align a proposed solution across component boundaries**

```text
Output a structured Solution Alignment Contract comparing direct download and
background file generation using the repository DSL and Constitution component
IDs. Starting at the Export action, trace data flow, waiting state, and failure
retry behavior.
```

**`sdd-research` · You need to know which parts of the existing system you can reuse**

```text
Trace the order filters from the UI through the query API to the data model.
Draw a sequence diagram, identify where pagination and access checks happen,
cite the source locations, and flag branches that lack test coverage.
```

**`sdd-research` · You need to compare technical options**

```text
Run a TECH evaluation for a 100,000-order export. Compare streaming the
download with generating a file in the background on memory use, timeout
risk, and recovery cost. Date and cite sources, and flag assumptions to test.
```

**`sdd-constitution` · A rule should apply across features**

```text
Use the repository research and system boundaries to update the constitution.
Bulk reads must enforce the same access rules as individual reads. Identify
affected subsystems and ask me to resolve any conflicts.
```

### Prepare the spec and acceptance scenarios

**`sdd-specify` · You want to try the feature before building it**

```text
Support agents need a CSV of all matching orders across pages, with only
order ID, order date and time, and amount. Create spec.md, an interactive
prototype.html, and expectation-only acceptance scenarios in uat.md covering
multiple pages, no matches, and missing export permission.
```

**`sdd-clarify` · The spec leaves a decision open before task breakdown**

```text
Review the no-results case in the order export spec. Should we disable
export or allow a CSV with just the header? Ask one question at a time
and record my decisions in spec.md.
```

**`sdd-checklist` · Reviewers need to assess the quality of the requirements**

```text
Create a requirements review checklist for pagination scope, currency units,
time zone, permission errors, and empty results. Make each question
answerable by reading the spec.
```

### Deliver an approved feature

**`sdd-tasks` · The spec, prototype, and acceptance scenarios have passed review**

```text
Turn the approved order export contract into dependency-ordered work packages
in tasks.md. Link each package to its requirements and acceptance scenarios.
Leave technical choices for implementation.
```

**`sdd-analyze` · You want to catch gaps before coding starts**

```text
Compare spec.md, prototype.html, uat.md, and tasks.md. Flag any place
where “all matching orders” became “current page” and check that a task
covers denied access. Cite the locations of conflicts and omissions.
```

**`sdd-implement` · The tasks are ready to build and verify**

```text
Implement order export from tasks.md. Choose a technical approach consistent
with the constitution. Run each acceptance scenario in uat.md against the
real build, record EVD-### evidence separately without modifying uat.md, and
explain any scenario you couldn't run.
```

**`sdd-converge` · You need to find remaining work in an existing implementation**

```text
Check the code against the approved spec, prototype, acceptance scenarios,
and constitution. Look for skipped pages and unauthorized exports. Return a
read-only `CONVERGED` or `REMEDIATION_SPEC_READY` specification without
editing tasks.md or code.
```

### Keep the repository clean

**`sdd-cleanup` · A replaced feature still leaves specs, code, or tests behind**

```text
The new export flow replaced the old single-page export. Starting from a
clean working tree, list what can be deleted under our delivery phase and
wait for my confirmation. Then delete it and show that nothing still refers to it.
```

## Installation and setup

With `uv` and Git available, install the global onboarding Skill from a
tested commit or release tag in this repository. No global CLI install is needed:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

Open the project in your Harness and invoke `sdd-init`. It installs the
project's Core files under `.sdd/`, initializes or updates the repository's
top-level `AGENTS.md`, exposes the Skills using the Harness's own
conventions, and verifies the handoff. Use `--dest <directory>` at
bootstrap if your Harness does not read Skills from `~/.agents/skills/`.
The installer does not add a command to `PATH`.

**`sdd-init` · Set up SDD Workflow in a repository for the first time**

```text
Initialize SDD Workflow in this repository. Check that my coding agent can
discover thirteen atomic Skills and the unified `sdd-workflow` entry and report the verification results.
```

## About the project

SDD Workflow ships thirteen atomic Skills, five on-demand `sdd-implement`
guides, and the unified resumable `sdd` workflow (`sdd-workflow`) for
[Core workflows](docs/workflows/overview.md). The workflow engine checkpoints
deterministic progress and enforces read-only `validate` gates (zero `shell`
steps); your coding agent (the **Harness**) runs the Skills and reports their
results. Core does not install or start an agent.

SDD Workflow is the independently installable workflow subsystem of `sdd-workbench`.
The project also includes [SDD Terminal Workbench](https://github.com/bigsmartben/sdd-terminal-workbench),
the local terminal workbench for developers, and [SDD Harness](https://github.com/bigsmartben/sdd-harness),
the Chatbox for general users with planned mobile and desktop clients.

See the [documentation index](docs/README.md) for [installation](docs/installation.md),
the [quickstart](docs/quickstart.md), [five scenarios, human review, and recovery](docs/workflows/scenarios.md),
[artifact contracts](docs/reference/scenario-contracts.md), the [workflow CLI](docs/workflows/cli.md),
and [upgrades](docs/upgrade.md).
For repository changes, see [CONTRIBUTING.md](CONTRIBUTING.md).
See [NOTICE.md](NOTICE.md) for attribution and [LICENSE](LICENSE) for the MIT terms.

[简体中文](README.zh-CN.md)

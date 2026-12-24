# SDD Workflow

Express your goal through one unified project Skill — `sdd-workflow` — without choosing Roles, memorizing commands, or juggling separate vertical Skills. One Requirements Analyst aligns requirements and produces unified specification contracts across domains, independent QA verifies specifications and deliveries, and a deterministic Workflow Engine orchestrates six native Harness Roles across eight logical stages. See [Core overview](docs/overview/core.md), [artifact contracts](docs/reference/scenario-contracts.md), and [Roles & Commands reference](docs/reference/agentic-sdd.md).

[Set up the project](#installation-and-setup) first, then invoke `sdd-workflow` in your coding agent (Harness) with your goal.

## How it works

| Layer | Responsibility |
| --- | --- |
| **User-level bootstrap (`sdd-init`)** | Installed once via `uvx --from <approved-source> sdd install`. Onboards projects, maintains managed `AGENTS.md` entrypoints, registers native Harness Roles, and verifies handoff. |
| **Sole project runtime Skill (`sdd-workflow`)** | The single user-facing entry (`workflow run sdd --input "goal=..."`). Drives the Engine loop, dispatches requests to mapped native Roles, and surfaces strict-choice human confirmation gates with provenance (`--gate-source`). |
| **Six native Harness Roles** | `sdd-analyst` (Analyst), `sdd-architect` (Architect), `sdd-planner` (Planner), `sdd-implement` (Implementer), `sdd-qa` (context-isolated QA), and `sdd-cleanup` (explicit-only Cleanup). |
| **Fourteen on-demand Command modules & five Guides** | Stored under `.sdd/commands/` and `.sdd/commands/implement/guides/` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, `REFACTOR`). Loaded on demand by their owning Role — never registered as separate business Skills or Agents. |
| **Deterministic Workflow Engine** | Executes the single bundled `workflows/sdd/workflow.yml` (`checkpoint_schema: 3`), enforces strict-choice human gates, multi-domain matching & Clarify-to-Specify synchronization, read-only `validate` checks (`validate_contract`, `validate_qa_coverage`, `verify_authorization`, `compute_task_assignment`, `evaluate_cycle`, governance and exit guards), finite budgets, and idempotent resume with zero `shell` steps and zero human decision gates inside Stages 05–07. |

Human interaction is kept to two modes: (1) reading concise summaries or experiencing the interactive prototype and giving plain-language feedback in the same chat, and (2) making explicit strict selections at **three separate, independent mandatory gates** (never combined and never inferred from natural-language remarks):

1. **Requirement Confirmation** — confirm the concise requirement summary (goal, scope, exclusions, constraints, version basis) before authoring any specification or prototype.
2. **Prototype / Non-UI Spec Review** — experience `prototype.html` (for UI changes) or review the concise specification summary (when UI is `NOT_APPLICABLE`) to **freeze the specification only** (`REVIEW_APPROVAL`).
3. **Independent Delivery Authorization** — explicitly authorize full delivery, select and separately confirm a partial scope, or defer development (`DELIVERY_AUTHORIZATION`).

Internal engineering artifacts (`contract.json`, expectation-only `uat.json`, `tasks.json`, checklists, `EVD-###`, and `DEC-###`) remain versioned, schema-validated machine contracts for Agents and the Engine — read on demand by ID (including the declarative, data-only `.sdd/contracts/domain-rules.json` catalog covering 7 requirement types and 12 vertical domains) and updated atomically via controlled field-level writes (inspectable on demand, never required reading for routine reviews). Before any spec freeze or specialist work-package authorization, deterministic Engine checks and independent QA verify confirmed-scope coverage, applicable vertical-domain and cross-domain rules (100% per dimension, catching omitted domains and stale/empty evidence without masking failures behind global averages), while single-domain non-UI demands stay concise with zero unrelated questions or fabricated HTML. Pure governance, research, bug, or refactor requests never fabricate a Feature contract or touch `.sdd/feature.json`.

## Example goals with `sdd-workflow`

Send your intent directly to `sdd-workflow` (for example `$sdd-workflow` in Codex CLI or `/sdd-workflow` in other Harnesses):

- **Analyze and deliver a feature (Stages 01–07)**

  ```text
  Add order CSV export for all orders matching the active filters across all pages (order ID, timestamp, amount). Analyze and deliver it.
  ```

  Analyst aligns requirements for your **Requirement Confirmation**; after you confirm, Analyst authors the internal spec, UAT, and interactive prototype while QA reviews independently; you review and freeze the prototype/spec (**Prototype / Spec Review**), then separately grant **Delivery Authorization** (full or two-step partial scope); Planner, Implementer, and QA autonomously build, verify, and remediate in-scope gaps without asking extra business questions during Stages 05–07.

- **Specification and prototype only (Stages 01–04, no engineering)**

  ```text
  Only design and review the member points requirement and prototype — do not start development yet.
  ```

  Ends cleanly after Requirement Confirmation, QA review, and your freeze confirmation with zero delivery authorization prompt, zero Planner/Implementer calls, and zero code changes.

- **Fix a bug against an approved rule**

  ```text
  Per the approved login rule, accounts must lock after 5 failed attempts, but a 6th login still succeeds. Reproduce and fix it.
  ```

  Analyst triages `F-###` with reproduction evidence, you confirm fix scope, and the unified Planner → Implementer (BUGFIX guide) → QA loop delivers before/after regression proof.

- **Combined Research + Runnable Demo + Conditional Integration**

  ```text
  Research local full-text search, build an isolated runnable Demo, and integrate it only if feasible.
  ```

  Tracks Research, Demo, and conditional Feature obligations separately; falsified research blocks only feasibility-dependent integration while independent Demo verification still runs honestly.

- **Read-only compliance audit (zero writes)**

  ```text
  Only audit whether the current implementation matches the approved spec — do not modify anything.
  ```

  `sdd-qa` runs strictly read-only `speckit.converge(AUDIT)` and returns the scoped gap report immediately without touching `tasks.json`, code, or requesting fix authorization.

- **Explicit domain alignment or retired asset cleanup**
  - Ask explicitly to align domain terms in `.sdd/memory/domain.md` (`speckit.align` via `sdd-analyst`, strictly isolated from normal runs).
  - Ask explicitly to clean up retired assets (`speckit.cleanup` `PLAN` → human confirmation → `base_commit` recheck → `APPLY` via `sdd-cleanup`, never triggered automatically).

See [stages, review gates, and recovery](docs/workflows/scenarios.md) for full details.

## Installation and setup

With `uv` and Git available, install the global `sdd-init` onboarding Skill from a tested commit or release tag in this repository (no global CLI on `PATH`):

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

Open your repository in your Harness (Codex, AGY, CodeBuddy, or GitHub Copilot CLI) and invoke `sdd-init`. It:

1. Installs Core assets into `.sdd/` (`.sdd/roles/`, `.sdd/commands/`, `.sdd/contracts/`, `.sdd/scripts/`, `.sdd/templates/`, and the sole project Skill `.sdd/skills/sdd-workflow/SKILL.md`).
2. Mechanically initializes or updates the managed SDD entrypoint block in `AGENTS.md` (preserving user content; ongoing architectural governance belongs to `sdd-architect`).
3. Generates native Harness Role definitions for the six Roles from `contracts/roles.json`, retires unmodified legacy vertical Skill copies (including `sdd-tasks`), and verifies discovery and handoff.

Use `--dest <directory>` at bootstrap if your Harness does not read global Skills from `~/.agents/skills/`.

```text
Initialize SDD Workflow in this repository. Register the sole `sdd-workflow` Skill and the six native Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implement`, `sdd-qa`, `sdd-cleanup`), retire legacy vertical Skill copies, and verify discovery and handoff.
```

## About the project

SDD Workflow is the independently installable workflow subsystem of `sdd-workbench`, alongside [SDD Terminal Workbench](https://github.com/bigsmartben/sdd-terminal-workbench) and [SDD Harness](https://github.com/bigsmartben/sdd-harness).

See the [documentation index](docs/README.md) for [installation](docs/installation.md), the [quickstart](docs/quickstart.md), [stages, review, and recovery](docs/workflows/scenarios.md), [artifact contracts](docs/reference/scenario-contracts.md), the [workflow CLI](docs/workflows/cli.md), and [in-place upgrades](docs/upgrade.md).
For repository changes, see [CONTRIBUTING.md](CONTRIBUTING.md).
See [NOTICE.md](NOTICE.md) for attribution and [LICENSE](LICENSE) for the MIT terms.

[简体中文](README.zh-CN.md)

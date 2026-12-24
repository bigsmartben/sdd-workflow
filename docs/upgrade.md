# Upgrade Core

Core uses `sdd-init` and a pinned engine. Existing specs, constitutions,
evidence records, decisions, and custom YAML/Skills/Roles remain project files.
Review `.sdd/` and your Harness configuration before changing the pin.

Core uses `.sdd/` as its only project directory. It does not discover,
migrate, or remove a previous `.specify/` installation.

To upgrade, follow [installation](installation.md) with the new commit or tag
and approve the project upgrade when prompted:

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<new-commit-or-tag>' sdd install
```

Then invoke `sdd-init` in the target project's Harness. An approved upgrade
refreshes unmodified managed files, reports user-modified files or naming
conflicts without silently overwriting them, and keeps user assets intact.

## Human-interaction minimization & separate mandatory gates (Issue #87)

Issue #87 stays backward-compatible with `checkpoint_schema: 3`, existing
`sdd workflow` commands, `request_id` handoff, and historical `DEC-###` files
(`human-decision.schema.json` remains `1.0` with additive `REQUIREMENT_CONFIRMATION`
and optional `source` provenance fields):

- **Three separate mandatory strict-choice gates**: new runs under
  `workflows/sdd/workflow.yml` enforce `confirm-requirements` before `AUTHOR`,
  freeze-only `review-prototype` / `review-spec-summary` (`REVIEW_APPROVAL`
  only; combined `approve-and-authorize` is removed), and separate
  `DELIVERY_AUTHORIZATION` (`authorize-post-freeze-delivery`,
  `authorize-delivery`, `authorize-after-reverify`, `authorize-upstream-delivery`,
  plus two-step partial-scope confirmation).
- **Cryptographic gate provenance (`--gate-source`)**: strict-choice mandatory
  gates require `--gate-source <attestation.json>` pointing to a signed
  `sdd_gate_attestation` JSON file (`sshsig`, namespace `sdd-workflow-gate-v1`)
  verified against the external OS-home `gate-allowed-signers` allowlist
  outside the project root (created by a trusted Harness signer or out-of-band
  via `sdd workflow attest`), alongside a single `--gate-response
  "<gate_id>=<exact-option>"`. Self-asserted inline tokens, unsigned workspace
  JSON receipts, and raw TTY/PTY stdin are rejected; when no external trust
  anchor is configured, the run stays `PAUSED` and surfaces the capability
  boundary. Non-strict custom gates and recovery `retry`/`abort` gates continue
  working unchanged.
- **In-flight runs**: already-started v3 runs continue using their saved
  workflow snapshot; new runs automatically use the updated `workflow.yml`.

## In-place switch to Role-based SDD (`checkpoint_schema: 3`, Issue #84)

This release switches Core in place to **one** runtime project Skill
(`sdd-workflow`), **six** native Harness Roles (`sdd-analyst`, `sdd-architect`,
`sdd-planner`, `sdd-implement`, `sdd-qa`, `sdd-cleanup`), **fourteen**
on-demand Command modules (`.sdd/commands/`), and **five** on-demand
`implement` guides (`.sdd/commands/implement/guides/`). Legacy vertical-Skill
distribution, `sdd-tasks`, legacy `skill`-field request dispatch, and pre-v3
checkpoint continuation are retired with zero compatibility shims or dual-track
fallbacks.

On an approved upgrade:

1. Run `core status --json` to inspect locally modified files and any pre-v3
   `legacy_runs` (`checkpoint_schema < 3`, including v1 and v2 checkpoints).
2. Run `core install --json` (or invoke `sdd-init`):
   - Materializes `.sdd/roles/` (6 Roles), `.sdd/commands/` (14 Commands + 5
     guides), updated `.sdd/contracts/` (`roles.json`, `asset-ownership.json`
     v2.0, `step-request.schema.json`, `step-outcome.schema.json`), and the
     sole `.sdd/skills/sdd-workflow/SKILL.md`.
   - Automatically removes unmodified managed copies of all 13 retired
     vertical Skills (`sdd-specify`, `sdd-tasks`, `sdd-implement`,
     `sdd-research`, `sdd-refactor`, `sdd-bug`, `sdd-converge`, `sdd-align`,
     `sdd-clarify`, `sdd-checklist`, `sdd-analyze`, `sdd-constitution`,
     `sdd-cleanup`), `sdd-triage`, and `sdd-wf-*` launcher Skills.
   - Runs `adapt_roles.py` to generate native Harness Role files and clean up
     unmodified retired vertical Skill copies in Harness directories; reports
     conflicts if any user-modified file collides with managed names.
   - Preserves `.sdd/memory/`, `specs/`, `bugs/`, `refactors/`, `tests/explore/`,
     decisions, evidence, and custom user YAML/Skills/Roles untouched.
3. Verify `workflow list` contains `sdd`, `.sdd/skills/` exposes ONLY
   `sdd-workflow`, `.sdd/roles/` exposes all 6 Roles (zero `sdd-tasks`), and
   `adapt_roles.py check` reports clean native Role discovery with zero
   remaining retired vertical Skill copies.
4. Pre-v3 workflow runs (`checkpoint_schema` 1 or 2, or runs referencing
   `type: shell` or retired bundled workflow IDs) are surfaced under
   `legacy_runs` and rejected strictly read-only by `workflow next`,
   `workflow resume`, and `workflow complete` without mutating a single byte on
   disk. Start new work with `sdd workflow run sdd --input "goal=..."`.
5. Existing `tasks.md` files containing retired `[BUILD]` tasks remain rejected
   (`RETIRED_TASK_TYPE`) until explicitly reclassified via `speckit.tasks`
   (`sdd-planner`) to `FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`, or `REFACTOR`.

## Retired workflow `type: shell` step (#78)

`ShellStep` (`type: shell`) remains removed from the workflow engine registry.
Definitions containing `type: shell` fail validation and execution explicitly,
unfinished legacy shell runs are rejected read-only, and completed historical
runs remain readable via `workflow status`, `workflow definition`, and
`workflow next` (`type: "done"`).

Repeat [connection setup](workflows/scenarios.md#connect-the-client) for each
installed client after a pin or path change. To roll back, disconnect new
handlers first, restore the previous reviewed pin and matching assets, and keep
run directories and user evidence intact.

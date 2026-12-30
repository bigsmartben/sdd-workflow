# Unified SDD workflow in an existing Harness

After [installation](../installation.md), invoke the **sole shared runtime project Skill**
`sdd-workflow` (`.agents/skills/sdd-workflow/SKILL.md`) using your Harness's native syntax
(e.g., `$sdd-workflow` in Codex CLI or `/sdd-workflow` in compatible Harnesses) from the
project root. You never need to choose Roles, memorize Commands, maintain per-CLI Role
files, or invoke retired vertical Skills.

| Goal / Branch | Example request | Stages & what to review |
| --- | --- | --- |
| Specify (with optional delivery) | Define and deliver CSV export for filtered orders across pages (or specify only without engineering). | Stages 01–04 with three separate, independent strict-choice gates: (1) Analyst classifies Entry, Requirement Types, and applicable Vertical Domains on demand via `.sdd/contracts/domain-rules.json` (anchoring to `SYS/SUB/CMP` boundaries, excluding non-applicable domains, and merging equivalent questions within the unified budget) before **Requirement Confirmation** (`confirm-requirements`); (2) Architect runs `sdd.govern(PROPOSE)`, Analyst authors internal `contract.json` (v2.0), `uat.json` (v1.0), and applicable `prototype.html` (with atomic `sdd.specify(CLARIFY)` updates in place), deterministic `validate_contract` checks bidirectional scope/obligation integrity, independent QA (`sdd-qa`) runs `analyze(SPEC_REVIEW)` (no `tasks.json`) and Engine `validate_qa_coverage` verifies 100% per-dimension coverage before **Prototype / Non-UI Spec Review** (`review-prototype` / `review-spec-summary`) freezes the specification only (`REVIEW_APPROVAL`, persisted by Engine); (3) when engineering is requested, a separate **Delivery Authorization** gate (`authorize-delivery`) authorizes full scope, two-step partial scope, or defer. Spec-only goals exit after freeze with zero Planner/Implementer calls. |
| Architecture / Governance | Propose and ratify cross-system boundary or delivery-phase governance updates. | On first use, review and apply the full charter before formal work. For later revisions, after Requirement Confirmation, Architect (`sdd-architect`) produces read-only candidate designs (`sdd.govern(PROPOSE)`), human confirms `GOVERNANCE_DECISION`, Architect applies (`sdd.govern(APPLY)`) to `.sdd/governance.json`, and Engine re-baselines governance. Governance approval never unlocks feature engineering without a separate `DELIVERY_AUTHORIZATION`. Governance-only goals exit without fabricating a Feature or tasks. |
| Research / Demo / Combined | Research local full-text search, build an isolated runnable Demo, and integrate if feasible. | Architect investigates (`sdd.research`) into `tests/research/<slug>.json` or `tests/explore/<EXP-###>-<slug>/package.json` with full clarified requirement context, tracks Research, Demo, and conditional Feature obligations separately, and passes independent QA review + `validate_qa_coverage` before isolated authorization; falsified research blocks only dependent integration while independent Demo runs under `tests/explore/<EXP-###>-<slug>/` without touching `.sdd/feature.json`. |
| Deliver (from approved spec) | Deliver approved contract `specs/001-wrong-char-retry/v1/contract.json` for scope `FR-001`. | Engine `verify_authorization` checks contract/review/governance/auth deterministically (and enforces Engine gate-record binding and separation from `REVIEW_APPROVAL`); if valid, jumps straight to Stages 05–07 (Planner `tasks` anchored to `SYS/SUB/CMP` boundaries → `stage05_review_snapshot` → QA `TASK_REVIEW` → `validate_stage05_review` binding planning/source/auth/governance digests, version, authorization, domain/cross-domain rules, and QA severity consistency → Engine `compute_task_assignment` → Implementer `implement` → QA unified `converge(VERIFY)` → Engine persists `evidence/state/deliver-exit.json` `READY_FOR_ACCEPTANCE`). Zero human decision gates inside Stages 05–07. |
| Bug | Reproduce and fix login lockout defect `F-001` against an approved rule. | Architect triages `bugs/<id>/bug-package.json` (`sdd.bug(TRIAGE)`) with clarified scope and `F-###` reproduction (separating `SPEC_CONFORMING` rule changes from `FIX` scope); independent QA + `validate_qa_coverage` guard pre-authorization; human approves minimal `FIX_AUTHORIZATION`; unified Stages 05–07 Planner → Implementer (BUGFIX guide) → QA loop proves fail-before/pass-after regressions. |
| Refactor | Refactor retry scoring responsibility or migrate storage across modules. | Architect authors `refactors/<REF-###>/<vN>/work-package.json` (`sdd.refactor(SPECIFY)`) with clarified scope and dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`, including per-type targets for `COMPOSITE`), independent QA + `validate_qa_coverage` review before authorization, human approves `REFACTOR_AUTHORIZATION`, Stages 05–07 execute and verify dual baselines. |
| Independent Audit (`AUDIT`) | Only audit whether the current implementation matches the approved spec — do not modify. | `sdd-qa` runs strictly read-only `sdd.converge(AUDIT)` and returns a scoped report immediately with zero writes, zero tasks, and zero fix-authorization prompts. If the user explicitly requests fixes and gaps exist, Engine verifies authorization before entering Stage 05. |
| Independent Acceptance (`ACCEPT`) | Run formal human UAT on a fresh `READY_FOR_ACCEPTANCE` build. | Stage 08: Engine `accept_entry_readiness` verifies current-version exit, Engine persists UAT feedback rounds in `<FEATURE_DIR>/acceptance.json`, deviations route through Architect `sdd.bug(TRIAGE)` + `FIX_AUTHORIZATION` + Stages 05–07 (requiring fresh-version `READY_FOR_ACCEPTANCE` before re-acceptance), and exact three-way `ACCEPTANCE_SIGNOFF` binds human choice, `DEC-###`, and closeout state `evidence/state/accept-exit.json`. |
| Explicit Cleanup (`CLEANUP`) | Explicitly delete wholly retired tracked assets from a clean Git tree. | `sdd-architect` · `sdd.refactor(CLEANUP_PLAN)` → human plan confirmation (`CLEANUP_CONFIRMATION` persisted by Engine) → deterministic `cleanup_plan_check` (`base_commit` & clean tree) → `sdd-implementer` · `sdd.implement(CLEANUP_APPLY)`; any drift invalidates confirmation and returns to `CLEANUP_PLAN`. |

Five logical Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`,
`sdd-implementer`, `sdd-qa`) own the nine on-demand Command modules under
`.sdd/commands/` and five `implement` guides under
`.sdd/commands/implement/guides/` (`FEATURE`, `BUGFIX`, `RESEARCH`, `DEMO`,
`REFACTOR`; retired `BUILD` is rejected). Legacy vertical Skills (including
`sdd-tasks`), retired `sdd-cleanup`, and retired commands (`sdd.align`,
`sdd.clarify`, `sdd.checklist`, `sdd.constitution`, `sdd.architect`,
`sdd.cleanup`) are removed and never dispatched.

## Connect the client

Run `sdd-init` once per supported Harness (Codex CLI, agy CLI, or GitHub Copilot CLI).
`sdd-init` installs `.sdd/` Core assets and the sole shared project Skill
`.agents/skills/sdd-workflow/SKILL.md`, maintains the mechanical `AGENTS.md` index, and
creates five native Role instances using the confirmed local model mapping.
The Harness uses these bindings for command requests. Optional local stop-check hooks (`guard.py` and
`verify.py`) remain private under `.sdd/connection/` and are independent of base onboarding.
Never grant trust on behalf of the user.

| Client | Shared project Skill & optional Hook | Verification |
| --- | --- | --- |
| Codex CLI | `.agents/skills/sdd-workflow/SKILL.md` (and optional `.codex/hooks.json`) | Confirm shared `sdd-workflow` discovery; inspect `/hooks` after trust approval if continuation hooks are enabled. |
| agy CLI | `.agents/skills/sdd-workflow/SKILL.md` | Confirm shared `sdd-workflow` discovery and context-isolated `sdd-qa` verification. |
| GitHub Copilot CLI | `.agents/skills/sdd-workflow/SKILL.md` | Confirm shared `sdd-workflow` discovery and `AGENTS.md` instruction inheritance. |

When policy, trust, runtime permissions, configuration changes, or unsupported versions
prevent or invalidate continuation hooks, `sdd-workflow` and the manual driver loop below
continue working normally.

## Capability evidence

The global `sdd-init` Skill includes a client-neutral capability verifier (`verify.py`) for
optional continuation hooks. From the target root run:

```text
uv run --no-project --python ">=3.11" --with "<pin>" python -I -X utf8 "<skills>/sdd-init/verify.py" --client "<name>" --version "<version>" --environment "<OS and shell>" --config "<project-relative file>" --lab "<scratch root>"
```

The verifier compares normalized, redacted traces against Engine checkpoints, `request_id`,
expected `operation`/`role`/`mode` (and recorded `invoked_role`/`invoked_mode`), actual
QA context isolation (`HC-005`), cross-role deliverable continuity (`HC-006`, without
requiring a fixed session count), and produced artifacts. Missing or simulated observations
remain unverified; contradictory live evidence fails. When local hook configuration changes,
`guard.py` automatically pauses continuation until `verify.py` re-verifies the updated setup.

### Interruption evidence (HC-010)

Keep the existing Stop, permission, interruption, clarification and gate observations.
Include an ordered `observed.lifecycle` array in the same hashed live trace. These
are normalized snapshots from scratch runs. The Harness maps its own events to them.
Capture the pending Run before work resumes. Each row contains `event`, a stable
redacted `session`, the Run's `state.json` SHA-256 in `checkpoint`, and the session's
Guard `binding` after the event (empty object when released). Also record `peer`
with the same three observation fields (`session`, `checkpoint`, `binding`) for
another bound session kept idle throughout. Both checkpoints and the peer binding
must stay unchanged.

| Event | Observation |
| --- | --- |
| `bind`, `interrupt` | The active binding for the Run clears on normal interruption. |
| `bind`, `exit` | Bind the Run again and interrupt without cleanup. Capture the active binding before and after exit and the empty `cleanup_events` list. |
| `chat` | Ordinary input in a fresh session finishes freely. Leave the original binding untouched. |
| `reopen` | Reopen the original session. Capture its stale binding as `previous` before the Harness handles reopening. A passive reopen may defer release until user input. Manual cleanup invalidates the probe. |
| `chat` | Ordinary input in that original session finishes freely with the old binding released. |
| `explicit_resume` | Explicitly request recovery there. Rebind the same Run and record the pending `request_id` returned by `workflow next` before execution. |

Record `action` on both chat rows and reopen. Use `allow` only when the Harness
neither reminded, blocked completion, nor initiated workflow work. Keep the
native event log for diagnosis. Missing lifecycle evidence requires a new probe.

## What happens on Stop

The shared `guard.py` maps a client and native session ID to a project-specific opaque key.
The Harness must keep old bindings out of Stop checks on reopen or fresh input.
Release stale bindings before ordinary chat and bind only for an explicit start,
recovery, or gate response. Preserve reminder history during internal continuation.
Release on interruption, permissions, clarification, cancellation, or session end.
If this ordering cannot be guaranteed, use manual recovery. Guard's only Engine call
is read-only `workflow next`, advising at most one reminder per `request_id` and never
dispatching Roles or deciding human gates.

## Recovery without hooks

Use `uvx --from "<pin>" sdd` for ENGINE. Find a lost ID with
`ENGINE workflow status --json` and verify the project and saved definition (`checkpoint_schema: 4`,
`data_contract_version: 3`; pre-v4 runs are rejected read-only and must not be resumed). Run these
commands one at a time per the [driver protocol](cli.md#driver-protocol):

```text
ENGINE workflow next <run_id> --json
ENGINE workflow definition <run_id> --json
ENGINE workflow complete <run_id> --request <id> --status completed --role <invoked_role> --mode <invoked_mode> --evidence <verified-path> --result '<json>' --json
ENGINE workflow complete <run_id> --request <id> --status failed --role <invoked_role> --mode <invoked_mode> --error "<reason>" --json
ENGINE workflow resume <run_id> --gate-response "<gate_id>=<human-choice>" --json
```

Compare `request_id`, `operation`, `role`, `mode`, and `attempt` with existing work before
acting. A failed step retry issues a new `request_id` with incremented `attempt` (bounded by
`max_attempts`). Stale IDs, wrong roles/modes, nonexistent evidence paths, or invalid
strict-choice gate responses are rejected without mutating run state. Whole-run step budgets
(`workflow.max_steps`) persist across resumes and never reset.

## Reproduce the acceptance checks

See the [acceptance record](evidence/README.md) for automated test coverage, native Harness
status, and unverified manual CLI boundaries.

Automated checks live in `tests/skills/`, `tests/workflows/test_unified_sdd_workflow.py`,
`tests/workflows/test_issue84_role_based_sdd.py`, `tests/workflows/test_issue87_human_interaction.py`,
`tests/workflows/test_issue91_baseline_regressions.py`,
`tests/workflows/test_issue91_compositional_scenarios.py`,
`tests/test_issue91_domain_rules_and_coverage.py`, `tests/workflows/test_epic36_e2e.py`,
`tests/test_scenario_contracts.py`, and `tests/contract/test_core_wheel.py`. Run targeted
tests and wheel verification (`SDD_TEST_WHEEL=1`) in this checkout's `.venv`, and
record live Harness CLI evidence separately.

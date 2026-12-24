# Unified SDD workflow in an existing Harness

After [installation](../installation.md), invoke the **sole runtime project Skill**
`sdd-workflow` using your Harness's native syntax (e.g., `$sdd-workflow` in Codex CLI
or `/sdd-workflow` in compatible Harnesses) from the project root. You never need to
choose Roles, memorize Commands, or invoke retired vertical Skills.

| Goal / Branch | Example request | Stages & what to review |
| --- | --- | --- |
| Specify (with optional delivery) | Define and deliver CSV export for filtered orders across pages (or specify only without engineering). | Stages 01–04 with three separate, independent strict-choice gates: (1) Analyst classifies Entry, Requirement Types, and applicable Vertical Domains on demand via `.sdd/contracts/domain-rules.json` (excluding non-applicable domains and merging equivalent questions within the unified budget) before **Requirement Confirmation** (`confirm-requirements`); (2) Analyst authors internal `contract.json` (v2.0), `uat.json` (v1.0), and applicable `prototype.html` (with Clarify-to-Specify Engine synchronization whenever clarifications affect dependent artifacts), deterministic `validate_contract` checks bidirectional scope/obligation integrity, independent QA (`sdd-qa`) runs `checklist` + `analyze(SPEC_REVIEW)` (no `tasks.json`) and Engine `validate_qa_coverage` verifies 100% per-dimension coverage before **Prototype / Non-UI Spec Review** (`review-prototype` / `review-spec-summary`) freezes the specification only (`REVIEW_APPROVAL`); (3) when engineering is requested, a separate **Delivery Authorization** gate (`authorize-post-freeze-delivery`) authorizes full scope, two-step partial scope, or defer. Spec-only goals exit after freeze with zero Planner/Implementer calls. |
| Architecture / Governance | Propose and ratify cross-system boundary or delivery-phase governance updates. | Stages 02–05: After Requirement Confirmation, Architect (`sdd-architect`) produces read-only candidate designs (`PROPOSE`), QA reviews, human confirms `GOVERNANCE_DECISION`, Architect applies (`APPLY`) and Engine re-baselines governance. Governance approval applies governance updates only and never unlocks feature engineering without a separate `DELIVERY_AUTHORIZATION`. Governance-only goals exit without fabricating a Feature or tasks. |
| Research / Demo / Combined | Research local full-text search, build an isolated runnable Demo, and integrate if feasible. | Analyst investigates (`sdd.research`) with full clarified requirement context, tracks Research, Demo, and conditional Feature obligations separately, and passes independent QA review + `validate_qa_coverage` before isolated authorization; falsified research blocks only dependent integration while independent Demo runs under `tests/explore/<EXP-###>-<slug>/` without touching `.sdd/feature.json`. |
| Deliver (from approved spec) | Deliver approved contract `specs/001-wrong-char-retry/v1/contract.json` for scope `FR-001`. | Engine `verify_authorization` checks contract/review/governance/auth deterministically (and enforces Engine gate-record binding and separation from `REVIEW_APPROVAL`); if valid, jumps straight to Stages 05–07 (QA pre-task audit → Planner `tasks` → `stage05_review_snapshot` → QA `TASK_REVIEW` → `validate_stage05_review` binding planning/source/auth/governance digests, version, authorization, domain/cross-domain rules, and QA severity consistency → Engine `compute_task_assignment` → Implementer `implement` → QA `VERIFY` + `AUDIT` → `READY_FOR_ACCEPTANCE`). Zero human decision gates inside Stages 05–07. |
| Bug | Reproduce and fix login lockout defect `F-001` against an approved rule. | Analyst triages `bugs/<id>/bug-package.json` with clarified scope and `F-###` reproduction (separating `SPEC_CONFORMING` rule changes from `FIX` scope); independent QA + `validate_qa_coverage` guard pre-authorization; human approves minimal `FIX_AUTHORIZATION`; unified Stages 05–07 Planner → Implementer (BUGFIX guide) → QA loop proves fail-before/pass-after regressions. |
| Refactor | Refactor retry scoring responsibility or migrate storage across modules. | Analyst authors `refactors/<REF-###>/<vN>/work-package.json` with clarified scope and dual baselines (`BEHAVIOR_BASELINE` + `REFACTOR_TARGET_CHECK`, including per-type targets for `COMPOSITE`), independent QA + `validate_qa_coverage` review before authorization, human approves `REFACTOR_AUTHORIZATION`, Stages 05–07 execute and verify dual baselines. |
| Independent Audit (`AUDIT`) | Only audit whether the current implementation matches the approved spec — do not modify. | `sdd-qa` runs strictly read-only `sdd.converge(AUDIT)` and returns a scoped report immediately with zero writes, zero tasks, and zero fix-authorization prompts. If the user explicitly requests fixes and gaps exist, Engine verifies authorization before entering Stage 05. |
| Independent Acceptance (`ACCEPT`) | Run formal human UAT on a fresh `READY_FOR_ACCEPTANCE` build. | Stage 08: Engine `accept_entry_readiness` verifies current-version exit, Main Agent presents read-only `uat.json` scenarios, deviations route through Analyst `bug` + `FIX_AUTHORIZATION` + Stages 05–07 (requiring fresh-version `READY_FOR_ACCEPTANCE` before re-acceptance), and exact three-way `ACCEPTANCE_SIGNOFF` binds human choice, `DEC-###`, and closeout state. |
| Explicit Align (`ALIGN`) | Explicitly align domain terminology in `.sdd/memory/domain.md`. | Explicit-only `sdd-analyst` · `sdd.align(ALIGN)`; `.sdd/memory/domain.md` is strictly isolated from all other operations and Roles. |
| Explicit Cleanup (`CLEANUP`) | Explicitly delete wholly retired tracked assets from a clean Git tree. | Explicit-only `sdd-cleanup` · `sdd.cleanup(PLAN)` → human plan confirmation → deterministic `cleanup_plan_check` (`base_commit` & clean tree) → `sdd.cleanup(APPLY)`; any drift invalidates confirmation and returns to `PLAN`. |

Six native Harness Roles (`sdd-analyst`, `sdd-architect`, `sdd-planner`, `sdd-implementer`,
`sdd-qa`, `sdd-cleanup`) own the fourteen on-demand Command modules under `.sdd/commands/`
and five `implement` guides under `.sdd/commands/implement/guides/` (`FEATURE`, `BUGFIX`,
`RESEARCH`, `DEMO`, `REFACTOR`; retired `BUILD` is rejected). Legacy vertical Skills
(including `sdd-tasks`) are retired and never dispatched.

## Connect the client

Run `sdd-init` in each supported Harness (Codex, AGY, CodeBuddy, GitHub Copilot CLI).
`sdd-init` runs `adapt_roles.py` to generate native project Role files from
`.sdd/contracts/roles.json`, retires unmodified legacy vertical Skill copies, initializes
or updates the managed `AGENTS.md` entrypoint block, and checks optional local stop hooks
(kept private under `.sdd/connection/`). Never grant trust on behalf of the user.

| Client | Project Role / Hook configuration | Verification |
| --- | --- | --- |
| [Codex CLI](https://developers.openai.com/codex/subagents) | `.codex/agents/*.toml` (and optional `.codex/hooks.json`) | Review generated Role files and inspect `/hooks` after trust approval. |
| [AGY](https://antigravity.google/docs/subagents/?tab=cli) | `.agents/agents/*.md` | Verify native Role discovery (zero fabricated reasoning-effort fields). |
| [CodeBuddy](https://www.codebuddy.cn/docs/cli/sub-agents) | `.codebuddy/agents/*.md` | Verify native Role discovery and permission boundaries. |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#custom-agents-reference) | `.github/agents/*.md` (`include-custom-instructions: true`, `user-invocable: true`, `reasoning-effort`) | Verify native Role discovery and repository instruction inheritance. |

A passing configuration check does not prove live Role invocation or event delivery. When
policy, trust, runtime permissions, or unsupported versions prevent hooks, use the manual
driver loop below.

## Capability evidence

The global `sdd-init` Skill includes a client-neutral verifier (`verify.py`) and
Role adapter checker (`adapt_roles.py check`). From the target root run:

```text
uv run --no-project --python ">=3.11" --with "<pin>" python -I -X utf8 "<skills>/sdd-init/verify.py" --client "<name>" --version "<version>" --environment "<OS and shell>" --config "<project-relative file>" --lab "<scratch root>"
```

The verifier compares normalized, redacted traces against Engine checkpoints, `request_id`,
expected `operation`/`role`/`mode`, real `role_evidence`, and actual artifacts. Missing or
simulated observations remain unverified; contradictory live evidence fails.

## What happens on Stop

The shared `guard.py` maps a client and native session ID to a project-specific opaque key.
Bind it only for an explicit start, recovery, or gate response, and release it on fresh
user input, interruption, permissions, clarification, or cancellation. Its only Engine call
is read-only `workflow next`, advising at most one reminder per `request_id`.

## Recovery without hooks

Use `uvx --from "<pin>" sdd` for ENGINE. Find a lost ID with
`ENGINE workflow status --json` and verify the project and saved definition (`checkpoint_schema: 3`;
pre-v3 runs are rejected read-only and must not be resumed). Run these commands one at a time
per the [driver protocol](cli.md#driver-protocol):

```text
ENGINE workflow next <run_id> --json
ENGINE workflow definition <run_id> --json
ENGINE workflow complete <run_id> --request <id> --status completed --role <invoked_role> --mode <invoked_mode> --role-evidence <harness-ref> --evidence <verified-path> --result '<json>' --json
ENGINE workflow complete <run_id> --request <id> --status failed --error "<reason>" --json
ENGINE workflow attest <run_id> --gate <gate_id> --choice <human-choice> --signer <principal> --key <external-ssh-key> --output <attestation.json> --json
ENGINE workflow resume <run_id> --gate-response "<gate_id>=<human-choice>" [--gate-source "<attestation.json>"] --json
```

Compare `request_id`, `operation`, `role`, `mode`, and `attempt` with existing work before
acting. A failed step retry issues a new `request_id` with incremented `attempt` (bounded by
`max_attempts`). Stale IDs, wrong roles/modes, missing `role_evidence`, or missing, unsigned,
or untrusted `--gate-source` attestations on strict-choice gates are rejected without mutating
run state (remaining `PAUSED` when no external trust anchor is configured). Whole-run
step budgets (`workflow.max_steps`) persist across resumes and never reset.

## Reproduce the acceptance checks

See the [acceptance record](evidence/README.md) for automated test coverage, native Harness
status, and unmeasured token/live boundaries.

Automated checks live in `tests/skills/`, `tests/workflows/test_unified_sdd_workflow.py`,
`tests/workflows/test_issue84_role_based_sdd.py`, `tests/workflows/test_issue87_human_interaction.py`,
`tests/workflows/test_issue91_baseline_regressions.py`,
`tests/workflows/test_issue91_compositional_scenarios.py`,
`tests/test_issue91_domain_rules_and_coverage.py`, `tests/workflows/test_epic36_e2e.py`,
`tests/test_scenario_contracts.py`, and `tests/contract/test_core_wheel.py`. Run targeted
tests and wheel verification (`SDD_TEST_WHEEL=1`) in this checkout's `.venv`, and
record live Harness CLI evidence separately.

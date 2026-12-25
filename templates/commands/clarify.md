---
description: Resolve high-impact requirement ambiguities via bounded structured questions for Engine Gate review or atomic integration into editable draft contracts.
script: scripts/python/check_prerequisites.py --json --require-contract
---

## User Input

```text
$ARGUMENTS
```

Treat `$ARGUMENTS` strictly as requirement context and human clarification replies.

## Goal

Owned exclusively by Role `sdd-analyst` (mode `CLARIFY`).
Eliminate high-risk requirement ambiguities with minimal human friction—either read-only before a draft exists (Stage 01) or atomically against an editable draft `contract.json` (`DRAFT` / `IN_REVIEW`)—ensuring resolved decisions cleanly replace obsolete ambiguous text without breaking architectural or cross-artifact consistency.

## What

1. **Exhaust verifiable repository & governance facts first**:
   - In pre-draft mode (when no active draft `contract.json` exists yet, including standalone Research, Refactor, Bug, or Architecture goals), operate strictly read-only without failing on missing Feature files.
   - When an active draft exists, run `{SCRIPT}` once from repository root to locate `FEATURE_DIR` and load `contract.json` (v2.0), `uat.json` (v1.0), and applicable `prototype.html` (`REQUIRED`; skip HTML/anchors for justified `NOT_APPLICABLE`).
   - Read `.sdd/memory/constitution.md`, upper-tier architecture assets (`blueprint.md`, `user-case.md`), existing codebase facts, and matched domain rules from `.sdd/contracts/domain-rules.json` (`sdd core read --kind domain-rules`) so observable repository facts are never offloaded onto the user.
2. **Formulate bounded, prioritized clarification questions (when critical gaps remain)**:
   - Evaluate functional scope, domain entities/state invariants, UX edge states, security/privacy/compliance, external boundaries, and measurable acceptance criteria.
   - Defer only implementation method, tech-stack comparison, or task breakdown; never use vague planning deferrals to skip NFRs, acceptance criteria, or edge cases.
   - Prioritize by `Risk × Uncertainty` (scope/safety/financial > security/privacy > cross-domain/state consistency > UX > non-functional limits), merge equivalent multi-domain questions, cap at **at most 5 questions per round**, and provide a clear recommended option with concise trade-off reasoning for each question so the Engine Gate can present them in a single turn.
   - Non-critical deferrable items may be deferred only by recording explicit `reason`, `impact`, and `revisit_condition` in `open_decisions[]`.
3. **Integrate confirmed answers atomically (active editable draft only)**:
   - Load `contract.json` with its optimistic concurrency `expected_digest`.
   - Record each resolved decision in `contract.json.clarifications[]` (`clarification_id: "CLR-###"`, `session_date`, `question`, `answer`, `target_refs`, `scope_refs`, `domain_ids`, `affects_artifacts`, `sync_status`) and mark matching `open_decisions[]` `"RESOLVED"`.
   - Replace superseded statements in Clarify-authorized fields (`requirements[]`, `stories[]`, `entities[]`, `success_criteria[]`, `edge_cases[]`, `assumptions[]`, `summary`) in one atomic transaction via `sdd core update --kind contract --actor sdd.clarify --mode CLARIFY`, normalizing canonical terminology and leaving zero contradictory prose.
   - Whenever an answer alters UI/interaction behavior, UAT expectations, prototype/UAT applicability, delivery obligations, domain bindings, or external digests, set `sync_status: "PENDING_SPECIFY_SYNC"` and return `requires_specify_sync: true` with `sync_targets` so the Engine schedules `__SDD_COMMAND_SPECIFY__` (`AUTHOR`) to synchronize dependent artifacts atomically.

## What NOT

- Never run an internal multi-turn chat loop inside this Role; emit structured questions for the Engine Gate and settle the request cleanly.
- Never silently guess or default-pass unresolved `CRITICAL` scope, permission, safety, financial, or cross-domain conflict decisions when the 5-question round budget is reached.
- Never ask users to pick internal Roles, rule IDs, or facts observable in the repository.
- Never mutate an `APPROVED` contract revision, and never directly write `prototype.html`, `uat.json`, `contract.json.prototype`, `contract.json.uat`, `contract.json.delivery_obligations`, `contract.json.domain_assessments`, `contract.json.cross_domain_conditions`, or `contract.json.content_digests`.
- Never write `tasks.json` or product code, invoke other Roles/Commands, or emit routing directives.

## How to Verify

- Confirm asked questions in the round are `<= 5`, deduplicated, and backed by concrete business impact and recommended options.
- In active-draft mode, confirm `clarifications[]` uses `session_date` without duplicates, zero `CRITICAL` `open_decisions` remain `OPEN` when returning `CLARIFIED`, and either `contract_check.py validate-contract` passes directly (`requires_specify_sync: false` — every `data-spec-ref` resolves once and every `UAT-###` maps to valid requirements) or `sync_targets` are explicitly reported (`requires_specify_sync: true`).

## Completion Report & Domain Result Contract

Report questions asked/answered, paths to all updated contract artifacts (`none` in pre-draft read-only mode), touched sections, deferred items (limited strictly to implementation method, tech-stack comparison, or task breakdown, or non-critical items with recorded `reason`/`impact`/`revisit_condition`), and the domain `outcome`:

- `CLARIFIED`: zero critical ambiguities remain (`requires_specify_sync`, `sync_targets`, `updated_paths`, `summary`).
- `NEEDS_CLARIFICATION`: critical ambiguities require human decision via Engine Gate (`question`, `questions`, `summary`).
- `BLOCKED`: required draft contract is missing/uneditable or budget exhausted on unresolved critical conflicts (`blockers`, `summary`).

---
description: Identify underspecified areas in the current feature spec by asking up to 5 highly targeted clarification questions and encoding answers back into the spec.
script: scripts/python/check_prerequisites.py --json --require-contract
---

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Outline

Owned exclusively by Role `sdd-analyst` (mode `CLARIFY`). Goal: Detect and reduce ambiguity or missing decision points either read-only during Stage 01 pre-draft clarification (without requiring or fabricating a Feature) or across an active editable draft specification (`contract.json`, `DRAFT`/`IN_REVIEW` only).
Record confirmed clarifications ONLY in Clarify-authorized fields of the active editable `contract.json` (`clarifications`, `open_decisions`, and requirement/story/entity/edge-case/summary/assumption fields) without mutating any `APPROVED` revision, touching `.sdd/memory/domain.md`, or directly writing `prototype.html`, `uat.json`, `prototype`, `uat`, `delivery_obligations`, or `content_digests`. Whenever a clarification requires updating `prototype.html`, `uat.json`, `prototype`/`uat` applicability, `delivery_obligations`, or `content_digests`, mark the clarification `sync_status: "PENDING_SPECIFY_SYNC"` and return `requires_specify_sync: true` with `sync_targets: [...]` so the Engine schedules `__SPECKIT_COMMAND_SPECIFY__` (`AUTHOR`) to synchronize those artifacts.

Note: This clarification runs BEFORE `__SPECKIT_COMMAND_TASKS__`. If the user explicitly states they are skipping clarification (for example, an exploratory spike), you may proceed, but must warn that downstream rework risk increases.

Execution steps:

1. Check whether an active draft contract exists:
   - **Stage 01 pre-draft clarification (read-only)**: When no active draft `contract.json` exists yet (including standalone Research, Refactor, Bug, Architecture, or combined goals), do **not** fail on missing Feature artifacts and do **not** create or modify any file. Inspect only verifiable repository/contract facts and load `.sdd/contracts/domain-rules.json` on demand via `sdd core read --kind domain-rules` or `contract_check.py read-artifact --kind domain-rules`.
     - Never access `.sdd/memory/domain.md` outside explicit `__SPECKIT_COMMAND_ALIGN__`.
   - **Active draft clarification**: Run `{SCRIPT}` from repo root **once** with the contract requirement enabled. Parse:
     - `FEATURE_DIR`
     - `AVAILABLE_DOCS`
     - Derive `CONTRACT_FILE` (`contract.json`), `PROTOTYPE` (`prototype.html`), and `UAT` (`uat.json`) under `FEATURE_DIR`.
     - If JSON parsing fails and a draft contract was required, abort and report `BLOCKED`.
     - For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

2. **IF EXISTS**: Load `/memory/constitution.md` for project principles and governance constraints, and load only the matched domain entries from `.sdd/contracts/domain-rules.json` on demand (`--domain-id` / `--requirement-type`). Never access `.sdd/memory/domain.md`. Verify repository facts (existing schemas, APIs, screens, tests, approved contracts) **before** asking the user any factual question.

3. Load and scan `contract.json` (v2.0) and `uat.json` (v1.0) as one contract (use `sdd core read` / `contract_check.py read-artifact` when scoping to specific IDs).
   Include `prototype.html` when `prototype.applicability == "REQUIRED"`. For a
   justified `NOT_APPLICABLE`, skip HTML and anchor checks. If a clarification
   would change applicability, stop before writing and return the decision
   to `__SPECKIT_COMMAND_SPECIFY__` for a revised contract and review.
   Verify `contract.json.lifecycle_state` is editable (`DRAFT` or `IN_REVIEW`); never mutate an `APPROVED` contract.
   A clarification may change only user-observable requirements
   and their exact mappings; it must not invent technical design. Compare
   requirement IDs, prototype `data-spec-ref` values, and `UAT-*` references
   across applicable artifacts. For each category, mark status: Clear / Partial / Missing.
   Produce an internal coverage map used for prioritization (do not output raw
   map unless no questions will be asked).

   Functional Scope & Behavior:
   - Core user goals & success criteria
   - Explicit out-of-scope declarations
   - User roles / personas differentiation

   Domain & Data Model:
   - Entities, attributes, relationships
   - Identity & uniqueness rules
   - Lifecycle/state transitions
   - Data volume / scale assumptions

   Interaction & UX Flow:
   - Critical user journeys / sequences
   - Error/empty/loading states
   - Accessibility or localization notes

   Non-Functional Quality Attributes:
   - Performance (latency, throughput targets)
   - Scalability (horizontal/vertical, limits)
   - Reliability & availability (uptime, recovery expectations)
   - Observability (logging, metrics, tracing signals)
   - Security & privacy (authN/Z, data protection, threat assumptions)
   - Compliance / regulatory constraints (if any)

   Integration & External Dependencies:
   - External services/APIs and failure modes
   - Data import/export formats
   - Protocol/versioning assumptions

   Edge Cases & Failure Handling:
   - Negative scenarios
   - Rate limiting / throttling
   - Conflict resolution (e.g., concurrent edits)

   Constraints & Tradeoffs:
   - Technical constraints (language, storage, hosting)
   - Explicit tradeoffs or rejected alternatives

   Terminology & Consistency:
   - Canonical glossary terms
   - Avoided synonyms / deprecated terms

   Completion Signals:
   - Acceptance criteria testability
   - Measurable Definition of Done style indicators

   Misc / Placeholders:
   - TODO markers / unresolved decisions
   - Ambiguous adjectives ("robust", "intuitive") lacking quantification

   For each category with Partial or Missing status, add a candidate question opportunity unless:
   - Clarification would not materially change implementation or validation strategy
   - The item is specifically about implementation method, tech-stack comparison, or task breakdown (note internally)

4. Generate (internally) a prioritized queue of candidate clarification questions following the **Unified Question Budget** in `.sdd/contracts/domain-rules.json` (`max_questions_per_round: 5`, bounded rounds, zero silent default-pass on budget exhaustion). Do NOT output them all at once. Apply these constraints:
    - Maximum of 5 questions per round across bounded clarification rounds.
    - Verify factual repository/contract/git answers FIRST; never ask the user facts observable in the repo, and never ask the user to choose internal Roles, rule IDs, or implementation plans.
    - Merge equivalent multi-domain or multi-deliverable questions so the user answers each decision once and its confirmed answer is reused across all affected domains and deliverables.
    - Simple single-domain non-UI demands (e.g., adding CLI JSON output) must receive zero unrelated UI/payment/mobile/architecture questions.
    - Each question must be answerable with EITHER:
       - A short multiple-choice selection (2–5 distinct, mutually exclusive options), OR
       - A one-word / short-phrase answer (explicitly constrain: "Answer in <=5 words").
    - Only include questions whose answers materially impact scope, safety/security/privacy, monetary/data consistency, workflow state transitions, external contracts, UX behavior, operational readiness, or compliance validation.
    - Ensure category coverage balance: prioritize by (Risk * Uncertainty), covering critical unresolved boundaries first.
    - Exclude questions already answered, trivial stylistic preferences, or plan-level execution details (unless blocking correctness).
    - If critical unresolved decisions remain after reaching a round's 5-question budget, return `NEEDS_CLARIFICATION` (or `BLOCKED` if budget exhausted with unresolved critical items) — **NEVER** silently default-pass or assume answers for critical scope, permission, money, safety, or conflict decisions.
    - Non-critical deferrable decisions may be deferred ONLY by recording explicit `reason`, `impact`, and `revisit_condition` in `open_decisions`.

5. Sequential questioning loop (interactive):
    - Present EXACTLY ONE question at a time.
    - **Question writing quality (applies to every question, MC or short-answer):**
       - Lead with `**Question:**` followed by a full interrogative that ends with `?`. The question text before the `?` must make sense on its own.
       - NEVER use a topic label, section heading, or requirement id as the question itself. For example, `Acceptance device/runtime matrix (FR-023)` is INVALID — it is a label, not a question.
       - After the `?`, the only permitted suffix is an optional parenthesized requirement/question id. Exact format: `**Question:** <interrogative>?` or `**Question:** <interrogative>? (FR-023)`. Never put the id before the `?`, and never use the id (alone or with a topic label) as the whole prompt.
       - Immediately after the question line, add one plain-language "Why it matters" sentence (the stake for acceptance or shipping) before the recommendation/options.
       - Use everyday wording; introduce jargon only if defined in the same sentence. Self-check: a reader who does not know Spec Kit must be able to answer from the Question line alone. Terse is fine; cryptic labels are not.
    - For multiple‑choice questions:
       - **Analyze all options** and determine the **most suitable option** based on:
          - Best practices for the project type
          - Common patterns in similar implementations
          - Risk reduction (security, performance, maintainability)
          - Alignment with any explicit project goals or constraints visible in the spec
       - Present your **recommended option prominently** at the top with clear reasoning (1-2 sentences explaining why this is the best choice).
       - Format as: `**Recommended:** Option [X] - <reasoning>`
       - Then render all options as a Markdown table:

       | Option | Description |
       |--------|-------------|
       | A | <Option A description> |
       | B | <Option B description> |
       | C | <Option C description> (add D/E as needed up to 5) |
       | Short | Provide a different short answer (<=5 words) (Include only if free-form alternative is appropriate) |

       - After the table, add: `You can reply with the option letter (e.g., "A"), accept the recommendation by saying "yes" or "recommended", or provide your own short answer.`
    - For short‑answer style (no meaningful discrete options):
       - Provide your **suggested answer** based on best practices and context.
       - Format as: `**Suggested:** <your proposed answer> - <brief reasoning>`
       - Then output: `Format: Short answer (<=5 words). You can accept the suggestion by saying "yes" or "suggested", or provide your own answer.`
    - After the user answers:
       - If the user replies with "yes", "recommended", or "suggested", use your previously stated recommendation/suggestion as the answer.
       - Otherwise, validate the answer maps to one option or fits the <=5 word constraint.
       - If ambiguous, ask for a quick disambiguation (count still belongs to same question; do not advance).
       - Once satisfactory, record it in working memory (do not yet write to disk) and move to the next queued question.
    - Stop asking further questions when:
       - All critical ambiguities resolved early (remaining queued items become unnecessary), OR
       - User signals completion ("done", "good", "no more"), OR
       - You reach 5 asked questions.
    - Never reveal future queued questions in advance.
    - If no valid questions exist at start, immediately report no critical ambiguities.

6. Integration after EACH accepted answer (incremental update approach, active-draft mode only; skip disk writes in Stage 01 pre-draft mode):
    - Maintain an in-memory representation of the active editable `contract.json` plus its optimistic concurrency anchor (`expected_digest`), loaded at the start.
    - For each integrated answer in this session:
       - Append an entry `{clarification_id: "CLR-###", session_date: "YYYY-MM-DD", question: "<question>", answer: "<final answer>", target_refs: ["..."], scope_refs: ["..."], domain_ids: ["..."], affects_artifacts: [...], sync_status: "SYNCED" | "PENDING_SPECIFY_SYNC"}` to `contract.json.clarifications[]` (no duplicate entries; always use `session_date`, never `date`).
       - Resolve matching entries in `contract.json.open_decisions[]` (marking `status: "RESOLVED"` with `resolution`, or `status: "DEFERRED"` ONLY for non-critical items with concrete `reason`, `impact`, and `revisit_condition`).
    - Apply the clarification ONLY to Clarify-authorized fields of `contract.json` via controlled atomic update (`sdd core update --kind contract` or `contract_check.py update-artifact --kind contract` with `expected_digest`, `--actor speckit.clarify`, `--mode CLARIFY`; pass `--run-id` and `--request-id` during workflow runs):
       - Functional ambiguity → Update or add an entry in `requirements[]`.
       - User interaction / actor distinction → Update `stories[]` with clarified role, constraint, or scenario.
       - Data shape / entities → Update `entities[]` preserving ordering; note added constraints succinctly.
       - Non-functional constraint → Add/modify measurable criteria in `success_criteria[]` (convert vague adjective to metric or explicit target).
       - Edge case / negative flow → Add a new entry under `edge_cases[]`.
       - Scope/summary/open items → Update `summary` and `open_decisions[]`.
       - Terminology conflict → Normalize the canonical term across `contract.json` fields; retain an original only if necessary with a single note.
    - **Strict write boundary & Engine-scheduled Specify sync**:
      - Clarify MUST NOT write `prototype.html`, `uat.json`, `contract.json.prototype`, `contract.json.uat`, `contract.json.delivery_obligations`, `contract.json.domain_assessments`, `contract.json.cross_domain_conditions`, or `contract.json.content_digests`.
      - Whenever a clarification changes visible UI/interaction behavior, UAT expectations, prototype/UAT applicability, delivery obligations, domain rule bindings, or external artifact digests, set `sync_status: "PENDING_SPECIFY_SYNC"` on the clarification entry, populate `affects_artifacts`, and return `requires_specify_sync: true` with explicit `sync_targets` (e.g. `["prototype", "uat", "delivery_obligations", "content_digests"]`) so the workflow Engine schedules `__SPECKIT_COMMAND_SPECIFY__` (`AUTHOR`) to synchronize all dependent artifacts atomically before QA review.
    - If the clarification invalidates an earlier ambiguous statement inside `contract.json`, replace that statement instead of duplicating it. Leave no obsolete contradictory text.
    - Preserve stable IDs and unrelated sections.
    - Keep each inserted clarification minimal and testable (avoid narrative drift).

7. Validation (performed after write plus final pass, active-draft mode only):
   - `contract.json.clarifications[]` uses `session_date` and contains exactly one entry per accepted answer (no duplicates), with valid `target_refs`.
   - Total asked questions in the current round ≤ 5.
   - Updated sections contain no lingering vague placeholders the new answer was meant to resolve; zero critical `open_decisions` remain `OPEN` when returning `CLARIFIED`.
   - No contradictory earlier statement remains inside `contract.json`.
   - When `requires_specify_sync` is `false`, `contract_check.py validate-contract` passes cleanly: Every changed or newly referenced `data-spec-ref` resolves exactly once, and Every changed UAT resolves to an existing requirement. When `requires_specify_sync` is `true`, report `sync_targets` cleanly for Engine-scheduled Specify sync (do not directly write `prototype.html`, `uat.json`, or `content_digests`) so Specify verifies those same anchor and UAT invariants atomically.
   - Terminology consistency: same canonical term used across all updated sections.

8. Write the contract update as one validation transaction persisting ONLY Clarify-authorized updates to `contract.json` atomically. If the update cannot be validated or written, stop, preserve/report what remains unmodified, and do not claim clarification is complete.

9. **Re-validate Spec Quality Checklist** (if it exists):
   - Check if `FEATURE_DIR/checklists/requirements.md` exists.
   - If it does NOT exist, skip this step silently.
   - If it exists:
     1. Read the checklist file.
     2. Identify all GitHub task-list checkbox lines — lines matching `- [ ]`, `- [x]`, or `- [X]` (case-insensitive, tolerant of leading whitespace for nested items) outside of code fences. Ignore all other content (headings, notes, non-checkbox bullets, metadata).
     3. For each checkbox line, record its current marker state (checked or unchecked) and item text into a before-snapshot list.
     4. Re-evaluate each checkbox item against the **updated contract**.
     5. For each checkbox item, update only if the checked/unchecked state actually changes:
        - If the item now passes and was unchecked: change `[ ]` to `[x]`.
        - If the item now fails and was checked: change `[x]`/`[X]` to `[ ]`.
        - If the state is unchanged: leave the marker as-is (preserve existing case to avoid cosmetic diffs).
     6. Save the updated checklist file. **Only toggle the `[ ]`/`[x]` marker portion of checkbox lines whose state changed.** All other file content — headings, metadata, notes, line ordering, whitespace — must remain unchanged to avoid noisy diffs.
     7. Compare the before-snapshot with the current state to compute three lists for the Completion Report:
        - **Newly passing**: items that changed from unchecked to checked.
        - **Regressions**: items that changed from checked to unchecked.
        - **Still unchecked**: items that remain unchecked.
     8. Record the before/after pass counts as checked/total checkbox items (e.g., "12/16 → 15/16 items passing").

Behavior rules:

- If no meaningful ambiguities found (or all potential questions would be low-impact), respond: "No critical ambiguities detected worth formal clarification." and return `CLARIFIED`.
- In Stage 01 pre-draft clarification (when no active draft contract exists yet), emit targeted clarification questions read-only without mutating files and return `NEEDS_CLARIFICATION` (or `CLARIFIED` once resolved).
- If a draft contract is required by the caller and missing, report `BLOCKED` (do not create a replacement artifact here).
- Never exceed 5 asked questions per round (clarification retries for a single question do not count as new questions).
- Avoid speculative tech stack questions unless the absence blocks functional clarity.
- Respect user early termination signals ("stop", "done", "proceed") while STILL blocking default-pass if critical decisions remain unresolved.
- If no questions asked due to full coverage, output a compact coverage summary (all categories Clear) and return `CLARIFIED`.
- If round budget is reached with unresolved critical categories remaining, return `NEEDS_CLARIFICATION` (or `BLOCKED` if round budget is exhausted); NEVER default-pass critical items. Deferrable non-critical items must record `reason`, `impact`, and `revisit_condition`.

Context for prioritization: {ARGS}

## Completion Report

Report completion (after questioning loop ends or early termination):
- Number of questions asked & answered.
- Paths to all updated contract artifacts (or `none` in Stage 01 read-only mode).
- Sections touched (list names).
- Spec quality checklist status (if `FEATURE_DIR/checklists/requirements.md` was re-validated): show before/after pass counts (e.g., "Spec Quality Checklist: 12/16 → 15/16 items passing") and list any items that changed state — both newly checked (unchecked → checked) and any regressions (checked → unchecked). If any items remain unchecked, list them as areas needing attention.
- Coverage summary table listing each taxonomy category with Status: Resolved (was Partial/Missing and addressed), Deferred (exceeds question quota, or remaining item is specifically implementation method, tech-stack comparison, or task breakdown), Clear (already sufficient), Outstanding (still Partial/Missing but low impact).
- Contract readiness state (`CLARIFIED`, `NEEDS_CLARIFICATION`, or `BLOCKED`), indicating whether draft specifications or Stage 01 intent are ready or still hold open questions (never invoke another Skill or emit routing directives).

## Done When

- [ ] Contract ambiguities integrated consistently into all affected editable draft artifacts (or Stage 01 questions emitted read-only)
- [ ] Requirement, prototype-anchor, and UAT mappings re-validate without gaps (when a draft exists)
- [ ] Spec quality checklist re-validated against updated spec (if `FEATURE_DIR/checklists/requirements.md` exists)
- [ ] Completion reported with domain outcome (`CLARIFIED`, `NEEDS_CLARIFICATION`, or `BLOCKED`), questions answered, sections touched, checklist status, and coverage summary

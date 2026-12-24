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

Owned exclusively by Role `sdd-analyst` (mode `CLARIFY`). Goal: Detect and reduce ambiguity or missing decision points across active editable draft specifications (`contract.json`, `DRAFT`/`IN_REVIEW` only) and record confirmed clarifications directly in the editable draft without mutating any `APPROVED` revision or touching `.sdd/memory/domain.md`. When a clarification requires regenerating `prototype.html` or `uat.json`, return the clarification summary so `__SPECKIT_COMMAND_SPECIFY__` synchronizes those artifacts.

Note: This clarification runs BEFORE `__SPECKIT_COMMAND_TASKS__`. If the user explicitly states they are skipping clarification (for example, an exploratory spike), you may proceed, but must warn that downstream rework risk increases.

Execution steps:

1. Run `{SCRIPT}` from repo root **once** with the frozen-contract requirement
   enabled. Parse:
   - `FEATURE_DIR`
   - `AVAILABLE_DOCS`
   - Derive `CONTRACT_FILE` (`contract.json`), `PROTOTYPE` (`prototype.html`), and `UAT` (`uat.json`) under `FEATURE_DIR`.
   - If JSON parsing fails, abort and instruct user to re-run `__SPECKIT_COMMAND_SPECIFY__` or verify feature branch environment.
   - For single quotes in args like "I'm Groot", use escape syntax: e.g 'I'\''m Groot' (or double-quote if possible: "I'm Groot").

2. **IF EXISTS**: Load `/memory/constitution.md` for project principles and governance constraints.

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

4. Generate (internally) a prioritized queue of candidate clarification questions (maximum 5). Do NOT output them all at once. Apply these constraints:
    - Maximum of 5 total questions across the whole session.
    - Each question must be answerable with EITHER:
       - A short multiple‑choice selection (2–5 distinct, mutually exclusive options), OR
       - A one-word / short‑phrase answer (explicitly constrain: "Answer in <=5 words").
    - Only include questions whose answers materially impact architecture, data modeling, task decomposition, test design, UX behavior, operational readiness, or compliance validation.
    - Ensure category coverage balance: attempt to cover the highest impact unresolved categories first; avoid asking two low-impact questions when a single high-impact area (e.g., security posture) is unresolved.
    - Exclude questions already answered, trivial stylistic preferences, or plan-level execution details (unless blocking correctness).
    - Favor clarifications that reduce downstream rework risk or prevent misaligned acceptance tests.
    - If more than 5 categories remain unresolved, select the top 5 by (Impact * Uncertainty) heuristic.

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

6. Integration after EACH accepted answer (incremental update approach):
    - Maintain in-memory representations of all applicable draft artifacts plus
      their optimistic concurrency anchors (`revision` / `digest`), loaded together at the start.
    - For each integrated answer in this session:
       - Append an entry `{date: "YYYY-MM-DD", question: "<question>", answer: "<final answer>"}` to `contract.json.clarifications[]` (no duplicate entries).
    - Then immediately apply the clarification to the most appropriate structured field(s) in `contract.json`:
       - Functional ambiguity → Update or add an entry in `requirements[]`.
       - User interaction / actor distinction → Update `stories[]` with clarified role, constraint, or scenario.
       - Data shape / entities → Update `entities[]` preserving ordering; note added constraints succinctly.
       - Non-functional constraint → Add/modify measurable criteria in `success_criteria[]` (convert vague adjective to metric or explicit target).
       - Edge case / negative flow → Add a new entry under `edge_cases[]`.
       - Terminology conflict → Normalize the canonical term across all affected
         artifacts; retain an original only if necessary with a single note.
    - Apply the same requirement decision everywhere it is observable:
      - Update `contract.json` via controlled atomic update (`sdd core update` or `contract_check.py update-artifact` with `expected_digest`; pass `--run-id` and `--request-id` during workflow runs).
      - For REQUIRED, recheck the affected screens and scoped design inputs
        before updating `prototype.html` for the exact visible/interaction/state
        behavior fixed by that clarification, preserving or deliberately
        adding stable `data-spec-ref` anchors and updating `contract.json.prototype.anchors` plus `content_digests["prototype.html"]`.
      - Update `uat.json` via controlled atomic update for user-observable actions, expected results, pass
        criteria, requirement references, and applicable prototype references
        without adding execution status, actual results, evidence, deviations,
        or human signoffs, and refresh `contract.json.content_digests["uat.json"]` (never self-hashing `contract.json`).
    - If the clarification invalidates an earlier ambiguous statement, replace
      that statement in every affected artifact instead of duplicating it.
      Leave no obsolete contradictory text.
    - Write the contract update as one validation transaction: stage all
      changed contents, validate with `contract_check.py validate-contract`, then save the
      affected files atomically. Never save only `contract.json` while leaving a dependent
      prototype or `uat.json` stale.
    - Preserve stable IDs and unrelated sections.
    - Keep each inserted clarification minimal and testable (avoid narrative drift).

7. Validation (performed after EACH write plus final pass):
   - `contract.json.clarifications[]` contains exactly one entry per accepted answer (no duplicates).
   - Total asked (accepted) questions ≤ 5.
   - Updated sections contain no lingering vague placeholders the new answer was meant to resolve.
   - No contradictory earlier statement remains across the applicable artifacts.
   - Every changed or newly referenced `data-spec-ref` resolves exactly once in
     `prototype.html`.
   - Every changed UAT resolves to an existing requirement. Require exact prototype
     references for UI contract scenarios and `[]` otherwise. UAT IDs remain unique.
   - `uat.json` contains zero execution, evidence, deviation, or signoff fields; no
     PASS/FAIL claim is written by Clarify.
   - `contract_check.py validate-contract` passes cleanly with updated external `content_digests`.
   - Terminology consistency: same canonical term used across all updated sections.

8. Write all affected contract artifacts as the single aligned update. If one cannot be validated or
   written, stop, preserve/report what remains unmodified, and do not claim
   clarification is complete.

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
- Never exceed 5 total asked questions (clarification retries for a single question do not count as new questions).
- Avoid speculative tech stack questions unless the absence blocks functional clarity.
- Respect user early termination signals ("stop", "done", "proceed").
- If no questions asked due to full coverage, output a compact coverage summary (all categories Clear) and return `CLARIFIED`.
- If quota reached with unresolved high-impact categories remaining, explicitly flag them under Deferred with rationale.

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

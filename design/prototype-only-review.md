# Prototype-only human review

Proposed replacement for the human interaction model in
[Core workflow](core-workflow-only.md). The current workflow still uses three
mandatory gates. This proposal changes their semantics and requires a versioned
workflow cutover before adoption.

## User experience

The user describes a goal in their own language. For a visible product change,
the first reviewable deliverable is a working, standalone `prototype.html`.
The Harness opens it or provides a direct link. No reading assignment precedes
it. The user tries the product, describes changes in conversation, or selects
an action for the displayed version. They never need to read requirements,
scope summaries, technical decisions, task lists, test scripts or QA reports.

For example, a user asks to export selected orders. The prototype opens on
the order list with realistic sample rows. Selecting two rows and exporting
produces a sample file with exactly those rows. An archived row demonstrates
the exclusion at the point of selection. Removing all selections demonstrates
the empty state. A failed export offers retry. The user can now say “include
archived orders too” without locating a requirement or editing a document.

Keep workflow controls in the Harness, outside the simulated product. A click
on Export, Delete or Approve inside the prototype only acts on sample data.
Opening, closing, exploring or remaining silent never settles a decision.

| Harness action | Durable effect |
| --- | --- |
| Give feedback | Revise the draft and reopen the updated prototype. No approval. |
| Approve design only | Freeze the reviewed revision. Stop before engineering. |
| Approve design and start development | Freeze the reviewed revision and authorize its bounded delivery in one explicit action. |
| Pause or decline | Preserve a resumable draft or close the proposal without authorizing work. |

Localize these actions to the user's language. Show the combined action only
when delivery scope is unambiguous and all necessary permissions are available.
If the user only approves the design, a later explicit request to build that
revision can authorize delivery without asking them to review it again.
Avoid a second approval for the same decision.

## Workflow and ownership

| Stage | Owner and output | Verification and limits |
| --- | --- | --- |
| 01 Intent | Analyst derives an English scope baseline from the request and repository facts. | Keep the original request and stable scope IDs. Mark inferred details as assumptions. Never label inferred scope human-confirmed. |
| 02 Clarification and governance | Analyst resolves behavior through examples. Architect identifies applicable constraints and proposes necessary changes. | Prefer showing reversible choices in the prototype. Ask a focused question only when an unresolved choice prevents an honest draft or requires authority. Proposals cannot change ratified policy. |
| 03 Authoring and review | Analyst authors the contract, applicable prototype and UAT expectations. Independent QA checks the latest draft against the original intent, constraints and applicable domain rules. | Replace the preliminary summary gate with validation of the draft baseline. Expose only the working prototype after QA passes. Feedback loops through draft revision and QA. |
| 04 Decision | Harness captures the selected action. Engine freezes the reviewed artifacts and records only the decisions explicitly made. | Bind the action to the displayed revision, artifact digests and scope. Reject stale decisions. Never authorize broader work from a design approval. |
| 05 Planning | Architect applies separately authorized policy changes. Planner derives tasks from authorized obligations. Independent QA checks scope and terminology. | Keep exclusions and task coverage enforceable. No document review by the user. |
| 06 Implementation | Implementer builds the authorized behavior and tests against current inputs. | Compare the rendered product with the approved prototype across reachable states. Escalate scope changes upstream. |
| 07 Verification | Independent QA verifies product behavior and nonvisual obligations on the current build. | Require real evidence for each objective check. A prototype or screenshot cannot prove backend correctness. |
| 08 Acceptance | Engine records engineering readiness. Harness accepts voluntary feedback or explicit signoff on the real product. | No UAT reading list. A required subjective judgment remains pending until actually supplied. Never infer human acceptance from prototype approval or passing tests. |

## What the prototype must demonstrate

Every changed user-observable rule must have a reachable example. Include
applicable normal, empty, loading, denied, invalid, failed, recovery and
success states. Show consequential defaults, limits and exclusions where they
affect behavior. Model state changes across screens. Use realistic fixtures
and local simulation without live side effects. A scenario switcher may select
fixtures for otherwise hard-to-reach cases. Keep it separate from product UI.

Use the product locale for visible content and accessible names. Keep
`data-spec-ref` values stable and invisible. Preserve the existing mapping from
requirements to prototype anchors and UAT scenarios. QA must exercise the
paths and compare outcomes in both directions. A matching anchor alone cannot
prove behavior. Reject invented product capabilities, unreachable states,
contradictory translations and important rules hidden in explanatory text.

## Work without a visible interface

For mixed work, demonstrate the visible consequences and verify hidden
obligations independently. For API, CLI, infrastructure, governance, research
or refactoring work with no product UI change, retain the applicable native
contract and omit HTML. Never convert a specification into an HTML report.

Proceed within explicit authority already supplied by the user. A request to
investigate or design grants no implementation authority. If a decision is
missing, ask only for the consequential choice in ordinary language, such as
“Should existing clients keep working after this change?” Do not require a
document, internal IDs or a scope inventory. If the user supplies no decision,
pause only the dependent work. Preserve separate authorization for governance
changes, destructive cleanup, expanded scope and external release.

When the user selects a subset through feedback, revise the draft to show
that subset before approval. Record the excluded scope internally. Reuse a
previous approval only for the unchanged revision and authorized scope.

## Language and traceability

All Agent-authored engineering prose uses precise English. Reuse canonical
domain names from the repository. Define ambiguous terms where they first
become binding. Write mandatory behavior with MUST or MUST NOT, naming the
actor, applicable condition, action and observable result. Do not invent
thresholds. Preserve original quotes, product strings, API identifiers,
paths, logs and raw evidence exactly.

Normalize scope before the first baseline. Link the source request, scope
items, obligations, requirements, prototype states, UAT and evidence by stable
IDs. Retain original feedback separately from its English interpretation.
The Engine checks identifiers, revisions, coverage and digests. Independent
QA checks meaning, language, terminology and fidelity to the user's intent.

## Cutover and regression criteria

Update the entry protocol, role contracts, command templates, workflow,
decision schemas, settlement logic and documentation together. Replace
dependencies on a human requirement-confirmation record with a versioned
scope snapshot and provenance. Bind pre-review QA to the snapshot digest.
For the combined action, persist distinct review and authorization records
from the same explicit event atomically. Recovery must never grant delivery
after a partial write or replay. Preserve existing runs under their original
decision semantics. Never synthesize historical approvals.

Before enabling the new workflow, verify these cases in the checkout's own
test environment and with native prototype walkthroughs.

- A Chinese request reaches a localized working prototype without summary
  gates. English requirements preserve quoted Chinese product strings.
- Feedback changes the relevant state, contract and UAT together. A stale
  approval fails. Unchanged scope IDs survive revision.
- Opening the page, using simulated controls and approving design only each
  leave delivery unauthorized. The combined action authorizes exactly once.
- A missing error path or mistranslated permission rule fails independent QA
  even when every referenced anchor exists.
- A non-UI change produces neither a dummy prototype nor a summary gate.
  An unauthorized governance change remains blocked.
- Passing objective checks can reach engineering readiness without user
  reading. Missing human judgment cannot produce formal human signoff.

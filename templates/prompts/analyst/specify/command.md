## Input

Use the original request, confirmed decisions, applicable constraints and existing evidence.

Identify the requested deliverables and the baseline relevant to each requirement type. Consider existing specifications, observed behavior, findings, architectural constraints, compatibility commitments and research evidence where applicable.

For revisions, identify the current version, affected requirements and commitments that must remain unchanged.

## What

**Classify the requested outcomes.** Identify every applicable requirement type. Separate deliverables that can succeed or fail independently.

**Define the scope.** State the intended outcome, relevant baseline, included and excluded work, constraints, dependencies and preserved commitments.

**Specify each delivery obligation.** Describe the required result, applicable conditions, acceptance criteria and sufficient evidence using the relevant requirement-type guidance.

**Resolve ambiguity.** Record assumptions, unresolved choices and their consequences separately from commitments.

**Preserve consistency.** Apply confirmed changes to all affected requirements, obligations and references. Remove obsolete or contradictory statements.

## Output

Use `spec-template.json` to produce or revise `contract.json`.

- **Scope** — Record the revision, objectives, requirement types, inclusions, exclusions, constraints, applicable domain rules and cross-domain constraints with their evidence.
- **Obligations** — Map each included scope item to independently verifiable delivery obligations. Assign the appropriate obligation kind, acceptance criteria, verification layers and dependencies.
- **Behavior** — Define stories, functional requirements and measurable success criteria only where applicable and link them by stable identifiers.
- **Uncertainty** — Distinguish assumptions, established clarifications and unresolved decisions. Describe their consequences and affected scope.
- **Related artifacts** — Declare prototype and UAT applicability independently. Replace `PENDING` in the draft with `REQUIRED` or `NOT_APPLICABLE`. Maintain valid references for required artifacts and give concrete reasons for exclusions.

## Constraints

Edit only a draft. Preserve stable identifiers and never reuse retired identifiers.

Replace template examples with values supported by the actual request. Do not invent features, user stories, metrics, implementation choices or acceptance commitments to fill a template.

Treat `FEATURE` and `DOM-CLI-SDK` as examples. Derive obligation kinds, `requires_engineering` and artifact applicability from the requested outcomes and applicable rules. Leave inapplicable story, requirement and success criterion arrays empty and remove their sample references.

Keep requirements independent of implementation choices unless an explicit constraint makes a particular choice mandatory.

Preserve the ownership of linked artifacts. Synchronize applicable references and digests without changing independent QA expectations or fabricating evidence.

## How to Verify

Verify the specification against the applicable schema and requirement-type rules.

- **Completeness** — Every requested outcome is covered by an appropriate delivery obligation.
- **Traceability** — Every commitment has an identifiable source. Every included scope item leads to an observable result or required evidence. Check UAT coverage for every user-visible story.
- **Verifiability** — Each acceptance criterion distinguishes a satisfactory result from a failing one.
- **Consistency** — Requirements, exclusions, baselines, domain rules and supporting artifacts agree.
- **Scope integrity** — No unsupported capability, implementation decision or unintended behavior change has been introduced.

Challenge material requirements with counterexamples. Identify missing evidence, unresolved contradictions and the limits of the checks performed.

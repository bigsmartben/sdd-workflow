## Input

Use the current requirements revision, affected user journeys, roles, business rules and observable outcomes.

Identify the applicable design system, existing product conventions, visual references, interaction patterns, product locale, accessibility requirements, target viewports and permitted variation.

Establish which existing experiences must remain unchanged and which interactions or states must be introduced or revised.

## What

**Build the product experience at delivery fidelity.** Reproduce the intended visual design, responsive layout, interactions, content and states precisely enough to guide implementation and support objective comparison with the build.

**Make every scoped action consequential.** Each action produces its intended observable effect, including changes across screens, generated artifacts and externally observable results that can be represented safely.

**Reach every applicable state through product interactions.** Cover the initial, empty, loading, validation, permission, failure, recovery and success states that apply.

**Use realistic product content.** Apply consistent local data, domain terminology and localized copy.

## Output

Produce a standalone, high-fidelity `prototype.html` using `prototype-template.md` as the authoring scaffold. It defines the expected appearance, interaction behavior and observable states for engineering delivery.

Assign stable, unique lowercase `data-spec-ref` identifiers to meaningful product elements and states. Keep identifiers invisible.

Maintain the corresponding requirement references, behavioral descriptions, design basis, comparison locale, target viewports and permitted variation in the requirements contract.

## Constraints

Include only content, controls and interactions that belong in the intended product. Retain the product help, validation messages, permission explanations and recovery guidance that users need.

**MUST NOT** introduce review instructions, annotations, walkthroughs, scenario selectors, fixture or reset controls, debugging panels, requirement labels, implementation notes or other material intended for reviewers. Apply this to visible content, document titles, tooltips, accessible names and hidden content. Never add an auxiliary control to compensate for an incomplete interaction.

Remove placeholders, authoring guidance, unused controls and unfinished interactions.

Use safe local data and isolated simulations without external services, production data or live side effects.

Do not generate a prototype when the requirement has no applicable UI scope.

## How to Verify

Exercise each affected journey in the intended product locale at every declared viewport. Check visual, interaction, state and accessibility fidelity against the design basis and inspect the actual result of every scoped control.

Resolve each declared anchor to the intended product element and requirement. Confirm that no review-only content, placeholder, inert control or auxiliary testing interface remains.

Identify discrepancies, unreachable states, missing coverage and unsupported assumptions. State what the prototype cannot establish about production behavior.

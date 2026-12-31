# Role and Command Review Rules

## Role and Command Tree

Use the [professional tree](#professional-prompt-tree) to review ownership.
Check installed bindings separately against [the registry](../../contracts/roles.json).
Review each Role once, then each of its [Commands and applicable Guides](../../templates/prompts/).
Read the Role and Command together. Use the following questions to assess
their content. The [installed prompts](../../templates/commands/) retain
their own operation names and runtime contracts.

### Role — standing principles

| Dimension | Review question |
| --- | --- |
| **Core value** | Why does this Role exist? What problem does it solve for delivery? |
| **Professional responsibilities** | What is the Role accountable for across scenarios? |
| **Judgment principles** | Which priorities guide trade-offs when goals compete? |
| **Boundaries** | Which decisions and work belong to other Roles or the user? |

Keep concrete paths, schemas, tool invocations and workflow sequencing out
of the Role's professional principles.

### Command — scenario contract

Each Command puts its parent Role's responsibilities into practice in a
specific scenario. It inherits the Role's principles and may refine them
without repeating, contradicting or expanding them.

| Field | Review question |
| --- | --- |
| **Input** | Which inputs, versions, decisions and authorizations does this scenario require? |
| **What** | What work must the Command accomplish with those inputs? |
| **Output** | What is the primary deliverable? Which template or native format defines its minimum content, ownership and supporting evidence? |
| **Constraints** | What additional limits apply specifically to this scenario? |
| **How to Verify** | What observable evidence establishes success? Which judgments remain with a Role or the user? |

Architect owns repository policy. Analyzer may specify a consistency check.
Implementer owns the executable rule and its automated tests. QA evaluates
how well the check protects the intended behavior. The Linter provides
shared execution infrastructure. Under **How to Verify**, cite applicable
checks, what they prove, evidence of passing or failing, and any judgment
that remains with a Role or the user.

In installed prompts, **What NOT** states the scenario constraints. Review
the professional scenarios below separately even when they share one
installed Command. Keep the input, product and verification of each scenario
understandable without loading another Role's instructions.

### Example — task planning

```text
sdd-planner
  Core value                     Cover delivery goals and prevent avoidable rework.
  Professional responsibilities  Plan the work and its dependencies.
  Judgment principles            Preserve completeness and quality when improving efficiency.
  Boundaries                     Leave implementation choices to the implementer.
  └── sdd.tasks
      ├── Input          Authorized requirements, constraints and existing evidence
      ├── What           Assign uncovered obligations to tasks and order their dependencies
      ├── Output         Task graph and coverage in tasks.json, plus the planning outcome
      ├── Constraints    Preserve execution fields and respect explicit exclusions
      └── How to Verify  Trace each obligation to evidence or a planned check
```

The workflow runs `lint_tasks` before assignment. The
[validation step](../../src/sdd_workflow/workflows/step/validate/__init__.py)
calls [`validate_stage05_review`](../../scripts/python/contract_check.py).
`VALID` allows task assignment, `PLANNING_FIX_REQUIRED` returns the plan for
correction and `STALE_REVIEW` triggers a fresh check. The Planner judges
whether task boundaries will cause avoidable rework.

## Professional prompt tree

The six Roles own **17 professional Commands** with **38 Guides**.
Select a Command by its primary deliverable. A Role may reuse its own skills to finish the work.
A Guide describes a practice within that scope. It adds no authority,
mandatory handoff, independent deliverable or execution step.

Each Role alone defines, maintains and answers for the quality of its own
artifacts. Collaborate through the versioned artifact, its scope, constraints
and evidence. Preserve other owners' definitions. QA and Analyzer identify
gaps and request verifiable corrections from the affected owner. The user
decides business intent, major technical choices and final acceptance.

Record decisions with the affected output. Keep conceptual decisions with
the blueprint, policy decisions with governance and implementation choices
with the engineering design or research. Identify the alternatives, rationale,
consequences and any pending user decision. Do not infer approval from a
recommendation.

Edit the English prompt sources in [templates/prompts](../../templates/prompts/).
Each Role has a `role.md`, each Command has a `command.md` under its Role,
and each Guide lives in its Command's `guides/` directory. For example,
[Analyst](../../templates/prompts/analyst/role.md) owns both
[specify](../../templates/prompts/analyst/specify/command.md) and
[prototype](../../templates/prompts/analyst/prototype/command.md).
The descriptions below give review criteria for the sources. The coverage
column records the separate bindings of installed operations.

Run `uv run python -m tools.review` and open
[Role → Command](http://127.0.0.1:8765/role-command.html) to inspect the
current sources, their translations and output forms. The review tree reads
the catalog and working files on refresh. It grants no execution rights.

| Role | Scenario labels | Current prompt coverage |
| --- | --- | --- |
| Analyst | specify, prototype | [specify](../../templates/commands/specify.md) covers both and can synchronize confirmed UAT expectations. |
| Architect | blueprint, govern | [govern](../../templates/commands/govern.md) groups model and policy. [research](../../templates/commands/research.md), [bug](../../templates/commands/bug.md) and [refactor](../../templates/commands/refactor.md) still dispatch to Architect despite the engineering ownership below. |
| Planner | tasks | [tasks](../../templates/commands/tasks.md) maintains one plan across its three modes. |
| Implementer | research, diagnose, retirement, implement, automate, experiment, demo | [implement](../../templates/commands/implement.md) covers assigned execution and approved cleanup. No standalone design mode or independent research, diagnosis or retirement operation is bound to this Role. |
| QA | uat, test-design, verify, audit | [converge](../../templates/commands/converge.md) exposes verification and audit. UAT and test design have no independent write binding. |
| Analyzer | analyze | [One analysis Command](#analyzer-role-and-command-tree) combines five object-specific Guides. No runtime operation is registered. |

The [installed template catalog](../../templates/command-templates.json)
groups assets by professional Role and Command. `templates` lists the forms
linked from **Output**. Each entry in `guides` lists only the specialist
forms linked from that Guide. An empty list adds no separate file. For
`analyze`, insert the relevant Guide forms into the shared report form,
which a documentation review also uses. Shared optional `attachments` apply
to the following Commands.

- [Decision record](../../templates/decision-template.md) — `blueprint`, `govern`, `research`, `implement`.

Use the existing schema or native project layout.
A template cannot add fields to a closed schema or authorize a write.
Return read-only results inline. When a material input is missing, identify
the gap rather than inventing a value.

### Analyst — requirements specification and high-fidelity prototyping

#### `specify` — define verifiable requirements

- **Input** — Original request, confirmed decisions, applicable constraints, existing evidence and the current specification and baseline for each requested outcome.
- **What** — Identify all applicable requirement types. Define scope, exclusions, dependencies and preserved commitments. Separate outcomes that can succeed or fail independently. Record unresolved choices and their consequences.
- **Output** — One [requirements contract](../../templates/spec-template.json) in `contract.json` linking scope to delivery obligations, acceptance criteria, evidence and applicable domain rules. Specify prototype and UAT applicability independently.
- **Constraints** — Revise only a draft. Preserve identifiers and QA's independent expectations. Keep assumptions separate from commitments. Include stories, functional requirements and success criteria only where applicable.
- **How to Verify** — Check the schema and type rules. Trace each obligation to a requested outcome and each outcome to evidence. Use counterexamples to test whether the criteria distinguish success from failure.

##### Specification Guides

Apply the relevant Guides together for mixed requests. Use the
[requirement type rules](../../contracts/domain-rules.json) to select the
allowed obligation kinds for each outcome.

- `feature` — Define actors, triggers, business rules, permissions, observable effects and exceptions. Test the boundaries with negative examples.
- `prototype` — Specify the experience, journeys, design basis, states, accessibility needs, target viewports and limits of local simulation.
- `architecture-governance` — State the decision needed, affected boundaries, guarantees, evidence and acceptance criteria. Leave the design and policy recommendations to the Architect.
- `bugfix` — Establish the expected behavior, observed deviation, reproduction conditions, correction boundary and regression evidence. Separate new expectations from defect correction.
- `refactor` — Define independently measurable improvements, the baseline, behavior and interfaces to preserve, justified differences and exclusions.
- `research` — Specify the question, decision criteria, evidence and limits of the conclusion. For an experiment, state the claim, judgment criteria and resource limits and leave its design to engineering. Allow supported negative or inconclusive findings.
- `demo` — Specify the runnable entry point, core path, safe inputs, real and simulated dependencies, limitations and execution evidence for each claimed capability.

#### `prototype` — build the high-fidelity product experience

- **Input** — Current UI requirements, journeys, roles, business rules, design references, existing conventions, product locale, accessibility needs, viewports and permitted variation.
- **What** — Reproduce the intended appearance, responsive layout, interactions, content and states with realistic local data. Make the consequences of each action observable and reach each state through product interactions.
- **Output** — Standalone `prototype.html` from the [HTML scaffold](../../templates/prototype-template.md) as the visual and behavioral reference for engineering delivery. Map stable, unique lowercase `data-spec-ref` anchors to requirements in the contract.
- **Constraints** — Omit the prototype when no UI is in scope. Use isolated simulations without live side effects. Keep anchors invisible. Retain product feedback and remove review instructions, scenario, fixture or reset controls, debugging aids and placeholders from all content, including accessible descriptions. Never compensate for an incomplete interaction with an auxiliary control.
- **How to Verify** — Exercise each journey in the intended locale at every declared viewport. Compare the rendered experience with the design basis, inspect action results, resolve anchors and identify unreachable states or limits of simulation.

##### Prototype Guides

- `visual` — Derive hierarchy, typography, color, imagery, spacing and density from the design basis or product conventions rather than scaffold defaults. Compose each declared viewport deliberately.
- `interaction` — Trace each control to its intended consequence, preserve navigation, selection and context across screens and remove controls without a product result.
- `state` — Derive states from business rules. Verify entry conditions, retained input, unavailable actions, failure consequences and recovery through normal product interactions, never through state switchers.
- `accessibility` — Prefer native semantics. Check accessible names, keyboard operation, focus movement and status announcements across the applicable input methods and viewports.

### Architect — conceptual architecture and repository governance

#### `blueprint` — define the conceptual model

- **Input** — Agreed capabilities, exclusions, existing model, accepted architectural decisions and constraints.
- **What** — Define systems (SYS), subsystems (SUB) and components (CMP). Assign responsibilities, exclusions, relationships, permitted dependency directions and inherited invariants. Select the views that clarify the change.
- **Output** — A conceptual blueprint in the [governance model](../../templates/governance-template.json), with boundary IDs, capability relationships, invariant scope and the reasoning behind changed abstractions.
- **Constraints** — Stay at the conceptual level in every view. Reference engineering contracts by identity. Leave technologies, detailed interfaces, storage schemas, algorithms and implementation mechanisms to the Implementer.
- **How to Verify** — Trace each capability to its owner, resolve overlapping responsibilities, follow dependencies and check that inherited constraints hold across the selected views.

##### Blueprint Guides

- `logical` — Relate capabilities, exclusions and responsibilities across SYS, SUB and CMP. Identify the owner of each business decision.
- `physical` — Describe conceptual locations, topology, trust and isolation boundaries. Keep provider, machine and deployment choices open.
- `engineering` — Define abstract layers, their responsibilities and allowed dependency directions. Leave module paths, build tooling and package layout to engineering.
- `data` — Identify authoritative owners, information flows and consistency obligations. Leave tables, formats and storage engines open.
- `runtime` — Identify participating responsibilities, interaction boundaries and required behavior under failure. Avoid prescribing protocols or runtime mechanisms.
- `evolution` — State which capabilities may vary and which guarantees must survive a change. Leave concrete migrations and rollout plans to engineering.

#### `govern` — define repository standards

- **Input** — Blueprint references, repository scope, existing policies, delivery phase, compatibility commitments and authorized exceptions.
- **What** — Define the obligations for managing assets, dependencies, contracts, quality and lifecycle. Specify applicability, exceptions and the evidence needed to demonstrate adherence.
- **Output** — Repository standards and their rationale in the [governance record](../../templates/governance-template.json). Reference established blueprint IDs and distinguish proposals from ratified policy.
- **Constraints** — Keep the blueprint and policy in their respective parts of the shared artifact. Reuse boundary facts. Leave contract bodies, specific solutions, executable checks and check specifications to their owners.
- **How to Verify** — Apply each changed standard to representative in-scope and exempt assets. Resolve conflicting obligations and confirm unchanged boundaries and effective approvals.

##### Governance Guides

- `ownership` — State how assets are classified, their accountable owner and how ownership changes are recorded. Reference the blueprint for capability ownership.
- `dependency` — Set repository rules for introducing, updating, exposing and retiring dependencies within permitted directions.
- `contract` — Set requirements for publishing, versioning, evolving and deprecating contracts. Link to the engineering-owned definitions.
- `quality` — Specify quality obligations and acceptable evidence. Leave violation predicates to Analyzer, rule code to Implementer and effectiveness evaluation to QA.
- `lifecycle` — Define maintenance phases, support windows, exception expiry and retirement criteria. Leave named candidates, removal plans and execution to engineering.

### Planner — engineering plan

#### `tasks` — maintain one executable plan

- **Input** — Authorized requirements or work package, delivery obligations and their kinds, constraints, prior plan, valid evidence and any correction or prerequisite gaps.
- **What** — Decide which obligations need engineering, divide the work by obligation kind, resolve dependencies without false ordering, assign verification coverage and revise only the affected tasks.
- **Output** — One [task graph](../../templates/tasks-template.json) in `tasks.json` with typed tasks, boundaries, dependencies, `done_when` naming required, preserved and prohibited effects, and coverage keyed by the derived condition and layer. Retain the source obligation ID separately. Record `zero_tasks_reason` when no task is needed.
- **Constraints** — Preserve execution fields. Reference test and rule definitions without changing them. Prescribe no unconfirmed solution and plan no production work for design-, prototype-, governance- or research-only obligations.
- **How to Verify** — Check the graph for cycles and duplicates. Trace each obligation in both directions, compare task content with its conditions and prohibited effects, and confirm that unaffected tasks stay unchanged.

### Implementer — software engineering

#### `research` — deliver a technical conclusion

- **Input** — Technical question, decision criteria, affected contracts, constraints, sources and available measurements.
- **What** — Assess feasibility, compare alternatives and test consequential assumptions. Design a bounded observation if the available evidence cannot resolve the question. Classify the conclusion from feasible to unresolved as the evidence supports.
- **Output** — A [technical conclusion](../../templates/research-template.json) with sources, applicable conditions, limitations, recommendation and unresolved questions. Attach the experiment or demo specification when needed. Preserve the criteria with any later evaluation.
- **Constraints** — Separate evidence, assumptions and unresolved choices. A failed environment cannot falsify a hypothesis. Reserve major choices for the user.
- **How to Verify** — Recheck decisive sources and measurements. Explain what evidence could reverse the recommendation and where it stops applying.

##### Research Guides

- `evaluation` — Compare alternatives against the same criteria and baseline. Account for competing explanations, counterexamples, migration cost and uncertainty.
- `experiment-design` — Use the [experiment or demo specification](../../templates/explore-template.json) to define a falsifiable hypothesis, controls, variables, safe samples, measurement method, budget, stopping conditions and judgment criteria before observing results. For a demo, fill the experience goal, runnable entry, core path, safe samples, mock boundaries, known limits and pass conditions.

#### `diagnose` — explain a defect

- **Input** — Observed deviation, expected behavior, tested revision and environment, reproduction evidence and relevant source.
- **What** — Classify each finding by nature, reproduction status and disposition. Separate requested behavior changes and ambiguities from defects. Trace the cause, escape cause, affected interfaces and repair boundary, and define regression criteria.
- **Output** — A [defect finding](../../templates/bug-template.json) or an entry in the affected [acceptance round](../../templates/acceptance-template.json), including baseline, causal evidence, escape cause, impact, exclusions, repair limits and regression criteria.
- **Constraints** — Preserve QA observations and prior findings. Label unproven causes as hypotheses. A diagnostic assignment alone does not authorize a repair or record post-repair observations.
- **How to Verify** — Reproduce the deviation or state the missing evidence. Show why the proposed mechanism explains the observed failure, which test could disprove it and that the regression criteria fail now.

##### Diagnosis Guides

- `reproduction` — Identify build, environment, safe inputs, expected and actual effects. Minimize the case while preserving the failure and record a comparable baseline.
- `root-cause` — Trace the failing path to the responsible implementation or contract. Compare competing explanations against evidence, identify affected consumers and the check that missed the failure, and bound the repair.

#### `retirement` — assess engineering assets for removal

- **Input** — Candidate assets, source baseline, active consumers, compatibility obligations and applicable lifecycle policy.
- **What** — Determine whether each asset is still needed. Assess replacement coverage, dependencies, migration risks and uncertainty.
- **Output** — A [retirement assessment](../../templates/retirement-template.json) identifying eligible paths, retained and undecided items, evidence, risks and the evaluated baseline.
- **Constraints** — Protect supported consumers and partially migrated assets. Do not delete anything or infer approval from an assessment.
- **How to Verify** — Trace each disposition to current consumers and support commitments. Check the baseline and account for every candidate.

#### `implement` — deliver an engineering solution

- **Input** — Requested design or authorized change, requirements, blueprint, repository policy, affected engineering contracts, task limits and applicable test or check specifications. For DevOps changes include the target environment, delivery phase, health signals and recovery objectives.
- **What** — Investigate, diagnose, design, specify interfaces, implement, test, inspect and correct the solution as needed within the assignment. Use a separate engineering Command when its output is the requested goal. Routine supporting work stays here.
- **Output** — The [engineering design and contracts](../../templates/implement-template.md) needed for the request. For implementation include native changes, supporting tests, changed paths and [self-check evidence](../../contracts/evidence-record.schema.json). Use the relevant Guide for a refactor package, cleanup diff or rule and test scaffold.
- **Constraints** — Stop at the design for a design-only request. Preserve requirements, prototype, blueprint, governance, QA expectations and check specifications. Keep credentials out of assets and logs. Implementation authority does not authorize live releases or deletions outside the approved scope.
- **How to Verify** — Trace design obligations and failure semantics through consumers. For executed changes demonstrate desired and preserved effects with reproducible checks. Record dry runs, failures and outstanding gaps. Never claim an unexecuted change is implemented.

##### Implementation Guides

- `design` — Describe responsibilities, alternatives, data flow, failure handling, compatibility and verification. Resolve local choices and record consequential trade-offs with the solution.
- `contract` — Define concrete APIs, schemas, inputs, results, errors, side effects, versioning and compatibility for providers and consumers within the approved boundaries.
- `feature` — Connect the behavior to real dependencies. Implement supporting tests against agreed expectations and self-check normal, boundary and failure cases.
- `bugfix` — Reproduce the reported deviation and its cause. Repair the owning code, demonstrate failure before the fix and success after it, and preserve adjacent behavior.
- `refactor` — State preservation constraints, measurable targets, migration limits and baseline observations in the [refactor package](../../templates/refactor-template.json). Compare before and after under equivalent conditions. Avoid adding product behavior.
- `cleanup` — Recheck explicit confirmation, exact paths, protected assets and the assessed revision. Stop on drift. Limit the [cleanup diff](../../templates/cleanup-template.md) to approved items, then check surviving references and regressions.
- `implement-rules` — Use the [rule and test scaffold](../../templates/implement-rules-template.md) to translate Analyzer's specification into the shared Linter and matching tests. Preserve applicability and exceptions. Verify valid, violating and exempt cases, expected rule ID and location, including surviving coverage after retirement.

| Delivery scope | Native output template | Evidence to retain |
| --- | --- | --- |
| Product | Source and scripts in the owning module, with the affected entry point | Observable change and preserved behavior |
| Infrastructure | Infrastructure as code (IaC), environment parameters and provisioning scripts | Valid configuration, intended change set and repeat-run behavior |
| CI/CD | Pipeline definition, build and packaging scripts, checks and artifact promotion rules | Source-to-artifact trace and a failed check preventing promotion |
| Operations (Ops) | Deployment manifests, runtime configuration, probes, alerts, recovery automation and runbook as applicable | Triggered signal, observed stop or containment and recovery against the stated objective |

#### `automate` — deliver independent test automation

- **Input** — Test design, case identifiers, expected assertions, fixtures required and real integration boundaries.
- **What** — Build or maintain the requested test suite, automation harness, deterministic fixtures and test entry points. Keep tests supporting a product change with that change.
- **Output** — [Native test code, fixtures and data](../../templates/automate-template.md) in the project's test layout, with a runnable entry point and results linked to case IDs, conditions and layers.
- **Constraints** — Preserve the specified inputs, oracles and forbidden effects. Request clarification of missing expectations.
- **How to Verify** — Show that each assertion observes the intended effect and detects the relevant failure without agent intervention.

#### `experiment` — collect measurements

- **Input** — Experiment design, controls, environment, budget and stopping criteria.
- **What** — Implement the isolated experiment and capture observations, failures and deviations from the plan.
- **Output** — An [isolated experiment directory](../../templates/experiment-template.md) with code, run instructions, settings, raw measurements in the instrument's format and logs linked to the experiment ID.
- **Constraints** — Preserve the hypothesis and measurement criteria. Keep technical interpretation in the associated research conclusion and preserve raw measurements.
- **How to Verify** — Repeat the controls, account for incomplete runs and trace each reported value to raw data.

#### `demo` — demonstrate a working path

- **Input** — Demo specification, agreed journey, target environment, safe data and permitted simulations.
- **What** — Build a runnable demonstration and identify which interactions use simulated dependencies.
- **Output** — [Runnable demo code and safe samples](../../templates/demo-template.md), with startup and reset instructions, the observed journey and a list of simulated effects.
- **Constraints** — Keep exploratory code isolated. Do not treat a successful demo as product acceptance.
- **How to Verify** — Launch the demo and reproduce the core path with every simulation disclosed.

### QA — test design and independent quality verification

#### `uat` — define user acceptance

- **Input** — Confirmed business criteria, product roles, intended journeys, applicable prototype and previous expectations.
- **What** — Translate each user goal into realistic preconditions, actions, observable results and any genuinely subjective judgments.
- **Output** — [UAT expectations](../../templates/uat-template.json) in `uat.json` with stable scenario IDs, preconditions, actions, expected effects and requirement and prototype references.
- **Constraints** — Keep actual results and signoff separate. Define scenarios only for user-visible outcomes that require acceptance and report missing criteria instead of inventing them. Only the Analyst defines business criteria and the user makes the acceptance decision.
- **How to Verify** — Walk through every scenario from its stated starting point and trace each expected result to agreed behavior.

#### `test-design` — define engineering tests

- **Input** — Requirements, UAT scenarios, interfaces, architectural constraints, known failure modes and existing cases.
- **What** — Design test coverage and the conditions for accepting each test result. Select layers, boundary cases, negative cases, recovery paths and regression checks.
- **Output** — A [Markdown test plan](../../templates/test-design-template.md) with risk coverage, setup, action, expected and prohibited effects, and a counterexample. Repeat the case section for each independently verifiable condition or group of equivalent conditions.
- **Constraints** — Preserve the business criteria and distinguish required behavior from an implementation preference.
- **How to Verify** — Identify a failure each case would detect. Justify exclusions and show that the assertion can distinguish success from failure.

#### `verify` — assess the actual deliverable

- **Input** — Current build, applicable contract, test expectations, environment and raw observations.
- **What** — Independently exercise affected behavior, trace boundary and policy obligations to actual dependencies and check the evidence for every applicable condition.
- **Output** — [Verification evidence](../../templates/verify-template.json) in JSON and a result mapping each condition and layer to the tested build, verdict, evidence, observed defects and required corrections.
- **Constraints** — Preserve the deliverable and the expected result. Keep defect observations distinct from root-cause diagnoses.
- **How to Verify** — Reproduce each finding against the identified build. Distinguish failed checks from missing evidence.

#### `audit` — assess quality risk

- **Input** — Intended scope, risk areas, available coverage, unresolved defects and prior evidence.
- **What** — Assess whether safeguards detect the intended failures. Identify gaps in quality assurance coverage, stale proof and residual risks. Distinguish an untested condition from a demonstrated failure.
- **Output** — A [read-only result](../../templates/audit-template.md) listing examined scope and unverified areas. For each gap return the obligation, evidence, severity, impact, uncertainty and required verification. Write no audit file.
- **Constraints** — Avoid inferring a product verdict from missing evidence or assigning repair tasks.
- **How to Verify** — Tie each reported risk to an obligation and the evidence examined. Identify unexamined scope.

## Analyzer Role and Command Tree

### Analyzer principles

- **Core value** — Detect inconsistencies within and across engineering artifacts and the project knowledge base so people can rely on both when making decisions.
- **Professional responsibilities** — Own the definition, maintenance and quality of consistency reports, professional review checklists and deterministic check specifications. Trace discrepancies to the affected artifacts and request verifiable corrections from their owners.
- **Judgment principles** — Establish the authority, scope and effective version of each claim before comparing it. Distinguish contradictions from missing evidence, historical records and proposed changes. Specify automation only when the predicate is stable and repeat use justifies it.
- **Boundaries** — Preserve reviewed artifacts. Their owners make corrections. Architect defines the standards, Implementer codes and tests the rules, and QA evaluates their effectiveness. The Linter is shared infrastructure.

### Consistency analysis Commands

#### `analyze` — assess consistency within and across artifacts

| Command scenario | Input | What to analyze |
| --- | --- | --- |
| Analyze | Review goal, scope, risks, engineering artifacts and documentation, their status and revisions, applicable contracts, baselines, decisions, observations and prior review items | Choose Guides by object and apply any relevant relations to each object. Internal consistency checks the context and claims within one artifact. Horizontal consistency compares shared standards and meaning among peers of the same kind. Vertical consistency traces definitions, constraints and inheritance across levels. Cross-domain consistency compares artifact contracts between disciplines. Temporal consistency checks current claims against effective baselines, decisions and versions. Use a checklist to frame questions requiring professional judgment across the selected artifacts. |

- **Output** — Always deliver one traceable Consistency Report in the [shared report form](../../templates/analyze-template.md) with scope, revisions, conclusions and coverage gaps. For each finding identify the location, conflicting claims, governing evidence, impact, owner, requested correction and observable completion criteria. Two sections are independently optional. Use a Review Checklist for questions requiring professional judgment and a Linter Rule Specification for deterministic checks. Specify each rule's source, applicability, violation predicate, exceptions, expected diagnostic and positive and negative examples.
- **Constraints** — Preserve standards, test expectations and the reviewed artifacts. Never write rule or test code. Generating review items does not establish a pass. Keep implementation steps, executable test cases and acceptance verdicts out of the checklist.
- **How to Verify** — Reconstruct each finding from the cited locations, versions and applicable authority. Check that its completion criteria resolve the discrepancy. Verify that each new checklist item is unchecked, has a stable ID, states one review question or criterion and cites the applicable artifact or rule. Merge duplicates across Guides while retaining all references. Check proposed rules against valid, invalid and exempt examples and existing coverage.

Use the checklist method across requirements, architecture, tasks and
implementation, including comparisons that span several artifacts. Select
questions by goal, scope, revision and risk. Keep an item's ID when its
meaning is unchanged, even if it moves. Give materially different questions
new IDs. If only questions have been prepared, record the review as pending
in the report and identify the unexamined scope.

For example, whether the term “prominent warning” has an agreed measurable
meaning requires judgment. Put that question in the checklist with the
requirement and prototype references. Whether the referenced anchor exists
can be checked deterministically. Reuse an existing check or specify the
predicate and its exceptions. Keep observed discrepancies in the report.

##### Analysis Guides

Choose among requirements, architecture, tasks, implementation and
documentation by the objects in scope. The five relations in **What to
analyze** apply to every Guide. Combine relevant comparisons in one
report and consolidate duplicate findings.

- `requirements` — Use the [requirements comparison](../../templates/analyze-requirements-template.md) to assess completeness, clarity, measurability and domain rule coverage. Trace intent, conditions, exceptions and business acceptance criteria to reachable prototype states and UAT expectations. Analyst defines business criteria. QA owns UAT, test coverage design and the conditions for accepting test results. QA audits assurance gaps and risks.
- `architecture` — Use the [3×5 SOLID matrix](../../templates/analyze-architecture-template.md) for affected SYS, SUB and CMP boundaries. Assess responsibility (S), extension (O), substitution (L), segregation (I) and dependency inversion (D). Check blueprint and governance obligations against engineering contracts, published providers, consumer needs and inherited constraints. Skip irrelevant cells and scoring.
- `tasks` — Use the [coverage comparison](../../templates/analyze-tasks-template.md) to trace authorized obligations, exclusions and layers to task content, dependencies, completion criteria and reusable proof. Check meaning even when IDs agree.
- `implementation` — Use the [source comparison](../../templates/analyze-implementation-template.md) to trace actual calls, imports, configuration, effects and tests against the task, engineering contract and applicable standards. Identify bypasses and uncovered dynamic paths.
- `documentation` — Compare project knowledge against the intended audience, scope and effective baseline. Use these six checks where relevant.
  1. **Context** — Trace definitions and assumptions through the argument. Verify that later instructions and conclusions follow from them.
  2. **Documents of the same kind** — Compare structure, level of detail, how responsibilities are stated and the quality requirements for comparable documents.
  3. **Across documents** — Trace the same fact, rule or responsibility to its authoritative definition. Identify conflicting claims in documents that apply to the same context.
  4. **Terminology** — Check that terms, aliases and identifiers have consistent meanings. Respect explicitly scoped differences.
  5. **References** — Verify that the target and section exist, the version still applies and the cited passage supports the claim. A working link alone proves only reachability.
  6. **Currency** — Distinguish historical records, target designs and currently effective definitions. Compare each with the decisions and versions that govern its period. Report a superseded instruction presented as current. Preserve accurate history and clearly labeled proposals.

For example, a proposal can describe five analysis Guides while a release
note accurately describes four in a past version. Report a discrepancy
only if a claim conflicts with its applicable version, such as a current
reference presenting that historical list as complete.

For example, an order writer may consume Stock's reservation port but
cannot call its private ledger. Compare the published boundary, the
declared engineering dependency and the actual import in one finding.
Ask the Architect to clarify conflicting boundary definitions or the
Implementer to repair an incorrect declaration or source dependency.
Record both issues separately if they have distinct causes and remedies.

## Core Positioning

SDD Workflow is a **software engineering process best practice**, not a security
compliance gatekeeper or adversarial policing system. Every Role boundary and
core prompt exists solely to serve three primary engineering outcomes:

1. **Deterministic delivery**: Clear goals, explicit contracts, and objective
   verification criteria produce predictable, verifiable outcomes.
2. **Orderly continuity across high-frequency iterations**: Agents evolve,
   consolidate, and replace existing structures within established boundaries
   rather than stacking additive patches or accumulating context entropy.
3. **Deterministic landing of architectural constraints**: System boundaries,
   module invariants, and architectural constraints penetrate specifications,
   task graphs, code, and verification rather than stopping at paper approval.

## The Five Review Rules

### Rule 1: Reject Security Theater and Step-by-Step Friction (Flow)

- **Standard**: Reserve human gates strictly for high-leverage human decisions
  (intent ambiguity resolution, cross-boundary architectural trade-offs, and
  final delivery acceptance). Authorized engineering flows should advance
  smoothly without bureaucratic friction.
- **Red flags**: Ceremonial checkpoints created purely for control or policing
  (for example, cryptographic signature rituals for routine workflow progress,
  rejecting clear natural-language confirmation in favor of rigid machine option
  codes, asking humans to re-confirm the same decision repeatedly, or lecturing
  the model with defensive prose over invariants already enforced by the engine).
  Remove them or push mechanical checks silently into deterministic code.

### Rule 2: Orderly Continuity Over Additive Bloat (Anti-Entropy)

- **Standard**: Prompts and Role responsibilities must require understanding
  existing architecture and contracts first—favoring coherent evolution,
  consolidation, and clean retirement over bolted-on additions.
- **Red flags**:
  - *Target-project drift*: Allowing Roles to add parallel mechanisms, duplicate
    abstractions, or compatibility shims without reconciling existing boundaries
    and retiring superseded assets.
  - *Prompt self-bloat*: Retaining warnings about retired task types or legacy
    commands, dual-command fallback prose, or issue-by-issue defensive patches
    inside active prompts. Prune historical residue aggressively.

### Rule 3: Keep each Command focused on a coherent scenario

- **Standard**: Compare sibling Commands for distinct responsibilities.
  Consider a split when each scenario has its own inputs, deliverable and
  independent acceptance criteria. Keep supporting work within its primary deliverable.
  Coordinate requirements, prototypes and UAT through versioned references
  without transferring professional ownership.
- **Red flags**: Repeating Role principles, assigning the same work to siblings,
  prescribing routine reasoning steps or restating schema definitions in prose.

### Rule 4: End-to-End Architectural Constraint Penetration (Landing)

- **Standard**: Architectural boundaries, layering rules, and invariants owned
  by `sdd-architect` must have explicit handoff and verification hooks across
  `sdd-analyst` (specs), `sdd-planner` (task decomposition), `sdd-implementer`
  (code and tests), and `sdd-qa` (independent verification).
- **Red flags**: Treating architecture as an isolated document-approval ritual
  while downstream implementation and QA evaluate only local feature behavior
  and ignore boundary erosion.

### Rule 5: Determinism in Code, Judgment in Roles (Orthogonality)

- **Standard**: Schema validation, state transitions, digest checks, and task
  assignment belong in the Python engine and validation scripts. Role prompts
  carry only responsibilities requiring domain comprehension, architectural
  trade-offs, engineering reasoning, and quality judgment. Each writable field
  has a single authoritative owner for the operation.
- **Red flags**: Duplicating deterministic engine checks as lengthy prompt rules
  (causing token waste and contract drift) or overlapping write ownership across
  Roles.

## Stepwise Review Protocol

1. Present the Role and its child Commands as a tree. Record shared principles
   once at the Role. Review each child against its scenario contract. Record
   optional review checklists and rule specifications in the single analysis report.
   Compare siblings for overlaps and omissions.
2. Under each Command, trace its actual uses from [the entry](../../workflows/entry.md)
   through [the workflow](../../workflows/sdd/workflow.yml). In execution order,
   identify step IDs, input sources, applied constraints, output consumers and
   verification on success, failure, retry and resume paths. Flag unused
   registrations or missing bindings. Keep repeated calls under the same Command.
3. Report gaps, contradictions and redundant instructions at their owning
   level. Cite file locations, delivery impact and evidence. Propose concise
   revisions for human alignment before editing contracts or templates.

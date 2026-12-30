# Contract-driven acceptance

The workflow definition advances from 4.0.0 to 5.0.0. The CLI and data
contract version 3 remain stable. The Engine loads the recorded workflow
definition and rejects an incompatible resume. Finish an open run with
its original installation or start a new run against the reviewed inputs.
Historical receipts and evidence remain readable. A new approval cannot
be inferred from a previous decision, a draft revision number or an
incomplete event.

## From scope to proof

1. Run `setup_tasks.py --json --authorization decisions/DEC-003.json` with
   the project's actual decision path and relevant package arguments.
   `EXPECTED_COVERAGE` identifies obligations and unresolved issues before
   the planner writes. The reviewed decision fixes scope and exclusions.
   The Engine takes a second snapshot before QA. A changed plan, governing
   source, rule decision or authorization requires fresh review.
2. Use the returned `source_id`, `condition_id` and layer. For example,
   `UAT-001/PC2/DELIVERABLE` means the second objective criterion.
   `UAT-001/SJ1/HUMAN_JUDGMENT` remains pending. Use `HUMAN` in a planning
   row. `OBL-001/AC1` is a separate check at each requested layer.
   Existing single-criterion aliases remain valid when unambiguous.
   Finalize the plan with the normal controlled update. Repair missing
   assignments or provide matching case evidence before implementation.
3. Read `coverage_summary.rule_decisions` from the validated review.
   Reuse the recorded authority, rule version, binding, targets and basis.
   PASSED supplies positive and negative checks. FAILED and UNRESOLVED
   block admission. EXEMPT and OUT_OF_SCOPE contribute no required checks.
   The coverage numerator counts assigned or verified conditions, including
   separately identified human obligations. The denominator counts the
   entire expected set. Neither number certifies execution.
4. Bind a report to the build, revision, environment and input digests.
   Each `case_bindings` item identifies a test, layer and exact condition
   references without the layer suffix. A case may establish several
   conditions. QA inspects assertion meaning and actual effects. For PRN
   and INV checks, QA records a conclusion, basis and cited source digests.
   Core inspects Python imports among owned paths. Other languages and
   dynamic dependencies need project checks and independent inspection.
5. Preserve original reports. See [evidence reuse](../evidence.md) for
   input changes, inherited cases and current-build deliverable proof.
   A missing binding requires revalidation before a new success verdict.

## Verdict authority

| Result | Required evidence |
| --- | --- |
| READY_FOR_ACCEPTANCE or ALREADY_SATISFIED | Valid Stage 05 review and current delivery exit, including every objective case and outstanding human checks. Zero tasks require equivalent existing proof. |
| VERIFIED | The authorized findings have matching pre-fix failures and passing regressions on the identified repair build. |
| REFACTOR_VERIFIED | Verified behavior and structural targets for the current refactor. A generic convergence result cannot promote it. |
| Research conclusion | Executed work passes experiment isolation and applicable runnable demo checks before evaluation. A research conclusion grants no product readiness. |
| Audit and cleanup | Audit inventories gaps. Remediation returns through engineering. Cleanup requires a separate approval, unchanged base and an observed change set matching the plan. |
| NEEDS_REACCEPTANCE | The repaired product passes its own verification and the original product checks on a new build. |
| ACCEPTED | A current engineering exit, explicit scoped human decision, reconciled ledger and acceptance exit. Ordinary feedback cannot approve anything. |

The cycle checks its own run, verification request, state digest and build.
A partial phase preserves evidence without publishing final readiness.
A new UAT round may append to the reviewed ledger. Editing the prior
rounds invalidates the binding.

## Acceptance trace

Numbers follow the criterion order in each linked issue. Each section
names the implementation and executable evidence. The PR records candidate
SHAs, actual checks and platform skips. Workflow tests use scripted Role
replies. Only the separately labelled sessions in the [walkthrough](prototype-review.md)
used a native Harness or live Chrome. Scripted decisions carry no human
authority.

### [#117](https://github.com/bigsmartben/sdd-workflow/issues/117) Authorized obligations

Implemented in sdd_conditions.derive and assign, setup_tasks and validate_stage05_review.

See [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_issue87_human_interaction](../../../tests/workflows/test_issue87_human_interaction.py), [test_evidence_reuse](../../../tests/test_evidence_reuse.py), [test_rendered_review](../../../tests/workflows/test_rendered_review.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 117.1 | Expand `ALL`, selected scope and exclusions deterministically. Preserve applicable FR, SC, UAT criteria, prototype states, delivery obligations and specialist targets. Report any unresolved reference. | Scope closure and cross-domain criteria |
| 117.2 | Check the required layers per condition. A UNIT row for FR-001 cannot fill a missing UNIT requirement for FR-002. A single UAT with multiple pass criteria retains every criterion. | Individual UAT criteria and mixed layers |
| 117.3 | With FR-001 and FR-002 authorized, submitting only FR-001 in both QA lists fails even under `ALL`. A complete submission passes. An explicitly excluded FR-002 creates no delivery requirement. | Dropping both QA rows and excluding FR-002 |
| 117.4 | Validate the same baseline at planning, completion and exit. Surface missing condition IDs and keep subjective judgments distinct from objective proof. | Reviewed inputs and pending human judgment |
| 117.5 | Add before/after regression fixtures for omitted conditions and mixed verification layers. Document how existing plans map to the new checks. | Controlled plan finalization and legacy records |

### [#118](https://github.com/bigsmartben/sdd-workflow/issues/118) Execution bindings

Implemented in contract_check._load_report_set, `_verify_task_proof` and `_verify_state_verifications`, sdd_evidence.native_reports.

See [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_evidence_reuse](../../../tests/test_evidence_reuse.py), [test_scenario_contracts](../../../tests/test_scenario_contracts.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 118.1 | At task completion and delivery exit, resolve each claimed test or EVD to the relevant condition and layer. Validate applicable build, revision, input and environment bindings. Preserve the mapping across the Implement-to-QA handoff. | Layer, build, environment and split handoff |
| 118.2 | A passing FR-999 report cannot complete T001 for FR-001 or serve as its DELIVERABLE proof. An unrelated success cannot hide a skipped, missing, failed or conflicting required case. | Unrelated target and omitted failed or skipped case |
| 118.3 | Apply equivalent proof requirements to native reports, case-bound EVDs and reused results. Keep older records readable and explain any missing binding required for a new verdict. | Bound EVD, reuse and stale evidence |
| 118.4 | Allow one execution to prove several explicitly mapped conditions when its assertions cover each. Independent QA assesses the meaning of those assertions. | Shared case across two tasks |
| 118.5 | Add positive and before/after negative tests covering several tasks in one batch, conflicting report IDs, layer mismatch and a valid many-to-many mapping without unnecessary reruns. | Conflicting report ID and changed layer |

### [#119](https://github.com/bigsmartben/sdd-workflow/issues/119) Decision integrity

Implemented in core/review.py, core/data_contracts.py, step/gate and validate_uat_signoff.

See [test_issue119_decisions](../../../tests/test_issue119_decisions.py), [test_prototype_only_review](../../../tests/test_prototype_only_review.py), [test_issue87_human_interaction](../../../tests/workflows/test_issue87_human_interaction.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 119.1 | Bind confirmation to the reviewed draft, applicable prototype and UAT digests, scope, governance and rule context. Compare the reviewed snapshot before changing lifecycle state. A changed draft with an unchanged revision requires renewed review of affected content. | Same revision edits to the draft, UAT, prototype and catalog |
| 119.2 | A product decision alone never grants governance authority. Use prior applicable authority or an explicit decision on the proposed change. No routine technical review is added for users. | Separate governance decision |
| 119.3 | Free text records feedback without marking scenarios passed or clearing prior deviations. Only explicit decisions can advance the selected scope. A batch must respect authorized scope and exclusions. | Free text and unauthorized batch selection |
| 119.4 | Keep design approval, development authorization and actual product signoff distinct. Support the combined, explicitly labeled action in #113 without inferring any additional authority. | Design only and combined approval |
| 119.5 | Exercise failure between persistence actions, retry, replay and recovery. Verify no partial grant or duplicate decision. Include before/after tests for all three examples and retain a valid signoff path. | Failure injection and replay of approval and UAT writes |

### [#120](https://github.com/bigsmartben/sdd-workflow/issues/120) Verified exits

Implemented in workflow.yml, check_experiment_exit, cleanup_plan_check and evaluate_cycle_state.

See [test_issue84_role_based_sdd](../../../tests/workflows/test_issue84_role_based_sdd.py), [test_issue87_human_interaction](../../../tests/workflows/test_issue87_human_interaction.py), [test_unified_sdd_workflow](../../../tests/workflows/test_unified_sdd_workflow.py), [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_unified_tasks_implement](../../../tests/test_unified_tasks_implement.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 120.1 | A zero-task claim based on evidence must pass the same applicable coverage and reuse checks as a complete plan. Reject missing or stale proof and accept a fully verified claim without creating synthetic tasks. | Stage 05 review and ALREADY_SATISFIED |
| 120.2 | A generic success code cannot grant a refactor verdict without validated behavior and target baselines. Validate experiment isolation and runnable-demo obligations for executed experiments. | Dual baselines, isolated experiments and demo obligations |
| 120.3 | Exercise feature delivery, bug repair, acceptance, refactor, research, audit remediation and cleanup against their applicable exit criteria. Keep investigative conclusions separate from product readiness. | Specialist, audit, cleanup and UAT paths |
| 120.4 | Outstanding in-scope obligations, a failed exit or a stale result from an earlier cycle preclude final success. Partial and resumed runs preserve the verified subset. | Wrong run or request and remaining obligations |
| 120.5 | Add workflow-level positive and negative regression tests for routing, interrupted persistence and replay. Document which validated result authorizes each terminal verdict. | Replay through the acceptance loop |

### [#121](https://github.com/bigsmartben/sdd-workflow/issues/121) Governance

Implemented in sdd_conditions.governance_errors and implementation_edges, `_record_governance` and `_verify_reviewed_plan`.

See [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_governance_ratification](../../../tests/test_governance_ratification.py), [test_issue124_impact](../../../tests/test_issue124_impact.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 121.1 | Validate declared hierarchy, IDs, allowed dependency targets and ownership consistency. Detect missing required parents, invalid parent kinds, cycles and dangling targets. Keep the supported empty-boundary case usable without inventing modules. | Invalid hierarchy, dependency cycle and duplicate ownership |
| 121.2 | Link applicable governance principles, invariants, delivery phase and compatibility obligations to responsible tasks and verification conditions. Explain justified exclusions. | Phase, PRN and partial scope |
| 121.3 | For an invariant forbidding direct UI-to-database access, an actual prohibited dependency fails review even when governance bytes are unchanged. A compliant dependency graph passes with check results tied to the affected modules. | Same policy, changed import in ui/service.py |
| 121.4 | Use executable checks for observable constraints and independent QA rationale with source references for semantic constraints. Missing proof stays unresolved. | Missing or stale cited sources |
| 121.5 | Add before/after examples for declared boundaries, empty boundaries, partial scope and invalidated evidence after an approved governance change. | Empty boundaries and reratification during execution |

### [#122](https://github.com/bigsmartben/sdd-workflow/issues/122) Rule decisions

Implemented in validate_qa_coverage, sdd_conditions.applicable_rules and `_derive_baseline`.

See [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_issue91_domain_rules_and_coverage](../../../tests/test_issue91_domain_rules_and_coverage.py), [test_issue119_decisions](../../../tests/test_issue119_decisions.py), [prototype-review](../../../docs/workflows/evidence/prototype-review.md).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 122.1 | Resolve required, conditional and cross-domain rules per applicable scope. Distinguish passed, failed, exempt, out of scope and unresolved. Record positive and negative expectations where applicable. | Domain catalog, cross-domain checks and negative expectations |
| 122.2 | A justified exemption for a static display survives planning and exit. Adding an interactive form reopens the affected rule. A blanket unsupported exemption or severity downgrade fails. | Static display exemption and interactive revision |
| 122.3 | Report coverage against required conditions with explicit numerator, denominator and exemptions. One covered condition cannot hide a second missing criterion or layer. | Individual condition numerator and denominator |
| 122.4 | Partial authorization narrows applicability without suppressing applicable shared constraints. Retain the basis and revision of every exemption through recovery. | Scoped exclusion, persisted rule decision and refreshed authority |
| 122.5 | Add regression fixtures for these cases and document how a consumer resolves the active rule decision without reinterpreting it independently. | Replaying the native CLI exemption |

### [#113](https://github.com/bigsmartben/sdd-workflow/issues/113) Prototype review

Implemented in workflow.yml, core/review.py, step/gate and the entry protocol.

See [prototype-review](../../../docs/workflows/evidence/prototype-review.md), [test_prototype_only_review](../../../tests/test_prototype_only_review.py), [test_issue119_decisions](../../../tests/test_issue119_decisions.py), [test_issue87_human_interaction](../../../tests/workflows/test_issue87_human_interaction.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 113.1 | A Chinese request reaches a working localized prototype without a summary gate. Engineering prose is English and quoted product strings remain intact. | Localized native review |
| 113.2 | Feedback updates all affected artifacts together. Unchanged scope IDs survive. A stale approval cannot authorize the revised scope. | Stable IDs and invalidated revision |
| 113.3 | Browsing, simulated actions and design-only approval leave delivery unauthorized. The combined action authorizes exactly once, including after interruption and replay. Partial writes cannot grant delivery. | Interrupted combined review and later explicit build |
| 113.4 | QA detects an omitted error path, mistranslated permission rule or invented capability even when every anchor exists. | Intact-anchor counterexamples |
| 113.5 | A non-UI request produces neither a dummy HTML report nor a summary gate. A design-only request grants no implementation authority. | CLI design with no HTML |
| 113.6 | Objective checks can establish readiness without user reading. Missing human judgment cannot produce formal signoff. | Pending engineering exit and explicit acceptance |
| 113.7 | Add before/after regression coverage for the old gates, versioned recovery and authorization boundaries. Walk through a localized prototype and a non-UI request in a native Harness. | Historical gates and current native sessions |

### [#114](https://github.com/bigsmartben/sdd-workflow/issues/114) Browser fidelity

Implemented in domain-rules.json, validate_qa_coverage, `_check_ui_evidence` and `_check_ui_exit`.

See [prototype-review](../../../docs/workflows/evidence/prototype-review.md), [test_prototype_fidelity](../../../tests/test_prototype_fidelity.py), [test_rendered_review](../../../tests/workflows/test_rendered_review.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 114.1 | A localized standalone prototype supports a complete journey, including failure and retry, at every declared target viewport. A dead button or unreachable error state fails review even with intact anchors. | Standalone journeys and keyboard retry |
| 114.2 | A matching build passes with reproducible visual and behavioral evidence. A documented dynamic timestamp difference is allowed while a hidden action, clipped mobile layout or lost form input fails. | Paired screenshots and controlled mutations |
| 114.3 | An order export prototype produces sample output for exactly the selected eligible rows. The product test verifies the real export contents and permission enforcement, including direct requests. | Authenticated export and direct denial |
| 114.4 | An old prototype digest, changed build, missing viewport result or missing comparison artifact prevents a passing verdict until valid evidence is available. | Stale digests, missing renders and changed build |
| 114.5 | A non-UI change adds no prototype or visual comparison requirement. No new user-facing report or human gate is introduced. | Native CLI design |
| 114.6 | Update the relevant guides, domain rules, task and evidence validation, and design documentation. Include positive, negative and before/after regression tests plus a native browser walkthrough. | Installed prompts and browser walkthrough |

### [#123](https://github.com/bigsmartben/sdd-workflow/issues/123) Role boundaries

Implemented in roles.json, core/render.py, workflows/entry.md and templates/commands.

See [prototype-review](../../../docs/workflows/evidence/prototype-review.md), [test_rendered_review](../../../tests/workflows/test_rendered_review.py), [README](../../../linter/README.md).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 123.1 | Review the entry protocol, `contracts/roles.json`, all nine Command modules and on-demand guides in workflow order. For each Role, make its inputs, owned outputs, boundaries and required proof clear under Goal, What, What NOT and How to Verify. | Installed Commands and Guides |
| 123.2 | Assign data shape to schemas, rule applicability to the catalog and its decisions, deterministic validation to Core, orchestration to the workflow and human interaction to the Harness. | Registry and schema projection |
| 123.3 | Remove redundant procedural instructions only after verifying the underlying behavior has an authoritative owner. Preserve semantic review guidance and independent QA isolation. | Role-specific guidance mutations |
| 123.4 | Keep the existing five Roles and field-level write ownership. Avoid new routine human gates or additional mandatory user-facing documents. | Ownership, isolation and actor checks |
| 123.5 | Verify rendered instructions and representative handoffs, including missing evidence and conflicting scope. Show before/after examples and regression checks for the preserved boundaries. | Missing evidence and conflicting scope |

### [#124](https://github.com/bigsmartben/sdd-workflow/issues/124) Impact

Implemented in sdd_conditions.compare, sdd_impact.py and sdd_evidence.py.

See [test_issue124_impact](../../../tests/test_issue124_impact.py), [test_issue119_decisions](../../../tests/test_issue119_decisions.py), [test_contract_acceptance](../../../tests/test_contract_acceptance.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 124.1 | Identify which conditions depend on each requirement, applicable rule, governance constraint, scope decision, prototype state and UAT criterion. Track the relevant revision and digest. | Revision and condition dependencies |
| 124.2 | Editing an error recovery rule invalidates the affected planning, QA and evidence claims. An unrelated verified condition can be reused only when its equivalence and bindings are established. Never silently transfer an approval to a different reviewed snapshot. | Changed requirement and unaffected case |
| 124.3 | Distinguish revalidation, rerun, renewed review and renewed authorization. A fresh product build still requires current deliverable proof. Missing dependency information causes conservative revalidation with an explicit reason. | Missing bindings and current delivery build |
| 124.4 | Preserve original records and the reason for each reuse or invalidation. Replay after interruption produces the same outstanding obligations without duplicate grants. | Replay and immutable source evidence |
| 124.5 | Include before/after cases for governance changes, catalog changes, localized prototype behavior, scope reductions and expansions, and unchanged input. Verify compatibility for historical runs. | Locale, policy, catalog, reduced and expanded authorization |

### [#125](https://github.com/bigsmartben/sdd-workflow/issues/125) Repository lint

Implemented in linter, scripts/ci.py and .github/workflows/lint.yml.

See [README](../../../linter/README.md), [test_core_wheel](../../../tests/contract/test_core_wheel.py).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 125.1 | Map each retired check to its old and new location, rule ID, retained tests and retirement reason. Keep one authoritative implementation. | Migration inventory |
| 125.2 | Compare the same valid and invalid samples, preserve the incremental baseline and legitimate exceptions, and resolve duplicate prompt and workflow checks without losing behavior coverage. | Paired mutations and legitimate exceptions |
| 125.3 | Use the standalone python -m linter entry locally and in CI. | Local and hosted invocation |
| 125.4 | Exclude lint from runtime imports, the wheel, Core distribution and downstream installation. | Core, wheel and installed footprint |
| 125.5 | Map the six principles to rule IDs, targets, existing checks, gaps and limits. | Six rule families |
| 125.6 | Pair legal and rejected samples, including partial scope, exemptions, failure paths, retries and formatting changes. | Positive samples and counterexamples |
| 125.7 | Exercise the real entry in this checkout, including diagnostic locations and the independence of PR checks. | Invocation diagnostics and independent CI steps |
| 125.8 | Document invocation, diagnostics and the remaining runtime and human responsibilities. | Contribution and troubleshooting guide |

### [#116](https://github.com/bigsmartben/sdd-workflow/issues/116) Integrated acceptance

Implemented in workflows/sdd/workflow.yml and the Core checks above.

See [test_issue87_human_interaction](../../../tests/workflows/test_issue87_human_interaction.py), [test_contract_acceptance](../../../tests/test_contract_acceptance.py), [test_unified_sdd_workflow](../../../tests/workflows/test_unified_sdd_workflow.py), [test_issue84_role_based_sdd](../../../tests/workflows/test_issue84_role_based_sdd.py), [test_issue119_decisions](../../../tests/test_issue119_decisions.py), [prototype-review](../../../docs/workflows/evidence/prototype-review.md).

| ID | Acceptance criterion | Evidence to inspect |
| --- | --- | --- |
| 116.1 | An end-to-end fixture traces one change through intent, governance, scope, prototype when applicable, planning, implementation, QA, delivery and acceptance. It exposes which obligation failed, which evidence was rejected and what remains to verify. | Single-review delivery into real engine acceptance state |
| 116.2 | Dropping a mandatory condition, submitting unrelated green tests, changing a reviewed draft or replaying ordinary feedback cannot produce a false success or an unauthorized decision. | Omission, unrelated success, drift and feedback probes |
| 116.3 | Exercise full and partial scope, valid evidence reuse with zero new tasks, non-UI delivery, bug repair, research, refactoring and interrupted recovery. Success requires the corresponding verified exit. | Zero tasks, partial authorization, specialists and recovery |
| 116.4 | Show positive, negative and before/after regression evidence for the affected paths. Preserve the meaning of historical decisions and document any versioned cutover. Keep CLI and JSON compatibility explicit. | Versioned handoffs and evidence history |
| 116.5 | Verify the prototype-only review experience in a native Harness. Objective engineering checks require no user review of internal artifacts. | Independent browser and native sessions |

# Repository lint

Run `python -m linter` from the repository root with this checkout's virtual
environment active. The checks use the standard library, PyYAML and existing
Core parsers. They read repository assets without dispatching commands or
running the product workflow. A finding reports a stable ID, path, node or
field, reason and repair hint. Any finding fails the invocation.

For a committed PR candidate, fetch the target branch and run
`python -m linter --base origin/main --head HEAD` on the clean checkout.
The explicit head must resolve to the checked-out commit. Local CI uses the
verified SHAs. PR CI compares the target base SHA and checked-out merge SHA.
Manual dispatch compares the first parent and the selected commit. With no
arguments, compare the current catalog and tracked source edits against
`HEAD`. Stage new files to include them in Git-based checks. Without Git
metadata the catalog diff, tracked-name scan and incremental I/O comparison
are unavailable. Full PR validation requires Git history.

## Engineering acceptance coverage

| Rule | Source and existing checks | Additional static checks | Evidence still required |
| --- | --- | --- | --- |
| SDD101 Scope | Schema and template IDs, ownership, authorization and exclusions | Resolve references across examples and check the unified input contract and design-only boundary | Effective authorization, applicability and implementation scope on each run |
| SDD201 Criteria | Requirement and obligation enums, catalog checks, layers and targets | Domain inventory and nonblank exemption basis in a declared rule binding | QA must assess both positive and negative behavior, omissions and exemption rationale |
| SDD301 Proof | Evidence fields, successful handoff requirements and completion inputs | Per-case condition and layer fields, UI observations and parent-bound resumed reports | Actual report contents, artifacts, assertion meaning, environment and freshness |
| SDD401 Independence | Role ceilings, command modes, field ownership and goal-derived coverage | Check writer uniqueness, engine state isolation, review targets and independent exemptions | QA isolation in the Harness and whether the expected set is complete |
| SDD501 Success | Workflow validation, mandatory decision predicates and exit persistence | Compare branch ancestry, order, retry guards, zero-task admission, cleanup and experiment checks, and cycle result sources | Execute all routes including interruptions and retries against current proof |
| SDD601 Freshness | Compare catalog policy to the Git base independently of JSON formatting | Check the workflow cutover, approval context, rule decisions, specialist digests and plan selection after retry | Resolve per-condition impact, validate equivalence or rerun, and renew affected approvals |

The workflow rules traverse the built-in branches, including switch cases and
loop bodies. They parse expressions after YAML decoding. A guard in an OR
expression is necessary only if every disjunct requires it. For selected
success bindings, the checker compares the parsed expression to the reviewed
data flow, including the branch predicates that make previous results current.
A structurally different but equivalent expression may need rule review.
Dynamic values, user intent and arbitrary program behavior are outside this
analysis. The Engine and independent QA still verify the running project.

## Migration map

Paths in the first column refer to the pre-migration tree at `3bee652`.
All new rule paths are relative to `linter/rules/`. The tests under
`tests/linter/` exercise the rules, including invalid examples.

| Former location | Rule and new location | Retained behavior or reason for retirement |
| --- | --- | --- |
| `.github/scripts/check_acceptance_rules.py` | SDD201 `sdd/catalog.py`, entry in `../__main__.py` | Contract-driven enumeration and nonblank checks retained. One CLI emits diagnostics for every family. |
| `.github/scripts/acceptance_contracts.py` | SDD101, SDD201, SDD301, SDD401, SDD601 `sdd/contracts.py` | Schema and example validation, links, ownership and semantic catalog comparison retained. |
| `.github/scripts/acceptance_workflow.py` | SDD101, SDD301, SDD401, SDD501, SDD601 `sdd/workflow.py` | Reuse expression parsing, decision and exit guards. The single entry contract requires goal and defaults delivery intent to ask. |
| `.github/scripts/check_file_helper_migration.py` | ARCH102 `architecture/file_helper.py` | Incremental AST, aliases, moved calls and the three documented [low-level exceptions](../design/file-helper.md#migration-guard) retained. Dynamic receivers still need review. |
| `tests/contract/test_acceptance_rules.py`, `test_file_helper_migration_guard.py` | SDD101–601, ARCH102 under `tests/linter/` | Reuse mutations and Git fixtures with the module entry. A real Git test checks diagnostics and process status. |
| `tests/core/test_import_boundary.py` | ARCH101 `architecture/boundary.py` | Resolve absolute and relative imports. Also reject product imports and literal invocation of the linter. Computed imports need review. |
| `tests/core/test_core_invariants.py`, `tests/contract/test_wheel_core_pack_scripts.py` | ARCH103 `architecture/boundary.py`, PROMPT101–102 `prompts/structure.py`, SDD501 `sdd/workflow.py` | Package map, Python-only scripts, frontmatter, coupling and entry checks moved. Rendered commands and roles remain tested. Actual build, wheel contents, installation and handoff remain in `tests/contract/test_core_wheel.py`. |
| `tests/core/test_naming_cutover_guard.py` | ARCH104 `architecture/naming.py` | Path and tracked-name exclusions retained, with the patterns' new owner excluded. Registry parsing, manifest upgrade, install and handoff stay in pytest. |
| `tests/test_scenario_contracts.py` | SDD301, SDD401 `sdd/contracts.py` | Consolidate JSON inventory and ownership matrix checks. Retain fixture validation, ownership calls, CLI and exit tests. |
| `tests/test_issue91_domain_rules_and_coverage.py`, `test_issue93_stage05_planning_and_admission.py` | SDD201 `sdd/catalog.py`, SDD301 `sdd/contracts.py` | Merge the inventory and count checks. Retain installed validation, projections, domain counterexamples and admission tests. |
| `tests/workflows/test_issue91_baseline_regressions.py` | SDD101, SDD301, SDD501 and PROMPT101–102 | Keep draft prototype fields and command retirement in lint. Keep clarification, package validation and revision regressions in pytest. |
| `tests/workflows/test_bundled_scenario_workflows.py`, `test_unified_sdd_workflow.py`, `test_issue84_role_based_sdd.py` | SDD101, SDD401, SDD501 `sdd/workflow.py` and `sdd/contracts.py` | Merge entry, mode/outcome, forbidden-step and gate checks. Preserve registry behavior, rendering, execution, interruption and recovery tests. |
| `tests/test_align_contract.py`, `test_specify_template_numbering.py`, `test_tasks_template_constraints.py` | PROMPT101–102 `prompts/structure.py`, SDD101 and SDD301 `sdd/contracts.py` | Check headings and numbering once, registered modes, guide references, retired names, tasks and governance seeds. Historical decision writers remain tested. |
| `tests/test_converge_template_scaffold.py`, `test_specify_prototype_presentation.py`, `test_unified_tasks_implement.py` | PROMPT101–102, SDD301, SDD401, SDD501 | Retain retired tokens, placeholder restrictions, isolation and assignment requirements. Preserve real empty-selection, package and evidence tests. Review prose meaning as described below. |
| `tests/test_github_workflows.py`, `test_security_workflow.py` | CI101 pins and permissions, CI102 PR checks and audits, CI103 matrices and releases, CI104 globs in `ci/actions.py` | Parse Actions YAML, including inline mappings. Keep release, whitespace, prerequisite failure propagation and dependency script execution in pytest. |
| `scripts/ci.py`, `.github/workflows/lint.yml` | CI102, `../__main__.py` | Both call the same module. Dependency resolution and snapshot generation, Ruff, Markdownlint, ShellCheck, pip-audit and CodeQL retain separate owners. |

### Prompt review

The registry owns command outcome lists and the renderer supplies those lists
to each role. Repeating every outcome in command prose created a second
authority. The workflow checks declared outcomes against the registry and
rendering tests check the generated handoff. The linter also checks section
order on rendered role text, the entry, all nine commands and five guides.

Literal wording about repository research, architectural intent, UI fidelity,
realistic fixtures, layered testing, CLI arguments, remediation and evidence
reuse cannot establish those behaviors. Use the
[role review rules](../docs/agent-guides/role-prompt-review.md), browser
walkthroughs and the product tests to verify them. Keep the existing explicit
coupling patterns as a limited check for known dispatch regressions. They do
not establish semantic independence.

### Paired regression evidence

The same edits were applied separately to disposable copies of `3bee652`
and the migrated checkout using this checkout's Python environment.
The previous acceptance script and `python -m linter` returned these exit
codes. A zero means that particular lint invocation found no violation.

| Input | Previous | Migrated |
| --- | ---: | ---: |
| Unmodified shipped assets | 0 | 0 |
| Documented exclusion on a rule binding | 0 | 0 |
| Partial selection replaced with ALL | 1 | 1 |
| COMPLETE made evidence-optional on resume | 1 | 1 |
| Planner ALREADY_SATISFIED routed directly to Stage 07 | 0 | 1 |
| Cycle reports a new exit unconditionally | 0 | 1 |
| Cycle takes raw QA success instead of a validated exit | 0 | 1 |
| Cleanup post-check uses the pre-apply phase | 0 | 1 |
| Rule exemption reason contains only whitespace | 0 | 1 |

Run `python -m pytest tests/linter -n auto -q` for the maintained counterexamples.
Use `uv run --extra test python scripts/ci.py` on the clean candidate for
the rest of the repository checks and wheel installation tests.

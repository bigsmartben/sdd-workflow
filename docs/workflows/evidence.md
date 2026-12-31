# Collecting and reusing test evidence

Use the project's pinned `sdd` CLI. The Harness owns permissions and
execution. The CLI accepts project-relative JSON files and prints one JSON
result. All commands accept `--project-root` and `--json`.

## Collect a result

Save this example as `check.json` and adjust the paths, environment and
case IDs to the test runner. For a Feature, also include `contract_path`
pointing to the frozen contract. Core binds its revision and content digests.

```json
{
  "product_version": "build-42",
  "environment": {
    "os": "Windows",
    "runtime": "python-3.13",
    "deployment_target": "local",
    "data_profile": "synthetic",
    "contains_sensitive_data": false
  },
  "entrypoint": "python -m unittest -v",
  "report_path": "reports/build-42.txt",
  "format": "unittest",
  "capture": "stderr",
  "cases": [
    {
      "test_id": "test_retry.Retry.test_empty",
      "asset_path": "test_retry.py",
      "inputs": ["src/retry.py", "tests/samples.json"],
      "components": [],
      "condition_refs": ["FR-002", "UAT-002/PC1"],
      "layer": "UNIT"
    }
  ]
}
```

Use the same standard entry for the complete suite, filtered runs and
independent cases that the project's runner can run in parallel. The
Implementer chooses the mechanism. Supply `entrypoint` when governance has
no `verification_obligations.standard_test_entry`. When both are present
they must agree.

```sh
sdd core collect-evidence --spec check.json --output evidence/implement/EVD-001.json --argv '["python","-m","unittest","-v"]' --json
```

Only an explicit `--argv` array runs a process. By default the runner must
create a fresh `report_path` file. Use `capture: "stdout"` or
`capture: "stderr"` for streamed reports. Core checks the declared inputs
before and after the command. It records the actual exit code and elapsed
time. The standard entry in `method.command_or_steps` is declared.
`verification.execution` records the observed start, the digest of the
actual argument array (including filters) and the workspace before launch.
Keep secrets out of the entry and reports. For a local run and a filtered
run compare argument digests and the case IDs in each native report.

Omit `--argv` to import. Provide `execution_inputs` only from the original
run, as a map of all bound project paths to their `sha256:…` digests.
Core compares that declaration with the selected case manifests. Without
it the report remains historical, with unknown inputs and no reusable
binding. `recorded_at` dates collection. An import has no observed start,
argument digest, Git stamp or exit code. Keep fresh reports and changing
query files under `evidence/` so they stay outside product changes.

| Format | Input and test ID |
| --- | --- |
| `junit-xml` | JUnit XML, `classname::name` or `name` without a class |
| `cargo` | Stable libtest pretty output on stdout, case name with complete matching suite counts |
| `cargo-json` | Rust [libtest JSON events](https://github.com/rust-lang/rust/blob/master/library/test/src/formatters/json.rs), case `name`. Use a toolchain supporting test JSON. Compiler messages alone cannot verify tests. |
| `flutter-machine` | [Dart test events](https://github.com/dart-lang/test/blob/master/pkgs/test/doc/json_reporter.md) from `flutter test --machine`, case `name` |
| `unittest` | Complete Python `unittest -v` output, fully qualified case ID in parentheses |
| `test-json` | An object such as `{"cases":[{"test_id":"retry","status":"PASSED"}]}`. Status is `PASSED`, `FAILED` or `SKIPPED`. |

The reply includes ready-to-use evidence paths in `evidence_records`.
For contract-bound executions, `test_reports` also contains the native
report metadata and digest. Derived EVDs never relabel an older report as
a current-build execution.

Use unambiguous test names within each report. Missing, skipped and
conflicting selected cases cannot yield a passing EVD. A failed selected
test yields a failed EVD and exit code 1. Invalid input exits 1 without
publishing evidence. Keep reports and original EVDs immutable. Each new
record needs a unique `EVD-###.json` path in the writing role's directory
under `evidence/implement/`, `evidence/qa/` or `evidence/architect/`.

For a defect, use the same finding ID, case, test asset and environment
for both builds. Pass `before_evidence_ref` pointing to the failed record
on the fixed build's collection request. For refactoring, supply
`refactor_id` and `baseline` (`behavior` or `target`) separately.
In `test-json` a case may carry `"observations": {"T-001/AC-001": 195}`
for a bound target, or `"observations": {"REF-237": true}` for preservation.
List the same references in its `condition_refs` and include the reviewed
work package and measured files in the post-change case inputs. Collection
retains the values in `actual_result.metrics`. Verification checks them
against the original report before applying the approved criteria.
A promoted experimental asset can carry its `test_asset` promotion record.
Keep temporary exploration out of formal evidence.

## Select cases for reuse

Use `components` to name the owning CMPs. Core includes their owned paths
and dependencies in the input manifest. Explicitly list additional inputs
such as fixtures, shared configuration and documents used by the build.
Without component ownership, list the relevant source files or directories
in `inputs`. Do not include output directories in these inputs.

Add `"evidence_records": ["evidence/implement/EVD-001.json"]` to the
request and set the desired current build and environment. A direct run
retains the Git revision, stage entries and working file digests, including
non-ignored untracked files. Core compares both manifests, including dirty
inputs, additions, deletions and both ends of renames. Outside Git it compares
the retained file digests. Declare ignored runtime dependencies in `inputs`.
Use `changed_paths` for supplemental changes or standalone impact queries.
An incomplete historical baseline cannot establish cross-build equivalence.
For example, `{"changed_paths":["src/api/route.py"]}` is sufficient for
the impact query alone.

```sh
sdd core impact --spec check.json --json
sdd core verify-evidence --spec check.json --json
```

Impact follows reverse dependencies. Unknown ownership, missing graph
information and shared inputs can require full regression. The verifier
also compares live input manifests. Inspect `reusable`, `stale`, `missing`,
`failed`, `conflicting`, `rerun` and per-case `details`. A successful
query means the assessment ran. Only `reusable` identifies usable results.

Inspect `details` for record validity, case and batch status, source version,
test asset, conditions, layer and native report. A passing case in a failed
batch is `blocked`. Only failed cases appear in `failed` for that batch.
Cite the original record for each reassessment. The optional `--output`
projection remains available to readers of inherited records. Cross-build reuse needs
known changes and component ownership. A new product build always needs
current `DELIVERABLE` verification.

## Reassess after an approved revision

For condition-level reuse, provide the three paths below in the original
collection request and the corresponding paths for the new revision in
the verification request. Preserve the original frozen files and reports.

```json
{
  "contract_path": "specs/001-export/v2/contract.json",
  "review_approval_path": "decisions/DEC-004.json",
  "authorization_path": "decisions/DEC-005.json"
}
```

Core verifies review and delivery authority independently. It derives
the same scoped conditions used at planning and exit, including applicable
rules, governance, UI and UAT obligations. Each case must name its exact
condition references and layer. Collection records this baseline under
`verification.acceptance`. A changed draft must receive fresh review.
An earlier approval cannot transfer to another revision.

With a complete verification request including `changed_paths`, both
`sdd core impact` and `sdd core verify-evidence` explain the changes.
The path-only impact query retains its component analysis. Inspect
`condition_changes` by original EVD path and condition ID.

| Action | Required follow-up |
| --- | --- |
| `AUTHORIZE` | Check the newly included obligation under its own authority and collect proof. |
| `OUT_OF_SCOPE` | Keep the old result in history and leave it out of the active verdict. |
| `REVIEW` | Review the changed criterion, rule or policy. Human judgments stay with the user. |
| `REVALIDATE` | Resolve missing dependencies or a changed execution policy. |
| `RERUN` | Exercise the deliverable on its current build. |
| `CHECK_REUSE` | Check the case declaration, layer, test inputs, source dependencies, environment and report. |

Only a case listed in `reusable` has cleared the execution checks.
For example, changing the retry criterion reopens a retry case. A separate
visibility case can survive if all its dependencies remain equivalent.
A single execution covering both must still prove each named criterion.
Select the passing subset by `test_ids` and cite the original EVD. For
a revised contract include its `authorization_path` and `review_approval_path`
in the claim. Legacy `verification.inherited_from` links remain checked.
Replaying verification with unchanged inputs yields the same outstanding
checks. Historical EVDs without dependency bindings remain readable.
They cannot establish equivalence across revisions.

## Planning and handoff

A `satisfied_by_evidence` claim names the source, evidence paths, expected
`product_version`, `environment`, contract revision, verification layers
and basis. Only validated current case bindings establish that claim.
Historical reports and EVDs remain readable. Use `finalize: true` in the
last planner patch to `sdd core update` for complete scope validation.
Earlier patches may be incomplete but must use known references.
The Stage 05 gate still validates the complete plan.

Stage 07 receives the implementation evidence and reports. QA checks
meaningful assertions, negative paths, actual boundaries and architecture,
then supplies independent findings and any supplemental results. The exit
merges both sets and rejects conflicts. Acceptance retains every user
journey, even when one automated test verifies several expectations.

## Recovery and judgment

Before approving a refactor, check both original observations against A.
Authorization captures the workspace, including shared and unowned files.
On resume Core reads the approved records and their reports at A, checks
actual writes against allowed and excluded paths, and rechecks B against
each criterion. Keep A unchanged. Publish a fresh EVD for B. Behavior tests
can establish preserved behavior while an architectural constraint still
lacks measurement. Legacy migration logs can explain old writes only.

Trace a request through the active configuration. A cache mentioned in a
README may be unreachable. An undeclared runtime switch can invalidate a
claim even when the known hashes match. Record the gap, bind the switch and
rerun affected checks. A dependency change signals possible impact. Inspect
whether a changed comment is ordinary prose or a generator directive and
check generated output when relevant. Explain uncertainty and obey required
regression checks in either case.

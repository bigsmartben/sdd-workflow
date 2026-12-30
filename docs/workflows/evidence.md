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
time. To import an existing report from the declared build, omit `--argv`.
The caller must know which inputs produced that report. An import cannot
reconstruct historical source files, exit codes or elapsed time.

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
A promoted experimental asset can carry its `test_asset` promotion record.
Keep temporary exploration out of formal evidence.

## Select cases for reuse

Use `components` to name the owning CMPs. Core includes their owned paths
and dependencies in the input manifest. Explicitly list additional inputs
such as fixtures, shared configuration and documents used by the build.
Without component ownership, list the relevant source files or directories
in `inputs`. Do not include output directories in these inputs.

Add `"evidence_records": ["evidence/implement/EVD-001.json"]` to the
request and set the desired current build and environment. Provide
`changed_paths` as the complete project-relative change set since the
original build, including new and deleted files and both ends of renames.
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

For a subset from one original execution, add
`--output evidence/qa/EVD-002.json` to publish a separate current-build
record with the original path, digest, version, timestamp and change set.
Use the original record for each reassessment. Cross-build reuse needs
known changes and component ownership. A new product build always needs
current `DELIVERABLE` verification.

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

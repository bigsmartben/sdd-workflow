# Author a local workflow

Create `.sdd/workflows/<id>/workflow.yml` to run by ID, or pass a YAML path
to `workflow run`. An ID is lowercase letters, digits, and hyphens. ID-based
workflows must use the same ID in their directory and YAML metadata.

```yaml
schema_version: "1.0"
workflow:
  id: review-draft
  name: Review a draft
  version: "1.0.0"
inputs:
  draft:
    type: string
    required: true
steps:
  - id: review
    type: prompt
    prompt: "Review the draft at {{ inputs.draft }}."
  - id: approve
    type: gate
    message: "Approve the draft review?"
    options: [approve, reject]
```

Inspect the definition with `workflow info review-draft`. Start it with
`workflow run review-draft --input draft=draft.md --json`, through the
[pinned engine](cli.md). Use `workflow next` to read the prompt and
`workflow complete` to record its result.

Declare inputs as `string`, `number`, or `boolean` and use `required`,
`default`, and `enum` to describe the accepted values. For a YAML path
outside a project, the working directory is the default run root. For
noninteractive orchestration, use `--json` and do not infer a verdict when
the run pauses at a gate.

Use [built-in steps](../workflow-steps/types.md) and their
[expression syntax](expressions.md). There is no publishing, overlay,
or plugin discovery step. Test branch and gate choices and resume behavior
with a small run before using a new workflow on project work.

## Bundled entries

The package includes a shared `workflows/entry.md` and one directory per
bundled workflow. Set `workflow.entry_input` to the name of a required
string input. The directory and `workflow.id` must match. Supply a concise
`workflow.description`. Include the directory in the wheel. Core validates
the YAML before writing files and generates the declared `entry_skill` (`sdd-workflow` for bundled `sdd`) from the shared
template. Local YAML files can still run directly without an entry.

Command and prompt steps may opt into `require_evidence: true`. Completed
reports then need at least one nonempty evidence path. A step can list
exceptions in `evidence_optional_for`, a subset of its declared `outcomes`.
Use an exception for a domain result that can occur before an artifact exists.
The Harness verifies evidence contents and records the actual outcome.

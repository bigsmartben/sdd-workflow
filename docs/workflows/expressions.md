# Workflow expressions

Steps can reference inputs and previous step outputs using `{{ expression }}` syntax:

| Namespace                      | Description                          |
| ------------------------------ | ------------------------------------ |
| `inputs.spec`                  | Workflow input values                |
| `steps.specify.output.file`    | Output from a previous step          |
| `item`                         | Current item in a fan-out iteration  |
| `fan_in`                       | Fan-in aggregation context |
| `context.run_id`               | Current workflow run ID              |
| `context.workflow_dir`         | Resolved absolute path to the workflow source directory. Empty string for string-loaded workflows. |

Available filters: `default`, `when`, `get`, `join`, `contains`, `map`, `from_json`, `to_json`, `upper`, `lower`, `split`, `length`.

Core only supports these built-in filters.

## Syntax

| Form | Example |
| --- | --- |
| Dot-path lookup | `{{ inputs.name }}`, `{{ steps.test.output.exit_code }}` |
| Literals | Strings, numbers, `true`, `false`, `none`/`null`, and lists such as `[1, 2]` |
| Comparisons | `==`, `!=`, `>`, `<`, `>=`, `<=` |
| Boolean logic | `and`, `or`, `not` |
| Membership | `in`, `not in` |
| Filters | `{{ inputs.tags \| split(',') \| length }}` |

This is a dedicated expression language, not full Jinja2 or Python.

## Filters

| Filter   | Example                                    | Behavior                                                                                        |
| -------- | ------------------------------------------ | ----------------------------------------------------------------------------------------------- |
| `default`| `{{ val \| default('fb') }}`               | Fallback for `None` or an empty string                                                                  |
| `when` | `{{ val \| when(flag) }}` | Pass value through when condition is truthy, or `None` when falsy |
| `get` | `{{ result \| get('outcome') }}` | Dictionary field, or `None` for a missing key or a non-dictionary value |
| `join`   | `{{ list \| join(', ') }}`                 | Join list elements into a string                                                                   |
| `contains`| `{{ text \| contains('sub') }}`           | Substring or membership check                                                                      |
| `map`    | `{{ list \| map('attr') }}`                | Extract an attribute from each item                                                                |
| `from_json`| `{{ out \| from_json }}`                 | Parse a JSON string into a typed value                                                             |
| `to_json`| `{{ obj \| to_json }}`                     | Serialize a value to a JSON string — the inverse of `from_json`; mapping keys must be strings |
| `upper`  | `{{ text \| upper }}`                      | Uppercase a string                                                                                 |
| `lower`  | `{{ text \| lower }}`                      | Lowercase a string                                                                                 |
| `split`  | `{{ csv \| split(',') }}`                  | Split a string on a separator into a list of strings                                               |
| `length` | `{{ items \| length }}`                    | Number of elements in a list, or characters in a string                                            |

`default` falls back only for `None` and the empty string. Other falsy values — `0`, `false`, `[]`, `{}` — are passed through unchanged, so `{{ count | default(10) }}` still yields `0` for a zero count. Falsy is not the same as empty here.

Notes on the newer filters:

- **Types are validated, not coerced.** `upper` and `lower` accept strings only, `split` requires both a string value and a non-empty string separator, and `length` accepts lists and strings but rejects mappings. Anything else raises a `ValueError` naming the problem. Coercion is deliberately not performed: a type mismatch nearly always means the workflow is wired to the wrong variable, and a coerced result would hide that. A filter given the wrong number of arguments (`| upper('x')`, `| split` with no separator, `| split(',', 1)`) is reported as a known filter misused, which is distinct from an entirely unknown filter name: a call carrying more than one argument falls through to that same unsupported-form error rather than being evaluated as a single expression. The older filters (`join`, `map`, `contains`) are more permissive and unchanged: `join` stringifies unsupported values and `map`/`contains` return fallbacks rather than raising.
- **`from_json` rejects non-JSON numeric constants.** Bare `NaN`, `Infinity`, and `-Infinity` raise a `ValueError` naming `from_json`, including inside objects and arrays. Quoted strings such as `"NaN"` remain valid JSON strings.
- **`to_json` output is deterministic.** Object keys are sorted and non-ASCII characters are left as-is rather than escaped, so the same value always serializes to the same bytes. That buys reproducibility only — interpolation adds no quoting or escaping when spliced into text fields.
- **`to_json` rejects non-finite floats.** `NaN`, `Infinity`, and `-Infinity` raise a `ValueError` naming `to_json` instead of serializing to bare tokens. None of the three is valid JSON, so emitting them would hand a standards-compliant downstream parser a string it must reject.
- **`to_json` requires string mapping keys.** JSON objects have string keys, so a mapping with any other key type — `{1: "a"}`, `{True: "a"}` — raises a `ValueError` naming the key type instead. Left to `json.dumps`, an integer key would be coerced to `"1"` and collide with an existing `"1"` key, while mixed key types would fail `sort_keys` with an ordering `TypeError` reported only as "not JSON-serializable".
- **Comparing filtered counts requires parentheses.** A filter chain cannot be an operand of an operator, so an unparenthesized trailing comparison such as `{{ inputs.items | length > 0 }}` raises an "ambiguous filter precedence" `ValueError`. Parenthesize the filtered operand to compare its result: `{{ (inputs.items | length) > 0 }}`. For a threshold of at least two:

  ```yaml
  condition: "{{ (inputs.items | length) >= 2 }}"
  ```

  For an emptiness check, use the filtered count's truthiness directly:

  ```yaml
  condition: "{{ inputs.items | length }}"   # 0 is False, any non-zero count is True
  ```

`and` and `or` return `true` or `false` and evaluate their right side only when the left side does not decide the result: `and` skips it when the left side is false, and `or` skips it when the left side is true. A condition can therefore guard a filter that would fail on an empty value. `{{ inputs.payload != '' and (inputs.payload | from_json | length) }}` is false for an empty optional `payload` instead of failing the run on invalid JSON. When the right side is evaluated, its errors still fail the run.

Operators bind from loosest to tightest as `or`, `and`, `not`, then the comparisons. All comparisons (`==`, `!=`, `>`, `<`, `>=`, `<=`, `in`, `not in`) share one level and are evaluated left to right; none has priority over another. `{{ a == b > 0 }}` therefore means `{{ (a == b) > 0 }}`. To combine comparisons, use parentheses or `and`/`or`.

The body of every `{{ }}` block must be a valid expression. Text that is not one, such as prose (`{{ some text }}`), a key with characters other than letters, digits, `_` and `-` (`{{ inputs.weird:key }}`), or arithmetic (`{{ count + 1 }}`), raises a `ValueError` naming the offending token. Numbers may be written as `5`, `-5`, `+5`, `1_000`, `0.5`, `.5`, `5.`, or `1.5e3`.

> **Compatibility:** Earlier releases could resolve an expression such as `{{ inputs.weird:key }}` when the key existed; this expression now fails at runtime. Rename keys you control (for example, `weird:key` to `weird_key`) and update their references. Quoted-key lookup is not supported. Workflow validation may not detect these expressions before execution.

Example:

```yaml
condition: "{{ steps.test.output.exit_code == 0 }}"
args: "{{ inputs.spec }}"
message: "{{ status | default('pending') }}"
tag_count: "{{ inputs.tags | split(',') | length }}"
shell_flag: "{{ inputs.branch | upper }}"
```

## Interpolation safety

Expressions are resolved by **plain string substitution** — the value of `{{ ... }}` is spliced into the surrounding text as-is, with no quoting or escaping added. The workflow engine has no `shell` step type (#78), so expressions are never handed directly to a system shell. Still treat untrusted data carefully in operator-facing text:

- **Gates print `message` verbatim.** Do **not** interpolate raw untrusted data into `message`: it is printed as-is with no control-character stripping, so agent or caller output could inject terminal/ANSI escapes that alter or hide an approval prompt. Surface untrusted material for review via `show_file` instead — its path and contents are control/ANSI-stripped before display.
- **Constrain inputs with `enum` where appropriate.** Validate workflow inputs to known values when they drive downstream prompts or branching.

## Runtime Context

`{{ context.* }}` exposes engine-managed runtime metadata for the
current run:

| Variable | Description |
|----------|-------------|
| `context.run_id` | The current workflow run id (the same value SDD Workflow prints as `Run ID:` at the end of `workflow run`). Auto-generated runs are 8-character hex from `uuid4`; operator-supplied ids may be any alphanumeric string with hyphens or underscores. Empty string outside a run context. |
| `context.workflow_dir` | The resolved absolute path to the directory containing the workflow source file. For file-loaded workflows this is the parent directory of the YAML file; for installed-by-ID workflows it is the absolute path to the installation directory (e.g. `<project>/.sdd/workflows/<id>/`); for string-loaded workflows it is an empty string. On resume the original source directory is preserved from the first execution. |

```yaml
# Pass run id into a command for artifact metadata.
- id: tag-artifact
  command: sdd.specify
  input:
    args: "{{ context.run_id }}"

# Pass workflow source directory into a prompt step.
- id: inspect-config
  type: prompt
  prompt: "Inspect defaults in {{ context.workflow_dir }}/defaults.yml."

# Route on run id with switch.
- id: route
  type: switch
  expression: "{{ context.run_id }}"
  cases:
    smoke-run: []
  default: []
```

## Typed values

A single expression (`{{ expr }}` by itself) returns its value without string conversion. Mixed templates (`prefix {{ expr }}`) return text; an embedded null becomes empty text. Use `to_json` when a structured value must cross a text boundary.

## See also

- [Workflow step reference](../workflow-steps/types.md)
- [Authoring workflows](developing.md)

# Executable lint rule and regression tests

Use the authorized rule ID, applicability, exceptions and diagnostics.
Adapt these slots to the existing linter's registration and test conventions.

```text
[rule module]
    check [parsed input] in [project context]
        skip when [outside specified scope]
        for each [relevant construct]
            skip when [specified exception applies]
            if [specified violation]
                emit [rule ID], [source location], [expected diagnostic]

[rule registry or discovery hook]
    [rule ID] -> [check] for [applicable inputs]

[matching test module]
    [valid example]       -> no finding for [rule ID]
    [violating example]   -> [rule ID] at [expected path and position]
    [exempt example]      -> no finding under [declared exception]
    [outside scope]       -> no finding for [rule ID]
```

For authorized retirement, remove the implementation, its registration and
its obsolete tests.

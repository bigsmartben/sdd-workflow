# Automated test and fixture

Use the project's runner, fixture conventions and standard test entry.
Translate each assigned QA case into a discoverable test. Replace the
slots with the case's actual inputs and assertions.

```text
[fixture location]/[scenario data]
    initial state = [specified records, role and environment]
    input = [case input or event]

[test location]/[owning module tests]
    test [stable case ID or mapped test name]
        arrange [isolated fixture with cleanup on failure]
        before = [observe state relevant to forbidden effects]
        result = [exercise the specified entry with the case input]
        assert [observed result] matches [independent expected result]
        assert [observed state change] matches [required effects]
        assert [prohibited effects] absent relative to before
```

Keep only assertions applicable to the case. Exercise the real dependency at
each required integration boundary. Preserve each case ID, condition, layer
and native result.

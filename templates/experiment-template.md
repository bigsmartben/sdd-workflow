# Experiment program and raw observations

Use the assigned isolated experiment directory. Adapt these slots to the
project's existing tools and the approved `experiment_spec`.

```text
[experiment root]/
    [runner]          entry point with invocation and required settings
    [inputs]          safe samples, controls and variable settings
    [run location]/[run ID]/
        [measurements]    instrument output in its original format
        [execution log]   experiment ID, environment, settings and stops
```

Implement the runner in the project's language.

```text
for trial in [specified controls and variants]
    stop if [budget exhausted or stopping condition met]
    prepare [trial state and sample]
    run [measurement method] within [remaining limits]
    retain [raw readings with units] and [trial identity]
    record [completion, failure or interruption] and [observed deviations]
```

Link each reported value to its raw reading and settings in `EXPERIMENT_RUN`
evidence. Keep counterexamples and incomplete runs in the raw record.

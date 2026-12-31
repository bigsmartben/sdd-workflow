# Runnable demonstration

Use the authorized project module for a contract-backed demo or the
assigned isolated directory for an exploratory demo. Adapt the following
entry points to the project's existing launcher and sample format.

```text
[demo sample]
    [safe initial records] + [role] + [starting state]

[demo entry]
    load [sample] into [isolated demo state]
    bind [permitted simulated service] to [declared sample response]
    connect [remaining dependencies] within [authorized environment]
    start [journey entry] with [demo state]

[reset entry]
    restore [only the demo's sample state] from [safe initial records]
```

Expose the startup and reset commands through the project's existing usage
instructions. Omit simulation bindings when none are authorized. Record the
observed steps and artifacts as `EXPERIMENT_RUN` or `UAT_EXECUTION` evidence
as applicable. Set `demo_runnable` to true only after a successful run.

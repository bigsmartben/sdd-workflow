# Product and DevOps changes

Fill only the sections the assignment needs. Replace bracketed slots with
project names, express each sketch in the existing source or configuration
format and edit the owning files in place.

## Engineering design

For a design request, deliver the applicable design and contract sections
without changing code. For an implementation, keep these details with the
affected module or its existing contract. Record only consequential choices.

- **Goal and constraints** — [requested effect, scope, blueprint boundaries and applicable policy]
- **Solution** — [affected components, responsibilities, interaction, data flow and failure handling]
- **Choice** — [alternatives, evidence, costs, risks and any pending user decision]
- **Compatibility** — [affected consumers, migration limits and recovery where applicable]
- **Verification** — [observable effects and evidence needed to check them]

## Engineering contract

Use the project's native contract format. Repeat for each changed interface.

- **Identity** — [provider, public entry, version and consumers]
- **Inputs and results** — [types, constraints, examples and guarantees]
- **Behavior** — [preconditions, state changes, errors and prohibited effects]
- **Compatibility** — [supported callers, evolution rules and checks]

## Product

In `[owning module]/[existing operation]` or its engineering script, keep
the public entry point and the existing error and state conventions.

```text
[entry point]([input])
    state = [read through the owning module]
    if [specified rejection condition]
        return [contract error with prohibited effects avoided]
    change = [apply assigned behavior to input and state]
    return [map change to the existing response contract]
```

## Infrastructure as code

Adapt the project's resource definition and environment parameters.

```text
[environment parameters]    [logical resource] = [target-specific values]
[provisioning module]       [resource identity] = [stable project key]
                            [desired settings] = [logical resource]
                            [dependency] = [existing resource reference]
[module output]             [consumer binding] = [resource endpoint or ID]
```

## CI/CD

Adapt the existing pipeline and build scripts to the project's required
checks and release policy.

```text
[build job]     [source revision] -> [build entry] -> [artifact ID]
[check jobs]    [matching revision and artifact] -> [required checks]
[promotion job] require [all applicable checks passed] and [release authority]
                promote [same artifact ID] to [authorized target]
```

## Operations

Fill only the affected deployment manifest, runtime settings, monitoring
rules, recovery script and corresponding runbook steps.

```text
[service]     [artifact ID] + [environment settings] -> [running instance]
[probe]       [health or error signal] over [agreed interval]
[alert]       [approved trigger] -> [diagnostic and response destination]
[stop]        [abort condition] -> [halt or contain affected work]
[recovery]    [phase-appropriate action] -> [service and data checks]
```

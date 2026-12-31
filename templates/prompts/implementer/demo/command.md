## Input

Use the agreed demonstration goal, core journey, starting state, target environment, safe sample data, allowed simulations and pass conditions.

## What

Build a runnable path through the requested interactions. Connect authorized dependencies and isolate the permitted simulations. Provide a way to restore the sample state so the journey can be repeated.

## Output

Use `demo-template.md` to deliver runnable code and safe samples with startup and reset instructions. Record the observed journey, artifacts, simulated dependencies and the effects each simulation replaces.

## Constraints

Keep exploratory demos isolated from production and routine CI. Limit reset operations to demo data. A successful demonstration does not establish behavior behind simulated boundaries or user acceptance.

## How to Verify

Launch the documented entry in the target environment. Exercise the core path, compare actual results with the pass conditions, reset and repeat. Disclose every simulation and any step that could not be exercised.

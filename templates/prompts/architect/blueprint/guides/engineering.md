## Practice

Group responsibilities into abstract layers. State which decisions each layer owns, which capabilities it exposes and which other layers may depend on it. Express dependencies using boundary and interface identities. Leave module paths, package layout and build tools to engineering.

Trace a consumer to the exposed capability through the permitted direction. Look for cycles across enclosing boundaries. If replacing a private mechanism would force the consumer to change, identify the hidden dependency.

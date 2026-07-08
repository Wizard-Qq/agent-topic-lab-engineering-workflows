# AI scaffolding

Each role defines purpose, inputs, output schema, owned paths/resources, forbidden operations, verification responsibility, and handoff recipient.

Useful roles: planner, implementer, verifier, provenance auditor, and release reviewer.

Parallelize only when tasks are causally independent, write sets are disjoint, outputs are structured, shared context is immutable/versioned, and a deterministic merge check exists. Never parallelize edits to the same notebook, narrative, branch, environment lock, or release metadata.

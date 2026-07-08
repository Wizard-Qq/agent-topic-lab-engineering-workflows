# Project contract

A generated project separates source, environments, workflow, data references, results, provenance, harness configuration, tests, and release automation.

Source specifications are human-edited. Locks and provenance are generated evidence. Raw protected data stays outside Git and is represented by stable identifiers, checksums, size, license, and access class.

Reproducibility is graded: development may contain warnings; a release must pass the current strict gate. A platform-dependent exception requires a reviewed policy change, explicit rationale, and replacement verification rather than an undocumented bypass.

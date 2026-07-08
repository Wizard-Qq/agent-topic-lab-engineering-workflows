# Changelog

## 3.1.1 — 2026-07-08

### Fixed

- Reject symbolic links and special files during validation and package construction, preventing release archives from including content outside the source tree.
- Make generated `harnessctl.py --help` succeed with exit code 0 and return exit code 2 for unknown commands.
- Stop `mcp --execute` from implicitly running optional self-tests; command execution now requires explicit `--self-test` confirmation.
- Run candidate baseline and candidate evaluations in disposable detached worktrees so evaluation side effects cannot enter the candidate patch or branch.
- Replace unbounded temporary stdout/stderr files with bounded in-memory tails plus full-stream byte counts and hashes.
- Add a sandbox file-count budget in addition to the byte budget.
- Require release evidence paths to remain inside the governed project.
- Run generated release verification through the restored micromamba environment and require a Linux reproducible runner label.
- Correct generated bootstrap instructions so real environment and lock creation are explicit before the first frozen CI run.
- Resolve generated project roots from the wrapper script location, so absolute `harnessctl.py` calls work from IDEs, schedulers, and unrelated working directories.
- Parse OCI attestations through the descriptor graph and verify referenced blob digest, size, subject linkage, provenance, and SBOM predicates.
- Exclude local virtual environments and tool caches from releases, and fail closed on `.env`, private-key, credential, and service-account files.
- Return structured JSON errors from the package validator instead of Python tracebacks.

### Validation

- Added local regression tests for symlink exfiltration, implicit MCP self-tests, candidate evaluation side effects, bounded process capture, CLI help semantics, locked release execution, and release-evidence path containment.
- Added regressions for external working-directory invocation, OCI descriptor-graph validation, sensitive local files, and local environment/cache exclusion.

## 3.1.0 — 2026-07-08

### Security

- Bound strict release evidence to one explicit run ID, current commit/tree, current lock hashes, current inputs/outputs, project contract, environment restore, and OCI attestations.
- Replaced Git-status write-boundary checks with full filesystem snapshots and isolated repair sandboxes.
- Added shared bounded process execution, process-tree termination, log truncation, and secret redaction.
- Made MCP self-tests explicit command execution requiring exact project confirmation; dry-run planning no longer starts servers.
- Restricted privileged `workflow_run` publishing to successful same-repository `push` events on `main`, with serialized publication.
- Made Harness readiness fail closed for unknown tasks, missing roles/capabilities, invalid profiles, and ancestor/descendant write conflicts.
- Added exact manifest/checksum set validation and isolated package construction.

### Added

- Isolated candidate Git worktree runner.
- Repeated evaluation runner and confidence-aware review gate.
- MCP tool allowlists, approval modes, timeouts, source hashes, bounded selection, and startup self-tests.
- Release evidence binding and explicit GitHub repository bootstrap planning.
- Adversarial regression tests for all 3.0.0 P0 findings and package-integrity bypasses.

### Changed

- GitHub releases are created only after CI, tests, official Skill validation, and asset construction succeed.
- Container release builds use OCI output and independently inspect embedded SBOM/provenance predicates.
- Package builds no longer mutate source release metadata.
- Self-correction creates reviewable local branches and never pushes automatically.

## 3.0.0 — 2026-07-08

### Added

- Harness and loop engineering Skill with explicit contracts, roles, budgets, episode traces, failure fingerprints, and promotion gates.
- Least-privilege MCP catalog/profile orchestration and a narrow project-local MCP server.
- Reproducible project scaffolding for generic and bioinformatics use.
- Local micromamba/conda-lock, uv/Python, renv/R, and Docker environment planning and restoration.
- Provenance capture with source state, parameters, seed, tool versions, environment-lock hashes, input/output snapshots, logs, and RO-Crate metadata.
- Strict reproducibility gate and data manifest validation.
- Release Please, GitHub Actions release assets, SHA-256, optional attestations, and Dependabot configuration.
- Harness and reproducibility research-source documentation.

### Changed

- Plugin expanded from three to five Skills.
- Version metadata can be updated by Release Please annotations.
- Deterministic archive root now uses `<plugin-name>-<version>` rather than the source directory name.
- Test matrix includes harness and scaffold modules.
- GitHub Actions dependencies are pinned to reviewed full commit SHAs.
- MCP stdio command rendering preserves project paths containing spaces as a single argument.

### Safety

- Repair adapters require a Git worktree and explicit write paths.
- MCP activation uses capability/risk allowlists and rejects unsupported or insecure remote transports.
- Self-improvement is candidate-and-PR based; no silent protected-branch mutation.
- Release upload does not clobber existing assets.

## 2.1.0 — 2026-07-08

- Added workspace governance, MEMORY lifecycle, and project scaffolding.

## 2.0.1 — 2026-07-08

- Corrected local plugin staging and several Git/submodule edge cases.

# Reproducible Agent Engineering Workflows

Version 3.1.1 is a Codex plugin containing five coordinated Agent Skills:

- `workspace-governance`: PRD gates, durable MEMORY, projects, reversibility, and supervised collaboration.
- `harness-loop-engineering`: validated task plans, minimum-capability MCP selection, bounded repair loops, isolated candidate worktrees, repeated evaluation, and review-only promotion.
- `reproducible-project-scaffolding`: generic or bioinformatics project scaffolds using micromamba/conda-lock, uv/Python, renv/R, OCI containers, exact-run provenance, and delayed GitHub releases.
- `code-contribution`: Agent Topic Lab implementation, validation, CI, and backend submodule workflow.
- `git-commit-conventions`: guarded staging, commits, history rewriting, identity handling, and remote updates.

## Version 3.1.1 security model

Version 3.1.1 is a local-test corrective release. It binds reproducibility evidence to one exact run, current Git commit/tree, current locks, current declared inputs/outputs, environment-restore evidence, and an OCI artifact whose provenance and SBOM attestations are independently inspected.

Repair adapters execute in isolated copies. Candidate changes execute in disposable Git worktrees. The original project receives only explicitly allowed changes after full filesystem snapshot comparison. Commands and captured output share one bounded redaction and process-tree timeout layer.

Harness readiness is dimensional: task, roles, write isolation, profile, MCP capability coverage, verification, and budgets must all pass. `ready=true` is not emitted for unknown tasks, unavailable capabilities, or ancestor/descendant write conflicts.

## Requirements

Core plugin:

- Python 3.11 or newer;
- Git 2.30 or newer;
- Codex or another Agent Skills-compatible client.

Generated reproducible projects can additionally use:

- micromamba and conda-lock;
- uv and Python;
- R and renv;
- Docker Buildx with OCI output;
- Snakemake or Nextflow;
- GitHub Actions and Release Please.

## Validate and test

```text
python tools/validate_package.py --root .
python tools/run_test_matrix.py --root . --jobs 1 --timeout-seconds 180 --keep-going
```

The release workflow installs a pinned Agent Skills reference validator and requires it. A local build reports `unavailable` rather than claiming validation when the executable is absent.

## Build reproducibly

```text
python tools/build_package.py --root . --output dist/package.zip
```

The build uses a temporary staging tree and does not rewrite source `MANIFEST.json` or `SHA256SUMS`. Archive timestamps and permissions are normalized.

## Scaffold a project

```text
python skills/reproducible-project-scaffolding/scripts/scaffold_project.py \
  --name "Example Analysis" \
  --slug example-analysis \
  --description "Traceable analysis project" \
  --profile bioinformatics \
  --workflow snakemake \
  --destination /absolute/path/example-analysis
```

The command is dry-run by default. Execution requires `--execute` and exact destination confirmation.

Generated projects do not contain fabricated locks. Use the generated environment commands to solve and restore real environments. Strict release validation additionally requires an exact provenance run ID.

## Self-correction lifecycle

1. Run deterministic verification in a bounded inner loop.
2. Aggregate repeated failure classes into a non-applying proposal.
3. Create a candidate in a disposable Git worktree.
4. Restrict changes to explicit paths.
5. Run repeated baseline and candidate evaluations.
6. Apply the promotion gate.
7. Retain a local review branch only when requested.
8. Use the separate guarded Git workflow for push or pull-request creation.

No component silently pushes, merges, raises permissions, or modifies global MCP configuration.

## MCP lifecycle

MCP configuration is project-local. Catalog entries declare immutable local source evidence or an HTTPS/OAuth remote, capabilities, risk, tool allowlists, approval mode, timeouts, and optional startup self-tests. External-write servers require explicit server authorization.

## GitHub releases

Release Please only maintains a version PR. After that accepted version reaches `main` and CI succeeds, the publish workflow validates the exact commit, constructs assets, then creates the tag and GitHub release. A failed gate does not create a release.

Initial repository creation is a separate explicit remote-write operation:

```text
python tools/bootstrap_github.py --root . --repo OWNER/REPOSITORY
```

Add `--execute --confirm-repo OWNER/REPOSITORY` only after reviewing the plan.

## Trust boundary

The package provides deterministic controls and evidence. It does not prove scientific validity, third-party MCP server integrity, semantic correctness of an AI patch, or successful operation on every platform. Real external services, credentials, protected branches, and destructive actions remain supervised.

## License

MIT. See `LICENSE`.

---
name: reproducible-project-scaffolding
description: "Create or upgrade a traceable, reproducible research or software project with declarative environments, provenance capture, workflow profiles, tests, containers, GitHub CI and release automation. Use when starting a project, converting an ad-hoc analysis into an engineered repository, adding micromamba/Python/R/Docker support, or making a bioinformatics or general data workflow reproducible."
license: MIT
compatibility: "Codex and Agent Skills clients on Windows, macOS, or Linux. Generated projects use Python 3.11+, Git, micromamba, optional uv, R/renv, Docker BuildKit, and optional Snakemake or Nextflow. Network and remote writes require separate authorization."
metadata:
  version: "3.1.1" # x-release-please-version
  scope: "reproducible-projects"
---

# Reproducible Project Scaffolding

Create projects whose code, environments, data inputs, commands, outputs, and releases can be traced to evidence.

## Instruction precedence

1. System, platform, safety, security, and managed policy.
2. Explicit user requirements.
3. Effective repository instructions and project decisions.
4. `workspace-governance` for planning, memory, confirmation, and project records.
5. This skill.
6. `harness-loop-engineering` for agent loops and MCP orchestration.
7. `code-contribution` and `git-commit-conventions` for implementation and Git writes.

## Reproducibility contract

A Dockerfile alone is not proof. Release readiness requires version-controlled source, declarative environment specifications and real generated locks, immutable/checksummed inputs, recorded commands/parameters/seeds/tool versions/Git state, output manifests, validation evidence, and deterministic release construction where practical.

## Required workflow

### 1. Scaffold safely

Run `scripts/scaffold_project.py` in dry-run mode. It supports `generic` and `bioinformatics` profiles plus `none`, `snakemake`, and `nextflow` workflow adapters. It refuses existing destinations; upgrades are reviewed patches, not wholesale replacement.

### 2. Generate, never fabricate, locks

The scaffold creates source specifications. Use `scripts/environment_manager.py` to generate micromamba/conda-lock, uv, renv, and observed container-digest locks. A strict gate fails until required locks exist.

Read `references/environment-strategy.md`.

### 3. Capture material runs

Use `scripts/provenance_run.py` or generated `tools/harnessctl.py run`. Capture argv, times, exit status, Git state, tool versions, declared inputs/outputs with bounded hashes, parameters, seeds, and logs. External inputs require explicit allowance; outputs remain inside the project.

### 4. Validate reproducibility

Run `scripts/reproducibility_gate.py --strict --run-id <exact-run-id>` before release. It binds one exact run to the current clean commit, current lock hashes, current declared inputs and outputs, environment-restore evidence, an OCI artifact with independently inspected SBOM/provenance attestations, version consistency, and release controls.

### 5. Release accepted versions

Generated repositories use Conventional Commits and Release Please. A release PR updates versions and changelog. Merging it updates the accepted version. After CI succeeds on that exact main-branch commit, the publish workflow restores locked environments, records the exact release run, runs the strict gate, builds deterministic assets and evidence, then creates the tag and GitHub release. A failed gate does not create the release.

This automates accepted versions, not every exploratory edit. Repository ownership, settings, and credentials remain explicit.

Read `references/github-release-and-supply-chain.md`.

### 6. Report execution honestly

Distinguish generated templates, dry-run plans, installed environments, solved locks, built images, executed workflows, and published releases. Never describe planned infrastructure as completed.

## Bundled resources

Scripts:

- `scripts/scaffold_project.py`
- `scripts/environment_manager.py`
- `scripts/provenance_run.py`
- `scripts/reproducibility_gate.py`
- `scripts/release_evidence.py`

References:

- `references/project-contract.md`
- `references/environment-strategy.md`
- `references/bioinformatics-profile.md`
- `references/github-release-and-supply-chain.md`

Evaluations:

- `evals/evals.json`

# Reproducibility model

## Layers

The scaffold treats reproducibility as an evidence chain rather than a single environment file.

1. Source: Git commit, branch, dirty state, and diff fingerprint.
2. Data: stable identifier or URI, SHA-256, size, license, and access class.
3. Conda: human-authored `environment.yml` plus generated multi-platform `conda-lock.yml`.
4. Python: `pyproject.toml` plus generated `uv.lock` restored with `--frozen`.
5. R: project-local renv activation plus generated `renv.lock`.
6. Container: Dockerfile plus resolved base-image digest.
7. Workflow: direct argv, Snakemake, Nextflow, or another explicit runner.
8. Execution: parameters, seed, tools, lock hashes, input/output snapshots, stdout/stderr, and RO-Crate metadata.
9. Release: version, tag, checksums, optional provenance attestation, and immutable release assets.

## Locks are generated, never fabricated

The scaffold intentionally starts without final lockfiles. `environment_manager.py lock` invokes the actual resolvers and records the container digest. A missing lock causes strict release validation to fail.

## Bioinformatics profile

The bioinformatics profile adds Bioconda and representative command-line tooling, but does not prescribe a scientific method. Protected data remain outside Git; the manifest records identifiers and integrity metadata. Workflow engines remain optional because small analyses may be more reproducible as direct argument arrays than as an unnecessary workflow graph.

## Provenance limitations

A recorded command does not prove scientific validity. Checksums prove identity, not correctness; deterministic seeds do not remove algorithmic bias; and containers do not replace data governance. Scientific review and domain-specific validation remain required.

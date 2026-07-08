# Environment strategy

- micromamba supplies native libraries and language runtimes.
- conda-lock resolves explicit multi-platform dependency locks.
- uv owns Python project resolution and `uv.lock`.
- renv owns R project libraries and `renv.lock`.
- Docker supplies portable execution but must consume pinned dependencies and an observed base digest.
- Snakemake or Nextflow owns the task DAG when the workflow justifies one.

Use one authority per dependency layer. Do not hand-edit generated locks. Bootstrap and lock are separate operations. Restore should use locks and fail on missing evidence.

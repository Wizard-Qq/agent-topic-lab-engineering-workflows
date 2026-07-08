# Local test remediation 3.1.1

This maintenance release was produced after re-running the packaged workflows locally rather than relying only on the prior regression matrix.

## Reproduced defects

1. Release packaging followed symbolic links and could include external file contents.
2. Generated `harnessctl.py --help` returned a failure status.
3. Writing MCP configuration implicitly executed optional self-test commands.
4. Candidate baseline and candidate evaluation side effects were not fully isolated from the candidate worktree.
5. Process output capture used unbounded temporary files despite reporting a bounded tail.
6. Generated release verification invoked `uv` outside the restored micromamba environment.
7. Release evidence accepted project-external artifact and report paths.
8. The OCI verifier did not reliably follow standard `blobs/sha256/...` descriptor paths.
9. Local `.venv`, cache, `.env`, and private-key material could enter package discovery.
10. Generated `harnessctl.py` failed when called by absolute path from outside the project root.
11. Direct package-validation failures emitted tracebacks instead of stable JSON.

## Remediation

The release builder and validator reject symlinks and special files. Process capture streams through bounded buffers. Candidate evaluations use disposable detached Git worktrees. MCP self-tests require an explicit flag and exact project confirmation. Generated release workflows execute verification through the restored environment. The OCI verifier now follows and hashes the descriptor graph. Packaging excludes local environments/caches and rejects sensitive files. Generated wrappers anchor themselves to the project root, and validator failures use stable JSON. Regression tests cover every reproduced defect.

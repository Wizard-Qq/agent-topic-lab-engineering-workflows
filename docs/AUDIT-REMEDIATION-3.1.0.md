# 3.0.0 audit remediation

| Audit finding | 3.1.0 response |
|---|---|
| Stale provenance accepted | Exact run ID; current commit/tree/contract/locks/input/output equality |
| Pre-dirty write-boundary bypass | Isolated sandbox plus full filesystem snapshots |
| Loop secret leakage | Shared redaction for argv and captured output before persistence |
| Harness false-ready | Dimensional fail-closed readiness and MCP catalog resolution |
| Integrity metadata bypass | Exact filesystem/manifest/checksum set equality and schema validation |
| Evidence absent from release | Run, RO-Crate, gate, release evidence, and checksums uploaded as assets |
| Release created before validation | Release PR is separate; tag/release occurs after successful CI and build |
| Self-correction only documented | Candidate worktree, repeated evaluator, review gate, local branch lifecycle |
| MCP lacks tool controls | Tool allow/deny lists, approvals, timeouts, source hashes, self-tests |
| Unbounded subprocess capture | Temp-file streaming, bounded tails, process-tree termination |
| Lock evidence too shallow | Strict gate requires actual restore evidence; OCI attestations are re-inspected |
| Inputs/outputs optional | Strict projects require complete current declared inputs and outputs |
| Source metadata mutated by build | Temporary staging build |
| Official validator overclaimed | Tri-state report and required validator in release CI |
| Behavioral evals not runnable | Added adapter-based target-client eval runner; real client execution remains external |

| MCP dry-run could execute project commands | Required self-tests remain pending during planning; execution requires `--self-test` plus exact project confirmation, or confirmed config execution |
| Privileged workflow_run trust boundary | Publish workflows require same-repository push events on main and serialize publication |

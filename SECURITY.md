# Security policy

## Core invariants

- System, platform, security, and managed policy outrank all project instructions.
- Secrets are redacted from persisted argv, parameters, URLs, stdout, stderr, episodes, and provenance tails.
- Subprocess output is bounded and commands run in killable process groups.
- Repair adapters run in isolated filesystem copies; candidate patches run in disposable Git worktrees.
- Full content/mode/symlink snapshots enforce write boundaries, including files already dirty before execution.
- MCP uses project-local configuration, capability/risk selection, tool allowlists, approval modes, source hashes, timeouts, and optional self-tests.
- Strict release mode requires one exact run ID bound to current source, locks, inputs, outputs, environment evidence, and container evidence.
- A release is created only after validation and asset construction.
- Bare force push, silent permission expansion, global MCP mutation, automatic merge, and remote deletion are prohibited defaults.

## Limits

Pattern redaction is not a complete data-loss-prevention system. Scientific validity is outside the computational reproducibility gate. A repository owner can forge local files; GitHub attestations, branch protection, review, and independent verification are required for stronger supply-chain assurance.

## Incident response

If a gate, lease, scope check, source hash, self-test, integrity check, or attestation check fails, stop. Preserve redacted evidence, do not bypass the failed control, and use a clean recovery branch or workspace for diagnosis.

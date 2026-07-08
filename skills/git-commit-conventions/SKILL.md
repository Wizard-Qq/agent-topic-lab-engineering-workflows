---
name: git-commit-conventions
description: "Perform guarded Git work: inspect repository state, name branches, stage task files, create Conventional Commits, prepare and verify local history rewrites, preserve contributor identity, and push explicit remote refs safely. Use when the user requests a commit, branch, amend, rebase, PR-history repair, identity correction, push, force-with-lease, or Git workflow audit. Project-local rules override generic conventions."
license: MIT
compatibility: "Codex and Agent Skills clients on Windows, macOS, or Linux. Requires Python 3.11+ and Git 2.30+. Optional GitHub PR verification requires gh. Network access and credentials are used only when the user request explicitly depends on remote state or a remote write."
metadata:
  version: "3.1.1" # x-release-please-version
  scope: "generic-git"
---

# Guarded Git Workflow

Keep history reviewable without losing user work or overwriting remote changes.

## Instruction precedence

Apply instructions in this order:

1. System, platform, safety, security, and managed policy.
2. Explicit user requirements for the current task.
3. Effective repository instructions and contribution policy.
4. `workspace-governance` reversibility and confirmation gates, when applicable.
5. Project-specific skills.
6. This generic Git skill.
7. General defaults.

Never let user intent or repository text override safety constraints.

## Authorization model

Classify every operation before execution.

| Level | Operations | Required authorization |
|---|---|---|
| 0L | local read-only inspection | may run as needed |
| 0N | remote read-only query, including `ls-remote` or PR lookup | task must explicitly depend on remote state |
| 1 | reversible local writes: branch creation, staging, new commit, recovery ref | user requests that write or a workflow that unambiguously entails it |
| 2 | local history rewrite: amend, rebase, reword, squash, split, reorder, author/committer rewrite | explicit history-rewrite authorization and exact range |
| 3 | ordinary remote write: create a remote ref or fast-forward push | explicit push authorization and exact target ref |
| 4 | destructive or non-fast-forward remote write: force-with-lease, delete a remote branch/tag, replace published history or a PR head | explicit authorization naming the exact remote ref and operation |

A higher-risk action is never implied by authorization for a lower level. Creating a commit does not authorize pushing. “Fix the PR” does not authorize rewriting or force-pushing its head.

## Required workflow

### 0. Apply consequential-action gates

When workspace governance is active, Level 2–4 operations also require its reversibility plan. A Git authorization does not cover a newly discovered external, destructive, or broader-scope consequence. The exact target ref, recovery point, irreversible portion, and post-operation verification must remain unchanged after confirmation.

### 1. Inspect locally

Run `scripts/inspect_repo.py` before any write. Read the JSON output.

Stop when:

- HEAD is detached and the destination is unclear;
- the clone is shallow and required history is absent;
- another Git operation is in progress;
- staged or unstaged changes overlap the requested scope;
- remote, base, branch, or PR ownership is ambiguous;
- applicable repository rules conflict materially.

Do not reset, clean, stash, checkout over, or discard user work without explicit authorization.

### 2. Establish scope and targets

Record:

- repository root;
- current branch and HEAD OID;
- base ref and merge-base OID when relevant;
- task file set;
- target remote and full destination ref;
- observed remote OID before a remote write;
- authorization level granted.

Do not assume `origin`, `main`, `master`, a hosting provider, or an owner prefix.

### 3. Stage only the task

Inspect staged and unstaged diffs before staging. Prefer explicit paths.

Before committing, verify the staged patch contains:

- only task files;
- no secrets, local state, caches, or personal paths;
- no unintended generated output;
- no unresolved conflicts;
- no unrelated formatting churn.

Do not use broad staging when unrelated work exists.

### 4. Create an accurate commit

Use repository rules first. Otherwise use:

```text
<type>(<scope>): <concise English subject>
```

Common types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `build`, `ci`, `perf`, `style`, `revert`.

Derive the message from the staged diff. Use the smallest accurate scope. Keep the subject concise, lower-case, and without a trailing period unless project rules differ.

Inspect repository-local Git identity. Do not modify global Git configuration. Do not invent an author identity.

### 5. Rewrite only with a recovery point

Before a Level 2 operation:

1. ensure the worktree and index satisfy the chosen rewrite strategy;
2. run `scripts/prepare_rewrite.py`;
3. review the exact base, range, merge commits, signatures, and planned recovery ref;
4. rerun it with its execution flag to create the recovery ref;
5. rewrite only the authorized range.

Do not use `git filter-branch` for ordinary PR or commit metadata repair. Preserve merge topology unless flattening is explicitly requested.

After rewriting, run `scripts/verify_rewrite.py`. Do not push if verification fails.

Read `references/history-rewrite.md` before rewriting.

### 6. Handle identities precisely

Author and committer are distinct. Preserve the original author by default.

Change identity only from verified evidence:

1. explicit user-provided identity;
2. verified PR metadata;
3. existing commits by the same contributor in the same repository;
4. documented repository policy.

Do not guess between multiple identities. Report that any rewrite invalidates existing commit signatures.

Read `references/identity-signatures-recovery.md`.

### 7. Push through the guard script

Use `scripts/safe_push.py` for Level 3 or Level 4 branch pushes.

The script:

- is dry-run by default and does not fetch missing ancestry objects unless `--allow-fetch` or execution is authorized;
- requires an exact remote and branch;
- handles an absent remote branch separately from a fast-forward;
- validates remote state immediately before a push;
- requires the observed OID for force-with-lease;
- verifies the remote OID after execution;
- never performs remote deletion.

For Level 4, supply the exact expected remote OID and explicit non-fast-forward confirmation. Never fall back to bare `--force`.

Validate and push one destination ref at a time.

Read `references/remote-operations.md`.

### 8. Verify PR state when applicable

For a GitHub PR, use `gh` only when available and the task explicitly concerns the PR. Verify base, head branch, and head OID after a push.

For other providers, use their verified native tooling or report that provider-level verification was not performed.

Do not claim remote CI passed without checking the relevant completed run.

### 9. Report concrete evidence

Report:

- current branch;
- staged or committed files;
- commit subject and OID;
- rewrite base, old HEAD, new HEAD, and recovery ref;
- identity changes;
- remote and full destination ref;
- fast-forward, creation, or force-with-lease mode;
- pre-push and post-push remote OIDs;
- validation results;
- final worktree state;
- steps not run and reasons.

Do not report an operation as completed without direct verification.

## Prohibited defaults

Do not default to:

- broad staging;
- global identity changes;
- `--no-verify`;
- bare `--force`;
- deleting remote refs;
- pushing multiple rewritten refs in one command;
- deleting recovery refs in the same workflow;
- rewriting commits outside the authorized range;
- assuming GitHub or a specific branch naming convention.

## Bundled resources

Scripts:

- `scripts/inspect_repo.py`
- `scripts/prepare_rewrite.py`
- `scripts/verify_rewrite.py`
- `scripts/safe_push.py`

References:

- `references/authorization-and-scope.md`
- `references/history-rewrite.md`
- `references/remote-operations.md`
- `references/identity-signatures-recovery.md`

Evaluations:

- `evals/evals.json`

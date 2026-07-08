# Authorization and scope

## Operation classification

### Level 0L: local read-only

Examples:

- status, diff, log, show;
- reading config without changing it;
- discovering instructions;
- computing merge bases;
- inspecting refs already present locally.

### Level 0N: remote read-only

Examples:

- listing remote refs;
- fetching PR metadata;
- checking a remote branch OID;
- reading remote CI status.

These operations can use credentials and disclose repository metadata to the configured service. Run them only when remote state is part of the user's request.

A fetch is not read-only local behavior: it changes object storage, remote-tracking refs, or `FETCH_HEAD`. Treat it as a reversible local metadata write performed only within an authorized remote workflow.

### Level 1: reversible local writes

Examples:

- create a branch;
- stage explicit files;
- create a new commit;
- create a recovery branch or tag.

The user must request the operation or an unambiguous workflow such as “commit these changes.”

### Level 2: history rewrite

Examples:

- amend;
- rebase;
- reword;
- squash, split, reorder, or drop;
- author or committer rewrite.

Require the exact commit range and preserve a recovery ref.

### Level 3: ordinary remote write

Examples:

- create a new remote branch or tag;
- fast-forward an existing remote branch;
- update a PR head by fast-forward.

Require exact remote and destination ref.

### Level 4: destructive remote write

Examples:

- force-with-lease;
- delete any remote branch or tag;
- replace a published PR head;
- rewrite shared history.

Require explicit authorization naming the exact ref and operation. Remote deletion is always Level 4.

## Scope rules

Before staging or rewriting, identify the task paths and all existing user changes.

- Stage explicit paths.
- Review the complete staged patch.
- Keep unrelated files unstaged.
- Do not use a temporary stash unless the user authorizes it and the recovery plan is explicit.
- Do not alter submodule working trees while committing only a parent pointer.
- Do not rewrite a shared base branch.

## Branch naming

Repository rules take precedence.

When no rule exists, choose a concise lowercase ASCII slug. An owner prefix is optional, not universal. Include an issue or PR number only when it improves traceability.

## Hooks

Treat hooks as repository policy evidence. Do not bypass them with `--no-verify` merely to complete the task. Investigate failure, or report why the hook cannot run in the current environment.

# Remote operations

## Remote identification

Do not assume a remote name. Verify:

- configured remote;
- destination branch;
- full ref name;
- whether the branch exists remotely;
- whether the remote URL is the intended repository or fork;
- whether the branch is protected.

## New remote branch

When the destination ref is absent:

- distinguish creation from update;
- confirm the branch name;
- push the explicit source and destination;
- verify the observed remote OID equals local HEAD.

Do not try to resolve a nonexistent remote-tracking ref as though it already existed.

## Fast-forward update

A dry run does not fetch missing ancestry objects by default. If the observed remote commit is absent locally, the script returns `requires_fetch`. Permit its temporary exact-ref fetch only as part of the authorized remote workflow. The fetch suppresses `FETCH_HEAD` updates and deletes its temporary safety ref afterward, although fetched objects may remain locally.

Before push:

- observe the current remote OID;
- fetch the exact branch into a temporary safety ref when ancestry objects are missing;
- prove the observed remote commit is an ancestor of local HEAD;
- re-observe immediately before execution;
- stop if the remote changed.

After push, query the exact ref and compare it to local HEAD.

## Force-with-lease

Require:

- exact destination ref;
- exact observed remote OID;
- explicit Level 4 authorization;
- locally verified rewritten history;
- no unrelated remote commits;
- a retained recovery ref.

Use a lease tied to the exact expected OID. Never retry automatically after lease failure. Fetch and reassess.

## Multiple branches

Validate and update one destination ref at a time. Separate operations provide independent leases, evidence, and failure reporting.

Updating a helper branch does not authorize updating the original PR head.

## Deletion

The bundled push script does not delete remote refs.

Remote branch or tag deletion is Level 4. Perform it only through a separately reviewed command or provider UI after naming the exact ref, verifying it is no longer required, and establishing recovery options.

## Provider verification

GitHub-specific verification may use `gh` when available. Do not assume GitHub for a generic Git repository.

For unsupported providers, verify Git refs with Git and clearly state that provider metadata or CI was not checked.

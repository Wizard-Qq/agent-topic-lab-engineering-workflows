# Submodule and CI reference

## Backend submodule states

Distinguish these workflows.

### Restore the parent-recorded revision

Use when backend source is not part of the task. Do not overwrite uncommitted backend work.

Verify the parent index OID and the checked-out backend OID match after restoration.

### Point the parent to an existing published backend commit

Verify:

- the commit exists;
- collaborators and CI can fetch it;
- it belongs to the intended remote or fork;
- backend tests associated with that commit are known;
- the parent diff changes only the gitlink when no other parent files are intended.

### Develop a backend change

1. enter the backend repository;
2. inspect its own instructions, branch, remotes, and worktree;
3. create or select an appropriate backend branch only when authorized;
4. implement and validate there;
5. commit and push there only when separately authorized;
6. return to the parent;
7. update and validate the parent pointer;
8. commit the pointer in the parent only when separately authorized.

A parent commit stores a backend commit OID, not backend file content.

### Advance a backend branch

Do not assume a remote name or default branch. Avoid unverified pull commands.

Fetch the verified remote and branch, then use a fast-forward-only update when that is the intended policy. Detached submodule HEAD is normal; do not confuse moving a detached checkout with updating a named backend branch.

## Publishability gate

Do not leave the parent pointing at a local-only backend commit.

Evidence should include:

- backend HEAD OID;
- remote branch containing that OID, when publication is required;
- parent gitlink OID;
- equality between the intended backend OID and parent gitlink;
- clean or explicitly reported backend worktree.

## CI discovery

Treat all current workflow files as sources of truth:

- `.github/workflows/*.yml`
- `.github/workflows/*.yaml`
- referenced local actions;
- reusable workflows;
- scripts invoked by jobs.

Path-sensitive CI is an optimization, not permission to skip behaviorally required checks. Ensure path filters include every file that can affect a job.

## CI-only limitations

Local validation may not reproduce:

- protected secrets;
- hosted-runner images;
- service containers;
- organization policies;
- required checks;
- merge-queue behavior.

Report CI-only evidence that remains pending. Do not claim a remote workflow passed without directly checking that run.

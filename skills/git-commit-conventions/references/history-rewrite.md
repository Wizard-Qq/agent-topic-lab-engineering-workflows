# History rewrite

## Preconditions

Before rewriting:

- identify old base, old HEAD, and authorized range;
- ensure required objects exist locally;
- inspect merge commits;
- inspect signed commits or tags;
- preserve user changes;
- create a named recovery ref;
- record old tree OID and commit sequence.

Use the bundled preparation script to make this evidence reproducible.

## Strategy selection

For a small linear range:

- use interactive or scripted rebase;
- use `reword` for messages;
- use `edit` plus amend for selected metadata;
- do not squash, reorder, split, or drop unless authorized.

For merge-containing history:

- preserve topology;
- use a merge-aware strategy;
- do not flatten by accident.

For repository-wide transformation:

- do not use `git filter-branch`;
- use a purpose-built history-rewrite tool only after explicit repository-wide authorization, backup, affected-ref enumeration, and remote coordination.

## Verification standard

For a metadata-only rewrite, require:

- identical final tree OID;
- identical ordered stable patch IDs for a linear range;
- identical logical commit count;
- no content diff between old and new heads;
- only intended messages or identities changed;
- no commit outside the range changed.

The verification script rejects unsupported merge comparisons unless explicitly handled.

For a content-changing rebase, document the intended content changes separately; do not call it metadata-only.

## Conflict handling

On conflict:

1. stop automatic progression;
2. compare both sides with the old commit and task intent;
3. resolve only with evidence;
4. rerun focused tests;
5. continue the rewrite;
6. rerun complete rewrite verification.

Do not resolve by choosing “ours” or “theirs” globally without inspecting the patch.

## Recovery reference retention

Keep the recovery ref until:

- local verification passes;
- required remote update succeeds;
- remote OID is verified;
- the user or repository policy authorizes cleanup.

Do not delete recovery refs in the same command sequence that creates them.

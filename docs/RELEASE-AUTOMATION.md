# Version and GitHub release automation

## Release semantics

“Every update has a version” is implemented as a release lifecycle, not as one version per local file edit:

1. changes use Conventional Commits;
2. Release Please opens or updates a release PR;
3. the release PR exposes the next version and changelog for review;
4. merging it creates the version commit, tag, and GitHub release;
5. a second job checks out the tag, validates, tests, rebuilds the archive, writes SHA-256, optionally attests it, and uploads assets.

This preserves auditability and avoids an uncontrolled bot force-pushing a protected branch.

## Repository setup

The workflow becomes active after the package is committed to a GitHub repository with Actions enabled. No personal access token is embedded. The standard `GITHUB_TOKEN` is used with explicit workflow permissions.

Recommended repository settings:

- protect `main`;
- require CI and review for pull requests;
- prevent force pushes and branch deletion;
- enable immutable releases when available;
- enable `ENABLE_ATTESTATIONS=true` after artifact attestations are configured;
- use Dependabot for action updates;
- keep all external actions pinned to reviewed full commit SHAs; Dependabot proposes reviewed updates.

## Failure behavior

A release asset job stops when validation, tests, deterministic build, checksum creation, action-pin checks, or strict project gates fail. Upload does not use `--clobber`; an existing asset is treated as a conflict requiring investigation.

## What remains external

The package cannot create the user’s GitHub repository, choose its owner, or grant itself credentials. Those are explicit one-time repository administration steps. Once configured, each merged release PR performs the version/tag/release/upload cycle automatically.

# GitHub release and supply chain

Release Please parses Conventional Commits and maintains a release PR. Merging the PR performs the accepted version change, creates a tag, and creates a GitHub Release.

Release jobs rebuild from the tag, rerun validation, create deterministic archives, write checksums, and upload without `--clobber`. Artifact attestations are enabled through an explicit repository variable because availability differs by repository plan and visibility.

GitHub Actions should be reviewed and preferably pinned to full commit SHAs. Dependabot can maintain references. Protected branches, required CI, immutable releases, and least-privilege permissions should be configured by the repository owner.

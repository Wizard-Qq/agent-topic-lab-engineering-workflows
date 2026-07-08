# Migration to 2.1.0

## What changes

Version 2.1.0 adds `workspace-governance` and integrates its confirmation and reversibility gates with the existing contribution and Git skills.

## What does not happen automatically

Updating or installing the plugin does not:

- create `AGENTS.md`, `MEMORY/`, `Resources/`, or `Projects/`;
- import the Eirwyn Sheen profile;
- modify an existing workspace;
- rewrite prior decisions or todos;
- enable multi-agent execution;
- send messages, publish content, charge a service, or perform Git writes.

Workspace creation is a separate dry-run-first command. Profile import occurs only when `--profile eirwyn-sheen` is explicitly supplied.

## Upgrade procedure

1. Validate the 2.1.0 source and checksum.
2. Replace the staged plugin source using the reviewed marketplace staging workflow.
3. Restart Codex and refresh or reinstall the plugin as required by the client.
4. Verify all three skills are visible.
5. Test activation in a disposable thread before using it on a live project.
6. Initialize a governed workspace only after reviewing the dry-run JSON plan.

## Existing AGENTS and MEMORY

The initializer never silently overwrites an existing template file. For an incomplete workspace, `--merge-missing` creates absent files and synchronizes the managed index. Appending a profile to an existing facts file requires `--append-profile`.

Back up an existing custom record system before migration. The validator reports structural incompatibility but does not convert arbitrary formats.

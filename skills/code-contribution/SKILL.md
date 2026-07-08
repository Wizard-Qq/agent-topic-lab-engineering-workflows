---
name: code-contribution
description: "Engineer changes in Agent Topic Lab: discover applicable rules, verify repository identity, classify frontend/backend/submodule changes, implement a minimal patch, select path-aware validation, and prepare a review-ready result. Use for features, fixes, tests, docs, configuration, CI, containers, or default expert/moderator content in this project. Use git-commit-conventions as well when staging, committing, rewriting history, or pushing."
license: MIT
compatibility: "Codex and Agent Skills clients on Windows, macOS, or Linux. Requires Python 3.11+ and Git 2.30+. The target project must contain frontend/ and a backend/ Git submodule. Network access is allowed only when the user task explicitly requires dependency, integration, PR, or remote Git operations."
metadata:
  version: "3.1.1" # x-release-please-version
  scope: "agent-topic-lab"
---

# Agent Topic Lab Code Contribution

Produce a correct, minimal, reproducible, and reviewable project change. Treat repository files and applicable instructions as the current source of truth.

## Instruction precedence

Apply instructions in this order:

1. System, platform, safety, security, and managed policy.
2. Explicit user requirements for the current task.
3. Effective `AGENTS.override.md`, `AGENTS.md`, and configured fallback guidance.
4. Repository documentation, hooks, manifests, and CI.
5. `workspace-governance` when the workspace uses PRD, memory, or reversibility gates.
6. This project skill.
7. `git-commit-conventions` for Git operations.
8. General defaults.

Never interpret a lower-priority instruction as permission to bypass a higher-priority constraint.

## Required workflow

### 0. Apply workspace governance when present

If the repository is inside a governed workspace or the task is complex, apply `workspace-governance` first. Read relevant root and project MEMORY, check Resources, produce the required PRD, and honor its confirmation mode before implementation.

A current implementation request does not bypass a separate destructive, external, financial, or overwrite confirmation gate. Record durable project decisions and unresolved work only after they are sufficiently verified.

### 1. Inspect before changing files

Run the bundled `scripts/inspect_project.py` against the repository root and current working directory. Read its JSON output.

Proceed only when:

- Git repository discovery succeeds;
- the required project markers are verified;
- the applicable instruction chain is understood;
- no merge, rebase, cherry-pick, or revert is already in progress;
- overlapping user changes can be preserved;
- the backend submodule state is understood.

The script does not replace instructions already loaded by Codex. It provides auditable evidence of the project-local chain and project identity.

Stop rather than guessing when repository identity, instruction scope, package manager, or submodule ownership remains ambiguous.

### 2. Classify the change

Classify the requested work as one or more of:

- documentation;
- frontend;
- backend API;
- backend agent or external integration;
- configuration;
- default expert or moderator content;
- CI, build, or container;
- backend submodule pointer;
- cross-layer contract.

Run `scripts/plan_validation.py` with the intended changed paths. Use its structured plan as a baseline, then refine it using repository documentation and CI.

Define before implementation:

- externally observable behavior;
- PRD approval state when workspace governance applies;
- exact files expected to change;
- compatibility constraints;
- proof required from tests or validation;
- whether work belongs in the parent repository, backend submodule, or both.

### 3. Control scope

Inspect staged, unstaged, untracked, and submodule changes. Preserve unrelated work.

Do not:

- reset, clean, stash, overwrite, or commit unrelated user work;
- combine feature work with opportunistic refactors or formatting sweeps;
- upgrade dependencies unless required;
- create a parallel project convention when an established pattern exists;
- treat a submodule file diff as part of a parent-repository commit.

Prefer the smallest coherent patch that fully implements the requested behavior.

### 4. Implement against current project evidence

Verify tool versions and commands from current manifests, lockfiles, CI, Dockerfiles, and project documentation. Do not rely on versions remembered from this skill.

General requirements:

- follow existing architecture, naming, typing, logging, and error patterns;
- validate untrusted input at system boundaries;
- preserve backward compatibility unless a breaking change is explicitly required;
- avoid new dependencies when existing facilities suffice;
- never print or commit credentials, `.env` contents, tokens, or personal paths;
- update tests in the same change as behavior;
- keep schemas, frontend types, API contracts, and docs synchronized.

For detailed project locations and coupling rules, read `references/architecture-and-scope.md`.

### 5. Validate by changed behavior

Use the generated validation plan and `references/validation-matrix.md`.

Principles:

- run focused checks before broad checks;
- run only commands supported by the repository;
- distinguish lint, formatting, type checking, tests, and builds;
- do not require real credentials for ordinary unit tests;
- run paid or state-changing integration tests only when the task requires them and the user has authorized that consequence;
- record skipped checks and the exact reason;
- never claim success for a command that was not executed successfully.

Always perform final diff and worktree review. Tests do not replace inspection.

### 6. Handle backend as a separate repository

Read `references/submodule-and-ci.md` before changing or advancing `backend/`.

Maintain separate evidence for:

- backend source changes and tests;
- backend commit and remote publication, when requested;
- parent repository submodule-pointer update;
- parent repository validation and commit, when requested.

Never advance the parent pointer to a backend commit that collaborators or CI cannot fetch.

### 7. Apply Git authorization separately

Use `git-commit-conventions` for staging, commits, history changes, and remote operations.

Project implementation and PRD approval do not imply authorization to:

- stage or commit;
- amend or rebase;
- change author or committer identity;
- push;
- delete or replace any remote ref.

### 8. Report evidence

Report:

- behavioral result;
- files changed in each repository;
- tests and checks run, with outcomes;
- checks skipped or blocked, with reasons;
- API, schema, configuration, or migration implications;
- submodule commit and pointer state;
- worktree state;
- commits and remote updates only when explicitly requested and verified.

Do not paste an unfiltered command transcript.

## Stop conditions

Stop and report when:

- project identity is not verified;
- applicable instructions conflict materially;
- package-manager evidence conflicts;
- required history is unavailable in a shallow clone;
- user changes overlap the intended patch and cannot be separated safely;
- a required secret, service, or dependency is unavailable;
- a backend commit is unpublished but the parent pointer would reference it;
- validation reveals a defect outside the authorized scope.

## Bundled resources

Scripts:

- `scripts/inspect_project.py` — local, read-only repository and instruction-chain inspection.
- `scripts/plan_validation.py` — deterministic path classification and validation planning.

References:

- `references/architecture-and-scope.md`
- `references/validation-matrix.md`
- `references/submodule-and-ci.md`

Evaluations:

- `evals/evals.json`

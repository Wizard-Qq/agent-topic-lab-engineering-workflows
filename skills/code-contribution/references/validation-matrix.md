# Validation matrix

Select checks from changed behavior and current CI. Do not invent commands.

## Universal checks

For every task:

- inspect the final diff;
- check for whitespace errors;
- review staged, unstaged, untracked, and submodule state;
- confirm no secrets or personal paths were introduced;
- compare the final file list with the planned scope.

## Documentation

Run available Markdown, link, spelling, schema, and example checks. Validate embedded JSON, YAML, shell, and code examples separately.

A documentation-only change does not require unrelated application suites unless documentation generation or examples execute product code.

## Frontend

Determine the package manager in this order:

1. `package.json` `packageManager`;
2. project Corepack configuration;
3. exactly one recognized lockfile;
4. CI and repository documentation;
5. stop on conflict or absence rather than defaulting silently.

Recognized managers include npm, pnpm, yarn, and Bun.

Run available checks separately:

1. focused tests;
2. lint;
3. format check;
4. type check;
5. production build.

Do not call a build command a lint check. Do not add `--run` or other framework flags unless the current test runner supports them.

## Backend API and unit logic

Use isolated tests. Avoid developer-home paths, global mutable state, network dependencies, and ordering assumptions.

Typical evidence includes:

- focused test for the changed behavior;
- broader non-integration suite required by CI;
- configured linter and formatter checks;
- schema or migration validation.

Commands in project documentation and CI override examples in this reference.

## Agent SDK and external services

First prove internal behavior with unit tests and fakes.

Run a real external integration only when:

- the changed path reaches that boundary;
- repository policy requires the check;
- credentials are already configured securely;
- the user has authorized cost or remote-state consequences.

Never print credential values. Report an unexecuted integration check as unexecuted.

## CI, build, and containers

Enumerate all `.yml` and `.yaml` workflows. Follow reusable workflow and script references.

Validate:

- changed-path filters;
- least-privilege permissions;
- untrusted pull-request secret exposure;
- shell syntax;
- matrix values and conditionals;
- Docker context, build arguments, and ignored files.

Do not publish images or deploy services unless explicitly requested.

## Cross-layer changes

At minimum:

- backend contract tests;
- frontend type check and build;
- tests for compatibility edge cases;
- public API or configuration documentation;
- migration note for breaking behavior.

## Failure handling

When a check fails:

1. preserve command, exit code, and relevant output;
2. classify the cause as code, environment, dependency, credential, or repository state;
3. correct only within scope;
4. rerun the failed check and dependent checks;
5. report unresolved evidence precisely.

Do not weaken tests, skip hooks, suppress material warnings, or modify CI only to conceal failure.

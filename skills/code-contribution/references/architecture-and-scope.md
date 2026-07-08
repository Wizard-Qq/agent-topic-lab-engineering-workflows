# Architecture and scope reference

Use this reference only after the skill is selected.

## Verify, do not assume

Expected structure:

| Concern | Typical location | Coupled evidence |
|---|---|---|
| Frontend UI | `frontend/src/pages/`, `frontend/src/components/` | tests, accessibility, type check |
| Frontend API client | `frontend/src/api/` | backend schemas and consumers |
| Backend API | `backend/app/api/` | API tests and schemas |
| Backend agent logic | `backend/app/agent/` | unit tests; integration tests at external boundaries |
| Backend configuration | `backend/app/core/` | docs and environment examples |
| Backend schemas | `backend/app/models/` | frontend types and compatibility tests |
| Default experts | `backend/libs/experts/default/` | corresponding registry metadata |
| Moderator modes | `backend/libs/moderator_modes/default/` | corresponding registry metadata |
| CI | `.github/workflows/*.yml`, `.github/workflows/*.yaml` | referenced scripts and reusable workflows |
| Containers | Dockerfiles and compose files | image/config validation |
| Backend revision | parent Git index entry for `backend` | published backend commit |

Paths may evolve. Search current repository files and follow the nearest established pattern.

## Coupling rules

A change is cross-layer when any of the following changes:

- request or response fields;
- enum values or discriminators;
- nullability, defaults, or validation;
- error status or error payload;
- environment-variable names or semantics;
- persisted data shape;
- tool or agent invocation contract.

For cross-layer changes, inspect all producers and consumers. Test omitted, null, empty, invalid, and legacy values where relevant.

## Content registration

For default experts or moderator modes:

1. use the existing content directory;
2. preserve frontmatter or content schema;
3. update the authoritative registry;
4. verify identifier, display name, and file path consistency;
5. validate JSON or YAML mechanically;
6. run registry loading tests when available.

## Dependency changes

Before adding or upgrading a dependency:

- establish why existing facilities are insufficient;
- determine whether the dependency is runtime, development, or optional;
- update the correct manifest and lockfile together;
- assess license, platform, and bundle implications;
- run the repository's dependency validation;
- avoid unrelated lockfile churn.

## Generated files

Commit generated output only when repository policy requires it. Confirm:

- the generator and source inputs are tracked;
- regeneration is deterministic;
- the generated diff is limited to intended output;
- no machine-local paths, timestamps, or credentials were introduced.

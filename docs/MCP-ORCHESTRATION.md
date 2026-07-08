# MCP orchestration

## Selection model

The project maintains an explicit catalog and one or more profiles. Selection is a constrained set-cover problem:

- required capabilities must be covered;
- only enabled servers are candidates;
- candidate risk must not exceed the profile or invocation ceiling;
- the minimum number of servers is preferred;
- lower aggregate risk is preferred;
- explicit project preferences break equivalent choices;
- unresolved ties are reported rather than guessed.

## Trust and risk

Risk order:

1. `read-only`;
2. `local-write`;
3. `external-write`;
4. `destructive`.

Catalog metadata records transport, source of trust, required environment variables, capabilities, and enablement. Discovery from a public registry does not automatically enable or trust a server.

## Output boundary

The orchestrator writes only a project-local Codex MCP file. It does not mutate user-global configuration. Remote transports must use an explicitly supported transport and HTTPS URL. External-write or destructive selections remain gated and are not written by the default orchestration path.

## Project-local MCP server

The generated scaffold includes a small stdio server for project inspection and provenance lookup. It is intentionally narrow and does not expose arbitrary shell execution. The server can be replaced or extended after adding tests and capability metadata.

## Secrets

Catalogs contain variable names, not secret values. Credentials remain in the runtime secret store or environment. Logs, provenance, generated config, and release assets must not contain tokens.

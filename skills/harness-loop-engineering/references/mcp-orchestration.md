# MCP orchestration

Every catalog entry must declare stable ID, transport, command or URL, enabled state, capabilities, risk class, trust source, and required environment-variable names. Version pin, health check, and write scope are recommended extension fields; the bundled selector does not claim to execute arbitrary health checks.

Risk order: `read-only < local-write < external-write < destructive`.

The orchestrator selects the lowest-risk minimum cover. It validates core metadata, required environment-variable presence without exposing values, supported transports, HTTPS remote URLs, and project-local output paths. Runtime server health and semantic tool safety remain separate checks.

Prefer project-local `.codex/config.toml`. A registry is discovery evidence, not a trust root; never auto-install a discovered server.

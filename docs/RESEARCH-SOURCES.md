# Research sources for version 3.0.0

This package translates the following primary documentation, research, and engineering guidance into bounded local workflows. The source list is intentionally broader than the generated commands: sources inform design, but repository evidence and explicit authorization remain authoritative at runtime.

## Harness and agent reliability

- OpenAI, **Harness engineering: leveraging Codex in an agent-first world**: https://openai.com/index/harness-engineering/
- Anthropic, **Building effective agents**: https://www.anthropic.com/research/building-effective-agents
- LangChain, **LangGraph documentation**: https://langchain-ai.github.io/langgraph/
- PydanticAI documentation: https://ai.pydantic.dev/
- OpenAI Agents SDK documentation: https://openai.github.io/openai-agents-python/

Design implications:

- The repository is the durable system of record.
- Task specifications, permissions, state, observability, verification, and failure attribution are explicit harness components.
- Fast inner loops and slower evidence-gated outer loops are separated.
- Agent-generated improvements become candidates or pull requests, not silent protected-branch mutation.

## Model Context Protocol

- MCP specification: https://modelcontextprotocol.io/specification/
- MCP security best practices: https://modelcontextprotocol.io/specification/draft/basic/security_best_practices
- OpenAI Codex MCP configuration: https://developers.openai.com/codex/mcp/
- MCP Registry: https://registry.modelcontextprotocol.io/
- GitHub MCP Server: https://github.com/github/github-mcp-server

Design implications:

- Registry presence is discovery evidence, not a trust root.
- Project-local allowlists, capability minimization, transport validation, and risk classes precede activation.
- Read-only, local-write, external-write, and destructive services have distinct gates.
- Global client configuration is never rewritten by default.

## Reproducible environments and workflows

- micromamba user guide: https://mamba.readthedocs.io/en/latest/user_guide/micromamba.html
- conda-lock: https://conda.github.io/conda-lock/
- uv project and lockfile documentation: https://docs.astral.sh/uv/
- renv introduction: https://rstudio.github.io/renv/articles/renv.html
- Docker build attestations: https://docs.docker.com/build/metadata/attestations/
- Docker SBOM attestations: https://docs.docker.com/build/metadata/attestations/sbom/
- Snakemake deployment: https://snakemake.readthedocs.io/en/stable/snakefiles/deployment.html
- Nextflow reproducibility: https://www.nextflow.io/docs/latest/cache-and-resume.html
- Common Workflow Language: https://www.commonwl.org/
- BioContainers: https://biocontainers.pro/
- RO-Crate specification: https://www.researchobject.org/ro-crate/specification/

Design implications:

- Environment specifications and generated locks are different artifacts.
- A Dockerfile or mutable image tag alone is not reproducibility evidence.
- Inputs, outputs, parameters, seed, Git commit, tool versions, lock hashes, logs, and checksums are recorded.
- Bioinformatics is a first-class profile, but the scaffold remains domain-neutral.

## GitHub release automation and supply chain

- Release Please: https://github.com/googleapis/release-please
- Release Please action: https://github.com/googleapis/release-please-action
- Release Please manifest configuration: https://github.com/googleapis/release-please/blob/main/docs/manifest-releaser.md
- GitHub artifact attestations: https://docs.github.com/en/actions/security-for-github-actions/using-artifact-attestations
- GitHub secure use of actions: https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- GitHub immutable releases: https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases

Design implications:

- Conventional commits feed a human-reviewable release PR.
- Merging the release PR creates one version, tag, and GitHub release.
- Assets are rebuilt from the tag, checksummed, optionally attested, and uploaded without clobbering existing assets.
- Credentials are provided by GitHub Actions, never embedded in the project.

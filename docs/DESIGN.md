# Design

## Package model

The bundle is a Codex plugin because it distributes five related skills as one installable unit.

The skills remain independently triggerable:

- complex work, durable records, project setup, or consequential actions activate `workspace-governance`;
- harness, loop, MCP, roles, or iterative-evaluation tasks activate `harness-loop-engineering`;
- reproducible project or research scaffolding activates `reproducible-project-scaffolding`;
- Agent Topic Lab implementation activates `code-contribution`;
- Git writes activate `git-commit-conventions`;
- a complex reproducible code contribution can activate all applicable skills in precedence order.

## Separation of concerns

The governed workspace separates:

- `AGENTS.md` — durable behavior and workflow policy;
- `MEMORY/` — mutable facts, decisions, todos, and working summary;
- `Resources/` — evidence, templates, source documents, and historical material;
- project code and artifacts — normal project files outside the record categories.

User identity and background are facts, not behavioral rules. The Eirwyn profile is therefore installed into `MEMORY/事实.md`, not embedded into `AGENTS.md`.

## Critical integration choices

The source principles were not copied literally where that would reduce safety or portability:

- reasoning transparency is implemented as concise rationale, evidence, assumptions, and alternatives, not hidden chain-of-thought;
- TodoWrite is treated as an optional host mechanism, not a dependency;
- PRD confirmation is explicit and configurable, with strict confirmation as the Eirwyn default;
- parallel agents are conditional on independent write scopes and deterministic synthesis;
- batch processing is distinguished from destructive batch mutation;
- continuous recording is limited to durable, sourced, non-secret information.

## Harness and loop separation

The inner loop verifies and optionally applies one bounded repair adapter. The outer loop aggregates episodes, compares a candidate with a baseline, and produces an eligible-for-review decision. Neither layer silently publishes changes.

## MCP orchestration

MCP selection is a minimum-capability, risk-bounded set-cover operation over a project catalog. The orchestrator validates transport, trust metadata, and required environment variable names, writes only project-local configuration, and never exposes secret values.

## Reproducibility evidence

Generated projects separate human-authored specifications from resolver-generated locks. Provenance binds command argv, Git state, parameters, seed, tools, lock hashes, data snapshots, outputs, logs, and RO-Crate metadata. Strict release validation blocks missing or structurally invalid evidence.

## Progressive disclosure

Each `SKILL.md` contains only:

- trigger scope;
- precedence;
- decision and authorization workflow;
- stop conditions;
- references and script inventory.

Detailed matrices, rationale, and high-risk procedures live in `references/`.

## Deterministic scripts

Scripts are used where reproducibility materially improves safety:

- workspace discovery and bounded context inspection;
- workspace and project scaffold creation;
- structured facts, decisions, todos, resolution, and summary updates;
- MEMORY integrity and index validation;
- repository and instruction-chain inspection;
- package-manager and project-marker detection;
- validation planning;
- rewrite preflight and recovery-ref creation;
- metadata-only rewrite verification;
- first-push, fast-forward, and explicit-lease push guards;
- isolated test-target execution with process-tree timeouts and visible progress;
- package validation and reproducible building.

Every script:

- is non-interactive;
- supports `--help`;
- emits JSON;
- uses nonzero exit status on failure;
- avoids third-party Python dependencies;
- defaults to read-only or dry-run behavior when it can write;
- verifies important writes by reading them back.

## Portability

Python scripts use argument arrays and `pathlib` rather than shell interpolation. Unicode and paths containing spaces are covered by tests. GitHub-specific PR checks remain optional.

## Authorization

Workspace governance separates normal execution approval from overwrite, external communication, financial, and irreversible confirmation. The Git skill separately models local read, remote read, local write, history rewrite, normal remote write, and destructive remote write. One permission never silently expands into another.

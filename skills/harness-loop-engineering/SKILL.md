---
name: harness-loop-engineering
description: "Design and run governed AI engineering harnesses: externalize task contracts, select minimum-capability MCP services, assign non-overlapping AI roles, execute bounded inner verification loops, analyze episodes, and promote improvements through evidence-gated proposals. Use for complex autonomous coding or research workflows, MCP orchestration, multi-agent scaffolding, self-correction, and harness iteration."
license: MIT
compatibility: "Codex and Agent Skills clients on Windows, macOS, or Linux. Requires Python 3.11+ for bundled scripts. Optional MCP runtime requires the official Python MCP package. Network and external-write services remain disabled unless explicitly configured and authorized."
metadata:
  version: "3.1.1" # x-release-please-version
  scope: "harness-loop"
---

# Harness and Loop Engineering

Build an observable, bounded engineering system around the model. A longer prompt is not a substitute for contracts, tools, tests, traces, and promotion gates.

## Instruction precedence

1. System, platform, safety, security, and managed policy.
2. Explicit user requirements and destructive-operation confirmations.
3. Effective workspace and repository instructions.
4. Project contracts and reproducibility policy.
5. This skill.
6. General defaults.

## Harness contract

For a complex task, externalize task specification, selected context, tool permissions, role ownership, task state, budgets, observations, failures, interventions, verification evidence, and promotion criteria.

Use `.harness/project.toml`, `.harness/roles.toml`, `.harness/mcp.catalog.toml`, `.harness/mcp.profiles.toml`, and `.harness/loop.toml` when present. Never silently widen their permissions.

## Required workflow

### 1. Inspect and plan

Run `scripts/plan_harness.py`. Stop if the contract is invalid, role write sets overlap, required capabilities cannot be satisfied, the verification command is missing, or budgets are unbounded.

### 2. Select the minimum MCP set

Run `scripts/mcp_orchestrator.py` in dry-run mode. Select the smallest enabled allowlisted set covering required capabilities. Prefer `read-only` over `local-write`, `external-write`, and `destructive`. Reject unknown servers, do not auto-install registry entries, and write only project-local configuration after exact confirmation.

Read `references/mcp-orchestration.md`.

### 3. Assign AI scaffolding roles

Use specialized roles only when inputs, outputs, verification responsibility, handoffs, and write ownership are explicit. A coordinator prevents concurrent writes to the same file, branch, database, mailbox, calendar, or remote resource.

Read `references/ai-scaffolding.md`.

### 4. Run a bounded inner loop

Use `scripts/loop_runner.py`. The loop establishes state, runs deterministic verification, fingerprints failure, optionally invokes an explicit repair adapter, reruns checks, and stops on success, timeout, budget exhaustion, repeated failure, or policy gate.

The runner is dry-run by default and never executes free-form shell text.

### 5. Run an evidence-gated outer loop

Use `scripts/analyze_episodes.py` to aggregate repeated failure classes. Generate a proposal, not an automatic mutation. Use `scripts/candidate_runner.py` to create an isolated candidate worktree and `scripts/evaluation_runner.py` for repeated baseline/candidate trials. Compare results with `scripts/promotion_gate.py`; retain only a reviewable branch or pull request after evidence passes.

Read `references/loop-and-promotion.md`.

### 6. Preserve bounded evidence

Each episode should record task/project IDs, harness and Git state, roles, MCP selections, command observations, failure fingerprints, interventions, budgets, status, and artifacts. Do not store secrets, unrestricted environment dumps, raw private prompts, or hidden chain-of-thought.

Read `references/observability-and-traces.md`.

## Self-correction boundary

Self-correction means proposing and evaluating a bounded change. It does not mean silently rewriting the harness, installing tools, raising permissions, changing global MCP configuration, force-pushing, or deploying to production.

## Bundled resources

Scripts:

- `scripts/plan_harness.py`
- `scripts/mcp_orchestrator.py`
- `scripts/loop_runner.py`
- `scripts/analyze_episodes.py`
- `scripts/candidate_runner.py`
- `scripts/evaluation_runner.py`
- `scripts/promotion_gate.py`
- `scripts/project_mcp_server.py`

References:

- `references/harness-contract.md`
- `references/mcp-orchestration.md`
- `references/ai-scaffolding.md`
- `references/loop-and-promotion.md`
- `references/observability-and-traces.md`

Evaluations:

- `evals/evals.json`

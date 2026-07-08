# Harness and loop architecture

## Harness contract

A harness is the executable boundary around an AI-assisted task. It externalizes what an unconstrained prompt tends to hide:

- project and task specification;
- effective instructions and durable memory;
- roles and write ownership;
- MCP/tool capabilities and authorization;
- environment and data contracts;
- deterministic verification;
- observability, traces, and failure fingerprints;
- iteration and time budgets;
- promotion criteria.

The generated `.harness/` directory is the machine-readable contract. The Agent may propose edits, but protected settings and external-write services are not activated merely because a model requested them.

## Inner loop

The inner loop is deliberately narrow:

1. execute deterministic verification commands;
2. normalize the failure into a fingerprint;
3. stop on pass, repeated failure, timeout, or exhausted iteration budget;
4. optionally call one explicitly supplied repair adapter;
5. verify that adapter writes remain inside declared paths;
6. repeat verification.

A repair adapter requires a Git worktree. This is not cosmetic: Git status is the write-boundary observation mechanism. If write scope cannot be verified, repair execution is rejected.

## Outer loop

The outer loop aggregates completed episodes rather than editing the harness after every failure. It may produce:

- recurring-failure reports;
- a candidate change to prompts, checks, roles, or tooling;
- baseline-versus-candidate evaluation;
- a promotion recommendation;
- a pull request.

Promotion requires evidence and remains separate from protected-branch publication.

## Failure classes

- specification failure: success criteria or constraints are incomplete;
- environment failure: tool, dependency, platform, or credential is missing;
- capability failure: no approved MCP/tool provides the required capability;
- implementation failure: code or configuration is defective;
- verification failure: checks are insufficient, flaky, or mis-scoped;
- authorization failure: the proposed action exceeds the granted risk level;
- repeated failure: the same normalized failure recurs beyond budget.

The loop stops rather than generating unlimited variants after repeated failure.

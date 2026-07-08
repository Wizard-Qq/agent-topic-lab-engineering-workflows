# Harness contract

A harness is the executable context surrounding an AI worker. It makes success, failure, permission, and intervention visible.

Required dimensions: task specification, selected context, tool identity and risk, task state, budgets, observability, deterministic verification, failure attribution, permissions, intervention history, and entropy auditing.

A task is complete only when acceptance criteria are supported by artifacts or deterministic checks. “The agent says it is done” is not evidence.

Periodically audit duplicate instructions, unused tools, flaky checks, repeated interventions, stale memory, excessive context, and permissions broader than observed need.

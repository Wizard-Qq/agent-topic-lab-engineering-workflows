# Reversibility and parallelism

## Action classes

### Class A — read-only local

Examples: inspect files, calculate, analyze, validate. No confirmation beyond the task request.

### Class B — reversible local write

Examples: create new files, write into a new output directory, append a structured memory record. Allowed when the task or active workflow clearly authorizes it. Preserve existing content and report writes.

### Class C — bulk mutation or overwrite

Examples: replace files, batch rename, move directories, modify many existing records. Present an impact list, backup, rollback, and validation. Require explicit `proceed` for the exact plan.

### Class D — external communication or publication

Examples: send email, post content, submit a PR, publish a package, modify a shared calendar. Show recipient or destination, exact content or diff, identity used, and reversibility. Require explicit `proceed`.

### Class E — financial, paid quota, or regulated action

Show amount or maximum exposure, recipient or service, fees, refund or cancellation limits, and evidence source. Require explicit `proceed`. Do not infer authority from a general project request.

### Class F — deletion or irreversible action

Show exact targets and recovery evidence. Prefer quarantine, archive, deactivation, or a reversible replacement. Require explicit `proceed` immediately before execution.

## Confirmation validity

A valid confirmation:

- follows the presented exact plan;
- identifies the action or clearly refers to it;
- has not been invalidated by a changed target, cost, recipient, or scope.

If the plan changes materially, obtain confirmation again.

## Parallel-agent eligibility

Parallel work is appropriate when all are true:

- work packages have independent inputs;
- output schemas are specified;
- no overlapping writes occur;
- dependencies are explicit;
- validation can compare or merge results;
- cost is proportionate.

Examples:

- independent literature searches with a synthesis agent;
- frontend and backend investigation without concurrent edits;
- separate static audit and test execution.

Do not parallelize:

- two agents editing the same file or branch;
- a single tightly coupled proof or narrative;
- destructive operations;
- tasks where one result determines the next step.

## Coordinator responsibilities

The coordinator must:

- assign bounded tasks;
- prevent duplicate scope;
- normalize evidence and terminology;
- reconcile contradictions;
- rerun integrated validation;
- disclose disagreement rather than averaging it away.

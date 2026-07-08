# Complex task protocol

## Complexity test

Treat the task as complex when at least one trigger is present:

- three or more meaningful execution steps;
- multiple deliverables;
- multiple repositories, systems, disciplines, or stakeholders;
- parallel work;
- material uncertainty;
- high recovery cost.

A long but mechanically simple transformation is not necessarily complex. A short operation affecting an external account may be high risk even if it has one step.

## Compact PRD

Use this structure:

```text
Problem
What must be solved and why it matters.

Success criteria
Observable conditions that define completion.

Scope
Included work and explicit non-scope.

Constraints and evidence
Technical, temporal, privacy, compatibility, budget, and source constraints.

Initial approach
Major phases, validation, and rollback.

Risks and reversibility
Failure modes, irreversible portions, and recovery.

Open questions and assumptions
Only questions that materially change execution; propose conservative defaults.
```

Keep the PRD proportional. A medium engineering task usually needs a few hundred words, not a full specification document.

## Confirmation state

Represent the gate explicitly:

- `awaiting_prd_confirmation`;
- `approved_to_execute`;
- `awaiting_destructive_confirmation`;
- `approved_for_exact_action`;
- `blocked`;
- `completed`.

A confirmation should identify the task or action. Generic earlier approval does not cover a newly discovered destructive step.

## Progress plan

After approval, maintain a short ordered checklist. Update it at milestones. A valid status update should include at least one of:

- completed artifact;
- finding that changes the approach;
- test result;
- blocker;
- risk requiring a decision.

Avoid narrating every command.

## Acceptance and evidence

Before declaring completion, compare outputs to each success criterion. Report checks not run and why. Distinguish:

- directly tested behavior;
- static validation;
- inferred behavior;
- unverified environmental behavior.

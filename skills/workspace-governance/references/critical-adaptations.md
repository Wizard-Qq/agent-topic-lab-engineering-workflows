# Critical adaptations

The original principles are valuable, but several literal readings would make the workflow unsafe, inefficient, or incompatible with common Agent environments.

## Reasoning transparency

Provide a useful reasoning record:

- assumptions;
- evidence;
- evaluation criteria;
- alternatives considered;
- why the selected approach is preferable;
- uncertainty and failure modes.

Do not provide private hidden chain-of-thought, token-by-token deliberation, or raw scratchpad content. A concise rationale is more auditable and less likely to contain irrelevant or sensitive internal material.

## Confirmation versus paralysis

A mandatory confirmation after every multi-step task can make automated checks, recurring workflows, and well-specified local work unusable. The workspace therefore supports two explicit modes:

- `prd_then_confirm` — strict two-stage workflow;
- `prd_then_proceed` — PRD is visible, but low-risk reversible work may continue.

The Eirwyn profile uses the strict mode by default. Destructive, external, financial, and difficult-to-reverse actions remain confirmation-gated in both modes.

A user's initial request to perform work does not automatically satisfy a later destructive-action gate. It may satisfy the normal execution gate only when the active mode allows it.

## Clarification threshold

Do not ask questions merely because more detail could exist. Ask when the answer changes:

- acceptance criteria;
- affected systems or people;
- irreversible scope;
- cost or legal exposure;
- data interpretation;
- compatibility or publication outcome.

For non-material ambiguity, state the assumption and its consequence.

## Portable progress tracking

`TodoWrite` is host-specific. The invariant is visible task state, not a particular tool. Use:

1. native task tracking when available;
2. a chat checklist;
3. durable `待办.md` only for work that remains open beyond the current interaction.

## Durable recording discipline

Writing every conversational detail creates noise and privacy risk. Record only information that is:

- likely to matter later;
- attributable to a source;
- sufficiently verified for its category;
- not already encoded as a behavioral rule;
- appropriate to keep in the workspace.

Never store credentials, authentication tokens, private keys, or unnecessary sensitive personal data.

## Parallelism is not automatically better

Multiple agents can increase cost, variance, merge conflicts, and duplicated work. Use them when decomposition is real and interfaces are testable. A single coherent agent is preferable for tightly coupled changes, a single narrative, or a small code path.

## Batch processing distinction

Read-only batch analysis and writing new outputs to an isolated directory are normally reversible. Bulk overwrite, rename, move, delete, external publish, or state mutation is gated. This distinction preserves safety without requiring confirmation for harmless computation.

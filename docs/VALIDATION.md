# Validation

## Static package validation

`tools/validate_package.py` checks:

- plugin manifest and version consistency;
- the exact five-skill inventory;
- required skill frontmatter;
- skill-name and directory matching;
- description and compatibility limits;
- main file line budgets;
- existence of referenced scripts, references, and assets;
- Eirwyn profile placement metadata;
- evaluation JSON structure;
- Python syntax;
- checksum integrity;
- unsafe force-push guidance;
- corrected safety precedence;
- destructive remote-deletion classification.

## Offline tests

Run:

```text
python tools/run_test_matrix.py --root . --jobs 1 --timeout-seconds 90
```

Tests create disposable workspaces, local Git repositories, and bare local remotes. They do not require internet access.

Coverage includes:

- Unicode workspace and project paths;
- profile placement in facts rather than AGENTS;
- no-op repeated initialization;
- custom profile IDs;
- project creation and inherited AGENTS behavior;
- decision, fact, todo, summary, and todo-resolution lifecycle;
- MEMORY index consistency;
- malformed records, duplicate IDs, extra entries, and incomplete structure;
- bounded resource and content inspection;
- obvious credential rejection;
- project identity and uninitialized submodules;
- instruction-chain precedence;
- package-manager ambiguity;
- validation planning;
- first remote branch creation;
- normal fast-forward push;
- stale lease rejection;
- force-with-lease;
- recovery-ref preparation;
- metadata-only rewrite verification;
- deterministic package construction;
- MCP minimum-capability selection, environment gates, HTTPS transport checks, and project-local writes;
- loop budgets, repeated-failure stopping, Git write-boundary enforcement, and non-auto promotion;
- generic and bioinformatics scaffolds;
- micromamba/uv/renv/Docker environment planning;
- provenance runs with RO-Crate metadata;
- release workflow, checksum, and no-clobber validation.

## Behavioral evaluations

Each skill includes `evals/evals.json` with positive activation, non-activation, boundary, and adversarial prompts.

The workspace evaluations specifically cover:

- strict PRD gating;
- simple-task fast path;
- chain-of-thought refusal with useful rationale;
- TodoWrite absence;
- decision conflicts;
- destructive versus read-only batch behavior;
- external communication;
- overlapping parallel writes;
- profile placement;
- resolved todo removal.

The harness and scaffold evaluations additionally cover capability minimization, sensitive MCP gates, bounded repair, release review, missing locks, and scientific-reproducibility boundaries.

These evaluation definitions must still be run inside the target Agent client. Static presence is not evidence of actual trigger precision.

## Release gate

A release is acceptable only when:

1. package validation and official `agentskills validate` checks pass for all five skills;
2. all offline tests pass;
3. two consecutive builds have identical SHA-256;
4. every main `SKILL.md` remains below 500 lines;
5. MEMORY scripts pass read-back and corruption tests;
6. P0 and P1 audit remediations remain satisfied;
7. residual host-dependent limitations are disclosed.

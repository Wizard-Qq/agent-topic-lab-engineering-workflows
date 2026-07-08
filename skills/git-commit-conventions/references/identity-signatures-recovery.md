# Identity, signatures, and recovery

## Author versus committer

- Author: person who originally created the change.
- Committer: person or process that created the current commit object.

Preserve the original author by default. A rewrite naturally changes committer metadata unless deliberately preserved.

Do not rewrite both fields merely to remove an automation identity. Follow the user's exact request and historical truth.

## Identity evidence

Accept identity from:

1. explicit user-provided name and email;
2. verified pull-request metadata;
3. unambiguous repository history for the same contributor;
4. documented repository policy.

Do not infer identity from an example, another repository, or a similar name. Stop on ambiguity.

Do not change global Git identity. Repository-local configuration requires explicit authorization.

## Signatures

Any commit rewrite changes the commit object and invalidates its prior signature. Rewritten signed tags are similarly affected.

Before rewriting signed history:

- report the signature impact;
- confirm whether re-signing is required;
- verify signing configuration without exposing private material.

## Recovery

Before rewrite, create a recovery branch or tag pointing to old HEAD.

If local verification fails:

- preserve the failed rewritten head on a diagnostic branch when useful;
- return to the recovery ref only after protecting uncommitted work;
- verify recovered HEAD and tree OIDs.

If incorrect history was pushed:

- preserve both the remote OID and recovery OID;
- do not immediately force-push again;
- explain the corrective plan;
- obtain new Level 4 authorization for the exact corrective ref update.

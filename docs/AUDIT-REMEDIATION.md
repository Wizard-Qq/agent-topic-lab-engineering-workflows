# Audit remediation

| Finding | Resolution |
|---|---|
| Safety precedence inverted | Safety, platform, security, and managed policy are first in both skills |
| Remote deletion in conflicting levels | Remote branch/tag deletion is Level 4 only |
| Inaccurate AGENTS discovery | Inspector implements root-to-CWD selection with override precedence and fallback support |
| Main files over 500 lines | Detailed content moved to references; validator enforces the line budget |
| No evals | Added ten positive, negative, boundary, and adversarial cases per skill |
| Fragile shell placeholders | High-risk procedures moved to argument-validated Python scripts |
| Network reads absent from authorization | Added Level 0N and explicit fetch/local-metadata distinction |
| First push unsupported | Safe push script detects absent refs and handles branch creation |
| Generic portability overstated | Standard-library Python and argument-array subprocess calls support Windows/macOS/Linux |
| Repository identity undefined | Project inspector verifies explicit required markers and reports evidence |
| CI discovery too narrow | Inspector enumerates both `.yml` and `.yaml`; reference requires following dependencies |
| Package-manager detection incomplete | Uses packageManager first, then unique lockfile; detects npm/pnpm/yarn/bun conflicts |
| Submodule detached HEAD ambiguity | Reference separates checkout, branch advancement, and backend development |
| No installable package | Added Codex plugin manifest and installation documentation |
| No version/license/changelog | Added plugin version, VERSION, MIT license, and changelog |
| No manifest/checksums/build | Added deterministic manifest, SHA256SUMS, validator, and reproducible builder |
| Misleading custom install/uninstall lifecycle | Added marketplace-aware source staging; installation and uninstall now follow the Codex plugin browser and cache lifecycle |
| Recovery example too destructive | Recovery guidance preserves diagnostic and recovery refs before any reset |

## 2.1.0 personal-workflow integration

| Risk | Resolution |
|---|---|
| Private reasoning disclosure | Replaced with concise rationale, evidence, assumptions, alternatives, and uncertainty |
| PRD confirmation could block all automation | Strict mode remains the Eirwyn default; reversible projects may adopt a recorded `prd_then_proceed` decision |
| TodoWrite dependency | Replaced with a portable visible-progress invariant |
| Continuous MEMORY writes could store noise or secrets | Limited to durable sourced context; obvious keys and private keys are rejected |
| User profile mixed into behavior | Profile is an optional fact record in `事实.md` |
| Multi-agent preference could create conflicts | Requires independent scopes, isolated writes, and coordinator-owned synthesis |
| Every batch required confirmation | Only mutation, overwrite, external, financial, or irreversible batches are gated |
| MEMORY could appear synchronized while corrupt | Added duplicate-ID, block-integrity, exact-file, and index-count validation |
| Resource limits still traversed all files | Inspection stops after the configured listing limit |
| Reinitialization changed timestamps without work | Complete no-op initialization preserves all files byte-for-byte |


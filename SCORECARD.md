# Scorecard

**Repo:** rnd
**Date:** 2026-10-07
**Note:** this is the assessment as it stood on that date, kept as a record. The tool has changed since: from 1.2 it keeps a local, never-sent search-miss log (see "Security and trust" in the README).
**Type tags:** `[all]` `[cli]` `[org]`

## Pre-Remediation Assessment

| Category | Score | Notes |
|----------|-------|-------|
| A. Security | 6/10 | No secrets or telemetry and an identity scan before pushes, but no SECURITY.md and no threat model in the README |
| B. Error Handling | 7/10 | Structured `code` / `message` / `hint` errors and documented exit codes; an unexpected exception still printed a raw traceback |
| C. Operator Docs | 7/10 | README and `--help` were current; no CHANGELOG, no `--version`, and a hint pointed at a missing `docs/schema.md` |
| D. Shipping Hygiene | 3/10 | Tests existed, but there was no verify script, no CI and no version tag |
| E. Identity (soft) | 1/10 | Description only: no logo, translations, landing page, homepage or topics |
| **Overall** | **24/50** | |

## Key Gaps

1. No CI: the tests and `rnd check` ran only when someone remembered to run them.
2. No SECURITY.md or threat model for a public repo that is written to fast.
3. Unexpected errors leaked raw tracebacks.
4. No identity: no logo, landing page, handbook or translations.

## Remediation Priority

| Priority | Item | Estimated effort |
|----------|------|-----------------|
| 1 | `verify.sh` plus CI (tests, `rnd check`, coverage, Atlas check) | small |
| 2 | SECURITY.md, a README threat model, and a structured last-resort error with `--debug` | small |
| 3 | Logo, landing page, handbook, translations, metadata | medium |

## Post-Remediation

| Category | Before | After |
|----------|--------|-------|
| A. Security | 6/10 | 10/10 |
| B. Error Handling | 7/10 | 10/10 |
| C. Operator Docs | 7/10 | 10/10 |
| D. Shipping Hygiene | 3/10 | 10/10 |
| E. Identity (soft) | 1/10 | 10/10 |
| **Overall** | 24/50 | 50/50 |

Updated 2026-12-25 (`v1.5.0.0.0`): CI now runs `pip-audit --strict -s osv` across locked `uv.lock`, hash-pinned `.github/requirements-py310.txt`, and `.`, alongside `npm audit --audit-level=high` and `site/scripts/verify-site.mjs` in `pages.yml` on both `pull_request` and `push`.

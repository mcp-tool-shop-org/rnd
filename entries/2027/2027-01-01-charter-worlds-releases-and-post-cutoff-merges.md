---
id: 2027-01-01-charter-worlds-releases-and-post-cutoff-merges
title: "Post-cutoff merges, four Charter Worlds npm releases, and release-verification lessons"
date: 2027-01-01
kind: finding
relevance: act
fields: [ci-cd, supply-chain-security, engineering-discipline, studio-tooling]
tags: [charter-worlds, oidc, trusted-publishing, provenance, pagefind, scorecard, claude-synergy, brand]
---

## Summary

Following the `10:55:54 UTC` evidence cutoff of [R&D #451](https://github.com/mcp-tool-shop-org/rnd/pull/451) (`c3153af4`), nine public merges landed across six repositories and four Director-authorized scoped packages shipped to npm via GitHub Actions OIDC Trusted Publishing with full tarball byte parity, Sigstore/SLSA provenance verification, clean-install checks, and live GitHub Pages deployments. (Two earlier `2027-01-01` merges — `vocal-synth-engine #80` `3d2f7f93` and `ai-jam-sessions #162` `12b6ef1a` — were already archived in [R&D #445](https://github.com/mcp-tool-shop-org/rnd/pull/445).)

## Public merges after `10:55:54 UTC`

| UTC | Repository & PR | Main SHA | Verified scope |
|---|---|---|---|
| `10:59:48` | [claude-synergy #98](https://github.com/mcp-tool-shop-org/claude-synergy/pull/98) | `38fcb0d3` | Stable full-key ordering, explicit ambiguous v1 citation diagnostic, duplicate/invalid rejection prior to writes (`7/7` PR checks, main Tests `53128929886` & CodeQL `53128929784` green). Follow-up doc note: `SCHEMA.md` still cites `EXTERNAL_NAMESPACES` in `build-dataset.mjs` after the allowlist moved to `dataset-citations.mjs`. |
| `11:46:11` | [brand #153](https://github.com/mcp-tool-shop-org/brand/pull/153) | `880f867e` | Scene Supply (`101,308` B) and Living Scenes (`93,702` B) marks and manifest update (`12` PR checks, main CI `53133951634`, CodeQL `53133946506`, Pages `53133951270` green). |
| `11:56:18` | [scene-supply #1](https://github.com/charter-worlds/scene-supply/pull/1) | `f0f14b77` | Initial public repository import, hosted tarball verification, and Pages deploy (`53135174469`). |
| `11:56:22` | [living-scenes #1](https://github.com/charter-worlds/living-scenes/pull/1) | `57e8b8b9` | Initial public repository import, hosted tarball verification, and Pages deploy (`53135179700`). |
| `12:14:16` | [living-scenes #2](https://github.com/charter-worlds/living-scenes/pull/2) | `7f1b25a1` | Committed `80%` Codecov project target (`0%` tolerance) alongside `90%` local line floor. |
| `12:14:24` | [scene-supply #2](https://github.com/charter-worlds/scene-supply/pull/2) | `7ca0149a` | Committed `80%` Codecov project target (`0%` tolerance) alongside `90%` local line floor. |
| `12:39:32` | [brand #154](https://github.com/mcp-tool-shop-org/brand/pull/154) | `75799193` | Boss Fight dragon emblem (`112,983` B, SHA-256 `745136add7...485c`) and manifest update (`11` PR checks, main CI `53139704401`, CodeQL `53139703507`, Pages `53139704324` green). |
| `13:28:43` | [charter-worlds #87](https://github.com/charter-worlds/charter-worlds/pull/87) | `702e551a` | Scoped v1.2.1 release prep, `ws`/`minimatch` audit closure, `10` PR checks (Chromium/Firefox/WebKit, Node 22/24, 3 CodeQL jobs), main CI `53145131356`, CodeQL `53145131453`, Pages `53145131310` green. |
| `14:13:43` | [boss-fight #1](https://github.com/charter-worlds/boss-fight/pull/1) | `2b3af261` | Scoped v1.0.1 public release baseline with main CI, Pages, and CLI/API verification green. |

## Four Director-authorized `@charter-worlds/*` public releases

Each release passed canonical public-registry tarball re-fetch matching the reviewed `main` archive byte-for-byte, Sigstore/SLSA provenance and `npm audit signatures` checks, identity-clean source/tarball scans, clean-cache install member verification, and CLI/API smoke checks:

| Scoped package & version | Tagged `main` | OIDC publish run | Canonical tarball SHA-256 | Processed Codecov (`>= 80%`) |
|---|---|---|---|---:|
| `@charter-worlds/scene-supply@0.1.0` | `7ca0149a` | `53137217128` | `0c4ea9085101767460564c957e0f061d8e00a193312083c9346336c5568f20d0` | `97.30%` |
| `@charter-worlds/living-scenes@0.1.0` | `7f1b25a1` | `53138031585` | `4b287ff963bf876cd8d5ebc5eb12f183c401f0ef2f607ffb3d3308d13d90e602` | `100.00%` |
| `@charter-worlds/charter-worlds@1.2.1` | `702e551a` | `53149846990` | `d1a08ac8fd01212b85ff39ced01efc8392274fabd12ba934f6dd7429550fe4b2` | `80.48%` |
| `@charter-worlds/boss-fight@1.0.1` | `2b3af261` | `53151074262` | `141cb43bbd84d5a28d00375899703ef37bdbffb7bbe05936f4c6ecd8cdc6e825` | `99.73%` |

Open security posture at release closeout: `charter-worlds` had `0` open CodeQL alerts and `0` open Dependabot alerts, while retaining three pre-existing high Scorecard alerts (`#7` Maintained, `#6` CodeReview, `#4` Vulnerabilities).

## Operational & release-verification lessons

1. **Cross-platform tarball byte parity requires hosted Linux reference bytes:** Windows local `npm pack` emitted CRLF line endings in JSON manifests (`324` B vs `318` B LF in Git blobs) and `0644` vs `0755` CLI permissions, changing tarball SHA-512 integrity even when member counts and parsed JSON matched. Halting on discrepancy and binding release verification to the hosted Linux CI artifact prevented silent mismatch.
2. **Audit vendor provenance before adding scan exclusions:** Live GitHub Pages scans on Starlight sites flagged three served JS assets (`pagefind-component-ui.js`, `pagefind-ui.js`, and `_astro/ui-core.*.js`) per site. Byte-for-byte comparison against the locked `@pagefind/default-ui@1.6.0` vendor tarball traced all matches to upstream `thanks_to` translator credits, allowing explicit adjudication without weakening global identity-scan rules.
3. **Registry propagation lag requires stop-and-recheck:** Immediately after OIDC publication of `@charter-worlds/scene-supply@0.1.0`, the registry metadata resolved while the tarball CDN returned transient `E404`. Pausing downstream publication until canonical tarball download and clean install succeeded avoided compounding releases on unverified state.
4. **OpenSSF Scorecard `analysis` jobs must contain strictly `uses:` steps:** Scheduled `rnd` run `53160810747` failed Scorecard API publication with HTTP `400` because a `run:` summary step lived inside the `analysis` job. Moving summary output into a separate `needs: analysis` job satisfies `ossf/scorecard-action` workflow restrictions while preserving step summaries.

## Sources

- [primary] `mcp-tool-shop-org/claude-synergy` [PR #98](https://github.com/mcp-tool-shop-org/claude-synergy/pull/98) (`38fcb0d3`) and `mcp-tool-shop-org/brand` [PR #153](https://github.com/mcp-tool-shop-org/brand/pull/153) (`880f867e`), [PR #154](https://github.com/mcp-tool-shop-org/brand/pull/154) (`75799193`).
- [primary] Public releases for [scene-supply v0.1.0](https://github.com/charter-worlds/scene-supply/releases/tag/v0.1.0) (`53137217128`), [living-scenes v0.1.0](https://github.com/charter-worlds/living-scenes/releases/tag/v0.1.0) (`53138031585`), [charter-worlds v1.2.1](https://github.com/charter-worlds/charter-worlds/releases/tag/v1.2.1) (`53149846990`), and [boss-fight v1.0.1](https://github.com/charter-worlds/boss-fight/releases/tag/v1.0.1) (`53151074262`).
- [primary] `mcp-tool-shop-org/rnd` [OpenSSF Scorecard run 53160810747](https://github.com/mcp-tool-shop-org/rnd/actions/runs/53160810747).
- [aggregator] Prior 2027-01-01 archives [R&D #445](https://github.com/mcp-tool-shop-org/rnd/pull/445) (`cc5989bc`) and [R&D #451](https://github.com/mcp-tool-shop-org/rnd/pull/451) (`c3153af4`).

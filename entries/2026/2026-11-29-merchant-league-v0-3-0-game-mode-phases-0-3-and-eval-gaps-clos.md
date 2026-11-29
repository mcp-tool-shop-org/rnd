---
id: 2026-11-29-merchant-league-v0-3-0-game-mode-phases-0-3-and-eval-gaps-clos
title: merchant-league v0.3.0: Game Mode Phases 0–3 built and Nov 26 benchmark gaps closed
date: 2026-11-29
kind: release
relevance: watch
fields: [evaluation, game-design, xrpl]
tags: [merchant-league, xrpl, v0-3-0, game-mode, blst]
---

## Summary

`mcp-tool-shop-org/merchant-league` shipped `v0.3.0` (`eb17f253`, source-only prototype, `publish = false`) on
2026-11-29, closing every evaluation and accessibility gap flagged in
[[2026-11-26-a-ledger-game-that-is-also-a-model-benchmark-what-the-resear]] and completing Game Mode Phases 0–3
end-to-end against a pinned stand-alone `xrpld 3.4.1` container and loopback HTTP. The workspace expanded to 13 crates
with the new `league-steward` settlement and coordination crate, added offline BLS12-381 `drand quicknet` beacon
verification via `blst 0.3.17` (`Apache-2.0`, licence row added to `licences/registry.json`), raised the CI line-coverage
floor to `92%` with OIDC Codecov, and deployed refreshed 8-language READMEs, landing page, and Starlight handbook.
Public-Testnet Game Mode networking and Playtest 1 (Phase 4) remain held pending Gemini Deep Research seed 71.

## Key points

- **All Nov 26 benchmark and UX gaps closed (`#117`–`#121`).**
  - **Evaluation Mode (`league-eval`, `league-relay`):** added `--communication <talk|silent>` (skipping `Round::Talk`,
    negotiation files, and act messages/pledges/conditional escrows with pinned silent wrapper), three seeded scripted
    `"file"` baselines (`random-legal`, `always-defect`, `tit-for-tat`), deterministic 4-seat Latin-square `seed-block`
    manifests, and seed-clustered `report` inference (exact `2^G` paired sign-flip p-values and studentized cluster
    bootstrap `95%` CIs).
  - **Club Mode accessibility & resume clarity (`league-seat-ui`, `league-tui`):** added `NO_COLOR`/`--no-color` paired
    with `▲`/`▼`/`=` glyphs, borderless linear `--screen-reader` mode across every screen, deterministic
    `"Previously This Season"` resume digest (`d`), and `EndOfSeasonTab::Mandates` turn-number provenance (`T<n>`).
  - **Core cryptography & scoring (`#29`, `#54`):** verified offline BLS12-381 `drand quicknet` signatures via
    `blst 0.3.17` (`default-features = false`, `features = ["portable", "no-threads"]`, leaving `#![no_std]` seat crates
    pure Rust) and enforced prior-turn resting whole-unit bids (`created_turn < turn`, `remaining_units >= UNIT_SCALE`)
    for close-mark eligibility.
- **Game Mode Phases 0–3 proven on stand-alone `xrpld 3.4.1` and loopback HTTP (`#122`–`#128`).**
  - **Phase 1 (`league-steward`, `#123`):** Steward-settled clearing over `BatchV1_1` (`tfAllOrNothing`, `<= 8` legs
    verified by inner tx hash, `ParentBatchID`, `tesSUCCESS`, and `account_lines` parity), `Clawback` custody locks,
    `PREIMAGE-SHA-256` commit-reveal + `DelegateSet` Standing Regent, and a 64-hex seated-account-only `MemoData`
    ingress firewall.
  - **Phase 2 (`#124`, `#125`):** Ed25519-signed off-ledger whisper relay with closed 5-variant `IntentHeader`s and
    discrete sub-round tick-barrier delivery; event-sourced `ArchivistMirror` and 3-wave `BatchV1_1` + `TicketCreate`
    Phoenix recovery proving Turn-15 container kill/restart rehydration in `<= 3` ledgers with bit-identical final
    scoreboard.
  - **Phase 3 (`#126`, `#127`, `#128`):** Diplomatic Desk tab (`4`), tucked `[Verified on XRPL Ledger #...]` drawer,
    git-ignored `.league/` Ed25519 keystore, `StewardLoopbackServer` + remote `league-tui --join` / `league-relay --join`
    with `SeasonMode` (`12h`) / `LiveClub` (`10m`) presets and opt-in scrubbed transcript export (`0` milli-unit offline
    replay divergence against real `xrpld 3.4.1` and compiled binaries), plus runtime synthetic path fixture cleanup so
    full-tree identity scans exit clean.
- **What stays held for Phase 4.**
  - Remote `--join` and `StewardLoopbackServer` remain strictly loopback-only (`127.0.0.1`, `[::1]`, `localhost`) until
    Phase 4 adds non-loopback hardening (strict URL parsing rejecting `@` userinfo, Ed25519 authentication on
    seat-private `GET` routes, and live public-Testnet qualification). Deep Research seed 71 was prepared on 2026-11-29
    to design Phase 4's public-Testnet networking and operational hardening before opening build cards.
  - Two pre-existing `llvm-cov` CI timing micro-races (`crates/league-steward/src/table_server.rs:1032` `150 ms` Turn 1
    clock and `crates/league-relay/tests/relay_integration.rs:3802` `30 ms` sleep before `set_file_writable`) were
    observed during `#129` CI and noted for a dedicated test-hygiene follow-up.

## Studio relevance

`watch`: `merchant-league` `v0.3.0` establishes a verified stand-alone XRPL settlement and evaluation baseline
(continuing [[2026-11-14-xrpl-rust-testnet-spike-merchant-league]]). Phase 4 opens once Deep Research seed 71 returns
and its claims are audited against live public-Testnet behaviour.

## Claims

- [verified] [c-885073fe] `mcp-tool-shop-org/merchant-league` `v0.3.0` (`eb17f253`) ships 13 workspace crates (including
  `league-steward`), passes CI (`46281801577`: Format, Clippy, `no_std`, `92%` coverage floor, guards, Atlas, site
  build, stand-alone `xrpld` harness, offline container smoke, and `cargo audit`), and deploys the landing page and
  8-page handbook via GitHub Pages (`46295294111`). (via: GitHub PR `#129`, tag `v0.3.0`, CI `46281801577`, and Pages
  run `46295294111`, 2026-11-29)
- [verified] [c-ccd95b3a] `blst 0.3.17` (`supranational/blst` commit `54e6e55674722fc2797ebb4bbb71b26d881eb4b8`) is licensed under
  Apache-2.0 (`Copyright Supranational LLC`), with no `NOTICE` file in the repository root. (via: primary read of
  upstream `LICENSE`, repo tree, and `src/lib.rs` header recorded in `licences/registry.json` `blst-apache-2-0`,
  2026-11-29)
- [verified] [c-5d8667d8] In `v0.3.0`, remote `--join` and `StewardLoopbackServer` are loopback-only; non-loopback networking, strict
  URL userinfo rejection, and Ed25519 authentication on seat-private `GET` routes are deferred to Phase 4. (via:
  `merchant-league` `v0.3.0` `site/src/content/docs/handbook/security.md` and `table_server.rs`, 2026-11-29)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/merchant-league/releases/tag/v0.3.0 — `merchant-league` `v0.3.0` release notes and commit `eb17f253` (2026-11-29).
- [primary] https://github.com/mcp-tool-shop-org/merchant-league/pull/129 — `merchant-league` `v0.3.0` full-treatment PR and CI run `46281801577`.
- [primary] https://raw.githubusercontent.com/supranational/blst/54e6e55674722fc2797ebb4bbb71b26d881eb4b8/LICENSE — `blst 0.3.17` Apache-2.0 licence text.
- [primary] https://mcp-tool-shop-org.github.io/merchant-league/handbook/ — live `merchant-league` handbook deployed at `v0.3.0`.

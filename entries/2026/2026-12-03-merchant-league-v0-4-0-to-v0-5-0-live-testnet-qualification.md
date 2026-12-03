---
id: 2026-12-03-merchant-league-v0-4-0-to-v0-5-0-live-testnet-qualification
title: "merchant-league v0.4.0 to v0.5.0: live public XRPL Testnet qualification and 25-wave hardening"
date: 2026-12-03
kind: finding
relevance: act
fields: [xrpl, security, game-design, testing]
tags: [merchant-league, xrpl, testnet, drand, rusqlite, dogfood-swarm]
---

## Summary

Closes the empirical loop on [[2026-11-29-merchant-league-phase-4-public-xrpl-testnet-and-hardening-seed]] (seed 71).
Between `2026-11-30` and `2026-12-03`, `mcp-tool-shop-org/merchant-league` moved from loopback stand-alone `xrpld 3.4.1`
(`v0.3.0`) through live public XRPL Testnet qualification and VPS packaging (`v0.4.0`) to a 25-wave dogfood hardening
and operator-tooling release (`v0.5.0`, commit `8f01cd8d`). All four live Testnet drills (`0` preflight, `A` full
24-turn remote season, `B` `3×` OS crash-recovery WAL drills, `C` live wipe + 3-Wave Phoenix rehydration) passed on
public Testnet (`network_id = 1`, `rippled 3.5.0-rc6`) with `0` milli-unit offline replay divergence and `0`
`AccountDelete` submissions.

## Key points

- **Live public XRPL Testnet qualification (`v0.4.0`, PRs `#130`–`#136`).**
  - **Drill 0 & Drill A (full 24-turn 4-seat remote season):** `24/24` turns settled live on public XRPL Testnet
    (`network_id = 1`, `rippled 3.5.0-rc6`) across `36` `BatchV1_1` batches (`188` inner legs) using pooled `ureq`
    keep-alive, multi-endpoint RPC failover, `1.25×` level-ratio fee scaling, `LastLedgerSequence = A + 6`, and live
    4-relay BLS12-381 `drand quicknet` `[L_last..=L_anchor]` anchoring — producing `Authenticated` offline replay with
    `0` milli-unit parity divergence.
  - **Drill B (`3×` real OS kill WAL resilience):** single-writer `rusqlite 0.43.0` SQLite WAL (`synchronous = FULL`,
    `foreign_keys = ON`) + 5-step startup crash reconciler survived `3×` hard process kills with `0` double-executions,
    `0` turn-clock resets (validated XRPL `close_time_unix` clocks), `409` watermark replay refusal, and
    `wal_checkpoint(TRUNCATE)` `busy = 0`.
  - **Drill C (live wipe + 3-Wave Phoenix rehydration):** simulated `actNotFound` + `LedgerRewind` recovered in `92.08 s`
    across `15` batches / `105` legs (with per-seat Wave 3A outer-signing fitting Wave 3A into one consensus ledger),
    `0` milli-unit divergence, and `0` `AccountDelete` calls.
  - **Hardened HTTP & VPS pack:** `hyper 1.12.0` (`64 KiB` body cap, `8 KiB` / `32`-header cap, Ed25519 binary-preimage
    read auth on seat-private routes, unauthenticated `/v1/healthz`), strict SSRF-safe DNS-pinned `--join`, and
    `deploy/vps/` Caddy 2 Auto-TLS + `systemd` + online WAL backup scripts.
- **25-wave dogfood hardening & operator/eval features (`v0.5.0`, PR `#147` `8f01cd8d`).**
  - Resolved `143` items (`134` Stages A–D findings + `9` bounded features, `0` open, `0` `vendor/` edits):
    - `league-steward reconcile [--apply]` read-only startup audit & opt-in idempotent recovery (`serve` stays fail-closed);
    - `league-steward cleanup --dry-run`, `--recycle-buffer-xrp <u64>`, 64-page paginated IOU checks, and live
      `ReserveParams` calibration from `server_info`;
    - Pooled `ureq::Agent` TLS reuse in `drand` and Testnet faucet transports;
    - `league-eval seed-block --init-turn0` (master Turn-0 `.save.json`/`.seal` + 4 duplicate `rot-0..rot-3` forks with
      Regent-suppression propagation) and joined `league-eval report --seed-block` regret/sensitivity/honour tables;
    - `#![no_std]` `?`/`F1` in-TUI help modal (`NO_COLOR` + `--screen-reader`), generalized remote `--join` RPC backoff,
      and structurally validated `--export-replay[=<file>]`.
  - **Verification gates:** `998` unit/integration tests + `17` compile-fail doc-tests, `thumbv7em-none-eabi` `#![no_std]`,
    `202` planted guard cases, live stand-alone `xrpld` harness, Club Mode container smoke, `cargo llvm-cov >= 92%`
    line coverage, `90.85%` Codecov patch coverage, `cargo audit --deny warnings` clean (after bumping newly yanked
    `pin-project-lite 0.2.17 -> 0.2.19`), `shipcheck` `100%`, and `v0.5.0.tar.gz` `RESULT CLEAN` + `HOMEPATH CLEAN`.

## Studio relevance

`act`: `merchant-league` `v0.5.0` is qualified for both live VPS Playtest 1 deployment and multi-model open-weight
Evaluation Mode benchmarks (`seed-block --init-turn0` + `report --seed-block`, currently queued in Colab Stage 2).

## Claims

- [verified] [c-86c02376] All four Phase 4a public XRPL Testnet qualification drills (`0` preflight, `A` `24/24` turns across `36`
  `BatchV1_1` / `188` legs, `B` `3×` real OS kills with `0` double-executions and `0` timer resets, `C` live wipe +
  3-Wave Phoenix `15` batches / `105` legs in `92.08 s`) passed on public Testnet (`network_id = 1`, `rippled 3.5.0-rc6`)
  with `0` milli-unit offline replay divergence and `0` `AccountDelete` calls. (via: `merchant-league` `v0.4.0`
  `docs/receipts/phase4a-testnet-qualification-2026-11-30/` and `CHANGELOG.md`, 2026-11-30)
- [verified] [c-d97e3526] `merchant-league` `v0.5.0` (`8f01cd8d`, PR `#147`) resolved `143` items across `25` dogfood swarm waves
  with `0` open findings and passed GitHub Actions CI run `47137584491` (`audit` clean, `check` green at `>= 92%` line
  coverage across `998` workspace tests + `17` doc-tests, `codecov/patch` `90.85%`, and re-fetched `v0.5.0.tar.gz`
  `RESULT CLEAN` + `HOMEPATH CLEAN`). (via: `mcp-tool-shop-org/merchant-league` release `v0.5.0`, 2026-12-03)

## Sources

- [rig] https://github.com/mcp-tool-shop-org/merchant-league/releases/tag/v0.4.0 — Phase 4 live public XRPL Testnet qualification drills, `league-steward` daemon, and Linux VPS + Caddy 2 pack (2026-11-30).
- [rig] https://github.com/mcp-tool-shop-org/merchant-league/releases/tag/v0.5.0 — 25-wave dogfood hardening, Steward `reconcile`/`cleanup --dry-run`, Eval `seed-block --init-turn0`/`report`, and TUI/Relay features (`8f01cd8d`, 2026-12-03).
- [rig] https://github.com/mcp-tool-shop-org/merchant-league/pull/147 — CI run `47137584491`, Codecov `90.85%` patch coverage, and full PR diff (2026-12-03).

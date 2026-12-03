---
title: "Qualifying a slow-turn game daemon live on public XRPL Testnet"
description: "Four live Testnet drills (24-turn season, 3x OS kill WAL recovery, 92 s Phoenix wipe rehydration) and a 25-wave hardening release on merchant-league v0.4.0–v0.5.0."
date: 2026-12-03
status: confirmed
shelf: not yet (XRPL game-mode readouts queued)
---

## The question

Seed 71 audited what could break when moving `mcp-tool-shop-org/merchant-league` off stand-alone Docker `xrpld 3.4.1` onto the live public XRP Ledger Testnet (`network_id = 1`, `rippled 3.5.0-rc6`), and caught a boot-time trap inside the report itself (retired core features `Checks`, `TicketBatch`, and `Clawback` report `enabled: false` on live `feature` RPC). Does the hardened `league-steward` daemon survive a real 24-turn remote season, repeated hard process kills, and a live ledger wipe with zero replay divergence?

## What we found

- **All four live public XRPL Testnet qualification drills passed (`v0.4.0`):**
  - **Drill 0 & Drill A (full 24-turn 4-seat remote season):** `24/24` turns settled live across `36` `BatchV1_1` batches (`188` inner legs) with multi-endpoint RPC failover, `1.25×` level-ratio fee scaling, `LastLedgerSequence = A + 6`, and live 4-relay BLS12-381 `drand quicknet` `[L_last..=L_anchor]` anchoring — producing `Authenticated` offline replay with **`0` milli-unit parity divergence**.
  - **Drill B (`3×` real OS kill crash recovery):** single-writer `rusqlite 0.43.0` SQLite WAL (`synchronous = FULL`, `foreign_keys = ON`) + validated XRPL `close_time_unix` turn clocks + 5-step startup reconciler survived `3×` hard kills with **`0` double-executions**, **`0` timer resets**, `409` watermark replay refusal, and `wal_checkpoint(TRUNCATE) busy = 0`.
  - **Drill C (live wipe + 3-Wave Phoenix rehydration):** simulated `actNotFound` + `LedgerRewind` recovered across `15` batches / `105` inner legs in **`92.08 s`** (with per-seat Wave 3A outer-signing fitting Wave 3A into one consensus ledger), **`0` divergence**, and **`0` `AccountDelete`** calls (preserving recyclable seat accounts).
- **25-wave dogfood hardening & operator tooling (`v0.5.0`, `8f01cd8d`):**
  - Resolved `143` items (`134` Stages A–D findings + `9` features, `0` open, `0` `vendor/` edits), adding `league-steward reconcile [--apply]`, `league-steward cleanup --dry-run` with live `ReserveParams` calibration and 64-page IOU pagination, pooled `ureq::Agent` reuse, `league-eval seed-block --init-turn0`, joined `league-eval report --seed-block`, and an accessible `#![no_std]` `?`/`F1` in-TUI help modal.
  - CI run `47137584491` cleared `998` workspace tests + `17` compile-fail doc-tests, `thumbv7em-none-eabi` `#![no_std]`, `202` planted guard cases, `cargo llvm-cov >= 92%` line coverage, `90.85%` Codecov patch coverage, and `cargo audit --deny warnings` (after bumping yanked `pin-project-lite 0.2.17 -> 0.2.19`).

## Caveats

- **Testnet only, source-only prototype:** all 13 workspace crates remain `publish = false` with no Mainnet path and no real money.
- **Live human VPS Playtest 1 still ahead:** Drills `0`–`C` proved public Testnet settlement, crash recovery, and wipe recovery; multi-day human + AI VPS playtesting behind Caddy 2 Auto-TLS comes next.

## Receipts

`mcp-tool-shop-org/rnd`:
- `entries/2026/2026-11-29-merchant-league-phase-4-public-xrpl-testnet-and-hardening-seed.md`
- `entries/2026/2026-12-03-merchant-league-v0-4-0-to-v0-5-0-live-testnet-qualification.md`

`mcp-tool-shop-org/merchant-league`:
- `v0.4.0` (`docs/receipts/phase4a-testnet-qualification-2026-11-30/`), `v0.5.0` (`8f01cd8d`, PR `#147`, CI run `47137584491`).

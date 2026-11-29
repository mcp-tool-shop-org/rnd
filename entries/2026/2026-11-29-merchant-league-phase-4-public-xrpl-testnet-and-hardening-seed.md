---
id: 2026-11-29-merchant-league-phase-4-public-xrpl-testnet-and-hardening-seed
title: "merchant-league Phase 4: public XRPL Testnet, drand quicknet, and hardening architecture (seed 71)"
date: 2026-11-29
kind: finding
relevance: act
fields: [xrpl, security, game-design]
tags: [merchant-league, xrpl, testnet, drand, rusqlite, hyper, deep-research]
---

## Summary

Deep Research seed 71 (2026-11-29) audited the move of `mcp-tool-shop-org/merchant-league` (`v0.3.0`,
[[2026-11-29-merchant-league-v0-3-0-game-mode-phases-0-3-and-eval-gaps-clos]]) from stand-alone `xrpld 3.4.1` and
loopback HTTP to public XRPL Testnet and an internet-facing Playtest 1 deployment. Direct primary checks against live
public Testnet (`s.altnet.rippletest.net:51234` running `xrpld 3.5.0-rc6`, `clio.altnet.rippletest.net:51234` running
`clio 2.8.0`), live League of Entropy `drand quicknet` relays, `crates.io`, `rustsec/advisory-db`, and `v0.3.0` source
code confirmed six load-bearing Phase 4 blockers while catching three errors inside the research report itself (most
importantly, retired core features `Checks`, `TicketBatch`, and `Clawback` report `enabled: false` in live `feature`
RPC and must not be asserted `enabled: true` on boot). Three Phase 4 architecture choices were locked following the
audit: reuse already-locked `hyper 1.12.0` behind Caddy 2 Auto-TLS on a dedicated Linux VPS, and persist coordinator
state in single-writer SQLite WAL via `rusqlite 0.43.0` (`bundled`, `RUSTSEC-2026-0459` clean).

## Key points

- **Live public XRPL Testnet checks (`2026-11-29`) and boot-guard correction.**
  - `s.altnet.rippletest.net:51234` runs `xrpld 3.5.0-rc6` (`network_id = 1`, `reserve_base_xrp = 1`,
    `reserve_inc_xrp = 0.2`, `close_time_resolution = 10`, `close_flags = 0`, `drops.base_fee = "10"`,
    `drops.open_ledger_fee = "10"`, `drops.median_fee = "5000"`, `levels.reference_level = "256"`). Within roughly three
    days of a Testnet reset, `s.altnet` already pruned ledgers `1..16110` (`complete_ledgers = 16111-98793`), while
    `clio.altnet` (`clio 2.8.0`) held `7-98793`. Steward therefore must pin validated outer/inner `tx` + `meta` +
    `ledger` headers at sweep time rather than querying public history later in a 14-day season.
  - **Boot trap caught in seed 71:** live `feature` RPC reports `enabled: true, supported: true` for the eight active
    amendments (`BatchV1_1`, `fixBatchV1_2`, `PermissionDelegationV1_1`, `fixCleanup3_4_0`, `TokenEscrow`,
    `PermissionedDomains`, `Credentials`, `PriceOracle`) and `enabled: false, supported: true` for retired core
    features (`Checks`, `TicketBatch`, `Clawback`). Boot checks must assert only the eight active amendments.
  - **Four live `v0.3.0` code blockers confirmed:**
    1. `codec.rs` unconditionally sets `"NetworkID": 21337` on outer and inner txs; public Testnet (`network_id = 1`)
       rejects `NetworkID` with `telNETWORK_ID_MAKES_TX_NON_CANONICAL`, so `NetworkID` must be omitted whenever
       `network_id <= 1024`.
    2. `queue_raw_json_tx` and `queue_batch_all_or_nothing` fail on `terQUEUED`; public Testnet must poll `tx(H)` to
       validation or `validated_ledger > LastLedgerSequence` (with continuous `complete_ledgers` coverage over
       `[A..LLS]`) using `TicketSequence` (`Sequence: 0`) on outer and inner `BatchV1_1` legs and `LLS = A + 6`.
    3. `open_ledger_unit_fee_drops` lacks level-ratio scaling (`ceil(BaseDrops * max(L_open, L_min) * 6 / (L_ref * 5))`),
       `CapDrops = 50 * BaseDrops`, DER `Fulfillment` sizing for `EscrowFinish` (`33 + floor(B / 16)` base units), and
       `Batch` fee summation (`(n_extra + 2) * d_base + sum(BaseDrops(inner_i))`), and must never read `median_fee`.
    4. `drand_quicknet_round_for_close` in `league-seat-types` currently has zero post-commit offset (`floor((close - GENESIS) / 3) + 1`),
       leaving a multi-second lookahead window under `close_time_resolution = 10s` midpoint rounding and
       `sLCF_NoConsensusTime`. Replace with consensus-anchored `L_anchor` (`close_flags & 0x01 == 0`, `>= +15s` at
       `R = 10s`) and pin `L_last..=L_anchor` headers in `.replay.json`.
  - **Between-season account recycling:** because `RequireAuth` sets `lsfLowAuth`/`lsfHighAuth` permanently on
    `RippleState` (blocking `AccountDelete` with `tecHAS_OBLIGATIONS`, alongside the `0.2 XRP` burn and
    `Sequence + 255` wait), post-season cleanup executes three ordered waves (cancel escrows/checks -> delete
    credentials/oracles/domains/delegations -> `Clawback` zero IOU + sweep excess liquid XRP to treasury) and recycles
    seat accounts instead of deleting them.
- **Live `drand quicknet` relay verification.**
  - `api.drand.sh`, `api2.drand.sh`, and `api3.drand.sh` serve `/v2/chains/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/rounds/latest`
    with `{ round, signature }` (omitting `randomness` on the wire). `drand.cloudflare.com` serves
    `/<chain>/public/latest` with `{ round, randomness, signature }` and returns `404` on `/v2/...`. Clients must
    deserialize `{ round, signature }`, derive `SHA256(signature_bytes)` locally, sleep until `t_round + 600 ms`, and
    fail over across `[api.drand.sh (v2), drand.cloudflare.com (v1), api2.drand.sh (v2), api3.drand.sh (v2)]`.
- **Crate, advisory, and licence corrections plus locked Phase 4 architecture.**
  - **`RUSTSEC-2026-0459` (`CVE-2026-119375`, 2026-10-30):** affects `libsqlite3-sys 0.6.0..=0.38.2` and
    `bundled-sqlcipher` (`sqlcipher-src =419.0.6`); patched in `libsqlite3-sys >= 0.39.0`. Phase 4 locks single-writer
    SQLite WAL using `rusqlite 0.43.0` (`MIT`, commit `43326c07`, MSRV `1.89`, `features = ["bundled"]`, never
    `bundled-sqlcipher`) + `libsqlite3-sys 0.40.0` (bundled SQLite public domain); both licence rows (`rusqlite-mit`,
    `sqlite-public-domain`) are recorded in `licences/registry.json`.
  - **`tiny_http 0.12.0` date error caught:** published `2022-10-06` (four years unmaintained), not `2026-10-07` as
    seed 71 claimed. Because `hyper 1.12.0`, `hyper-util 0.1.21`, `http 1.5.0`, `http-body-util 0.1.5`, and
    `tokio 1.54.1` are already locked in `merchant-league/Cargo.lock`, Phase 4a uses `hyper 1.12.0` (HTTP/1.1
    `header_read_timeout` + `64 KiB` body limit + `spawn_blocking` onto `Mutex<StewardCoordinator>`) behind Caddy 2
    Auto-TLS on a dedicated Linux VPS, adding zero new HTTP crates.
  - **Faucet citation error flagged:** seed 71 cited a NEAR faucet page alongside its XRPL `100 XRP` drip claim; exact
    `faucet.altnet.rippletest.net/accounts` drip size and `429` cooldown remain unverified until the first Phase 4a
    treasury warm-up probe.

## Studio relevance

`act`: directly governs `merchant-league` Phase 4a (Cards `4a.1`–`4a.5`, public XRPL Testnet qualification and HTTP /
durability hardening) and Phase 4b (Playtest 1 ops UX and 4-table Blitz/Async qualification).

## Claims

- [verified] [c-a5284adf] On `2026-11-29`, `s.altnet.rippletest.net:51234` runs `xrpld 3.5.0-rc6` (`network_id = 1`,
  `close_time_resolution = 10`, `drops.base_fee = "10"`, `drops.open_ledger_fee = "10"`, `drops.median_fee = "5000"`,
  `complete_ledgers = 16111-98793`) and reports `enabled: true` for `BatchV1_1`, `fixBatchV1_2`,
  `PermissionDelegationV1_1`, `fixCleanup3_4_0`, `TokenEscrow`, `PermissionedDomains`, `Credentials`, and
  `PriceOracle`, while reporting `enabled: false` for retired core features `Checks`, `TicketBatch`, and `Clawback`.
  (via: live JSON-RPC `server_info`, `fee`, and `feature` calls to `s.altnet.rippletest.net:51234` and
  `clio.altnet.rippletest.net:51234`, 2026-11-29)
- [verified] [c-ee1338f1] Live `drand quicknet` relays `api.drand.sh`, `api2.drand.sh`, and `api3.drand.sh` serve v2 round JSON
  containing only `{ round, signature }` (omitting `randomness`), whereas `drand.cloudflare.com` serves v1
  `/<chain>/public/latest` with `{ round, randomness, signature }` and returns HTTP `404` on `/v2/...`. (via: live
  HTTPS probes against all four relays, 2026-11-29)
- [verified] [c-8dc1a99e] `RUSTSEC-2026-0459` (`CVE-2026-119375`, 2026-10-30) affects `libsqlite3-sys 0.6.0..=0.38.2` and
  `bundled-sqlcipher`, and is patched in `libsqlite3-sys >= 0.39.0`; `rusqlite 0.43.0` (`MIT`, MSRV `1.89`) and
  `libsqlite3-sys 0.40.0` (bundled SQLite public domain) are clean and recorded in `licences/registry.json`. (via:
  primary `rustsec/advisory-db`, `crates.io` API, `rusqlite` tag `v0.43.0` `LICENSE`, and `sqlite.org/copyright.html`,
  2026-11-29)
- [verified] [c-a636066a] `tiny_http 0.12.0` was published `2022-10-06` (contradicting seed 71's `2026-10-07` claim), while
  `hyper 1.12.0`, `hyper-util 0.1.21`, `http 1.5.0`, `http-body-util 0.1.5`, `tokio 1.54.1`, `url 2.5.9`, `ureq 3.5.2`,
  `ed25519-dalek 2.2.0`, and `blst 0.3.17` are already locked in `merchant-league` `v0.3.0` `Cargo.lock`. (via:
  `crates.io` API and `merchant-league` `eb17f253` `Cargo.lock`, 2026-11-29)
- [unverified] [c-334b382e] The exact XRP drip size (`100 XRP` vs `1,000 XRP`) and HTTP `429` cooldown window on
  `https://faucet.altnet.rippletest.net/accounts` were not confirmed by a primary XRPL source in seed 71 (the report
  cited a NEAR faucet URL) and must be measured on the first Phase 4a treasury warm-up probe.

## Sources

- [primary] https://s.altnet.rippletest.net:51234/ — live public XRPL Testnet `xrpld 3.5.0-rc6` JSON-RPC (`server_info`, `fee`, `feature`, `ledger`; queried 2026-11-29).
- [primary] https://clio.altnet.rippletest.net:51234/ — live public XRPL Testnet `clio 2.8.0` JSON-RPC (`server_info`; queried 2026-11-29).
- [primary] https://api.drand.sh/v2/chains/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/rounds/latest — live League of Entropy `drand quicknet` v2 relay response (queried 2026-11-29).
- [primary] https://drand.cloudflare.com/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/latest — live Cloudflare `drand quicknet` v1 relay response (queried 2026-11-29).
- [primary] https://raw.githubusercontent.com/rustsec/advisory-db/main/crates/libsqlite3-sys/RUSTSEC-2026-0459.md — `RUSTSEC-2026-0459` / `CVE-2026-119375` advisory (2026-10-30).
- [primary] https://raw.githubusercontent.com/rusqlite/rusqlite/43326c07c018323d9c0ed0b7cd68c35f5b9a3c28/LICENSE — `rusqlite 0.43.0` MIT licence text.
- [primary] https://www.sqlite.org/copyright.html — SQLite public-domain dedication.
- [primary] https://crates.io/api/v1/crates/tiny_http — `tiny_http 0.12.0` crate metadata confirming `2022-10-06` publish date.
- [aggregator] https://share.gemini.google/7otndG0YaUoW — Gemini Deep Research seed 71 report (archived and audited against primary checks, 2026-11-29).

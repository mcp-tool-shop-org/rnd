---
id: 2026-12-25-facet-v0123-15wave-dogfood-swarm-and-pipeline-stack-audit
title: "Facet v0.12.3: 15-Wave Dogfood Swarm (121 Fixed, 1,573 Tests), Portable PIPELINE_STACK.json Provenance Auditor, Upstream Rig-Deformation Preflight, and Immutable Release Binary Alignment"
date: 2026-12-25
kind: finding
relevance: act
fields: [3d-graphics, character-rigging, geometry-processing, licensing, release-engineering, software-testing]
tags: [facet, charter-worlds, dogfood-swarm, pipeline-stack, spdx, rig-preflight, immutable-releases, mcp]
---

## Summary

`mcp-tool-shop-org/facet` completed a 15-wave dogfood swarm (`swarm-1798158556-441f`, `121` findings fixed, `0` open) and Phase 10 Full Treatment, shipping **`v0.12.3`** (`fd7b708b311be6be6676574dfedd743dbb8a5666`, PRs `#38` and `#39`, Release run `51748610727`) across **PyPI** (`facet-mcp==0.12.3`), **npm** (`@mcptoolshop/facet@0.12.3`), the **Official MCP Registry** (`0.12.3`), **GitHub Pages + Pagefind** (`HTTP 200`), and **Cosign-signed immutable GitHub Release binaries** (`10` assets, `isDraft: false`, `2026-12-25T07:44:10Z`). The release institutionalizes the Sprint 90 `FACET-DOGFOOD-01..07` catches as portable, CI-enforced manifests and upstream preflight gates backed by `1,573` total (`1,516` hermetic) tests.

### 1. Portable `PIPELINE_STACK.json` & Live Environment Drift Auditor (`tools/pipeline_stack_audit.py`)

- **Committed Provenance Manifest (`PIPELINE_STACK.json`, `schema_version: 1.0.0`):** Pins `5` commercial-clean Hugging Face checkpoints with 64-hex SHA-256 digests and 40-hex commit revisions (`ZhengPeng7/BiRefNet` MIT `9ab37426...`, `microsoft/TRELLIS.2-4B` MIT `af44b45f...`, `VAST-AI/UniRig` MIT with `gpl3-subtree:michelangelo` isolated `os_subprocess_only`, `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` Apache-2.0, `Wan-AI/Wan2.2-TI2V-5B-Diffusers` Apache-2.0), explicitly quarantines `1` non-commercial checkpoint (`briaai/RMBG-2.0`, `CC-BY-NC-4.0`, `status: blocked`), tracks `8` research repositories (`facet` `in_process`; `armature`, `trellis2`, `pixal3d`, `unirig`, `gem_x` `os_subprocess_only`; `skintokens_candidate` `eval_candidate`; `sleap_blocked` `blocked`), tracks `6` runtime toolchains (`python`, `blender-lts`, `open3d`, `comfyui`, `uv`, `node`), and codifies `FACET-DOGFOOD-01..07` with separate code-vs-weights SPDX auditing (`require_separate_code_and_weights_audit: true`, `gpl_isolation_mode: os_subprocess_only`).
- **Automated Drift & License Refusal (`tools/pipeline_stack_audit.py`, `809` lines):** `validate_manifest` (`L211`), `_is_non_commercial_or_denied` (`L168`), `_has_gpl_marker` (`L177`), `--check-env` (`L725`), and `--strict-env` (`L732`) detect version/revision drift and license violations across the live workstation and CI, halting with structured exit-4 JSON ANDON output (`_AndonExit`, `L90`) and backed by Atheris fuzzing selector 5 (`fuzz/fuzz_facet.py`).

### 2. Upstream Zero-Clip Rig Deformation Preflight & Self-Check CLI Contracts

- **Upstream Deformation Gate (`tools/charter_preflight.py`, `2,880` lines):** `_check_rig_deformation` (`L2169`, exposed as `--check-rig-deformation` at `L2768` with `--max-pivot-dist`, `--max-dc-weight-diff`, and `--max-lbs-stretch`) audits world-space joint-pivot containment, back-to-back Dual-Contouring double-wall skin-weight agreement, rigid metallic armor plate weight coherence, and synthetic `45 deg` hinge-bend LBS triangle-edge stretch before assets ever reach downstream `armature` animation. Paired with automatic `"rigid_armor_weights"` stage stamping in `asset.extras.facet_stages`.
- **Self-Check & 5-Site Version Parity:** `facet-mcp` and `facet-measure` expose deterministic `--version` and `--self-check [--json]` probes across `pyproject.toml`, `package.json`, `bin/facet.js`, `server.json`, and `tools/record_mcp.py`, gated by `tests/test_t27_packaging_shape.py`.

### 3. Immutable GitHub Release Operational Lesson (`v0.12.2 -> v0.12.3`)

- Creating a manual GitHub Release stub ahead of `release.yml` on an org repository with GitHub Immutable Releases enabled locked `tag_name: v0.12.2` with `HTTP 422: tag_name was used by an immutable release`, blocking `release.yml` from un-drafting the Cosign-signed `linux-x64` / `win-x64` launcher binaries even after PyPI, npm, and the Official MCP Registry succeeded.
- Advancing all five synchronized version declarations to `0.12.3` (PR `#39`) and triggering `release.yml` via a pure annotated tag push (`v0.12.3`) aligned `@mcptoolshop/facet@0.12.3` (`npx`), `facet-mcp==0.12.3`, the Official MCP Registry, GitHub Pages, and all `10` immutable GitHub Release assets 1:1.

## Key points

- **`PIPELINE_STACK.json` + `tools/pipeline_stack_audit.py --check-env` turns license and checkpoint provenance into a fail-closed exit-4 ANDON CI gate:** Pinning 5 commercial-clean HF checkpoints by 64-hex SHA-256 + 40-hex commit revision while quarantining `briaai/RMBG-2.0` and `talmolab/sleap` prevents silent non-commercial or GPL-3.0 drift.
- **Rig-deformation auditing (`--check-rig-deformation`) now catches pivot escape, hollow DC double-wall weight mismatch, and `45 deg` LBS stretch upstream in `facet` before animation starts.**
- **Never pre-create manual GitHub Release stubs on Immutable Releases repos:** Pure tag-push automation (`v0.12.3`) is mandatory so Cosign-signed binary uploads and `npx` wrappers stay aligned.

## Studio relevance

`act`: Treat `facet v0.12.3`'s `PIPELINE_STACK.json` + `--check-env` + `--check-rig-deformation` + pure tag-push immutable release flow as the baseline template for Campaign 2 (`mcp-tool-shop-org/armature` `v0.11.0` dogfood swarm). `mcptoolshop-rnd` publish cadence is freshly current (`v1.4.0.0.3` published `2026-12-25T00:53:52Z`, `< 1` day old); batch `v1.4.0.0.4` once Campaign 2 `armature` ships.

## Claims

- [verified] [c-f1231] Completing the 15-wave dogfood swarm (`swarm-1798158556-441f`, `121` findings fixed, `0` open, `1,573` total / `1,516` hermetic tests) shipped `mcp-tool-shop-org/facet` `v0.12.3` (`fd7b708b311be6be6676574dfedd743dbb8a5666`, Release run `51748610727`) live across PyPI (`facet-mcp==0.12.3`), npm (`@mcptoolshop/facet@0.12.3`), Official MCP Registry (`0.12.3`), GitHub Pages (`HTTP 200`), and a sealed immutable GitHub Release (`10` Cosign-signed assets, `isDraft: false`). (via: live PyPI, npm, GitHub Release `v0.12.3`, Release run `51748610727`, and `facet` `fd7b708`, 2026-12-25)
- [verified] [c-f1232] `facet v0.12.3` ships a portable `PIPELINE_STACK.json` (`5` commercial-clean HF SHA-256 + revision pins, `1` quarantined `briaai/RMBG-2.0` block, `8` research repos, `6` toolchains, `FACET-DOGFOOD-01..07`) audited by `tools/pipeline_stack_audit.py --check-env` (`L211`, `L725`, `L732`, exit-4 ANDON) and upstream zero-clip rig preflight `tools/charter_preflight.py --check-rig-deformation` (`L2169`, `L2768`). (via: `facet` `fd7b708` `PIPELINE_STACK.json`, `tools/pipeline_stack_audit.py`, and `tools/charter_preflight.py`, 2026-12-25)
- [verified] [c-f1233] Pre-creating a manual GitHub Release stub for `v0.12.2` triggered GitHub Immutable Releases `HTTP 422` (`tag_name was used by an immutable release`), blocking `release.yml` from publishing binary assets; advancing all 5 synchronized version sites to `v0.12.3` via pure tag-push automation restored 1:1 `npx`/PyPI/Registry/binary parity. (via: `facet` `fd7b708` `CHANGELOG.md` and Release run `51748610727`, 2026-12-25)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/facet/releases/tag/v0.12.3 — Sealed immutable GitHub Release `v0.12.3` (`10` Cosign-signed assets, `fd7b708b311be6be6676574dfedd743dbb8a5666`, `2026-12-25T07:44:10Z`).
- [primary] https://github.com/mcp-tool-shop-org/facet/actions/runs/51748610727 — Passing `Release` workflow run publishing PyPI, npm, Official MCP Registry, and immutable GitHub Release assets for `v0.12.3`.
- [primary] https://pypi.org/project/facet-mcp/0.12.3/ — Live PyPI distribution `facet-mcp==0.12.3`.
- [primary] https://www.npmjs.com/package/@mcptoolshop/facet — Live npm launcher wrapper `@mcptoolshop/facet@0.12.3`.
- [primary] https://mcp-tool-shop-org.github.io/facet/ — Live GitHub Pages + Pagefind handbook site (`HTTP 200`).
- [primary] https://github.com/mcp-tool-shop-org/rnd-data — Public telemetry archive storing sanitized `facet--v0-12-3-swarm-and-release-20261225` receipt run.

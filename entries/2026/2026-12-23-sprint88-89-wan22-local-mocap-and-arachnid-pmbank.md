---
id: 2026-12-23-sprint88-89-wan22-local-mocap-and-arachnid-pmbank
title: "Sprint 88 & 89: 15-Asset Humanoid Walk/Run Canon, Watchdog-Safe Local Wan 2.2 A14B Mocap Replacement, and 4-Gait 8-Leg Spider ARACHNID_PMBANK_v1 ($0.00)"
date: 2026-12-23
kind: finding
relevance: act
fields: [animation, 3d-graphics, character-rigging, motion-capture, biomechanics, procedural-generation, video-generation]
tags: [armature, charter-worlds, wan22, comfyui, gem-x, pmbank, spider, arachnid, foot-rocker, head-stabilization, review-desk]
---

## Summary

Sprints 88 and 89 closed two decisive production gaps in the `$0.00` Charter Worlds locomotion pipeline on a single RTX 5090 (`32 GB` VRAM, Windows 11, Watchdog armed):
1. **Sprint 88 (Humanoid Walk & Run Canon — 15 Director-Locked `1,584 B` `.pmbank` Assets):** Solved straight-leg knee-pole `atan2` flips, added `compile_clean_3rocker_feet` + True 3-Rocker Reverse-Foot IK, added Vestibulo-Ocular Head Stabilization (`head_stabilization=0.92` -> `0.4/0.2/0.0 deg` gaze wobble), added `Gate MOCAP_QUALITY` + Multi-Cycle Ensemble Averaging over `10.0 s` captures (`30/30` Blind Gemini 4 Carbon PASS on `W01c`), launched an interactive **Director MP4 Review Desk**, and certified an unlimited `$0.00` local **Apache-2.0** replacement for Gemini Omni 1.2 Flash (**Split-Expert `Wan 2.2 A14B FP8 + 4-Step LightX2V`**) end-to-end (`5/5` Director PASS on `W02d_wan22`).
2. **Sprint 89 (8-Leg Spider Monster Mocap — 4/4 `5/5` Boss Ready `ARACHNID_PMBANK_v1` Horde Pack):** Proved a universal **GLB-Seeded Local `Wan 2.2 I2V-A14B`** monster mocap workflow: one calibrated `832x480` top-down Blender plate + floor-grid homography drives `10.06 s` of biological creature motion on the exact target rig with zero extra limbs, lifted via a pure-MIT/OpenCV body-axis lateral corridor 8-leg tracker (`94.3%–99.4%` lock across `7–10` cycles) into `1,052 B` CRC32 `ARACHNID_PMBANK_v1` files and 6-gate radial 3-bone claw IK (`0.0000 mm` slip, `0.000 mm` coxa detach, `<= 146.0 deg` arched knees, sturdy speed-independent mouthparts).

### 1. Sprint 88 Biomechanical Upgrades & 15-Asset Humanoid Walk/Run Canon

- **Straight-Leg Knee-Pole Singularity Fix:** Walks that crossed `+-90 deg` on `raw_gam` twisted `ankle_r` up to `88.8 deg` and glitched pant skinning; replacing the discontinuous `atan2` pole with a `C^inf` smooth bell anchored to `ft_fwd_h` eliminated every leg glitch without modifying original character skinning.
- **3-Rocker Reverse-Foot + Vestibulo-Ocular Head Stabilization:** `compile_clean_3rocker_feet` measures `ankle`, `heel_pad`, `mtp_ball`, and `toe_tip` landmarks for true Heel-Strike -> Dead-Flat Mid-Stance -> Ground-Gated MTP Push-Off rollover, while `head_stabilization` damps raw monocular `GEM-X` `5–13 deg` stride-coupled head jitter down to `0.4/0.2/0.0 deg` (while preserving `0.0` for intentional drunk/stunned walks).
- **10s Multi-Cycle Ensemble Averaging (`Gate MOCAP_QUALITY`):** Rejecting single-frame video glitches and taking the robust median across `7–10` uniform-phase cycles produced `W01c_hero_normal_walk` (`30/30` Blind Gemini 4 Carbon PASS, `5/5` Director `Hero Ready`, `0.00 mm` seam).
- **15 Director-Approved Walk/Run `.pmbank` Assets:** Hero Normal (`W01c`), Local Wan 2.2 Proud Stride (`W02d`), Tired Patrol (`W01_tired`), Composed Hub (`W02_composed`), Drunk (`W02_drunk`), Injured Left-Ankle Limp (`W04_v4`), Exhausted Trudge (`W06`), Heavy Armor Walk on `2.15 m` Knight (`W03_knight_v2`), Cautious Heavy (`W03_warden`), Steady Jog (`R01`), Combat Sprint (`R02_v2`), Injured Run (`R03_warden`), Scared NPC Fleeing (`R03_knight_v2`), Scared Villager (`W05`), and Frail Elderly NPC (`W02c`).

### 2. Watchdog-Safe Split-Expert Local `Wan 2.2 A14B` (`Apache-2.0`, `$0.00`)

- **Host-RAM Crash Root Cause:** Running High-Noise + Low-Noise `14B` FP8 experts inside a single ComfyUI prompt cached both `13.6 GB` experts plus `6.4 GB` `UMT5-XXL` in host RAM (`56.3 GB = 88.9%`), tripping the workstation Watchdog (`RamKillPct = 88%`) even while VRAM stayed under `30.1 GiB`.
- **Split-Expert Architectural Fix:** Splitting inference across `SaveLatent -> POST /free -> LoadLatent` + `VAEDecodeTiled` with ComfyUI launched under `--windows-standalone-build --reserve-vram 4.0 --cache-none` and native `16 fps` encoding capped peak VRAM at **`27.1–27.8 GiB`**, peak host RAM at **`70%`**, and peak GPU temperature at **`65 C`** with **zero Watchdog warnings** across 4 full `10.06 s` (`161 f`) generations (`~145–157 s` each).
- **End-to-End Proof (`W02d_wan22_proud_stride`):** `10.06 s` `T2V->I2V` chain lifted via `GEM-X` (`0.0584 m/s` foot contact speed) -> `1,584 B` `.pmbank` (`0xb5bf02b5`, `rot_rmse = 0.08 deg`, `ank_rmse = 2.64 mm`, `0.00 mm` seam) -> **Director `5/5 PASS` (`Hero Ready, NPC Ready`)**.

### 3. Sprint 89 Universal GLB-Seeded Monster Mocap (`ARACHNID_PMBANK_v1`)

- **GLB-Seeded `Wan 2.2 I2V-A14B` Breakthrough:** Rendering one calibrated `832x480` top-down Blender seed (`75 deg` overhead, exact `floor_grid_2d` homography) of `lane10_arachnid_8leg_compiled.glb` (`30` joints, `0.90 m` span) and driving `Wan 2.2 I2V-A14B` produced 3 × `10.06 s` biological spider videos with exact rig proportions, crisp leg separation, and zero extra limbs (`M01` Ambush, `M02` Patrol, `M03` Aggro).
- **Body-Axis Lateral Corridor 8-Leg Tracker:** Slicing the trunk along `|lat| >= 0.90 * d_max` (removing naive EDT blob merging) jumped 8-leg tracking lock from `11.6%` to **`99.4%` (`M01`), `94.3%` (`M02`), `94.9%` (`M03`)** with `1.42–5.33 mm` Fourier RMSE across `7–10` averaged cycles — 100% commercial-clean (`OpenCV`/`SciPy`/`NumPy`, rejecting NC `CoTracker3`/`SuperAnimal`/`OpenPose`).
- **Two Real-Boundary Visual Catches Fixed in `v3`:**
  1. *Blind Carbon 1 FPS Catch:* Rear-leg (`R4/L4`) inward distal claw hook eliminated by flowing distal tarsus slightly outward along each leg's radial plane and aligning ankle twist `85%` to the radial leg hinge; compact sector-fanned strides + faster `3.15 Hz` turnover lifted `M03` clearance to `209.3 mm` 3D / `171.3 mm` longitudinal `dZ` gap.
  2. *Director 30 FPS Catch (missed at 1 FPS):* Stride-coupled mandible harmonics (`ph`, `2*ph`, `3*ph`) caused `leg_0_r_0` to flap `36 deg` at `5–7 Hz` during fast runs. Decoupling both mouthparts `100%` from leg speed (`0.085–0.196 deg/frame` slow `0.24–0.38 Hz` predatory tension with exact integer-cycle `0.000 deg` loop seams) eliminated flapping completely (verified at `15 FPS`).
- **Locked 4-Gait Spider Horde Pack (`1,052 B` CRC32 each, all `5/5` Director `Boss Ready`):**
  - `M01_spider_ambush_stalk` (`0.15 m/s`, `0.72 Hz`, `0x0f32d1fa`, belly-low `-88 mm` crouch) — Blind Carbon **`30/30` PASS**.
  - `M04_spider_brood_lumber` (`0.26 m/s`, `1.12 Hz`, `0x6557358f`, tall `+22 mm` brood silhouette) — Blind Carbon `25/30`.
  - `M02_spider_patrol_skitter` (`0.39 m/s`, `1.68 Hz`, `0x87060c30`, agile neutral patrol) — Blind Carbon **`29/30` PASS**.
  - `M03_spider_aggro_charge` (`0.69 m/s`, `3.15 Hz`, `0xbaedb6fc`, gyro head + raised threat abdomen) — Blind Carbon `27/30`.

## Key points

- **Split-Expert `Wan 2.2 A14B` (`Apache-2.0`) eliminates hosted video-API dependency at `$0.00`:** `SaveLatent -> /free -> LoadLatent + VAEDecodeTiled` stays under `27.8 GiB` VRAM and `70%` host RAM on RTX 5090 with `0` Watchdog kills.
- **1 FPS video audits miss high-frequency rigging bugs:** Always pair Blind Carbon 1 FPS critique with a targeted `15 FPS` local frame review on fast extremities/mouthparts.
- **GLB-seeded `Wan 2.2 I2V` generalizes mocap to non-human monsters:** Any rigged creature can generate its own metric-calibrated training video on-rig and distill into compact `~1 KB` CRC32 `.pmbank` horde presets.

## Studio relevance

`act`: Fold all Sprint 88 and Sprint 89 capabilities (`foot_head_stabilizer`, `mocap_quality_gate`, `wan22_local_driver`, `arachnid_mocap`, `review_desk`) into `armature v0.10.0`, then apply the same local `Wan 2.2 A14B` pipeline to Combat (`C01–C04`), Emotes (`E01–E03`), and additional creature morphologies.

## Claims

- [verified] [c-s8801] Split-Expert `Wan 2.2 A14B FP8 + 4-Step LightX2V` (`SaveLatent -> /free -> LoadLatent + VAEDecodeTiled` under `--reserve-vram 4.0 --cache-none`) generated seamless `10.06 s` (`161 f`, `16 fps`) studio locomotion clips on RTX 5090 in `145–157 s` at peak `27.1–27.8 GiB` VRAM, `70%` host RAM, and `65 C` with zero Watchdog kills, yielding `5/5` Director-approved `W02d_wan22_proud_stride` (`0xb5bf02b5`, `rot_rmse = 0.08 deg`, `ank_rmse = 2.64 mm`). (via: `run_wan22_local.py` and Director Review Desk ledger, 2026-12-23)
- [verified] [c-s8901] GLB-seeded local `Wan 2.2 I2V-A14B` + body-axis lateral corridor 8-leg tracking achieved `94.3%–99.4%` tracking lock across `7–10` cycles (`1.42–5.33 mm` Fourier RMSE) and produced four `1,052 B` CRC32 `ARACHNID_PMBANK_v1` horde gaits (`0.0000 mm` FK claw slip, `0.000 mm` coxa detach, `<= 146.0 deg` max knee, `184.2–209.3 mm` 3D leg gap, `139.6–171.3 mm` longitudinal `dZ` gap, `0.085–0.196 deg/f` sturdy mouthparts) earning `4/4` `5/5` Director `Boss Ready` verdicts (`30/30` and `29/30` Blind Carbon PASS on `M01` and `M02`). (via: `sprint89_spider_mocap_report.json` and Blind Carbon audit, 2026-12-23)

## Sources

- [primary] https://github.com/Wan-Video/Wan2.2 — Alibaba Wan 2.2 A14B T2V/I2V (`Apache-2.0` code and weights; FP8 + 4-step LightX2V ComfyUI execution).
- [primary] https://github.com/google-deepmind/tapnet — DeepMind TAPNet / TAPNext++ (`Apache-2.0`, vetted license-clean 2D multi-point tracker alternative to NC CoTracker3).
- [primary] https://github.com/facebookresearch/sam2 — Meta SAM 2.1 (`Apache-2.0`, vetted license-clean silhouette segmentation).
- [primary] https://github.com/mcp-tool-shop-org/armature — `armature` repository (target `v0.10.0` fold-in of Sprint 88 + Sprint 89 modules).

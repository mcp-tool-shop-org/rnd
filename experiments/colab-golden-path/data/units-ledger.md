# Colab units ledger: Stage 1 pilot budget

Budget: **200 units tonight** for the Publisher and R&D together (Mike, 2026-10-17: raised from 50 to 100 for a baseline night, to 150 at 19:45Z, then to 200 late in the night, given to R&D under his standing word that the budget can rise as needed). A typical day runs 25–70 units. If a window would take
the running total past 100, it doesn't start; it waits for Mike. RunPod is separate, and its top-ups are Mike's.

| Window | What | Start balance | End balance | Spent | Running total / 100 |
|---|---|---|---|---|---|
| 4 | Muse pins (A100), cap 8 | 1201.15 | 1199.76 | 1.39 | 1.39 |
| 5 | 5 conversions + Bolt fetch, smoke at ctx 32768 (A100), cap 12 | 1199.76 | 1192.18 | 7.58 | 8.97 |
| 6 | H100 (R1, Gemma, Qwen3.6): not assigned (Service Unavailable), twice | 1192.18 | 1192.18 | 0 | 8.97 |
| 7 | critic-control (A100), cap 14: both critics reproduced their pins, then stopped at the fit check (log buffered, no offload line read) | 1192.18 | 1189.18 | 3.00 | 11.97 |
| 8 + 7b | ran side by side from 1189.18: 8 = q6k, cut off by the shared cap watcher mid-Gemma (partial log only); 7b = critic-control, both critics pass R&D's bar | 1189.18 | 1178.14 | 11.04 (8 ≈ 3.8, 7b ≈ 7.2) | 23.01 |
| 9 | q6k alone (A100), cap 8: Qwen3.6, Gemma and R1-Distill Q6_K pinned and fit; Qwen3.6's reproduced window 8's | 1178.14 | 1171.51 | 6.63 | 29.64 |

Plan (R&D's split):
- window 5: the conversions and smoke serves, cap 12;
- the pilot's 8 arms: from what's left;
- about 5 held in reserve for a rerun;
- left over after the tasks: Mike's OK (2026-10-17) to test and troubleshoot, to get our bearings.

Earlier windows, outside this budget: window 2 spent 2.22 and window 3 spent 1.93.
| 10 | pilot arm 1 (A100): failed at start, PIN_RND_COMMIT not forwarded to the VM | 1171.51 | 1171.07 | 0.44 | 30.08 |
| 10b | pilot arm 1 (A100): Colab dropped the VM mid-download of Muse (~14:15); exec hung until killed | 1171.07 | 1168.81 | 2.26 | 32.34 |
| 10c | pilot arm 1 (A100): both conversions reproduced, then the first wave failed (rnd's package lacks the proxy module) | 1168.81 | 1166.22 | 2.59 | 34.93 |
| 11a | R1-Distill BF16 → Q6_K (A100), cap 6: stopped after the BF16 conversion, before the Q6_K. The cap counted 10.6/hr, both 11a's and 11b's sessions, because they opened together (mistakes #29; fixed in role-set 9402a8e) | 1165.42 | (shared, see below) | ≈ 3.0 (34 min × 5.3) | ≈ 37.9 |
| 11b | Qwen3.6 and Gemma Q8_0 fit at 32768 (A100), cap 7: Qwen3.6 fits (42/42 layers, peak 36022 of 40960 MiB, 89.7 tok/s, reproduces b7c0c8eb); stopped while hashing Gemma's Q8_0, same cap fault | 1165.42 | (shared) | ≈ 3.5 (40 min × 5.3) | ≈ 41.4 |

11a, 11b and 10d overlap; balance 1166.22 at 10d's start, 1155.35 at 16:08 with 10d still running. 11a and 11b are estimated from their own runtimes, then reconciled with the balance when 10d ends.
| 11c | R1-Distill BF16 → Q6_K rerun (A100), cap 6: the exec lost its connection at its first command; nothing ran on the VM, and the hung exec held the session ~35 min until I killed it (mistakes #30) | 1155.35 | (shared) | ≈ 3.2 (36 min × 5.3) | ≈ 44.6 |
| 11d | Gemma Q8_0 fit at 32768 (A100), cap 3.5: fits. 61/61 layers, projected 35070 MiB with 4943 free, 27.8 tok/s, reproduces e357a450, 1 slot × 32768 | 1155.35 | 1149.64 (its own end read) | ≈ 1.6 (18 min × 5.3) | ≈ 46.2 |

Balance 1146.99 at 16:51Z (12a's start), with 10d still running: 54.16 spent from 1201.15 across every window, 10d's part included.
| 10d | pilot arm 1, Qwen3.8 + Muse (A100), cap 14: hit its cap at 17:57 with w0 unfinished (no checkpoint); the rig log stopped receiving the exec's output at 15:46 while the job ran on (server log read at 16:09, dataminer file at 16:38) | 1166.22 | (shared) | 14.03 | ≈ 60.2 |
| 12a | w0 screen, Qwen3.6 + Lightning + Bolt around Muse (A100), cap 17: the exec's output stopped reaching the rig at 17:42 (hashing Lightning); Colab pruned the session at 18:10 (its history: session_terminated, reason pruned). Nothing came back (mistakes #31) | 1146.99 | 1134.18 | 12.81 | ≈ 73.0 |

Balance 1134.18 at 18:11Z with no session open: 66.97 spent from 1201.15 across every window. The per-window rows above sum higher because 11a/11b are estimates; the balance is the measure.
| 12p | watcher preflight (CPU, 0.08/hr), cap 1: mock job silent on the stream for 15 min; job.log followed, 7 BUSY readings, no stall, result fetched; the exec returned before the watcher's next look | 1134.18 | 1134.16 | 0.02 | ≈ 66.99 |
| 12q | watcher preflight (CPU), cap 1: mock job 5 min then hangs; JOB DONE from job.log at 18:57:58, exit fetch 2 s, session stopped | 1134.16 | 1134.15 | 0.01 | ≈ 67.00 |

Budget raised to 150 at 19:45Z (Mike). Balance 1130.49 at 19:44Z: 70.66 spent, 79.34 left of 150, with 12b (Granite, cap 11) in flight.
| 12b | Granite screen (A100), cap 11, from 53cb800 | 1134.15 | (open) | | |
| 12c | W2: Qwen3.6 then Bolt, Muse critic, 4 waves (A100), cap 14, from 53cb800 (eager setup) | ~1128.7 | (open) | | |
| 12d | W3: Lightning then Muse, each critiquing the other, 4 waves (A100), cap 15, from 8b12692 (lazy setup). A critic setup failure now shows only after the writers have run, and a resume then pays only the critic's setup (R&D) | ~1128.7 | (open) | | |
| 12s | v2 stub run (CPU, 0.08/hr), cap 1: refused at start, PIN_RND_COMMIT given as a short sha (my input error; the job's check was right) | 1091.52 | 1091.52 | 0.00 | |
| 12s2 | v2 stub run (CPU): failed before any wave, NameError __file__ (colab exec runs the script in the kernel); fixed in 38e8497 | | | ~0.00 | |
| 12s3 | v2 stub run (CPU) at 38e8497: PASS. STUB header, ok true, 2 arms x write+critique through the proxy (90 calls, 4 wave checkpoints), pilot-out.tar back in 2 s; extract and resume_from refuse stub drafts without PIN_STUB=1 | | | ~0.00 | |
| 12g | critique-only (A100) from 516ccd2, cap 7: hit the cap at 6.74 after 74 min (Muse's setup 15 min; Muse critiques about 29 min per writer). Granite's and Bolt's critiques finished and checkpointed (Granite 7 accepted / 1 rewrite; Bolt 7 accepted); Lightning's and Muse's arms not reached. No pilot-out.tar: the cap stop kills the job before its finally (Argon #1, open). | 1100.18 | 1087.05 (12f open) | ~6.6 | |

Projection error (12g): the critique-only window was projected at about 5 units (55 min) from critic-control's 20 s per item; it took 74 min and its cap. Critic-control items are one-shot; a critique wave runs about 4 critic calls a draft, each with the critic's full thinking (Muse about 86%). Measured: about 29 min per 8 drafts under Muse. Later critique projections use that.

**2026-10-18 (the morning order, step 6).** About 100 units arrived on the account at about 04:15Z (the Colab Pro plan). The study budget stays 200 (Mike's), so spend is counted as rate × runtime, checked against the balance less the top-up.
| 12s5a/b, 12s6a/b | CPU stub rungs (resume + chain), 4 sessions | 1071.67 | 1071.67 | 0.00 | 129.48 |
| cpu-measure | CPU default + high-mem gate reads, 2 sessions of about 20 s | | | ~0.00 | 129.48 |
| 13b | W-B (A100), cap 8.8, role-set c1cf4ae: Muse T02-C-08 rewrite via the card-pin chain, then Lightning's critique (8 accepted); twins for both. Lightning's twin write dropped both slots, and the critique after it was refused (a pin_window defect; ok false). Exec wall 5241 s | 1071.67 | 1163.79 (after the +100) | 7.95 by 1.50 h × 5.3 (7.88 by balance less 100) | 137.43 |

**Night one's open rows closed (2026-10-18, R&D's request).** Own rate (5.3/hr) × each session's time, from the rig's start reading to the job's end, plus the exit fetch and stop. These overlap, so the balance can't split them.
| 12b | Granite screen, cap 11 | 1134.15 | | 10.04 (rate × runtime) | |
| 12c | W2 Qwen3.6 + Bolt, cap 14 | ~1128.7 | | 10.88 (rate × runtime) | |
| 12d | W3 Lightning + Muse, cap 15 | ~1128.7 | | 8.45 (rate × runtime) | |
| 12e | stalled: job.log empty 10 min after the exec started | | | 1.29 (rate × runtime) | |
| 12f | Qwen3.8 + Gemma, w0 + w1 | 1111.70 | | 17.59 (rate × runtime) | |
| 12g | critique-only, cap 7 | 1100.18 | | 6.72 (rate × runtime; the cap read 6.74) | |
| 12h | Lightning + Muse critique each other | 1086.19 | 1071.67 | 8.90 (rate × runtime) | |
Reconciliation: 12b–12h total 63.87 by rate × runtime. Spent before 12b was ≈67.00, so night one comes to ≈130.87, against 129.48 by the balance. The 1.39 difference is within the earlier estimated rows (11a–11c, 12a). The balance (129.48) stays the measure. Each window's folder now holds an outcome.json with its window, card, cap, spent, basis, outcome and why.
| 13e | prebuild Muse (CPU --high-mem, 0.26/hr), cap 1, role-set cc71286: the Q8_0 byte-matched c321320a and was uploaded to the private GGUF repo (commit 71fab4f8). Download 230 s, convert 354 s, hash 101 s, upload ~138 s | 1163.66 | 1163.57 (survival session open too) | 0.07 (0.26/hr × ~14.7 min) | 137.50 |
| 13f | prebuild Qwen3.8 (CPU --high-mem), role-set cc71286: converted to 6beabf07, not the pinned 2ab268e0. The system python's torch is 2.11.0+cpu on the CPU image and +cu130 on the A100 image the pin was made on. Not uploaded; the chain stopped | 1163.57 | 1163.53 | 0.05 (0.26/hr × ~12.7 min) | 137.55 |
| 13g | prebuild Gemma 4 (CPU --high-mem), role-set cc71286: the VM gate rejected try 1 (HF 45.4 MB/s < 60) and passed try 2. Q8_0 byte-matched e357a450 (own venv, torch +cpu as on its pin's host) and was uploaded (commit ed13a8ac) | 1163.52 | 1163.44 (survival session open too) | 0.07 (0.26/hr × ~16 min) | 137.62 |
| 13i | prebuild Qwen3.8 on A100, cap 3, role-set cc71286: the Q8_0 REPRODUCED 2ab268e0 (system python, torch +cu130), then the upload raised ImportError (huggingface_hub replaced on disk mid-job by the converter's pip install). Nothing uploaded; Granite not run | 1163.44 | 1162.42 (survival session open too) | 1.34 (5.3/hr × ~15.2 min; the balance gives ~1.0, so the higher is booked) | 138.96 |
| 13j | prebuild Qwen3.8 on A100, cap 3, role-set 430285a (fix A: the upload in a child process): gate try 1 died before printing, try 2 passed. The Q8_0 REPRODUCED 2ab268e0 and was uploaded (commit 733c9901). Download 182 s, convert 503 s | 1162.35 | 1160.78 (survival session open too) | 2.17 (5.3/hr × ~24.6 min, launch to the next launch, both gate VMs counted; the balance gives ~1.57, so the higher is booked) | 141.13 |
| 13k | prebuild Granite 4.2 on A100, cap 3, role-set 430285a: gate passed try 1. The Q8_0 REPRODUCED 1b5c4783 and was uploaded (commit d847f5b8) with the vendored Apache text | 1160.34 | 1158.69 (survival session open too) | 2.01 (5.3/hr × ~22.7 min; the balance gives ~1.65, so the higher is booked) | 143.14 |
| 13c | survival run (CPU, 0.08/hr), cap 1: a busy exec session lasted 4.5 h. mock_job wrote 270 of 270 lines, gaps 60-61 s, exec exit 0 at 16203 s, no silence and no reclaim. Answers whether W-A (~4.1 h) fits one window | 1163.79 | 1158.67 (prebuild windows ran beside it) | 0.36 (0.08/hr × ~270 min) | 143.50 |
| 13m | rung at role-set 430285a before W-A (CPU --high-mem, 0.26/hr), cap 1: W-A's launch as a stub through smoke_window with the real gate, READ token and prefetch. 4 pre-built Q8_0s (122.4 GB, 854 s) matched their pins; stub waves passed (a)(b)(c)(e); 0 hf_-shape matches. A first launch at 09:5x refused before any VM (my launch.sh parse error, mistake #38) | 1158.67 | 1158.62 | 0.07 (0.26/hr × ~16 min) | 143.57 |
| 13l | W-A (A100), cap 25.1, wall 16200, role-set 430285a: gate try 1 (HF 114.6). Prefetch of the 4 pre-built Q8_0s from d847f5b8, all pins matched, 684 s. Granite T02-D-01 rewrite via the chain (prior 0af16945), critique: 8 accepted. Qwen3.8 8, Gemma 7, Bolt 7 carried. Twins accepted 2/2/1/1. Exec exit 0 at 11749 s; ended by itself | 1158.62 | 1141.14 | 17.55 (5.3/hr × 3.312 h, 10:18:57 to 13:37:39Z; the balance gives 17.48, so the higher is booked) | 161.12 |

---

## Stage 2 (`merchant-league` `v0.5.0`/`v0.5.1`) Colab Ledger (Campaign Cap: 330.0 CU within 1,000.0 CU grant; Safety Floor: 100.0 CU)

Interim reconciliation through the 2026-12-05T04:52Z host PC reboot (`0` active sessions, balance **`3,112.94 CU`**). Concurrent `2 × T4/standard` runs overlap on account balance, so per-window actual spend is `window_rate_stable × elapsed_s / 3600` reconciled against the exact account balance drop (balance stays the authoritative measure).

| Window | What | Start balance | End balance | Spent (actual rate×time / conservative) | Running Stage 2 (balance) |
|---|---|---|---|---|---|
| ml-v050-repros | `v0.5.0` T4 live repros (`qwen25-7b-t4-r3`, `mistral-nemo-12b-t4-r1`, `qwen25-14b-t4` dry/repro) that surfaced `llama-server b12969` `tools+response_format` HTTP 400 and `-c 12288` overflow (Report 001) | 3184.22 | 3173.23 | 10.99 (balance) | 10.99 |
| ml-v051-qwen25-7b-l4-r1 | `v0.5.1` (`1bcf321c`) `L4/standard` live proof (`-c 24576`, `wall=14400s`, `14425.0s`): `32/32` `talk` play + `12/32` `branch off/control/on`, `0/9` `wrong_part_refusals`, `0` HTTP 400s | 3173.23 | 3162.35 | 10.88 actual (2.73/hr; 14.0243 cons) | 21.87 |
| ml-v051-503-repros | `L4`/`A100`/`A100_80GB`/`G4` `HTTP 503` pool checks & `google-colab-cli 0.8.0` repros (`sdlab-score-partc-l4-w26-r12`, `ml-v051-qwen25-14b-a100-r11`, Report 002) | 3162.35 | 3162.13 | 0.22 (minor residual/0.0 per `open_failed`) | 22.09 |
| ml-v051-qwen25-7b-t4-s1 | Order 004 `T4/standard` canary (`101,102,103`, `7202.3s`): `12/12` `talk` play done, `progress_stall` under old `900s` guard | 3162.13 | (shared) | 2.64 actual (1.32/hr; 4.0013 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s2 | Order 004 `T4/standard` (`104,105,106`, `7954.8s`): `12/12` `talk` play + `2` branches, `progress_stall` under old `900s` guard | 3162.02 | (shared) | 2.92 actual (1.32/hr; 4.4193 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s3 | Order 004 `T4/standard` (`107,108`, `3.2s`): `open_failed` (2-T4 concurrency cap HTTP 412) | 3162.02 | 3162.02 | 0.00 | (reconciled below) |
| ml-v051-qwen25-7b-t4-s1r2 | Order 004 `T4/standard` (`101,102`, `25215.8s`, heartbeat fix): reached `30/32` steps, hit `wall=25200s` | 3156.98 | (shared) | 9.25 actual (1.32/hr; 14.0088 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s2r2 | Order 004 `T4/standard` (`103,104`, `22218.0s`): **DONE** (`run_rc=0`, `76 MB` `eval_outputs.tar.gz`, `0/9` branch refusals) | 3156.38 | (shared) | 8.15 actual (1.32/hr; 12.3433 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s3r2 | Order 004 `T4/standard` (`105,106`, `23663.3s`): **DONE** (`run_rc=0`, `78 MB` `eval_outputs.tar.gz`) | 3140.21 | (shared) | 8.68 actual (1.32/hr; 13.1463 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s1r3 | Order 004 `T4/standard` (`101,102`, `26113.2s`, `wall=36000s`): **DONE** (`run_rc=0`, `76 MB` `eval_outputs.tar.gz`) | 3139.22 | (shared) | 9.57 actual (1.32/hr; 14.5074 cons) | (reconciled below) |
| ml-v051-mistral-nemo-12b-t4-s101 | Order 004 Wave 2 canary (`101`, `4969.7s`): `9,113 MiB` VRAM, `4/4` `talk` play done, **failed** on `branch` (`llama-server b12969 --jinja` autoparser HTTP 400 on Mistral 9-char `tool_call_id` guard; excluded per Carbon Option B) | 3120.26 | (shared) | 1.82 actual (1.32/hr; 2.7609 cons) | (reconciled below) |
| ml-v051-qwen25-7b-t4-s4r2 | Order 004 `T4/standard` (`107,108`, ~`4.0h`, `progress=24238`): interrupted by unexpected host PC reboot at `2026-12-05T04:52Z`, session auto-reaped (`0` stranded VMs, `0` collected tar) | ~3123.46 | (shared) | ~5.28 est (1.32/hr) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s101 | Order 004 Wave 3 canary (`101`, ~`1.4h`, `progress=3079`): `10,913 / 15,360 MiB` VRAM (`71%`), interrupted by unexpected host PC reboot at `2026-12-05T04:52Z`, session auto-reaped (`0` stranded VMs) | ~3116.61 | 3112.94 | ~1.85 est (1.32/hr) | **71.28** (balance `3184.22 -> 3112.94`; Order 004 `T4` drop = **49.19 CU** vs 50.16 CU sum of `rate×time`) |
| ml-v051-qwen25-7b-t4-s4r3 | Order 004 Wave 1 final shard (`107,108`, `25155.7s`): **DONE** (`run_rc=0`, `72 MB`); completes all `8/8` Wave 1 `Qwen2.5-7B-Q4_K_M` seeds (`32/32` `talk` + `32/32` `silent` scored) | 3112.94 | (shared) | 9.2238 actual (1.32/hr; 13.9754 cons) | (reconciled below) |
| ml-v051-granite33-8b-t4-s101 | Order 004 Wave 2 Primary canary (`ibm-granite/granite-3.3-8b-instruct-Q4_K_M` @ `e40e9dd7`, `101`, `10868.8s`): **DONE** (`run_rc=0`, `7,053 MiB` VRAM, passed 1s `tools` `/apply-template` preflight, `24 MB`) | 3101.88 | (shared) | 3.9852 actual (1.32/hr; 6.0382 cons) | (reconciled below) |
| ml-v051-granite33-8b-t4-s102_103 | Order 004 Wave 2 (`102,103`, `18335.3s`): **DONE** (`run_rc=0`, `46 MB`) | 3094.03 | (shared) | 6.7230 actual (1.32/hr; 10.1863 cons) | (reconciled below) |
| ml-v051-granite33-8b-t4-s104_105 | Order 004 Wave 2 (`104,105`, `18291.3s`): **DONE** (`run_rc=0`, `47 MB`) | 3080.67 | (shared) | 6.7068 actual (1.32/hr; 10.1618 cons) | (reconciled below) |
| ml-v051-granite33-8b-t4-s106_107_108 | Order 004 Wave 2 final shard (`106,107,108`, `27779.2s`): **DONE** (`run_rc=0`, `69 MB`); completes all `8/8` Wave 2 `Granite-3.3-8B-Q4_K_M` seeds (`32/32` `talk` + `32/32` `silent` scored; Wave 2 total `27.60 CU` actual) | 3067.37 | (shared) | 10.1857 actual (1.32/hr; 15.4329 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s101r2 | Order 004 Wave 3 (`Qwen/Qwen2.5-14B-Instruct-Q4_K_M` @ `b466e1f8`, `101`, `15063.2s`): **DONE** (`run_rc=0`, `10,913 MiB` VRAM, `16 MB`) | 3112.94 | (shared) | 5.5232 actual (1.32/hr; 8.3684 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s102 | Order 004 Wave 3 (`102`, `15446.9s`): **DONE** (`run_rc=0`, `20 MB`) | 3094.62 | (shared) | 5.6639 actual (1.32/hr; 8.5816 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s103 | Order 004 Wave 3 (`103`, `15639.6s`): **DONE** (`run_rc=0`, `21 MB`) | 3083.29 | (shared) | 5.7345 actual (1.32/hr; 8.6887 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s104 | Order 004 Wave 3 (`104`, `15287.5s`): **DONE** (`run_rc=0`, `14 MB`) | 3071.94 | (shared) | 5.6054 actual (1.32/hr; 8.4930 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s105 | Order 004 Wave 3 (`105`, `14889.8s`): **DONE** (`run_rc=0`, `15 MB`) | 3060.84 | (shared) | 5.4596 actual (1.32/hr; 8.2721 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s106 | Order 004 Wave 3 (`106`, `15949.7s`): **DONE** (`run_rc=0`, `15 MB`) | 3049.89 | (shared) | 5.8482 actual (1.32/hr; 8.8610 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s107 | Order 004 Wave 3 (`107`, `14453.1s`): **DONE** (`run_rc=0`, `15 MB`) | 3047.04 | (shared) | 5.2995 actual (1.32/hr; 8.0295 cons) | (reconciled below) |
| ml-v051-qwen25-14b-t4-s108 | Order 004 Wave 3 final shard (`108`, `15912.5s`): **DONE** (`run_rc=0`, `14 MB`); completes all `8/8` Wave 3 `Qwen2.5-14B-Q4_K_M` seeds (Wave 3 total `44.97 CU` actual); `colab sessions` = `0` (`0.00/hr`) | 3038.28 | 3031.61 | 5.8346 actual (1.32/hr; 8.8403 cons) | **152.61 / 330.0** (balance `3184.22 -> 3031.61`; Order 004 `T4` total drop = **130.52 CU** vs 131.95 CU sum of `rate×time`; post-reboot drop **81.33 CU** vs 81.79 CU sum) |


---

## Stage 3 (`merchant-league` `v0.5.2` @ `5ba0553e`, Order 006) Colab Ledger (Campaign Cap: 350.0 CU; Safety Floor: 100.0 CU)

Balance **`3,031.61 -> 2,892.99 CU`** (drop **`138.62 / 350.0 CU`**), `colab sessions` = `0` at close (2026-12-09T16:48Z). All T4 windows at `window_rate_stable = 1.32/hr`; every non-T4 attempt refused at `0.0 CU`. Actual spend per row is `1.32 × elapsed_h` (two T4 windows overlap on the account balance, so the balance drop is the authoritative total). Sum of `rate × time` over all windows = `106.8 h × 1.32 = 140.98 CU` vs the `138.62 CU` balance drop.

| Group | Windows | Elapsed (h) | Actual CU (1.32/hr) | Outcome |
|---|---|---|---|---|
| Wave 1 `Qwen4-35B-A3B` | `a10080-s101`, `a10080-s101r2` (A100_80GB), `g4-s101` (G4/high-mem) | 0.10 | 0.00 | `open_failed` ×3: A100_80GB `colab new` timeout 180 s (×2); G4 rejected (`google-colab-cli 0.8.0` sends `shape=hm`, which single-shape G4 rejects per upstream #345) |
| Wave 2 `Qwen2.5-14B` (8/8 seeds) | `s101`, `s102r5`, `s103`, `s104`, `s106r2`, `talk/silent-s105r3`, `talk/silent-s107r2`, `talk/silent-s108` | 56.82 | 75.00 | all `done`, `run_rc=0` |
| Wave 3 `Qwen2.5-7B` (8/8 seeds) | `s101`, `s102_103`, `s104_105`, `s106_107r4`, `s108` | 25.17 | 33.22 | all `done`, `run_rc=0` |
| Wave 4 `Mistral-Nemo-12B` canary | `s101` | 5.00 | 6.60 | `done`; halted at canary gate (`wrong_part_refusals` 5/36 talk) |
| Host-restart losses | 14B `s102r2`, `s102r3`, `s102r4`, `s105`, `s105r2`, `s106`, `s107`; 7B `s106_107`, `s106_107r2` | 19.81 | 26.15 | interrupted by agent-host restarts/freezes (SIGHUP or WSL teardown); orphans stopped via `colab_runner stop`; no results kept |
| 3rd concurrent T4 check | `14b-s102` | 0.00 | 0.00 | `open_failed` HTTP 412 "Allocation refused (precondition failed)" (2-T4 account ceiling) |
| **Total** | | **106.90** | **140.98** | balance drop **138.62 CU** (authoritative) |

Notes: from 2026-12-09T05:53Z remaining 14B seeds ran as split `talk`/`silent` windows launched from one-shot Windows Task Scheduler tasks (outside Antigravity) so that host freezes could not kill launchers; each task deleted itself on exit.

---
id: 2026-12-25-mediapipe-478-point-face-mesh-v2-contracts-and-facet-seam
title: "MediaPipe Face Landmarker V2 (478-Point Face Mesh): Canonical Topology, Three Upstream C++/Python Traps, and Apache-2.0 Facet hero_face_hands Seam"
date: 2026-12-25
kind: finding
relevance: act
fields: [computer-vision, 3d-graphics, character-rigging, geometry-processing, licensing]
tags: [mediapipe, face-mesh, facemesh-v2, arkit-blendshapes, iris-tracking, facet, character-turnaround, apache-2.0]
---

## Summary

Google MediaPipe's **478-point face mesh** (`FaceLandmarker` V2, `face_landmarker.task` FP16 bundle `~3.76 MB`, **Apache-2.0** across both code and weights) upgrades V1's multi-tensor `192x192` Attention Mesh fusion into a single unified **`256x256x3` -> `1,434`-float (`478 x 3`)** regression tensor paired with an optional `4x4` metric centimeter Procrustes PnP pose matrix and a `52`-output HUND MLP-Mixer blendshape head (`face_blendshapes.tflite`). Primary-source inspection of `google-ai-edge/mediapipe` (`face_mesh_connections.py`, `canonical_face_model.obj`, `tensors_to_face_landmarks_graph.cc`, and `face_blendshapes_graph.cc`) verifies three upstream implementation traps that silently corrupt naive rigs, while confirming a direct `$0.00` CPU / Intel NPU (`0 MiB` RTX 5090 VRAM) integration seam onto **`facet`'s `hero_face_hands`** contract (`jaw`, `socket_eye_l`, `socket_eye_r` + `6` morph targets) and `character-turnaround`'s face-preservation mask.

### 1. Canonical 478-Point Topology & V1 -> V2 Distillation

- **Canonical 3D Surface (`canonical_face_model.obj`):** Defines **`468` surface vertices (`0..467`)**, **`468` 1:1 UV coordinates** in `[0, 1]^2`, and **`898` triangles** (`2,556` `FACEMESH_TESSELATION` edges and `124` `FACEMESH_CONTOURS` boundary edges in `face_mesh_connections.py`) in right-handed metric **centimeters** (`+X` viewer-right / subject-left, `+Y` up, `+Z` out of the nose).
- **Decoupled 10-Point Iris Anchors (`468..477`):** Indices `468..472` (subject's anatomical right iris: center `468`, limbus loop `469 -> 470 -> 471 -> 472`) and `473..477` (subject's anatomical left iris: center `473`, limbus loop `474 -> 475 -> 476 -> 477`) sit outside the triangulated skin OBJ. Given human horizontal iris diameter conservation (`11.7 +/- 0.5 mm`, Ablavatski et al. 2020), the 4-point limbus diameter estimates monocular camera-to-face metric distance within `< 10%` relative error.
- **V1 vs. V2 Tensor Shape:** V1 Attention Mesh (`face_landmark_with_attention.tflite`) ran on `192x192x3` crops and fused six separate tensors (`468x3` mesh, `80x2` lips, `71x2` left eye/brow halo, `71x2` right eye/brow halo, `5x2` left iris, `5x2` right iris) inside `LandmarksRefinementCalculator`. FaceMesh V2 (`face_landmarks_detector.tflite` inside `face_landmarker.task`) distills those regional attention heads into a single **`256x256x3` -> `1,434`-float (`478 x 3`)** tensor decoded by `ConvertTensorsToLandmarks` (`kMeshWithIrisLandmarksNum = 478`, `tensors_to_face_landmarks_graph.cc`).
- **Model Card Accuracy & Runtime:** FaceMesh V2 achieves **`2.62%` IOD MAE** in video tracking mode (near the `~2.56%` human inter-annotator floor) and **`3.24%` IOD MAE** in BlazeFace reacquisition mode across `1,700` images spanning `17` UN subregions, executing in **`1-3 ms`/frame** on desktop CPU (XNNPACK) or Intel Core Ultra 9 285K NPU/iGPU at `0 MiB` discrete GPU VRAM.

### 2. Three Upstream Implementation Traps Verified in Raw Source

1. **Subject-Anatomical vs. Viewer-Image Left/Right Naming Inversion:**
   - `face_mesh_connections.py` uses **subject-anatomical** naming: `FACEMESH_RIGHT_EYE` (`33` outer canthus, `133` inner canthus, `159` upper lid, `145` lower lid) and `FACEMESH_RIGHT_IRIS` (`469..472`, center `468`) lie at `X < 0` in `canonical_face_model.obj` (viewer-left on an un-mirrored image).
   - `tensors_to_face_landmarks_graph.cc` (`L106-177`) names those exact same indices from the **viewer's image perspective**: `kLeftEyeLandmarksIndicesMapping = {33, 7, ..., 133}` and `kLeftIrisLandmarksIndicesMapping = {468..472}`.
   - **Guard:** Rigs must inspect coordinate sign (`landmark[33].x < landmark[263].x` on an un-mirrored frontal frame identifies `33/468` as the subject's anatomical right eye) rather than trusting wrapper `LEFT`/`RIGHT` identifiers.
2. **Aspect-Skewed Weak-Perspective `z` & Planar Eyelid-Averaged Iris `z`:**
   - Normalized `(x, y, z)` scales `x` by image width `W`, `y` by image height `H`, and **`z` by image width `W`**. Computing 3D distances or normals on raw normalized `(x, y, z)` on a `16:9` frame stretches vertical distances by `1.778x`; always un-normalize to isotropic pixels `(x * W, y * H, z * W)` first.
   - Iris `z` (`468..477`) averages the `16` surrounding eyelid rim vertices (`kLeftIrisAvgIndices` / `kRightIrisAvgIndices`, `tensors_to_face_landmarks_graph.cc:160-182`) rather than protruding on a 3D corneal dome; eye-bone solvers (`socket_eye_l`, `socket_eye_r`) must project 2D socket-normalized iris offsets onto an anatomical eyeball sphere (`R ~ 12.0 mm`).
3. **52-Element `kBlendshapeNames` Off-by-One (`_neutral` Displaces `tongueOut`):**
   - `face_blendshapes_graph.cc` (`L88-143`) feeds a `146`-landmark 2D subset (`136` contour + `10` iris vertices, `kLandmarksSubsetIdxs`) into the HUND MLP-Mixer and outputs **`52`** floats where index `0` is **`"_neutral"`**, followed by **`51` ARKit channels** (`browDownLeft` .. `noseSneerRight`), **omitting ARKit's `"tongueOut"`** entirely (the 478-point mesh has zero tongue vertices). Positional `0..51` retargeting shifts every ARKit morph target by 1; always bind by `categoryName`.

### 3. First Studio Target: `facet` (`hero_face_hands`) + Secondary `character-turnaround` Seam

- **`facet` (`hero_face_hands`, First Target):** Both `google-ai-edge/mediapipe` and `face_landmarker.task` carry **Apache-2.0** licenses (`allowed_spdx` in `facet v0.12.3`'s `PIPELINE_STACK.json`). `tools/charter_preflight.py` already enforces `FACE_NODE_NAMES = ("jaw", "socket_eye_l", "socket_eye_r")` and `MORPH_TARGET_NAMES = ("blink_l", "blink_r", "jaw_open", "smile", "frown", "brow_up")`, mapping directly from `FaceLandmarker` V2's named blendshapes and 2D-to-sphere iris gaze vectors without touching RTX 5090 VRAM.
- **`character-turnaround` (`identity-preserve`):** Replaces non-commercial InsightFace (`2d106det`/`3d68`) with an Apache-2.0 `36`-vertex `FACEMESH_FACE_OVAL` convex hull + metric yaw angle from the `4x4` Procrustes PnP matrix (bounded honestly to human/humanoid faces within `|yaw| <= 60 deg`, using `detectForVideo()` so One-Euro temporal smoothing stays active).

## Key points

- **FaceMesh V2 (`face_landmarker.task`, `~3.76 MB`, Apache-2.0) unifies V1's 6 regional tensors into one `256x256` -> `478x3` (`1,434`-float) regression (`2.62%` tracking IOD MAE) at `1-3 ms`/frame on CPU/NPU (`0 MiB` 5090 VRAM).**
- **Upstream C++/Python traps require explicit adapter guards:** Check coordinate sign for subject-vs-viewer L/R eye naming, un-normalize `(x * W, y * H, z * W)` and solve gaze on a 3D eyeball sphere instead of planar iris `z`, and bind the `52`-element blendshape output by `categoryName` because index `0` `"_neutral"` displaces missing `"tongueOut"`.
- **Director selected `facet` (`hero_face_hands`) as the first integration target** once incoming Deep Research results land.

## Studio relevance

`act`: Target `mcp-tool-shop-org/facet` (`hero_face_hands` rig contract: `jaw`, `socket_eye_l`, `socket_eye_r` + `blink_l`, `blink_r`, `jaw_open`, `smile`, `frown`, `brow_up`) first once the Director's Deep Research lands, enforcing all three upstream MediaPipe FaceMesh V2 adapter guards and pinning `face_landmarker.task` by 64-hex SHA-256 under `PIPELINE_STACK.json` (`Apache-2.0`).

## Claims

- [verified] [c-fm478a] MediaPipe Face Landmarker V2 (`face_landmarker.task`, Apache-2.0, `~3.76 MB` FP16) accepts a `256x256x3` roll-aligned crop and outputs a unified `1,434`-float (`478 x 3`) landmark tensor (`468` canonical surface vertices / `898` triangles in `canonical_face_model.obj` + `10` decoupled iris landmarks `468..477`), achieving `2.62%` tracking IOD MAE and `3.24%` reacquisition IOD MAE across `1,700` evaluation images. (via: google-ai-edge/mediapipe tensors_to_face_landmarks_graph.cc, canonical_face_model.obj, and MediaPipe FaceMesh V2 Model Card, 2026-12-25) (supported-by: c-43f805ee, c-80901840)
- [verified] [c-fm478b] Upstream `face_mesh_connections.py` labels indices `33..133` and `468..472` `FACEMESH_RIGHT_EYE` / `FACEMESH_RIGHT_IRIS` using subject-anatomical convention (`X < 0` in `canonical_face_model.obj`), whereas `tensors_to_face_landmarks_graph.cc` lines `106-182` labels those exact same indices `kLeftEyeLandmarksIndicesMapping` / `kLeftIrisLandmarksIndicesMapping` from viewer perspective and computes iris `z` by averaging the `16` eyelid rim vertices (`kLeftIrisAvgIndices` / `kRightIrisAvgIndices`). (via: google-ai-edge/mediapipe face_mesh_connections.py and tensors_to_face_landmarks_graph.cc lines 106-182, 2026-12-25)
- [verified] [c-fm478c] MediaPipe's `face_blendshapes_graph.cc` lines `88-143` feeds a `146`-landmark 2D subset (`136` facial contour + `10` iris vertices) into its HUND MLP-Mixer and defines `52` `kBlendshapeNames` entries starting with index `0` `"_neutral"` plus `51` ARKit channels while omitting `"tongueOut"`. (via: google-ai-edge/mediapipe face_blendshapes_graph.cc lines 88-143 and MediaPipe Face Blendshapes Model Card, 2026-12-25)

## Sources

- [primary] https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py — Upstream Python `FACEMESH_TESSELATION` (`2,556` edges), `FACEMESH_CONTOURS` (`124` edges), and subject-anatomical eye/iris index definitions.
- [primary] https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/modules/face_geometry/data/canonical_face_model.obj — Canonical metric centimeter 3D face mesh (`468` vertices, `468` UVs, `898` triangles).
- [primary] https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/cc/vision/face_landmarker/tensors_to_face_landmarks_graph.cc — Upstream C++ Tasks V2 `478`-landmark tensor decoder, viewer-perspective eye/iris index tables, and 16-vertex eyelid-averaged iris `z` calculation.
- [primary] https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/cc/vision/face_landmarker/face_blendshapes_graph.cc — Upstream C++ `146`-landmark subset selector and `52`-entry `kBlendshapeNames` (`_neutral` + `51` ARKit channels, omitting `tongueOut`).
- [primary] https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Face%20Mesh%20V2.pdf — Official Google MediaPipe FaceMesh V2 Model Card (`256x256` input, `2.62%` tracking / `3.24%` reacquisition IOD MAE across `17` UN subregions).
- [primary] https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Face%20Blendshapes.pdf — Official Google MediaPipe Face Blendshapes HUND MLP-Mixer Model Card.
- [primary] https://arxiv.org/abs/1907.06724 — Kartynnik et al. 2019, Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs.
- [primary] https://arxiv.org/abs/2006.10962 — Grishchenko et al. 2020, Attention Mesh: High-fidelity Face Mesh Prediction in Real-time (`468 -> 478` topology).
- [primary] https://arxiv.org/abs/2006.11341 — Ablavatski et al. 2020, Real-time Pupil Tracking from Monocular Video for Digital Puppeteering (`5`-point iris limbus geometry and `11.7 +/- 0.5 mm` monocular metric depth).

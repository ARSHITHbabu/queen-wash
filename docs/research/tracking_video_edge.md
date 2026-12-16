# Tracking, video ingestion, Intel acceleration and edge frameworks: research notes

- **Purpose:** an external-evidence review for the technical audit of the CPU-based Indian ANPR system. The target is 4–6 continuous RTSP CCTV streams at a car wash, on one on-site PC.
- **Reference machine:** Intel i7-1165G7 (Tiger Lake, 4C/8T, Iris Xe), Windows 11, Python 3.12, onnxruntime 1.32 (CPU), OpenCV 5.1 headless.
- **Research date:** 2026-12-16. Every source below was accessed on 2026-12-16 unless a different date is given. Where a source carries a publication or upload date, that date is shown too.
- **Convention:** **UNVERIFIED** marks a claim that could not be confirmed against a primary source in this session. **Inference** marks a conclusion of this report, not a claim made by a source.
- **What this is not:** none of the numbers below were measured on the project's hardware. Published benchmarks come from GPUs or from other CPUs and datasets, and must be re-measured on site.

---

## 0. Executive summary (recommendations for this product)

| Area | Recommendation | Why (short) |
|---|---|---|
| Per-camera tracker | Use **ByteTrack or OC-SORT logic, motion only (no re-ID)**. Either take it from Roboflow `trackers` (Apache-2.0) or, better, vendor about 300 lines of the MIT reference implementation. Run it on the detector output for each camera. | Both trackers are free on CPU: association alone runs at ~700 FPS on a CPU, per the OC-SORT authors. Both are MIT-licensed upstream. OC-SORT is built to recover after occlusion and non-linear (stop-go) motion. Appearance features add CPU cost for little gain with slow, large, rigid vehicles. |
| Avoid | `boxmot` (AGPL-3.0, and it pulls torch and full `opencv-python==4.11`). `norfair` 2.3.0 (pins `numpy<2`, which conflicts with OpenCV 5.1's `numpy>=2`). Original SORT and StrongSORT (GPL-3.0). `trackers` as a plain dependency (it pulls full `opencv-python`, which clashes with headless). | Licence or dependency conflicts, verified from PyPI metadata (section 1). |
| Cross-camera | Use **plate-text matching plus fixed camera-sequence/time-window constraints**. Add cheap appearance cues (colour histogram, vehicle class, size) only as a tie-breaker. Do **not** deploy a VeRi-776-trained re-ID model. | VeRi-776 is released for non-commercial use only. The workflow is fixed and ordered, so topological and temporal gating removes most ambiguity. |
| Acceleration | 1) Apply **INT8 static (QDQ) quantisation** to the detector with ORT tools or NNCF, and keep the stock `onnxruntime` CPU EP. 2) Evaluate the **OpenVINO plugin EP** (`onnxruntime-ep-openvino` 1.9.0), which installs *alongside* `onnxruntime` 1.32. Avoid the legacy `onnxruntime-openvino` 1.24.1 and `onnxruntime-directml` 1.24.4 wheels: they overwrite the `onnxruntime/` package directory. | Wheel contents were inspected (section 3). Tiger Lake has AVX-512 and DL Boost (VNNI), so INT8 is the most promising CPU lever. The Iris Xe iGPU (96 EU) is an unused compute device. |
| Video ingest | Use **one grabber thread per camera** that keeps only the latest frame. Set explicit open and read timeouts (OpenCV's default is **30 s**). Reconnect with exponential backoff and jitter. **Detect on the camera sub-stream** (for example 640×360 at 5–10 fps), and **fetch the main-stream frame only for OCR** on gated events. Gate inference by motion and by zone. | The default 30 s FFmpeg timeouts are in OpenCV source. A sub-stream cuts decode cost roughly in proportion to pixel count (inference). |
| Frameworks | Stay with a Python service. DeepStream and Savant require NVIDIA hardware (DeepStream supports Ubuntu only on x86). DL Streamer (MIT, Windows 11 supported) is the only framework that fits Intel hardware. It is worth a look only if Python decode becomes the bottleneck at 6 cameras. Frigate (MIT) has built-in LPR and is a useful reference design for motion gating and sub-streams. | Section 5. |
| Best frame and fusion | Within each track, score crops by **plate pixel height, sharpness (variance of Laplacian), detector confidence and OCR confidence**. Run OCR on the top-K crops. Fuse with **majority vote by character position**, weighted by confidence, plus Indian plate-format regex validation. | Laroca et al. 2023 (model fusion); Nascimento et al. 2025 (MVCP). Section 6. |
| Calibration and auto-accept | Fit **temperature scaling** or **isotonic regression** on a held-out labelled set from site footage, at *plate* level after fusion. Pick the auto-accept threshold so that the **one-sided 95% Clopper–Pearson upper bound** of the wrong-accept rate is at or below the target. A 0-error claim of ≤1% needs at least 300 accepted reads; ≤0.1% needs at least 3,000. | Guo et al. 2017; Zadrozny & Elkan 2002; Clopper & Pearson 1934; Hanley & Lippman-Hand 1983. Section 7. |

---

## 1. Multi-object tracking for slow, stop-go vehicles

### 1.1 Use-case notes (inference)

A car-wash entrance or bay has a distinct kind of traffic:
- vehicles are few, large and slow-moving
- they stop for long periods, often tens of seconds
- they are partly occluded by staff, equipment, spray and foam
- they sometimes leave and re-enter the camera view

What this means for tracker settings:
- A long track buffer (`max_age` or `lost_track_buffer` of several seconds at the processing frame rate) matters more than raw MOT17 HOTA.
- A pure Kalman constant-velocity model drifts while a car is stopped and detections are missing. OC-SORT's "observation-centric re-update" (ORU) and "observation-centric momentum" (OCM) target exactly this kind of failure.
- ByteTrack's two-stage association (low-score boxes) helps under partial occlusion by spray or foam.
- Appearance re-ID mainly helps with crowds of similar objects (pedestrians, dancers), which do not occur here.

### 1.2 Algorithms: licence, published accuracy, appearance use

All MOT17 and MOT20 numbers below are *test-set* results that the authors themselves report, with their own (GPU) YOLOX detectors. They are not vehicle-specific.

| Algorithm (reference code) | Code licence | Appearance needed? | MOT17 test HOTA / IDF1 / MOTA | MOT20 test HOTA / IDF1 / MOTA | Speed claim | Source |
|---|---|---|---|---|---|---|
| SORT (abewley/sort) | **GPL-3.0** | No | n/a (README gives none) | n/a | not stated | https://github.com/abewley/sort |
| ByteTrack (ifzhang/ByteTrack) | MIT | No | 63.1 / 77.3 / 80.3 | 61.3 / 75.2 / 77.8 | 29.6 FPS incl. detector (V100) | https://github.com/ifzhang/ByteTrack ; https://arxiv.org/abs/2110.06864 (Oct 2021) |
| OC-SORT (noahcao/OC_SORT) | MIT | No ("pure motion-model-based") | 63.2 / 77.5 / 78.0 | 62.4 / 76.4 / 75.9 | ~28 FPS incl. detector (RTX 2080Ti). **Association alone ~700 FPS on an i9 3.0 GHz CPU**. A Mar-2026 refactor claims a further 1.5–2× speed-up. | https://github.com/noahcao/OC_SORT |
| BoT-SORT (NirAharon/BoT-SORT) | MIT | Optional (BoT-SORT-ReID) | 64.6 / 79.5 / 80.6 (ReID: 65.0 / 80.2 / 80.5) | 62.6 / 76.3 / 77.7 (ReID: 63.3 / 77.5 / 77.8) | Camera-motion compensation (CMC) is via OpenCV VideoStab GMC, or ORB/ECC in Python. Cost not stated. | https://github.com/NirAharon/BoT-SORT ; https://arxiv.org/abs/2206.14651 |
| Deep OC-SORT (GerardMaggiolino/Deep-OC-SORT) | MIT | **Yes** (FastReID / deep-person-reid weights) | 64.9 / 80.6 / – | 63.9 / 79.2 / – | – | https://github.com/GerardMaggiolino/Deep-OC-SORT ; https://arxiv.org/abs/2302.11813 |
| StrongSORT / StrongSORT++ (dyhBUPT/StrongSORT) | **GPL-3.0** | **Yes** | StrongSORT 63.5 / 78.5 / 78.3. StrongSORT++ 64.4 / 79.5 / 79.6. | StrongSORT 61.5 / 75.9 / 72.2. StrongSORT++ 62.6 / 77.0 / 73.8. | 7.5 / 7.1 FPS (MOT17). 1.5 / 1.4 FPS (MOT20). AFLink adds +1.7 ms and GSI adds +7.1 ms per image. | https://github.com/dyhBUPT/StrongSORT ; https://arxiv.org/html/2202.13514v2 (Tables IV–V) |
| Hybrid-SORT (ymzis69/HybridSORT) | MIT | Optional ("The ReID component is optional") | 63.6 / 78.4 / 79.3 (ReID: 64.0 / 78.7 / 79.9) | 62.5 / 76.2 / 76.4 (ReID: 63.9 / 78.4 / 76.7) | DanceTrack: 27.8 FPS without ReID vs 15.5 FPS with ReID | https://github.com/ymzis69/HybridSORT ; https://arxiv.org/abs/2308.00783 |

The Hybrid-SORT README orders its columns HOTA/MOTA/IDF1. They have been reordered to HOTA/IDF1/MOTA above.

**Vehicle datasets:**
- **UA-DETRAC: no published HOTA or IDF1 for these trackers was found in a primary source (UNVERIFIED / not available).**
- OC-SORT reports KITTI-cars HOTA 76.5 and MOTA 90.3 (https://github.com/noahcao/OC_SORT).
- KITTI is the only vehicle-specific number from an author source in this table.

### 1.3 Python libraries: version, licence, dependency weight

Data from the PyPI JSON API (`https://pypi.org/pypi/<pkg>/json`), queried 2026-12-16:

| Library | Latest version (upload date) | Licence | Trackers included | Hard dependencies of note | Pulls full `opencv-python`? | Pulls torch? | Verdict for this project |
|---|---|---|---|---|---|---|---|
| `trackers` (Roboflow) | 2.7.1 (2026-11-27) | Apache-2.0 | SORT, ByteTrack, OC-SORT, C-BIoU, BoT-SORT (+ReID optional), McByte | `supervision>=0.31` (which pulls `av`, `matplotlib`, `pillow`…), `opencv-python>=4.8`, scipy, rich, requests, jsonargparse | **Yes**. This conflicts with `opencv-python-headless` because both own the `cv2` namespace, and opencv-python says "SELECT ONLY ONE" (https://github.com/opencv/opencv-python). | Only with the `[mask]` extra (`[reid]` pulls the `reid` package) | Good algorithms and a good licence, but the dependency set is heavy and clashes with headless OpenCV. **Vendor the tracker source (Apache-2.0, keep the NOTICE) or install with `--no-deps` and test.** |
| `norfair` (Tryolabs) | 2.3.0 (2025-04-30) | BSD-3-Clause | Generic Kalman tracker with pluggable distances and optional ReID | filterpy, rich, scipy, **`numpy<2.0.0`** | Only with `[video]` (`opencv-python<5`) | No | **Incompatible** with `opencv-python-headless` 5.1.0.95, which requires `numpy>=2` on py≥3.9. No release for ~19 months. |
| `motpy` | 0.0.10 (2021-09-22) | MIT | IoU + Kalman, optional feature similarity | numpy, scipy, filterpy | No | No | Lightweight, but unmaintained since 2021 and with no benchmark numbers (https://github.com/wmuron/motpy). Not recommended. |
| `boxmot` | 26.0.0 (2026-10-27) | **AGPL-3.0** | OccluBoost, BoT-SORT, BoostTrack, StrongSORT, Deep OC-SORT, ByteTrack, Hybrid-SORT, OC-SORT, SFSORT | **torch, torchvision, timm, `opencv-python==4.11.0.86`**, pandas, pyarrow, scikit-learn, gdown, huggingface-hub | **Yes (pinned 4.11)** | **Yes (hard dependency)** | **Flag: AGPL-3.0.** It also pins full OpenCV 4.11 and requires torch. Do not ship. It is useful only as an offline benchmark harness (MOT17 HOTA table at https://github.com/mikel-brostrom/boxmot). |
| `lap` (assignment solver) | 0.5.14 (2026-11-03) | BSD-2-Clause | – | numpy | No | No | Fine. `scipy.optimize.linear_sum_assignment` also works. |
| `filterpy` | 2.0.0 (2026-10-26) | MIT | – | numpy, scipy, **matplotlib** | No | No | Note the new matplotlib dependency in 2.0.0. A vendored 8-state Kalman filter avoids it. |
| `supervision` | 0.34.0 (2026-12-16) | MIT | (ByteTrack wrapper historically) | `av>=15.1`, matplotlib, pillow, scipy, pyyaml… | No | No | Heavy for a headless service. |

Roboflow `trackers` publishes its own MOT17 HOTA (default parameters, YOLOX detections): SORT 58.4, ByteTrack 60.1, OC-SORT 61.9, C-BIoU 63.0, BoT-SORT 63.7, BoT-SORT+ReID 63.9, McByte 64.1 (https://github.com/roboflow/trackers). These are on a different split and settings from the paper numbers above, so do not compare them directly.

### 1.4 CPU cost (inference)

- Motion-only trackers (SORT, ByteTrack, OC-SORT, Hybrid-SORT without ReID) cost one small Kalman update plus one Hungarian assignment per frame. With fewer than 10 vehicles per camera this is far below a millisecond per frame. The OC-SORT authors' ~700 FPS (i9 CPU, association only) is the only published CPU figure found.
- BoT-SORT's CMC (ECC or ORB on the full frame) adds real per-frame CPU cost. **Fixed CCTV cameras do not need CMC, so disable it.**
- Any ReID variant adds one CNN forward pass *per detection per frame*. On this CPU that competes directly with the detector and OCR.

### 1.5 Recommendation

1. **OC-SORT logic as the primary tracker** (MIT): motion only, recovery after occlusion, robust to stop-go. Use ByteTrack's low-score second association pass as well (C-BIoU/ByteTrack-style). Both exist in `trackers` 2.7.1 (Apache-2.0).
2. **Vendor** the implementation rather than depending on `trackers`, which would drag in `supervision`, full `opencv-python` and `av`. If the package is used, pin it and install it `--no-deps` together with an explicit list of its real runtime imports. Verify that `cv2` still resolves to the headless build.
3. Tuning for the bay:
   - long `max_age`, expressed in seconds and converted using the *processing* fps
   - `min_hits` of 2–3
   - IoU gating and a class-consistency check
   - **zone/line events (entry → bay → exit) generated per track**
4. Treat "leave and re-enter" as a **new track joined by plate text** (section 2), not by appearance re-ID.

---

## 2. Cross-camera vehicle matching

### 2.1 Options

| Approach | What it needs | Licence / data issues | Fit for 4–6 fixed cameras |
|---|---|---|---|
| **Plate-text match + topology/time window** | OCR result per track; an ordered camera graph (Entrance → Bay → Exit) with min/max transit times | None | **Best fit.** The workflow is a fixed sequence, so the candidate set at each hop is tiny (usually 1–3 vehicles). |
| Fuzzy plate match (edit distance ≤1–2 with OCR-confusion costs such as 0/O, 8/B, 1/I) + time window | Same | None | Handles one-character OCR errors. Combine with fused confidence. |
| Cheap appearance tie-breaker (HSV colour histogram, vehicle class, bbox aspect, dominant colour) | Vehicle crop | None | Breaks ties when two cars are in a window and one plate read failed. Costs almost no CPU. |
| Deep vehicle re-ID (FastReID SBS-R50-ibn etc.) | ReID CNN per vehicle crop | **VeRi-776 is distributed only on request, for non-commercial purposes** ("only to make sure the dataset is used for non-commercial purposes"; https://vehiclereid.github.io/VeRi/ , https://github.com/JDAI-CV/VeRidataset). FastReID code is Apache-2.0 (https://github.com/JDAI-CV/fast-reid). **No licence is stated for the released weights** (https://github.com/JDAI-CV/fast-reid/blob/master/MODEL_ZOO.md), and weights trained on VeRi inherit the dataset's non-commercial restriction (inference; legal review needed). | Poor fit (see below). |

Published vehicle re-ID accuracy, for context only (FastReID model zoo):
- VeRi-776, SBS(R50-ibn): Rank-1 97.0%, mAP 81.9%
- VERI-Wild Large, BoT(R50-ibn): Rank-1 92.5%, mAP 77.3%
- VehicleID Large: Rank-1 80.6%

Source: https://github.com/JDAI-CV/fast-reid/blob/master/MODEL_ZOO.md

VeRi-776 itself: 776 vehicles, more than 50,000 images, 20 cameras over about 1 km², 24 h (https://vehiclereid.github.io/VeRi/).

### 2.2 Is re-ID worth it here? (inference)

**No, not for the first production version.** Reasons:
- The cameras follow a fixed, ordered workflow, so temporal and topological gating already shrinks each match to a handful of candidates.
- Indian car-wash traffic contains many near-identical white or silver hatchbacks and sedans. Global appearance re-ID is weakest exactly there, and plate text is strongest.
- The commercial-licence status of VeRi-trained weights is unclear-to-negative.
- Re-ID adds a CNN pass per vehicle crop on an already CPU-bound box.

Better targets for the effort:
- multi-frame plate fusion (section 6)
- a manual-review queue for low-confidence plate reads
- a site-specific colour/class tie-breaker

Revisit re-ID only if site logs show a meaningful rate of "plate unreadable at every camera" events. If so, train on the site's own (consented) data.

---

## 3. Inference acceleration on Intel CPU and iGPU

### 3.1 Hardware facts (i7-1165G7)

| Fact | Value | Source |
|---|---|---|
| Cores/threads | 4 / 8 | https://www.intel.com/content/www/us/en/products/sku/208662/intel-core-i71165g7-processor-12m-cache-up-to-4-70-ghz/specifications.html |
| Max turbo | 4.70 GHz | same |
| Configurable TDP | 28 W up / 12 W down | same |
| ISA | SSE4.1/4.2, AVX2, **AVX-512** | same |
| Intel Deep Learning Boost | **Yes** (VNNI) | same |
| GPU | Iris Xe, **96 EU** | same |
| Quick Sync Video | Yes | same |
| Launch | Q3'20, status Discontinued | same |

Because DL Boost (VNNI) is present, the ORT documentation's U8S8 saturation caveat (for AVX2/AVX-512 *without* VNNI) does not apply. INT8 should give real speed-ups on this CPU (https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html).

### 3.2 Packages (PyPI JSON, 2026-12-16) and whether they can coexist

Wheel contents were listed remotely (zip central directory via HTTP range requests) on 2026-12-16:

| Package | Latest | Upload date | Licence | Win cp312 wheel? | Installs into | Coexists with `onnxruntime` 1.32? |
|---|---|---|---|---|---|---|
| `onnxruntime` | 1.32.0 | 2026-11-13 | MIT | Yes (`win_amd64`, 16.7 MB) | `onnxruntime/` | – |
| `onnxruntime-openvino` (legacy, in-tree EP) | **1.24.1** | 2026-02-26 | MIT | Yes (13.7 MB) | **`onnxruntime/`** (ships its own `onnxruntime.dll` + `onnxruntime_providers_openvino.dll`) | **No.** It overwrites the same package directory and downgrades ORT to 1.24.1. The Windows wheel contains **no OpenVINO DLLs**: "Please install OpenVINO™ PyPi Package separately for Windows" (https://pypi.org/project/onnxruntime-openvino/). The ORT docs table maps ORT 1.24.1 → OpenVINO 2025.4.1 and label this EP **deprecated** in favour of the plugin EP (https://onnxruntime.ai/docs/execution-providers/OpenVINO-ExecutionProvider.html). |
| **`onnxruntime-ep-openvino`** (plugin EP) | **1.9.0** | **2026-12-15** | MIT | Yes (`py3-none-win_amd64`, 77.7 MB) | **`onnxruntime_ep_openvino/`** (separate dir; bundles `openvino.dll`, CPU/GPU/NPU plugins, TBB) | **Yes.** "Requires ONNX Runtime 1.23.0 or later". It is registered at runtime with `ort.register_execution_provider_library(...)`, then `ort.get_ep_devices()` and `sess_options.add_provider_for_devices(...)` (https://pypi.org/project/onnxruntime-ep-openvino/). **Bundled OpenVINO version: UNVERIFIED** (the manifest only carries the plugin version 1.9.0.0). |
| `onnxruntime-directml` | 1.24.4 | 2026-03-17 | MIT | Yes (25.1 MB) | **`onnxruntime/`** (ships `DirectML.dll` + `onnxruntime.dll`) | **No** (same directory; downgrades to 1.24.4). DirectML is "in sustained engineering", and "new feature development has moved to WinML" (https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html). Limitations: no memory-pattern or parallel execution, and "Only one thread may call Run at a time" per session. |
| `onnxruntime-windowsml` | 1.30.1.202610302006 | 2026-11-13 | MIT | Yes | (not inspected) | UNVERIFIED |
| `openvino` | **2026.5.1** | **2026-12-09** | **Apache-2.0** | Yes (cp312 `win_amd64`) | `openvino/` | Independent runtime (no ORT). Requires `numpy<2.6.0,>=1.16.6`. Python 3.10 was dropped in 2026.5 (https://github.com/openvinotoolkit/openvino/releases). |
| `nncf` | 3.5.0 | 2026-12-01 | Apache-2.0 | pure-Python wheel | `nncf/` | Yes (offline tool; pulls scikit-learn, networkx, ninja, scipy) |

OpenVINO 2026 system requirements:
- CPU: "6th - 14th generation Intel® Core™ processors" (covers Tiger Lake)
- GPU: "Intel® Iris® Xe Graphics"
- OS: Windows 10/11 64-bit
- **GPU drivers are not included** in the package

Source: https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html

OpenVINO EP device and precision notes, from https://onnxruntime.ai/docs/execution-providers/OpenVINO-ExecutionProvider.html:
- CPU runs FP32.
- GPU runs FP32 or FP16. "FP16 generally provides ~2x better performance on GPU/NPU with minimal accuracy loss."
- INT8 models quantised with NNCF are supported.

### 3.3 Quantisation

**ONNX Runtime tools** (https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html):
- Use **static** quantisation for CNNs. Dynamic quantisation is recommended for RNN and transformer models.
- Use **QDQ** format, with S8S8 as the default starting point on CPU.
- Run `quant_pre_process()` first.
- Calibration methods: MinMax, Entropy or Percentile.
- Use `qdq_loss_debug` to find layers that lose accuracy.

**NNCF** (https://docs.openvino.ai/2026/openvino-workflow/model-optimization-guide/quantizing-models-post-training/basic-quantization-flow.html):
- `nncf.quantize(model, calibration_dataset)` accepts ONNX models directly.
- The default `subset_size` is **300** samples.
- The `MIXED` preset is recommended for non-ReLU activations (YOLO-family models use SiLU, so try MIXED).
- `ignored_scope` keeps sensitive layers (typically the detection head) in FP32.

**Practical plan (inference):**
- Calibrate on 300–1,000 site frames covering day, night, rain and foam.
- Exclude the final head and decode layers.
- Accept the INT8 model only if plate-level recall and plate-text accuracy on the site validation set stay within an agreed tolerance.
- Apply the same process to the OCR recogniser separately. Text recognisers are often more sensitive to quantisation, so check per-character accuracy.

### 3.4 Published speed-ups on Tiger Lake

- **No primary-source YOLOX (or YOLOv5/8) INT8-vs-FP32 benchmark on the i7-1165G7 was found (UNVERIFIED / not available).**
- OpenVINO's published `yolox_s-int8-ov` model (Apache-2.0, NNCF PTQ, INT8 weights and activations) gives **no** accuracy or latency numbers (https://huggingface.co/OpenVINO/yolox_s-int8-ov).
- Older OpenVINO docs (2021–2022) carry INT8-vs-FP32 tables for an i7-1185G7, the sibling SKU, but not for YOLOX (https://docs.openvino.ai/2021.4/openvino_docs_performance_int8_vs_fp32.html). A third-party excerpt quoting YOLOv3 6.28 → 23.89 FPS on that CPU could not be confirmed on the primary page in this session (**UNVERIFIED**).
- **Action:** measure on the reference machine. Use `benchmark_app` (OpenVINO), and ORT with `onnxruntime_perf_test` or a Python timing harness. Test FP32 CPU EP vs INT8 CPU EP vs OpenVINO EP on CPU, on GPU (FP16), and on AUTO. Use the real input size and 4–6 concurrent sessions.

### 3.5 Recommendation

1. Keep `onnxruntime` 1.32 CPU as the baseline. Do **not** install `onnxruntime-openvino` or `onnxruntime-directml` into the same venv.
2. Produce INT8 QDQ models (ORT static or NNCF) and benchmark them on the CPU EP first. This option has the lowest risk and needs no new runtime.
3. Run a time-boxed trial of `onnxruntime-ep-openvino` 1.9.0 with the **GPU device** (Iris Xe, FP16) for the vehicle/plate detector, keeping OCR on the CPU. This moves the largest network off the 4 cores. Verify that the Intel GPU driver version on site meets OpenVINO's requirement.
4. Use OpenVINO directly (`openvino` 2026.5.1, Apache-2.0) only if the plugin EP is unstable. It means a second inference API to maintain.
5. Cap ORT intra-op threads per session (for example 1–2 threads × N sessions, or one shared detector session with batching). With 6 streams plus decode threads on 8 logical CPUs, oversubscription is a common cause of jitter (inference).

---

## 4. RTSP video ingestion

### 4.1 Library options

| Option | Licence of what ships | HW decode on Windows | Notes | Source |
|---|---|---|---|---|
| OpenCV `VideoCapture` (FFmpeg backend), `opencv-python-headless` 5.1.0.95 (2026-11-17) | Apache-2.0. "All wheels ship with FFmpeg licensed under the LGPLv2.1" | The FFmpeg and MSMF backends list **D3D11** for VideoCapture in the OpenCV HW matrix, enabled with `CAP_PROP_HW_ACCELERATION=VIDEO_ACCELERATION_ANY` (OpenCV ≥4.5.2). The feature is "in preview mode". **Whether the pip wheel's FFmpeg build enables D3D11VA decode: UNVERIFIED.** Test it with `cap.get(cv2.CAP_PROP_HW_ACCELERATION)` after open. | Already in the stack. Simple. | https://github.com/opencv/opencv-python ; https://github.com/opencv/opencv/wiki/Video-IO-hardware-acceleration |
| PyAV (`av` 19.1.0, 2026-12-12, requires Python ≥3.12) | PyAV code is **BSD-3-Clause**. The Windows wheel bundles FFmpeg (pyav-ffmpeg: "Currently FFmpeg 9.1 is built…") **plus `libx264` and `libx265` DLLs**, which are GPL-licensed. **The bundled FFmpeg is therefore very likely a GPL build** (inference: the wheel contents were verified, but no explicit licence statement was found; a third-party fork advertises "LGPLv3 wheels" in contrast to upstream). It also bundles `libvpl` (oneVPL, used for QSV). | QSV/D3D11VA support in the bundled build is UNVERIFIED (libvpl's presence suggests QSV support) | Finer control: per-packet timestamps, `options={'rtsp_transport':'tcp','timeout':...}`, keyframe-only decode, threaded decode. | https://pypi.org/pypi/av/json ; wheel listing; https://github.com/pyav-org/pyav-ffmpeg ; https://github.com/PyAV-Org/PyAV |
| GStreamer (via DL Streamer or OpenCV built with GStreamer) | LGPL core. Plugins vary. | Yes (d3d11/QSV/VA plugins) | The pip OpenCV wheels are not built with GStreamer. A custom build is needed. Highest integration cost on Windows. | – |
| FFmpeg subprocess (`ffmpeg -hwaccel qsv/d3d11va … -f rawvideo pipe:`) | Depends on the FFmpeg build you ship | Yes | Robust, with process isolation (a crash kills only that camera). Costs a pipe copy. | – |

**Licensing note (inference):** if PyAV wheels are shipped inside a commercial installer, the GPL obligations of the bundled x264/x265 build must be reviewed. The OpenCV wheel's LGPL-2.1 FFmpeg is simpler to comply with.

### 4.2 Timeouts and options (verified in OpenCV source)

From `modules/videoio/src/cap_ffmpeg_impl.hpp`, on both the 4.x and **5.x** branches (https://github.com/opencv/opencv/blob/5.x/modules/videoio/src/cap_ffmpeg_impl.hpp):
- `LIBAVFORMAT_INTERRUPT_OPEN_DEFAULT_TIMEOUT_MS 30000` and `LIBAVFORMAT_INTERRUPT_READ_DEFAULT_TIMEOUT_MS 30000` mean that **by default a dead camera can block `open()` or `read()` for 30 s**.
- `OPENCV_FFMPEG_CAPTURE_OPTIONS` is parsed with `av_dict_parse_string(&dict, options, ";", "|", 0)`. The key/value separator is `;` and the pair separator is `|`, for example:
  `OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp|stimeout;5000000"`
  It must be set **before** the first capture is opened. FFmpeg option names vary by FFmpeg version (`stimeout` vs `timeout` for RTSP); confirm against the FFmpeg bundled in the wheel.
- `OPENCV_FFMPEG_READ_ATTEMPTS` defaults to 4096.

From `modules/videoio/include/opencv2/videoio.hpp`:

| Property | Value | Meaning (quoted) |
|---|---|---|
| `CAP_PROP_OPEN_TIMEOUT_MSEC` | 53 | "(open-only) timeout in milliseconds for opening a video capture (applicable for FFmpeg and GStreamer back-ends only)" |
| `CAP_PROP_READ_TIMEOUT_MSEC` | 54 | "(open-only) timeout in milliseconds for reading from a video capture (FFmpeg and GStreamer only)" |
| `CAP_PROP_HW_ACCELERATION` | – | uses `VIDEO_ACCELERATION_NONE=0`, `ANY=1`, `D3D11=2`, `VAAPI=3`, `MFX=4` |
| `CAP_PROP_HW_DEVICE` | 51 | "(open-only) Hardware device index" |
| `CAP_PROP_N_THREADS` | 70 | "(open-only) maximum number of threads… 0 = as many as CPU cores (FFmpeg only)" |
| `CAP_PROP_BUFFERSIZE` | 38 | (not honoured by every backend; do not rely on it for RTSP latency) |

"Open-only" properties must be passed in the `params` list of the `VideoCapture(url, cv2.CAP_FFMPEG, [prop, value, ...])` constructor, not with `set()` afterwards.

### 4.3 Best-practice ingest design (inference, consistent with the sources above)

1. **One grabber thread (or process) per camera.** Loop on `grab()`/`read()` continuously and overwrite a single-slot "latest frame" holder that stores the frame, a monotonic timestamp and a sequence number. The inference workers pull the latest frame and never queue stale ones. This prevents RTSP buffer build-up and latency drift.
2. **Explicit timeouts.** Set `CAP_PROP_OPEN_TIMEOUT_MSEC` to about 5,000 and `CAP_PROP_READ_TIMEOUT_MSEC` to about 3,000–5,000, plus `rtsp_transport;tcp`. TCP avoids UDP packet loss and the smeared frames it causes on Wi-Fi or busy LANs.
3. **Reconnect with exponential backoff and jitter**, for example 1 → 2 → 4 → … capped at 30–60 s. Release the old capture, log camera state transitions, and surface "camera offline" in the UI and health endpoint.
4. **Watchdog.** If no new frame arrives within N seconds although `read()` returns (a frozen stream), force a reconnect.
5. **Sub-stream for detection, main stream for OCR.**
   - Most IP cameras expose a second RTSP profile, typically D1 or 640×360 at configurable fps.
   - Run vehicle detection, tracking and zone logic on the sub-stream at 5–10 fps.
   - When a track enters the plate-capture zone, take the *latest* main-stream frame for plate crop and OCR.
   - Keep the main stream connected but decode it only while needed, or decode only keyframes otherwise.
   - Frigate documents the same pattern: detect on a sub-stream, about 5 fps, with detect resolution matched to object size (https://docs.frigate.video/frigate/camera_setup).
   - Timestamps on the two streams are not synchronised. Match by arrival time and tolerate about 100–300 ms skew (inference).
6. **Motion and zone gating.** Compute a cheap frame difference or MOG2 on a downscaled grey ROI (for example 320 px wide). Run the detector only when motion exceeds a threshold inside the configured zones, or at a low heartbeat rate (1 fps) to keep tracks alive for stopped cars. Frigate uses the same motion-gated design and recommends masking timestamp overlays so they are not read as plates (https://docs.frigate.video/configuration/license_plate_recognition).
7. **Hardware decode.** Try `CAP_PROP_HW_ACCELERATION=VIDEO_ACCELERATION_ANY` and verify that it took effect. If the pip build lacks D3D11VA, the fallback is an FFmpeg subprocess with `-hwaccel d3d11va` or `qsv`. Frigate warns there is "no CPU fallback if hardware acceleration fails" in its pipeline (https://docs.frigate.video/configuration/hardware_acceleration_video), so keep a software fallback path.

### 4.4 Decode cost: 1080p vs 720p

- **No primary-source per-stream CPU figure for software H.264 decode on the i7-1165G7 was found (UNVERIFIED).**
- Inference only: software decode cost scales roughly with pixels per second. 1920×1080 is 2.25× the pixels of 1280×720, and 9× those of 640×360.
- Decoding 6 × 1080p25 main streams continuously in software would take a substantial share of a 4-core mobile CPU before any inference runs. That is the main argument for sub-streams plus on-demand main-stream decode, or for QSV/D3D11VA.
- **Action:** measure with `ffmpeg -benchmark -i rtsp://… -f null -` (and `-hwaccel d3d11va`) on site, per resolution.

---

## 5. Edge and production frameworks (reference)

| Framework | Licence | Hardware / OS | LPR relevance | When it would be worth it |
|---|---|---|---|---|
| **NVIDIA DeepStream 9.2** | Source code Apache-2.0, docs CC-BY-4.0. Release binaries are under the **NVIDIA SDK licence agreement**. `src/3rdparty` is LGPL. | **NVIDIA dGPU or Jetson only.** x86 requires Ubuntu 24.04, CUDA 13.2, TensorRT 10.16. **No native Windows** (Docker in WSL2 only). | The TAO sample apps include an LPR category, plus `deepstream-nvocdr-app` | Only if the site moves to an NVIDIA GPU or Jetson box with more than ~8 cameras. https://github.com/NVIDIA/DeepStream |
| **Savant** | Apache-2.0 | "require Nvidia hardware". 0.5.x is production (DeepStream 7.0); 0.6.x is dev, "NOT recommended for production". | – | Same as DeepStream. https://github.com/insight-platform/Savant |
| **Intel DL Streamer** | MIT | Intel CPU/GPU/NPU. Ubuntu 22.04/24.04/26.04 **and Windows 11**. | `gvadetect`, `gvaclassify`, `gvatrack` elements. No LPR sample listed. | When Python decode or copying becomes the bottleneck. It keeps decode (VA/QSV) → inference (OpenVINO) → tracking on the iGPU without host copies. Integration cost is high (GStreamer on Windows). https://github.com/open-edge-platform/dlstreamer |
| **Frigate (0.18 docs)** | **MIT** (the "Frigate" name and logo are trademarks) | Docker-centric NVR. Detectors on CPU/GPU/accelerators. | **Built-in LPR**: a YOLOv9 plate detector plus PaddleOCR-based recogniser. Needs ≥4 GB RAM and AVX+AVX2. Has a regex `format` option and a dedicated `lpr` camera type. | A useful **reference design** (sub-stream detect, motion gating, masks, plate-format regex). It is not a drop-in for car-wash workflow, billing or Indian multi-line plates. https://github.com/blakeblackshear/frigate ; https://docs.frigate.video/configuration/license_plate_recognition |

**Verdict (inference):** with one Windows PC, an Intel iGPU and 4–6 cameras, a **well-structured Python service is the right choice**. It needs:
- per-camera grabber threads
- a shared inference worker pool with bounded queues
- an OpenVINO or INT8 ORT backend
- clear health metrics

The frameworks above pay off only with NVIDIA hardware, or at camera counts where zero-copy GPU pipelines become necessary.

---

## 6. Plate-quality / best-frame selection and multi-frame fusion

| Technique | Evidence | Notes for this product |
|---|---|---|
| **Temporal redundancy / voting across frames** | Laroca et al., "Leveraging Model Fusion for Improved License Plate Recognition", CIARP 2023 (arXiv:2309.04331). Fusing up to 12 recognition models by "selecting the most confident prediction or employing majority vote-based strategies" "reduces considerably the likelihood of obtaining subpar performance". For time-tolerant applications, "combine 4-6 models". https://arxiv.org/abs/2309.04331 | The same voting logic applies across *frames* of one track. This is cheaper than multiple models on a CPU. |
| **Majority Vote by Character Position (MVCP)** | Nascimento et al., "Toward Advancing License Plate Super-Resolution in Real-World Scenarios: A Dataset and Benchmark", arXiv:2505.06393 (May 2025; accepted J. Brazilian Computer Society). UFPR-SR-Plates: 10,000 tracks, 100,000 LR/HR images. LCDNet + MVCP: 1.7% (LR) → 31.1% (SR); fusing 5 SR images: up to 44.7%. https://arxiv.org/abs/2505.06393 | The low absolute numbers reflect an extreme low-resolution benchmark. The relative gain from multi-frame voting is the transferable point. |
| **Multi-frame restoration (optical-flow alignment)** | Na et al., "MF-LPR²: Multi-Frame License Plate Image Restoration and Recognition using Optical Flow", arXiv:2508.14797 (Aug 2025; CVIU). 86.44% accuracy vs 14.04% for the best single-frame baseline and 82.55% for the best multi-frame baseline, on their RLPR dataset (200 sequences). https://arxiv.org/abs/2508.14797 | Strong gains on dash-cam LR plates. Probably too heavy for CPU at 6 streams. Consider it only for an offline "re-read" of rejected events. |
| **Best-frame selection by sharpness / IQA** | Parsa et al., arXiv:2508.01387 (Aug 2025): the pipeline "filters to sharp frames" before VLM-based recognition. 91.67% ALPR top-1 on their smartphone set, 83.05% on UFPR-ALPR. https://arxiv.org/abs/2508.01387 | Supports gating on sharpness. The VLM approach itself is not suitable for CPU. |
| **Sharpness metric: variance of Laplacian** | Pech-Pacheco et al., "Diatom autofocusing in brightfield microscopy: a comparative study", ICPR 2000, DOI 10.1109/ICPR.2000.903548 (bibliographic record verified; full text not read, so the metric wording is **UNVERIFIED** against the paper itself). | The standard cheap focus measure: `cv2.Laplacian(gray, CV_64F).var()`. Normalise by crop size and contrast. |
| Single-frame ALPR baselines | Laroca et al., IJCNN 2018 (arXiv:1802.09567): 93.53% on SSIG and 78.33% on UFPR-ALPR, at 47 and 35 FPS. Laroca et al., IET ITS 2021 (arXiv:1909.01754): 96.9% average across 8 datasets, layout classification plus post-processing heuristics. | Layout and format heuristics (Indian `AA00AA0000`, BH-series, two-row plates) are a proven post-processing step. |

**Recommended per-track pipeline (inference):**
1. For each plate crop in a track, compute a quality score: plate height in pixels (hard minimum, for example ≥20–25 px character height, to be tuned), normalised Laplacian variance, detector confidence, frontalness (aspect ratio vs the expected plate) and an over-exposure ratio.
2. Keep the **top-K (for example 3–5) crops**, spread in time to decorrelate errors. Run OCR only on these. This also saves CPU compared with OCR on every frame.
3. Fuse with **confidence-weighted character-position voting**, aligning strings of different length by edit distance. Validate against the Indian RTO format regex and state codes. Reject or flag strings that fail.
4. Output the fused string, a **plate-level confidence** (section 7), the supporting crop IDs and the best crop image for audit.

---

## 7. Confidence calibration and auto-accept threshold

### 7.1 Calibration methods

| Method | Reference | Use |
|---|---|---|
| Temperature scaling (1-parameter Platt) + reliability diagrams / ECE | Guo, Pleiss, Sun, Weinberger, "On Calibration of Modern Neural Networks", ICML 2017, arXiv:1706.04599. Modern networks "are poorly calibrated"; temperature scaling is "surprisingly effective". https://arxiv.org/abs/1706.04599 | Calibrate per-character softmax (CTC/attention) logits on a held-out set. |
| Isotonic regression (PAV) | Zadrozny & Elkan, "Transforming classifier scores into accurate multiclass probability estimates", KDD 2002, pp. 694–699 (citation verified via secondary indexes; https://www.cs.cornell.edu/courses/cs678/2007sp/ZadroznyElkan.pdf) | Map the **fused plate-level score**, whatever its form (for example min character probability × vote agreement × quality), to P(correct). Monotone and non-parametric. Needs several hundred labelled plates or more. |
| Selective classification with a guaranteed risk | Geifman & El-Yaniv, "Selective Classification for Deep Neural Networks", arXiv:1705.08500 (2017). Example: "2% error in top-5 ImageNet classification can be guaranteed with probability 99.9%" at ~60% coverage. https://arxiv.org/abs/1705.08500 | The formal framework for "auto-accept vs send to review" with a bounded error rate. |
| Learn-then-Test (risk control via multiple testing) | Angelopoulos, Bates, Candès, Jordan, Lei, arXiv:2110.01052 (2021). https://arxiv.org/abs/2110.01052 | Gives a finite-sample guarantee when *choosing* the threshold from many candidates. This avoids the optimistic bias of picking the best-looking threshold on the same data. |

### 7.2 Setting the auto-accept threshold for a maximum wrong-accept rate

Definition: **wrong-accept rate (WAR)** = (auto-accepted plates whose text is wrong) / (auto-accepted plates).

Procedure (inference, based on the references above):
1. Build a **site-representative labelled calibration set**: plate-level events after fusion, sampled across day/night, cameras and weather. Keep it separate from training *and* from the set used to fit temperature or isotonic calibration.
2. For each candidate threshold *t*, count n(t) = accepted events and k(t) = wrong among them.
3. Compute the **one-sided 95% Clopper–Pearson upper bound** U(t) on WAR. Clopper & Pearson, "The use of confidence or fiducial limits illustrated in the case of the binomial", *Biometrika* 26(4):404–413, 1934, DOI 10.1093/biomet/26.4.404.
4. Choose the *lowest* t (maximum coverage) with U(t) ≤ target WAR. To guard against multiple-comparison optimism, scan thresholds from strict to lax and stop at the first failure (fixed-sequence testing, as in Learn-then-Test), or confirm the chosen t on a fresh hold-out set.
5. Re-validate monthly, and after any model, camera or firmware change. Monitor the live WAR through the manual-review queue, by randomly auditing a few percent of auto-accepted reads.

**Rule of three:** if 0 errors are seen in n accepted reads, the 95% upper bound ≈ 3/n. Source: Hanley & Lippman-Hand, "If nothing goes wrong, is everything all right? Interpreting zero numerators", *JAMA* 249(13):1743–1745, 1983, DOI 10.1001/jama.1983.03330370053031 (citation verified via https://jamanetwork.com/journals/jama/article-abstract/389714 and secondary sources).

Exact Clopper–Pearson upper bounds, computed for this report (exact binomial, bisection):

| Accepted n | Wrong k | Observed WAR | One-sided 95% upper bound | Two-sided 95% CI upper limit |
|---|---|---|---|---|
| 300 | 0 | 0% | 0.994% | 1.222% |
| 500 | 0 | 0% | 0.597% | 0.735% |
| 1,000 | 0 | 0% | 0.299% | 0.368% |
| 1,000 | 1 | 0.10% | 0.473% | 0.556% |
| 1,000 | 3 | 0.30% | 0.774% | 0.874% |
| 2,000 | 5 | 0.25% | 0.525% | 0.582% |
| 3,000 | 0 | 0% | 0.100% | 0.123% |
| 5,000 | 10 | 0.20% | 0.339% | 0.367% |

**Implications:**
- To *claim* WAR ≤ 1% with 95% confidence you need at least **300** accepted, all-correct calibration events.
- A claim of ≤ 0.5% needs about 600 (0 errors) or about 2,000 (≤5 errors).
- A claim of ≤ 0.1% needs at least **3,000** error-free events.
- The audit report should state any WAR target together with the n and k behind it.

---

## 8. Source list (all accessed 2026-12-16)

**PyPI JSON metadata:**
- https://pypi.org/pypi/trackers/json
- https://pypi.org/pypi/norfair/json
- https://pypi.org/pypi/motpy/json
- https://pypi.org/pypi/boxmot/json
- https://pypi.org/pypi/onnxruntime/json
- https://pypi.org/pypi/onnxruntime-openvino/json
- https://pypi.org/pypi/onnxruntime-ep-openvino/json
- https://pypi.org/pypi/onnxruntime-directml/json
- https://pypi.org/pypi/onnxruntime-windowsml/json
- https://pypi.org/pypi/openvino/json
- https://pypi.org/pypi/nncf/json
- https://pypi.org/pypi/av/json
- https://pypi.org/pypi/opencv-python-headless/json
- https://pypi.org/pypi/opencv-python/json
- https://pypi.org/pypi/supervision/json
- https://pypi.org/pypi/filterpy/json
- https://pypi.org/pypi/lap/json
- https://pypi.org/pypi/ultralytics/json (AGPL-3.0, for reference)

**Wheel content listings:** inspected via the zip central directory over HTTP range requests, for `onnxruntime-1.32.0-cp312-win_amd64`, `onnxruntime_openvino-1.24.1-cp312-win_amd64`, `onnxruntime_ep_openvino-1.9.0-py3-none-win_amd64`, `onnxruntime_directml-1.24.4-cp312-win_amd64` and `av-19.1.0-cp312-abi3-win_amd64`.

**Tracker repositories and papers:**
- https://github.com/roboflow/trackers
- https://github.com/noahcao/OC_SORT
- https://github.com/ifzhang/ByteTrack
- https://github.com/NirAharon/BoT-SORT
- https://github.com/GerardMaggiolino/Deep-OC-SORT
- https://github.com/dyhBUPT/StrongSORT
- https://github.com/ymzis69/HybridSORT
- https://github.com/abewley/sort
- https://github.com/wmuron/motpy
- https://github.com/tryolabs/norfair
- https://github.com/mikel-brostrom/boxmot
- arXiv: 2110.06864, 2206.14651, 2302.11813, 2202.13514 (HTML v2), 2308.00783

**Re-ID:**
- https://github.com/JDAI-CV/fast-reid and its MODEL_ZOO.md
- https://github.com/JDAI-CV/VeRidataset
- https://vehiclereid.github.io/VeRi/

**ORT, OpenVINO and Intel:**
- https://onnxruntime.ai/docs/execution-providers/OpenVINO-ExecutionProvider.html
- https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html
- https://onnxruntime.ai/docs/install/
- https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html
- https://pypi.org/project/onnxruntime-openvino/
- https://pypi.org/project/onnxruntime-ep-openvino/
- https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html
- https://docs.openvino.ai/2026/openvino-workflow/model-optimization-guide/quantizing-models-post-training/basic-quantization-flow.html
- https://github.com/openvinotoolkit/openvino/releases
- https://huggingface.co/OpenVINO/yolox_s-int8-ov
- Intel ARK i7-1165G7 (URL in section 3.1)

**Video:**
- https://github.com/opencv/opencv/blob/5.x/modules/videoio/src/cap_ffmpeg_impl.hpp (and the 4.x branch)
- https://github.com/opencv/opencv/blob/4.x/modules/videoio/include/opencv2/videoio.hpp
- https://github.com/opencv/opencv/wiki/Video-IO-hardware-acceleration
- https://github.com/opencv/opencv-python
- https://github.com/PyAV-Org/PyAV
- https://github.com/pyav-org/pyav-ffmpeg
- https://pyav.basswood.io/docs/stable/overview/installation.html

**Frameworks:**
- https://github.com/NVIDIA/DeepStream
- https://github.com/insight-platform/Savant
- https://github.com/open-edge-platform/dlstreamer
- https://github.com/blakeblackshear/frigate
- https://docs.frigate.video/configuration/license_plate_recognition
- https://docs.frigate.video/frigate/camera_setup
- https://docs.frigate.video/configuration/hardware_acceleration_video

**ANPR and calibration papers:**
- arXiv: 1802.09567, 1909.01754, 2309.04331, 2505.06393, 2508.14797, 2508.01387, 1706.04599, 1705.08500, 2110.01052
- Pech-Pacheco et al., ICPR 2000 (DOI 10.1109/ICPR.2000.903548)
- Zadrozny & Elkan, KDD 2002
- Clopper & Pearson, Biometrika 1934 (DOI 10.1093/biomet/26.4.404)
- Hanley & Lippman-Hand, JAMA 1983 (DOI 10.1001/jama.1983.03330370053031)

### UNVERIFIED items (consolidated)

- Tracker HOTA/IDF1 on UA-DETRAC: not found in primary sources.
- The OpenVINO version bundled in `onnxruntime-ep-openvino` 1.9.0.
- `onnxruntime-windowsml` package layout and coexistence.
- Whether the `opencv-python(-headless)` pip FFmpeg build supports D3D11VA hardware decode.
- QSV/D3D11VA support and the exact licence configuration (GPL vs LGPL) of the FFmpeg bundled in PyAV 19.1.0 wheels. GPL is inferred from the bundled libx264/libx265.
- Any YOLOX/YOLO INT8-vs-FP32 speed-up on the i7-1165G7.
- Per-stream CPU cost of 1080p vs 720p H.264 software decode on this CPU.
- The exact variance-of-Laplacian wording in Pech-Pacheco et al. 2000.

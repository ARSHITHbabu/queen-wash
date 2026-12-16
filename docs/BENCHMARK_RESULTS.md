# Benchmark results: before and after the audit

* **Date:** 2026-12-16.
* **Hardware:** Intel i7-1165G7 laptop (4C/8T, power-managed), 31.7 GB RAM, Windows 11 Pro.
* **Software:** onnxruntime 1.32 CPU, 4 threads.
* **Inputs:** same data and same machine for every comparison. Raw data is in `docs/evaluation/`.
* **Labels:**
  * **Before** = tag `baseline-pre-audit` behaviour: yolo-v9 detector; policy 0.85 with support 2 or ≥ 0.97; no format gate; support counted the same engine twice.
  * **After** = the audited default: tinylens-small; policy 0.85, **strict** (no single-engine acceptance), format gate, distinct-engine support.

## 1. Accuracy on real Indian plates: Bapatla test split (487 images, held out)

From DATASET_EVALUATION.md (`evaluation/dataset_eval.json`).

| Metric | Before | After |
|---|---|---|
| Plate found | 77.8 % | **85.2 %** |
| Exact read (any) | 42.9 % | **45.0 %** |
| Mean character accuracy | 0.602 | **0.651** |
| Correct automatic acceptance | 36.8 % (179 images) | **4.1 %** (20 images) |
| **Wrong automatic identifications** | **23 (4.7 % of images; 95 % upper bound 6.6 %)** | **0 (95 % upper bound 0.61 %)** |
| Sent to staff review | 34.1 % | 79.7 % |
| No read at all | 22.8 % | 16.0 % |

* **Gain:** wrong automatic identification of a vehicle, the audit's first priority, went from about 1 in 21 images to none measured.
* **Cost:** most reads now need a one-tap staff confirmation.
* **Middle ground:** between the two sits "0.97 + gate", which keeps about 37 % auto-accept but 10 wrong accepts (2.1 %). The owner can choose it in Settings, accepting that risk (ACCURACY_IMPROVEMENTS.md).

## 2. Phase-1 sample set (29 plates in 28 photos, mostly Kerala; Wikimedia Commons)

Small and not held out (phase 1 tuned on it), so use it for regression checks only.

| Metric | Before | After, policy 0.97 + gate | After, strict default |
|---|---|---|---|
| Plates read exactly | 82.8 % (24) | 79.3 % (23) | 79.3 % (23) |
| Auto-accepted under policy | 75.9 % (22) | 62.1 % (18) | 27.6 % (8) |
| Wrong automatic identifications under policy | 0 | 0 | 0 |
| Mean character accuracy | 0.884 | 0.838 | 0.838 |

**Negative result, reported as found.** On this Kerala-heavy sample, tinylens-small missed 2 plates that yolo-v9 found (a car after a flood; an Ambassador taxi grille) and found 1 it missed (a painted jeep plate). That is net −1 of 29, not statistically meaningful on its own, but it is the more Kerala-like data.

The format gate also routes genuine older plates to review: 3-digit serials such as `KL54C892` and `KL06D827`, and series-less government plates such as the KSRTC bus `KL159051`. That is the gate's real cost.

Files: `evaluation/anpr_eval.json` (before), `evaluation/sample29_after_audit_0.97/`, `evaluation/sample29_after_audit_strict/`.

### Negative result: tinylens-base

The larger tinylens model (publisher AP50 85.3 vs 83.4 for small) was evaluated on the same 847 images after the main runs. On the test split it found fewer plates (71.5 % vs 85.2 %), read fewer exactly (37.6 % vs 45.0 %), had lower character accuracy (0.539 vs 0.651) and more images with no read (30.0 % vs 16.0 %). Calibration split: found 74.4 %, exact 42.8 %. Under the shipped policy it also had 0 wrong accepts (auto-accept 4.7 %). It was therefore not adopted. The probable cause (not investigated) is a domain shift between Open Images and close-up Indian phone photos, which a published AP50 cannot reveal.

## 3. Latency per image (60 Bapatla test images, about 9 MP)

| Detector | Plate-detection stage median | Pipeline median | Pipeline p95 | Model load |
|---|---|---|---|---|
| yolo-v9-t-640 (before) | 394 ms | 1502 ms | 3975 ms | 1.8 s |
| **tinylens-small (after)** | 419 ms | 1805 ms | 5159 ms | 2.4 s |
| tinylens-base | 767 ms | 1659 ms | 3587 ms | 1.6 s |

* Pipeline time includes OCR, which runs once per plate found. tinylens finds more plates, so it does more OCR. The detector itself costs about the same as yolo-v9.
* **Noise:** the laptop's power management makes p95 noisy.
* **Contaminated runs:** sample-set latencies in §2 (2.7–3.1 s) were measured while another evaluation was running and are **not** comparable.

## 4. Throughput with several cameras

From MULTI_CAMERA_PERFORMANCE.md: tinylens-small, 5 fps target per camera, 40 s per configuration.

| Streams | Total analysed fps, busy traffic (locked / parallel) | Total analysed fps, plate-heavy (locked / parallel) |
|---|---|---|
| 1 | 2.03 / 1.93 | 1.48 / 1.51 |
| 2 | 2.36 / 2.77 | 1.60 / 2.13 |
| 3 | 2.42 / 2.92 | – |
| 4 | 2.54 / 3.28 | 1.45 / 1.69 |
| 6 | 2.64 / 3.44 | 1.36 / 1.79 |

* CPU use: 70–100 %. Peak RSS: 0.5–2.2 GB.
* **Conclusion:** the CPU saturates with one camera, and the 5 fps target is not met.
* **Mitigations:**
  * Motion gating (added): idle cameras cost about 10 % of active ones.
  * Hardware sizing: see HARDWARE_REQUIREMENTS.md.
* No before/after: the stream benchmark did not exist before the audit, and it was run once with the new default.

## 5. Tracking (synthetic, exact ground truth; 150 seeds per cell)

From TRACKING_EVALUATION.md. Gap-aware prediction reduced ID switches in every drop-out case and changed nothing without drop-outs. Examples:

| Scenario | Before (ID switches per 100 vehicles) | After |
|---|---|---|
| crossing, 5 fps, 40 % drop-out | 90.7 | 17.7 |
| queue, 5 fps, no drop-out | 23.1 | 3.3 |
| queue, 2 fps, 20 % drop-out | 122.2 | 76.3 |

## 6. Reliability and functional checks

| Check | Before | After |
|---|---|---|
| Concurrent browser use | HTTP 500 "database is locked"; reads blocked up to 10 s by a long write | No lock errors. Regression test passes. |
| Dead RTSP camera detection | 30.0 s per attempt | 5.1 s |
| Browser suite (all 14 pages, 3 roles) | – | 146 passed, 0 failed, 1 not tested; 0 console, page or request errors |
| Backend tests (full suite incl. real-model slow tests) | 82 | 121 passed |
| Demonstrations A–K | 33/33 | 33/33 |

## 7. Not measured

* Accuracy on Queen Wash's own cameras.
* Night, IR, rain and foam.
* Multi-frame video accuracy against labels.
* INT8 or OpenVINO.
* Desktop CPUs.
* Real RTSP decode cost.
* Long-run stability.

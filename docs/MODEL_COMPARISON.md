# Model comparison per pipeline stage

* **Date:** 2026-12-16.
* **"Measured":** run in this repository on the i7-1165G7 laptop (4 cores / 8 threads, power-managed, Windows 11, onnxruntime 1.32 CPU, 4 threads).
* **Everything else:** publisher-reported, and labelled so. Sources are in research/models_and_licences.md.

## 1. Plate detector (the stage that blocked commercial use)

| | yolo-v9-t-640 (pre-audit) | **tinylens-small (adopted)** | tinylens-base |
|---|---|---|---|
| Architecture | YOLOv9-t, end-to-end NMS | D-FINE nano (DETR family) | D-FINE small |
| Weights licence | **Unclear** | Apache-2.0 | Apache-2.0 |
| File size | 7.8 MB | 18.0 MB | 44.7 MB |
| Model load (measured, whole pipeline) | 1.8 s | 2.4 s | 1.6 s |
| Plate-detection stage per image, median (measured, 60 test images, includes vehicle-crop searches) | 394 ms | 419 ms | 767 ms |
| Whole pipeline per image, median / p95 (measured, same 60 images) | 1502 / 3975 ms | 1805 / 5159 ms | 1659 / 3587 ms |
| Plate found (Bapatla test, measured) | 77.8 % | **85.2 %** | 71.5 % |
| Exact read, any (test) | 42.9 % | **45.0 %** | 37.6 % |
| Mean character accuracy (test) | 0.602 | **0.651** | 0.539 |
| No read at all (test) | 22.8 % | **16.0 %** | 30.0 % |
| Wrong auto-accepts, shipped policy (test) | 0 (auto-accept 4.9 %) | 0 (auto-accept 4.1 %) | 0 (auto-accept 4.7 %) |
| Publisher-reported | mAP50 0.958 on its own validation set | Open Images AP50 83.4, about 22 ms CPU (publisher's machine) | AP50 85.3, about 54 ms CPU |
| Decision | **REPLACE** (licence) | **ADOPT** | **Not adopted** (measured worse) |

**Notes on the latency numbers:**

* **Not comparable across rows in absolute terms.** OCR runs once per plate found, so a detector that finds more plates also spends more time in OCR. Whole-pipeline time therefore reflects both speed and recall.
* **High variance:** the laptop's power management makes p95 noisy.
* **Plate-detection stage:** tinylens-small costs about the same as yolo-v9 (+6 %). Base costs about 2× as much.

## 2. Vehicle detector

| | **YOLOX-S (retained)** | YOLOX-tiny | RF-DETR N/S, D-FINE N/S, RT-DETRv2, PicoDet |
|---|---|---|---|
| Licence | Apache-2.0 | Apache-2.0 | Apache-2.0 (RF-DETR N/S/M/L only) |
| COCO AP (publisher) | 40.5 | 32.8 | 42.8–53.0 |
| Measured stage time | about 250 ms per image (9 MP photos, resized) | not measured in this audit | not measured |
| Decision | RETAIN | Option for more cameras (lower accuracy) | RESEARCH REQUIRED. Vehicle detection is not the measured bottleneck, and the plate is what identifies a vehicle. |

## 3. OCR

| | fast-plate-ocr cct-s-v2 | PP-OCRv6 small (RapidOCR) | Awiros/anpr-ocr | PP-OCRv6 medium |
|---|---|---|---|---|
| Licence | MIT | Apache-2.0 | Apache-2.0 (repo) | Apache-2.0 |
| India in training data | **No** (maintainer) | General text | **Yes** (Indian 1- and 2-row) | General text |
| Role measured here | Rarely correct alone on Indian plates. Its main value is as the corroborating second engine. | Carries most correct reads, and also **all** wrong single-engine accepts | not evaluated (no ONNX; 37M parameters) | not evaluated |
| Stage time (measured, both engines, per image) | about 0.9–1.1 s combined with RapidOCR (both engines, original + low-light pass) | | – | – |
| Decision | RETAIN; fine-tune on Indian crops (RESEARCH REQUIRED: needs data) | RETAIN | RESEARCH REQUIRED: ONNX conversion and CPU cost | Not pursued |

## 4. Tracker

| | **In-house ByteTrack-style + gap-aware (retained, improved)** | OC-SORT reference | boxmot | norfair |
|---|---|---|---|---|
| Licence | Own code | MIT | AGPL-3.0 | BSD, but pins numpy < 2 |
| Measured | See TRACKING_EVALUATION.md | Not run | Rejected (licence) | Rejected (dependency conflict) |

## 5. Summary decision matrix (models)

| Component | Verdict |
|---|---|
| YOLOX-S vehicle detector | RETAIN |
| yolo-v9 plate detector | **REPLACE** → tinylens-small |
| tinylens-base | **Rejected on measurement:** lower recall and exact-read rate than both other detectors on this data, and about 2× slower detection stage (negative result: the larger model with the higher published AP50 was worse here) |
| fast-plate-ocr | RETAIN + fine-tune (needs site data) |
| PP-OCRv6 small | RETAIN |
| Awiros Indian OCR | RESEARCH REQUIRED |
| INT8 / OpenVINO acceleration | RESEARCH REQUIRED (no measurements yet) |
| Tracker | OPTIMISE (done) |

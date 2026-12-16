# Model selection

Audience: whoever maintains or replaces the recognition pipeline. All facts below were checked on 2026-12-16 against the linked sources; items we could not verify are marked **unverified**. Measured accuracy is in [evaluation/ANPR_EVALUATION.md](evaluation/ANPR_EVALUATION.md).

> **Superseded in part by the December 2026 audit.**
> * The default plate detector is now `tinylens-license-plate-detector-small` (Apache-2.0); yolo-v9 is evaluation-only.
> * The acceptance policy now adds a truncation/format gate, counts **distinct engines** as support, and defaults to **strict** corroboration (`uncorroborated_threshold` = 1.0, so a single engine is never auto-accepted).
>
> See TECHNICAL_AUDIT.md, COMMERCIAL_LICENSING_AUDIT.md and ACCURACY_IMPROVEMENTS.md. This document is kept as the phase-1 record.

## Constraints that drove the choice

- CPU only (development machine: Intel i7-1165G7, 8 threads, no GPU), Windows first, no system-wide installs.
- Commercial use intended, so licence clarity matters as much as accuracy.
- Must run through **onnxruntime** (one small runtime, no PyTorch in production).
- Indian plates, including **two-line** plates (bikes, autos, lorries), yellow/green/black variants and BH series.

## Pipeline as built

| Stage | Model | File(s) | Licence | Commercial status |
|---|---|---|---|---|
| Vehicle detection | YOLOX-S (Megvii), official ONNX, 640×640, COCO | `models/vehicle/yolox_s.onnx` (YOLOX-tiny also downloaded as a faster option) | Apache-2.0 — https://github.com/Megvii-BaseDetection/YOLOX | Cleared |
| Plate detection (default since audit) | `tinylens-license-plate-detector-small` (D-FINE) | `models/plate_detector/tinylens-.../*.onnx` | Apache-2.0 | Cleared (new publisher; provenance documented) |
| Plate detection (phase 1, evaluation only) | open-image-models `yolo-v9-t-640-license-plate-end2end` | only with `download_models.py --include-unlicensed` | Code MIT; **weights licence unclear** | **NOT CLEARED** — see below |
| Plate OCR (primary) | fast-plate-ocr `cct-s-v2-global-model` | `models/ocr/fast_plate_ocr/cct-s-v2-global-model/` | MIT (code and weights, per maintainer) — https://github.com/ankandrew/fast-plate-ocr | Cleared (maintainer statement; README update pending) |
| Plate OCR (second engine) | RapidOCR with PaddleOCR PP-OCRv6 small det + rec | bundled in the `rapidocr` 3.10.1 wheel | Apache-2.0 — https://github.com/RapidAI/RapidOCR | Cleared |
| Tracking | Own ByteTrack-style IoU tracker (`backend/app/vision/tracker.py`) | — | Project code | Cleared |

SHA-256 hashes and sizes of every weight file are recorded in `models/MANIFEST.json` by `scripts/download_models.py`. The registry (`backend/app/vision/registry.py`) exposes the licence and commercial status of each component to the UI (AI Recognition page and System Health), where non-cleared components are shown in red.

### Why each was chosen

**YOLOX-S.** Official prebuilt ONNX files (opset 11), Apache-2.0, ~27 GFLOPs, and pre/post-processing we verified against the reference code (BGR 0–255, top-left letterbox with 114, stride 8/16/32 grid decode, obj×cls scores). COCO classes map to CAR / BIKE / BUS / LORRY; autos are often classed as LORRY or CAR, and staff can correct the vehicle type.

**fast-plate-ocr.** Small (5 MB), fast, outputs per-character probabilities (used as real confidence scores). **Weakness:** the maintainer states India was not in the training data ("I didn't include Indian license plate, so I expect the performance to be poor in the v2 models" — https://github.com/ankandrew/fast-plate-ocr/issues/89) and there is no multi-row handling (issue #39). In our evaluation it frequently drops the last character.

**RapidOCR (PP-OCRv6).** A general text detector + recogniser. It handles two-line plates because it detects text lines separately; our code orders lines top-to-bottom and joins them. It often appends "IND" from the HSRP hologram strip, which the plate parser strips. Using two independent engines also gives **corroboration** (see acceptance policy).

**Ensemble rule.** Both engines read each plate crop; the reading that passes the Indian format validator with the highest model confidence is chosen. **Characters are never edited**: positional fixes (O↔0, I↔1, etc.) are only offered to staff as suggestions in the review queue.

### Acceptance policy (when a reading may change a visit automatically)

Implemented in `backend/app/domain/recognition_policy.py`, configurable in Settings:

- valid Indian format, **and**
- confidence ≥ `recognition.confidence_threshold` (0.85), **and**
- agreement ≥ `recognition.min_agreement` (0.6) across all reads of the track, **and**
- either support ≥ `recognition.min_support` (2 independent reads of exactly this plate — other engine and/or other frames) **or** confidence ≥ `recognition.uncorroborated_threshold` (0.97).

Anything else creates a NEEDS_REVIEW visit or review item. This rule was chosen from measurement: threshold-only accepted one wrong plate (`DL02SN625`, a truncated read at 0.922); requiring two engines to agree cut auto-accept recall from 0.83 to 0.45; the policy above gave 0 wrong accepts at 0.76 recall on our 29-plate test set. These are small-sample numbers, not a benchmark.

## The plate-detector licence problem (production blocker)

The only CPU-friendly ONNX plate detector we found with good accuracy is the open-image-models YOLOv9 model. Its maintainer says the weights "were trained with https://github.com/WongKinYiu/yolov9" (GPL-3.0) and "I'm not sure whether the exported weights have such license" (https://github.com/ankandrew/fast-alpr/issues/30), using a fork (https://github.com/ankandrew/open-image-models/issues/22) and ~11–15k images "scrapped from the web" (https://github.com/ankandrew/open-image-models/issues/14).

**It is fine for local evaluation, but must not go into commercial production until one of these is done:**

1. Obtain written clarification from the author, or
2. Train our own plate detector on a permissive base — e.g. MIT-licensed YOLO (https://github.com/MultimediaTechLab/YOLO), RF-DETR Nano/Small/Medium (Apache-2.0, https://github.com/roboflow/rf-detr), YOLOX (Apache-2.0) — using permissively licensed or our own captured data (see [DATASETS.md](DATASETS.md)).

Swapping is a configuration change: drop the new ONNX into `models/plate_detector/<name>/`, set `models.plate_detector` in Settings and press "Reload models" — provided the new model uses the same output format; otherwise add an adapter class next to `backend/app/vision/plate_detector.py` implementing the `PlateDetector` protocol (`backend/app/vision/types.py`).

## Alternatives considered

| Option | Licence | Why not (now) |
|---|---|---|
| Ultralytics YOLOv8/11/26 and community plate weights fine-tuned from them | AGPL-3.0 (https://www.ultralytics.com/license) | Copyleft obligations for a networked commercial product; avoided entirely. |
| boxmot trackers | AGPL-3.0 | Same. |
| `trackers` package (Roboflow ByteTrack) | Apache-2.0 | Depends on full `opencv-python`, conflicting with the headless build the OCR packages need; `supervision`'s own ByteTrack was removed in 0.31.0. We wrote a small tracker instead. |
| RF-DETR Nano (via open-image-models, ~120 MB ONNX) | Apache-2.0 (N/S/M only; other sizes PML 1.0) | Higher COCO AP (48.4) than YOLOX-S (40.5) but CPU latency unmeasured and likely much slower. Good upgrade candidate for vehicle detection. |
| D-FINE, RT-DETR | Apache-2.0 | No prebuilt ONNX; need PyTorch to export. |
| PaddleOCR full package | Apache-2.0 | 104 MB `paddlepaddle` wheel; RapidOCR runs the same PP-OCR models on onnxruntime. |
| EasyOCR, TrOCR | Apache-2.0 / checkpoint licence unverified | Need PyTorch; slow on CPU; EasyOCR last released 2024. |
| Indian-trained community models (krishnasidhvi/Capstone_DATA606, DushyantRajpurohit/indian-anpr, several Hugging Face repos) | AGPL, none, or unclear | Not usable commercially. **No Indian-trained plate model with both downloadable weights and a clear commercial licence was found.** |
| Cloud ANPR APIs | Paid | Excluded by the brief (no paid services); also sends customer vehicle images off-site. |

## Recommended path to production accuracy

1. Capture real footage at the branch (with signage/consent as required) and label plates, including two-line and BH plates.
2. Fine-tune `cct-s-v2-global-model` (MIT) on Indian crops; fast-plate-ocr supports custom training and plate configs.
3. Train a plate detector on a permissive base (above) to remove the licence blocker.
4. Re-run `scripts/evaluate_anpr.py` on a held-out set that was **never** used for training, and re-tune the acceptance policy from the measured wrong-accept rate.

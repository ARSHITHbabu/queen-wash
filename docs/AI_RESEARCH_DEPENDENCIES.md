# AI research dependencies

This document lists what the application **cannot fix with software alone**. Each item needs a new
or retrained model, new data, or site footage. Model, dataset, training and licensing research
belongs to the AI research track (Sachin). The application side has added safeguards so that each
gap causes manual work rather than wrong outcomes. Until the research lands, the shipped models stay
as they are:
- YOLOX-S (COCO) for vehicles;
- tinylens-small for plates;
- fast-plate-ocr cct-s-v2 plus RapidOCR PP-OCRv6 for reading.

All measurements come from `docs/evaluation/POST_FIX_BENCHMARK_RESULTS.md` and
`docs/evaluation/VEHICLE_CATEGORY_AND_ANPR_CAPABILITY_AUDIT.md`.

## Interface contract for any replacement model

So research output can be dropped in without changing the application:

| Stage | Where it plugs in | What it must return |
|---|---|---|
| Vehicle detector / classifier | `backend/app/vision/yolox_detector.py` (ONNX), class map to business categories in the same module | Boxes, a raw class name (stored as `ai_vehicle_class`), a confidence, and a mapping to the business categories CAR, BIKE, AUTO, VAN, LORRY, BUS, OTHER |
| Plate detector | `backend/app/vision/plate_detector.py` | Plate boxes with confidence |
| OCR engine | `backend/app/vision/ocr.py` (`EnsembleRecognizer`) | One or more readings with text, confidence, engine name and optional per-character confidence. Agreement is computed across **distinct engines**, so a second independent engine directly raises the auto-accept rate. |

What stays fixed:
- The category service (`vehicle_category_service.py`) treats every AI type as a *suggestion*.
- A business can opt in to auto-confirming specific types with `vehicle_category.ai_auto_confirm_types`. That should only be switched on for a type after site evaluation shows it is reliable.

## Dependencies

| # | Gap | Measured today | Why software cannot fix it | Needed from research | Safeguard in the app meanwhile | Status |
|---|---|---|---|---|---|---|
| R1 | **Auto-rickshaw classification** | 0/3 autos typed correctly; all typed LORRY | COCO has no auto-rickshaw class. A box-shape rule would be guessing (the brief forbids it). | Detector or classifier with an AUTO class, trained or fine-tuned on Indian traffic data with a licence that allows commercial use | AI type is a suggestion; billing blocked until staff confirm; prices come from the confirmed type only | PENDING AI RESEARCH |
| R2 | **Van / pickup / LCV classification** | 0/14 typed correctly (13 LORRY, 1 BUS) | Same: COCO "truck" covers pickups, vans and lorries | Classes for VAN and LCV (or a second-stage classifier on the vehicle crop) | Same as R1 | PENDING AI RESEARCH |
| R3 | **Low auto-accept rate** | 4.1 % of test images (20/487), with 0 wrong accepts | Acceptance needs two engines that agree and confidence ≥ 0.85; lowering the bar without evidence risks wrong plates | Better OCR for Indian plates (two-line, yellow/commercial, worn, angled); ideally a second strong engine; calibration on site footage | Strict policy kept; review queue shows ranked candidates and the selection reason; one-tap confirm of plate plus category | PENDING AI RESEARCH |
| R4 | **Two-line plates** (buses, autos, lorries) | Character accuracy 0.89–1.0 where read, but many reads are truncated or split | Engines read two-line plates as one line or drop a row. Row-splitting heuristics would need evaluation data per plate style. | A two-line-aware OCR model, or a plate-layout detector that returns the rows | Selection prefers complete readings over truncated ones (10 reads corrected, 0 made worse) | PENDING AI RESEARCH |
| R5 | **Series-less and government plates** (e.g. KL 15 9914) | Valid format, recognised and labelled correctly | It is impossible to tell a genuine series-less plate from an OCR read that dropped the series letters | Better character recall (R3), or site data on how common these plates are | Valid format with an explicit reason; acceptance only if `recognition.accept_series_less_registered` is on, the plate is registered exactly, and no lookalike with a series exists | MITIGATED THROUGH SAFE FALLBACK |
| R6 | **Fragmented tracks for large vehicles** | KURTC bus: one bus track plus two plate-only fragments | When the bus is detected, its plate sits just outside the bus box; tuning association margins needs footage from the real camera angles | Site footage; possibly a joint vehicle-and-plate detector | Duplicate events enrich the existing visit; plate-only text without a valid plate creates no visit; plates are attached only when exactly one vehicle is plausible | MITIGATED THROUGH SAFE FALLBACK |
| R7 | **Confidence calibration** | Thresholds chosen on public datasets (calibration n = 360) | Confidence scales differ by camera, lighting and plate style | Labelled site footage (a few hundred passes per camera) to re-fit thresholds | Shipped policy is conservative (0 wrong accepts on 847 public images) | BLOCKED BY SITE FOOTAGE |
| R8 | **Night / rain / glare** | Not measured on site | Needs footage from the actual cameras | Site footage; possibly IR cameras | Low-light enhancement pass (counted as the same engine, not as extra evidence) | BLOCKED BY SITE FOOTAGE |
| R9 | **Model licences for commercial use** | See `COMMERCIAL_LICENSING_AUDIT.md` | Legal review, not code | Licence confirmation for every model and any training dataset | Models are listed in the software bill of materials | PENDING AI RESEARCH |

## Data the AI research track will need from the site

1. Video from each camera position (CAM-1 entry, CAM-2 Bay 1, CAM-2B Bay 1→2, CAM-3 Bay 2 exit):
   - day, night and rain;
   - at least one full working day per camera.
2. Ground-truth plates and categories for a sample of those passes. The application's review history provides this: every staff correction or confirmation is stored with the original read and the image.
3. A count of autos, vans/LCVs, buses and lorries per week, to prioritise R1/R2.

## How to export confirmed labels from the application

- Every staff confirmation is audited: `visit.category_confirmed`, `review.confirm_plate` and plate corrections.
- Every event keeps the original read, the corrected plate and the image.
- A labelled set can be exported from the `recognition_events` and `visits` tables:
  - `plate_raw`, `corrected_plate`, `vehicle_class`;
  - `vehicle_type` with `vehicle_type_status = CONFIRMED`;
  - the snapshot and plate-crop media.

Only export with the site owner's consent, and follow the retention and privacy rules in `KNOWN_LIMITATIONS.md` ("Data, privacy and compliance").

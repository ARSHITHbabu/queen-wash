# ANPR approach comparison (A–F)

Audit date: 2026-12-16. "Measured" means measured in this repository on the i7-1165G7 test laptop; everything else is reasoning or vendor information, and is labelled as such.

## Approaches

| | Approach | Description |
|---|---|---|
| A | Modular, vehicle-first | Vehicle detector → plate detector on the vehicle crop → OCR → format validation |
| B | Direct plate detection | Plate detector on the full frame → OCR (no vehicle detector) |
| C | End-to-end | One network outputs plate text directly from the frame (text spotting / joint detection–recognition) |
| D | Multi-frame | Any of A/B per frame, plus tracking and fusion of reads across frames of the same vehicle |
| E | Hybrid local + external | Local pipeline, with a commercial service or camera as a second opinion for uncertain reads |
| F | Commercial SDK / ANPR camera | Replace the recognition stack with Plate Recognizer, Rekor, Sighthound, or Hikvision/Dahua ANPR cameras |

## What Queen Wash runs today

**B + A fallback, plus D for video.** Code: `backend/app/vision/analyzer.py`, `aggregator.py`, `tracker.py`.

* **Per frame:**
  * The plate detector runs on the full frame, and the vehicle detector runs alongside it.
  * Plates are associated with vehicles.
  * A large vehicle with no plate is searched again on its crop (`crop_search_min_side`).
* **OCR:** two engines (fast-plate-ocr + PP-OCRv6) read each plate crop.
* **Video:** reads are accumulated per track and voted on whole strings (D).
* **Acceptance:**
  * Requires format validity, confidence, and corroboration by two engines or two frames.
  * Since this audit, probably-truncated reads also go to review (ACCURACY_IMPROVEMENTS.md).
* **External ANPR cameras (E/F)** can already post reads through `/api/v1/ingest/events`. The recognition policy applies to them as well, so F is an *integration option* today, not a rewrite.

## Comparison

| Criterion | A | B | C | D (on top of A/B) | E | F |
|---|---|---|---|---|---|---|
| Accuracy on Indian plates | Bounded by the OCR (India not in its training data). Vehicle crop helps small or distant plates. | Same OCR bound. Full-frame detection misses small plates at 640 input. | No permissively licensed end-to-end model for Indian plates was found. **Not measurable.** | Improves recall and stability. Whole-string voting does not correct a consistently misread character. | Second opinion on the review queue only. | Vendor claims ≥ 98 % (Hikvision, under recommended installation) and India support (Plate Recognizer). **No independent India figures.** |
| Measured here | Partly: the crop fallback is part of the measured pipeline | Yes: the measured pipeline (DATASET_EVALUATION.md) | No | Tracker logic on synthetic data (TRACKING_EVALUATION.md). Multi-frame accuracy on real video is not measured (no labelled site video). | No | No (would need accounts or trials) |
| CPU cost | Higher: vehicle detector + plate detector + OCR | Lower | Unknown; usually heavier transformer models | Same per frame; fewer OCR calls with best-frame gating | Local cost + network | Near zero locally (camera) or SDK cost |
| Licence status | YOLOX Apache. Plate detector **blocked** (yolo-v9) unless replaced (tinylens Apache). OCR MIT/Apache. | Same | n/a | MIT in-house tracker | Vendor terms | Vendor terms. Rekor's OpenALPR heritage is AGPL for the open-source version. Commercial licences are paid. |
| Privacy | On-premises | On-premises | On-premises | On-premises | Images sent to a third party (cloud) unless the on-prem SDK is used | Camera/SDK on-prem possible. Plate Recognizer's on-prem SDK needs internet every 30 days for licence checks. |
| Recurring cost | None | None | None | None | Per lookup | Plate Recognizer Stream $35/camera/month (≈ $210/month for 6 cameras, vendor price 2026-12-16). ANPR cameras: one-off hardware (India price **UNVERIFIED**). |
| Lock-in / replaceability | Models swappable (registry + factory) | Same | – | – | Adapter on the ingest API | Ingest API already vendor-neutral |
| Explainability for review | Crops, per-engine reads and reasons shown to staff | Same | Lower | Track history | Mixed | Vendor confidence only |

## Decision

* **RETAIN B + A-fallback + D.** It is the only approach that can be measured, runs fully on site at no recurring cost, and keeps every component swappable. Its accuracy ceiling is the OCR's coverage of Indian plates, which a more complex architecture does not fix.
* **C: RESEARCH REQUIRED / not pursued.** No suitably licensed Indian end-to-end model exists, and it would remove the explainable intermediate steps that staff review relies on.
* **E: OPTIONAL.** A sensible future for reducing the review queue, if the owner accepts a per-lookup cost and the privacy trade-off. The integration point exists. Not implemented: no account, and it must not be presented as working without one.
* **F: VIABLE ALTERNATIVE**, especially ANPR cameras at the bay entrances. It needs a site trial measuring the same metrics as DATASET_EVALUATION.md before purchase. A vendor's accuracy claim is not evidence for Kerala plates in a wash bay.
* **The largest single improvement available** is not an architecture change. It is **fine-tuning the OCR (and the permissive plate detector) on consented Queen Wash footage**, which requires collecting and labelling site data (DATASET_EVALUATION.md §6).

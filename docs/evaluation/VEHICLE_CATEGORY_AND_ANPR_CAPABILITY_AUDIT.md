# Queen Wash: Vehicle Category and ANPR Capability Audit

**Date:** 19 December 2026. **Branch:** `audit-improvements` (application code unchanged by this audit).

**Evidence directory:** [`vehicle_category_audit/`](vehicle_category_audit/), which holds:

* `results.json`: per image, the full API job summary and its score
* `per_category.json`
* `video_results.json`
* `annotated/`: 75 annotated images
* `eval_dataset_profile.json`
* `eval_dataset_truck_bus_visual_check.json`
* `eval_dataset_random_sample.jpg`
* `ATTRIBUTION.md`

**Scripts:** [`scripts/capability_audit/`](../../scripts/capability_audit/):

* `fetch_category_media.py`
* `test_set.py`: hand labels
* `run_capability_tests.py`
* `profile_eval_dataset.py`
* `write_attribution.py`

**How the tests ran.** Every image and video result below came from the **real application path**:

* Upload to `POST /api/v1/recognition/jobs` on an isolated server (port 8031, its own data directory `demo_data/capability_audit`).
* Default settings, unchanged.
* The job worker then calls `FrameAnalyzer`, the OCR ensemble and the acceptance policy, exactly as production does.

No model was replaced, trained or tuned. No application file was edited. Nothing here is committed yet.

> **Read this first: what the numbers are and are not**
> * **Sample sizes are small** (3–24 images per category). They show *whether a path works and how it fails*, not production accuracy. No percentage here should be quoted as "accuracy at Queen Wash".
> * **The images are not car-wash CCTV.** They are photos from Wikimedia Commons, taken by people at street level, mostly in daylight.
> * **Labels are the auditor's.** Plate labels were read by eye from the full-resolution image. Unreadable plates are marked *uncertain* and are not scored. Vehicle categories were labelled by eye.
> * **Labels were corrected after earlier runs.** The first contact sheets cropped tall thumbnails. After seeing the first runs I added plates I had missed (commons 7, 25) and corrected categories (15, 30, 35, 42, 44). Every correction is commented in `test_set.py`. The final run used the corrected labels; no label was changed to match a model output.
> * **COCO class names are not ground truth.** Where I say YOLOX "called" something, that is a prediction.

---

## 1. Executive summary

**The pipeline is not car-only.** Detection, plate finding and OCR are category-agnostic:

* YOLOX-S keeps four COCO classes:

  | COCO class | App type |
  |---|---|
  | car | CAR |
  | motorcycle | BIKE |
  | bus | BUS |
  | truck | LORRY |

* The plate detector runs on the **whole frame** and is not conditioned on vehicle type.
* OCR and the Indian-plate grammar have no category logic.
* The business layer (prices, visits, billing, analytics, search) already has CAR, BIKE, LORRY, AUTO, BUS, VAN and OTHER.

**Measured on 75 real images through the API.** 54 plates were labelled and 42 were read exactly. The automatic acceptance policy accepted 12 reads and **all 12 were correct (0 wrong acceptances)**. Everything else went to staff review, as the strict policy intends.

| Category | Images | Vehicle detected* | Class correct (largest vehicle) | Labelled plates | Read exactly | Auto-accepted |
|---|---|---|---|---|---|---|
| Bus | 24 | 22 / 24 | 22 / 24 | 17 | **14** | 5 |
| Lorry / truck | 12 | 11 / 12 | 10 / 12 | 8 | **5** | 2 |
| Car | 13 | 10 / 12 | 8 / 12 | 13 | **10** | 2 |
| Two-wheeler | 4 | 2 / 2 | 2 / 2 | 4 | **2** | 0 |
| Auto-rickshaw | 3 | 2 / 3 | **0 / 3** (→ LORRY) | 2 | 2 | 1 |
| Van / pickup / mini-truck (LCV) | 14 | 14 / 14 | **0 / 14** (13 → LORRY, 1 → BUS) | 7 | 7 | 1 |
| No vehicle (crops, diagram, posters) | 5 | – | – | 3 | 2 | 1 |

\* Denominator = images in which the whole or most of a vehicle of that category is visible (close-up crops are excluded).

**What this establishes:**

1. **Buses and lorries are detected, typed and their plates read** on real Indian photos.
   * Bus 14/17 exact; lorry 5/8 exact.
   * No wrong automatic acceptance in either category.
   * This is **partial** verification: small n, photos rather than CCTV, and no video of a lorry.
2. **Autos, vans, pickups and mini-trucks are *read* but *mis-typed*.**
   * COCO has no class for them, so they arrive as LORRY.
   * At default prices that means LORRY ₹900, against AUTO ₹250 or VAN ₹500, until staff correct the type.
   * This is the most concrete business risk found.
3. **Cropped plates work, but do not prove vehicle support.**
   * The plate detector found the plate in 6 of 6 crops; 4 were read exactly.
   * No vehicle is detected in a crop, so a crop result says nothing about vehicle detection, classification or association.
4. **The previous 847-image evaluation was mostly two-wheelers.**
   * It used full photos, not crops: YOLOX predicts motorcycle as the largest vehicle in 643/847 (76 %).
   * It contained only about 14 bus, 1 lorry, 1 LCV and 8 auto images (visual check).
   * It scored **plate text only**. It never measured vehicle detection, class, association or tracking.
   * Sachin's concern is valid: those numbers are two-wheeler plate-reading numbers.
5. **Big-vehicle video showed a weakness.**
   * In the one real bus video, the plate was read correctly, KL159914, on a BUS track.
   * But fragment tracks of the plate alone fired first. The visit was created with **no vehicle type**, plus one spurious "unidentified" visit.
   * Duplicate suppression did stop the remaining repeats.
6. **Known plate-grammar limitation.**
   * Plates without series letters are always routed to review by design: old commercial, KSRTC and other government-bus plates such as KL15 9051, WB 63 4641, HR 73 0757.
   * They were read correctly, but they will never auto-accept.

**Bottom line.** The application *can* handle buses and lorries end to end today, with staff review. It *cannot* tell autos, vans and pickups from lorries. **No category has been validated on Queen Wash camera footage**, because none exists yet.

---

## 2. Model inventory

| Role | Configured (Settings) | Installed in `models/` | Actually used in these tests | Licence | Vehicle-category relevance |
|---|---|---|---|---|---|
| Vehicle detector | `yolox_s` | `yolox_s.onnx`, `yolox_tiny.onnx` | **yolox_s** (confirmed by `/models` in `results.json`) | Apache-2.0 | COCO-80. App keeps classes 2 car, 3 motorcycle, 5 bus, 7 truck ([yolox_detector.py:19](../../backend/app/vision/yolox_detector.py#L19)). Bicycle (1) is dropped. **No auto-rickshaw, van, pickup, tractor or tempo class exists.** |
| Plate detector | `tinylens-license-plate-detector-small` | tinylens small and base; yolo-v9-t-384/640 (legacy, licence-blocked) | **tinylens-small** (D-FINE, 640×640 input, aspect ratio not kept) | Apache-2.0 (trained on Open Images V7) | Single class "plate". Not conditioned on vehicle type. Trained on Open Images, which includes cars, buses and trucks worldwide; not Indian-specific. |
| OCR 1 | fast-plate-ocr | `cct-s-v2-global-model` | **yes** | MIT | Global plate OCR. Not trained on Indian plates. Reads single-line plates well and two-line plates less well. |
| OCR 2 | rapidocr | PP-OCRv6 small det+rec (in wheel) | **yes** | Apache-2.0 | General text OCR. Separates lines, so it rescues two-line plates (autos, bikes, lorry rears). Sometimes reads "IND" or decals instead of the number. |
| Plate grammar | – | `domain/plates.py` | yes | own | STANDARD `^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}$`, BH, temporary. No category logic. |

**Default recognition settings, as read from `GET /settings` during the run:**

* Plate gating:
  * confidence 0.85
  * min plate detection 0.35
* Vehicle gating:
  * min vehicle confidence 0.35
  * min vehicle area 0.02
* Corroboration:
  * min support 2
  * uncorroborated threshold 1.0 (strict: a single engine never auto-accepts)
  * agreement 0.6
* Video:
  * sample 5 fps
  * unidentified ≥ 3 frames and ≥ 0.08 area
  * motion gating on

---

## 3. Image pipeline

`FrameAnalyzer.detect` / `recognize` ([analyzer.py:96–172](../../backend/app/vision/analyzer.py#L96)):

### 3.1 Full-vehicle image (implemented)

```
upload ─► job worker ─► FrameAnalyzer.detect(frame)
             │
             ├─ 1. YOLOX-S on full frame ──► vehicles [CAR|BIKE|BUS|LORRY], conf ≥ 0.35, area ≥ 2 %
             ├─ 2. Plate detector on full frame ──► plate boxes, conf ≥ 0.35
             ├─ 3. Associate: plate ≥ 70 % inside a vehicle box → innermost vehicle;
             │                one plate (most confident) per vehicle               (analyzer.py:139)
             ├─ 4. Fallback: vehicle with no plate and min side ≥ 160 px
             │                → re-run plate detector on that vehicle crop (+5 %)
             └─ 5. Leftover plates → plate-only observation (vehicle = None)
                         │
             FrameAnalyzer.recognize(each plate)
             ├─ crop (+6 % x, +14 % y), skip if < 18 px wide
             ├─ fast-plate-ocr ‖ rapidocr ─► ensemble (valid & unambiguous, valid, agree, conf)
             ├─ low light → CLAHE second pass; best of the two passes
             └─ plate grammar → analysis
                         │
             decide(): format gate → confidence ≥ 0.85 → ≥ 2 distinct engines (strict)
                         │
             ACCEPTED  or  REVIEW (reason)  ─► summary JSON, annotated image, plate crops
```

### 3.2 Cropped plate image (implemented)

```
crop ─► YOLOX finds no vehicle (6/6 crops) ─► plate detector on full frame
         ├─ plate found (6/6 in tests) ─► OCR ─► decide()   (vehicle = None)
         └─ nothing found, no vehicle, and aspect ratio ≥ 2.0
                 ─► whole frame treated as the plate (method "full_frame")
```

A crop never produces a vehicle type. A visit created from it has `vehicle_type = None` and is billed as OTHER until staff set the type ([billing_service.py:127](../../backend/app/services/billing_service.py#L127)).

### 3.3 Multiple vehicles (implemented)

The same as 3.1: every vehicle is an observation, and every plate is read independently.

* Association is geometric only: plate box inside vehicle box. There is no plate-to-vehicle appearance model.
* Overlapping vehicles in a queue or depot can steal or lose plates. In commons:4 (six buses) a plate on the far-left bus was read but attached to no vehicle.
* Large vehicles cut by the frame edge are detected, but their plate is often outside the frame.

### 3.4 Video (implemented: upload of a recorded file)

```
video ─► sample at 5 fps ─► FrameAnalyzer per frame (motion gating)
        ─► ByteTracker (IoU, class-agnostic, on vehicle boxes; plate-only observations get their own tracks)
        ─► TrackAccumulator: plate votes (distinct engines × frames), vehicle type = confidence-weighted vote
        ─► qualifies()? (frames, area, plate or "unidentified" rules)
        ─► emit_track_event ─► debounce / duplicate suppression ─► visit (OPERATIONAL mode only)
```

### 3.5 Live CCTV (code exists; **not exercised in this audit**; never tested against a real site camera)

```
RTSP / webcam source ─► StreamWorker (ingest/stream_manager.py, StreamFrameSource via cv2.VideoCapture)
           ─► same FrameAnalyzer + ByteTracker + TrackAccumulator
           ─► per-source ROI ─► emit_track_event ─► visit
```

* **Status:** stream ingestion is implemented in [stream_manager.py](../../backend/app/ingest/stream_manager.py) and [sources.py](../../backend/app/ingest/sources.py).
* **Earlier benchmark:** about 2 fps per stream on this CPU, replaying the Kochi clip ([stream_benchmark.json](stream_benchmark.json)).
* **Not done in this audit:** no stream was run, and no real IP camera has ever been connected.

**What a real deployment still needs, per category:**

* Associating plate-only tracks with the large-vehicle track (see §10).
* Enough processing speed. Measured here: 0.9–2.3 fps per upload job on this CPU (see §10).
* Night or IR validation.
* Site footage.

---

## 4. Video pipeline: what is per-category

**Category-dependent:**

* Only the vehicle type vote ([aggregator.py:109](../../backend/app/vision/aggregator.py#L109)).
* The "unidentified vehicle" rule, which uses area. A distant bus and a near bike are treated the same.

**Class-agnostic:**

* Tracking, debounce and duplicate suppression.

**Consequence:** a bus is never confused with "two vehicles" because of its class. It can, however, be fragmented. When the plate detector sees the plate on frames where the bus box is cut by the frame edge, or does not contain the plate at ≥ 70 %, the plate forms its own track. That is what happened in the KURTC video (§10).

---

## 5. The previous dataset evaluation: what it establishes

The earlier figures for the Bapatla test split (487 images) were:

| Metric | Value |
|---|---|
| Plate found | 85.2 % |
| Mean character accuracy | 0.651 |
| Exact | 45.0 % |
| Correct auto-accept | 4.1 % |
| Wrong auto-accepts | 0 |

They came from `scripts/eval_dataset.py`, which runs `FrameAnalyzer(models, AnalyzerParams()).analyze(img)`. That is the same detect + recognize path as an upload, on **full phone photos**, not crops (`datasets/_cache/tinylens_small.jsonl`: 1018 plate reads via the detector, 4 via full-frame).

**Profile of the 847 images.** The vehicle columns are YOLOX predictions; the dataset has no vehicle labels ([eval_dataset_profile.json](vehicle_category_audit/eval_dataset_profile.json)).

| Largest vehicle predicted | Images |
|---|---|
| motorcycle | 643 (76 %) |
| none detected | 101 |
| car | 74 |
| truck | 17 |
| bus | 12 |

* 467 images have two or more vehicles.
* Largest-vehicle area quartiles are 24 / 40 / 56 % of the frame.
* In 245 images the largest vehicle touches the border.
* A random sample of 24 images (seed 20261219, [image](vehicle_category_audit/eval_dataset_random_sample.jpg)) showed about 20 two-wheelers, 1 car, 1 auto, 1 interior shot and 1 night close-up.

**Visual check of all 29 images YOLOX called truck or bus** ([json](vehicle_category_audit/eval_dataset_truck_bus_visual_check.json)):

| Actual category | Images | Plate found | Exact |
|---|---|---|---|
| Bus (mostly yellow school and college buses; 7 distinct plates; 5 images in the test split) | 14 | 14 | 13 |
| Auto-rickshaw | 8 | 6 | 4 |
| Lorry | 1 | 1 | 1 |
| LCV | 1 | 1 | 1 |
| Car / tractor / unclear | 2 / 1 / 2 | – | – |

**What it establishes:**

* Plate reading on real Indian plates, mostly two-wheelers, from full photos, in daylight.
* The 0-wrong-accept result for the strict policy.

**What it does not establish:**

* Accuracy for cars, buses or lorries (too few images).
* Vehicle detection or classification accuracy (not scored).
* Plate-to-vehicle association, multi-vehicle handling or tracking.
* Kerala plates, wet or foamy plates, CCTV angles, night.

`DATASET_EVALUATION.md` did say "mostly parked two-wheelers". `TECHNICAL_AUDIT.md` and `BENCHMARK_RESULTS.md` quote the percentages without that caveat, so they should not be read as all-vehicle figures.

---

## 6. Vehicle support matrix

**Legend:**

* **VERIFIED:** tested end to end with enough real data to rely on.
* **PARTIALLY VERIFIED:** works end to end on a small real sample; not validated on site footage.
* **SUPPORTED BUT UNTESTED:** the code path exists but was not exercised.
* **NOT SUPPORTED:** cannot work as designed.
* **BLOCKED:** cannot be tested without data we do not have.

| Category | Detection | Classification → app type | Plate detection + OCR | Video tracking | Business layer | **Overall** |
|---|---|---|---|---|---|---|
| Car | 10/12 | 8/12 CAR; jeep → LORRY | 10/13 exact | synthetic video only (CAR, correct) | yes | **PARTIALLY VERIFIED** |
| Two-wheeler | 2/2 here; 643 Bapatla images | BIKE 2/2 | 2/4 here; Bapatla 85 % found / 45 % exact | not on real video | yes | **PARTIALLY VERIFIED**. Strongest prior evidence, but phone photos, not CCTV. |
| Bus | 22/24 | BUS 22/24 | 14/17 exact; 0 wrong accepts | 1 real video: plate read, type lost on the visit (§10) | yes | **PARTIALLY VERIFIED** |
| Lorry / truck | 11/12 | LORRY 10/12; fire engine → BUS | 5/8 exact; 0 wrong accepts | **no real lorry video** | yes | **PARTIALLY VERIFIED** (images); video **BLOCKED** |
| Auto-rickshaw | 2/3 | **0/3: typed LORRY** | 2/2 exact (two-line) | synthetic video: plate correct, typed LORRY | AUTO type and price exist; set manually | Plate: PARTIALLY VERIFIED. **Classification: NOT SUPPORTED** |
| Van / pickup / mini-truck | 14/14 | **0/14: LORRY (13), BUS (1)** | 7/7 exact | not tested | VAN type exists; set manually | Plate: PARTIALLY VERIFIED. **Classification: NOT SUPPORTED** |
| Tractor, tempo-trax, other | not in the test set | no class | – | – | OTHER | **SUPPORTED BUT UNTESTED** (plate only) |
| Bicycle | dropped by design | – | – | – | – | **NOT SUPPORTED** (no plate; correct) |
| Cropped plate (no vehicle) | n/a (no vehicle) | none | 6/6 found, 4/6 exact | – | type None → OTHER price | **PARTIALLY VERIFIED** as plate-only |
| Any category on **Queen Wash CCTV** (angle, wet, foam, night, IR) | – | – | – | – | – | **BLOCKED** (no site footage) |

---

## 7. Full-vehicle results

The tests come from the brief: A car, B two-wheeler, C lorry, D bus, E crop, F same-category multiple, G mixed, H no readable plate, I partial vehicle. One image can count under more than one test.

| Test | Images | Vehicle detected | Any plate box | Labelled plates | Exact | Auto-accepted | Wrong accepts |
|---|---|---|---|---|---|---|---|
| A: car | 10 | 10 | 9 | 10 | 8 | 2 | 0 |
| B: two-wheeler | 3 | 2 | 2 | 3 | 1 | 0 | 0 |
| C: lorry | 11 | 10 | 9 | 8 | 5 | 2 | 0 |
| D: bus | 16 | 15 | 13 | 13 | 11 | 4 | 0 |
| E: cropped plate | 6 | 0 | 6 | 6 | 4 | 1 | 0 |
| F: several of one category | 11 | 10 | 11 | 7 | 6 | 2 | 0 |
| G: mixed categories | 12 | 12 | 12 | 10 | 10 | 5 | 0 |
| H: no readable plate | 13 | 12 | 5 | – | – | 0 | **0 (nothing invented)** |
| I: partial vehicle | 7 | 2 | 5 | 7 | 4 | 0 | 0 |

**Overall:**

* 75 images; 54 labelled plates; 42 exact.
* 12 automatic acceptances, 12 correct: KL01BY8401, KL01BV4102, KL07AA8514, KL07AS6100, WB19D2688, DL08CAK4510, 21BH2345AA (synthetic diagram), KL14G2333, TN33N3228, TS10UB8182, AP10U1000, WB23B7008.
* End-to-end job latency on this CPU: median 1.3 s, maximum 6.7 s per image.

### Failures, by cause

Each item has an annotated image in `annotated/`.

**Plate not detected:**

* `commons_18`: bus rear, plates mounted at the corners, missed even with the vehicle-crop fallback.
* `sample_gj_enfield_front`: bike front.
* `sample_kl_car_two_line_old`: old two-line car plate.
* `sample_kl_taxi_ambassador_grille`: grille close-up; no vehicle and no plate found.

**Two-line or green plates:**

* `commons_16`: EV bus, green two-line plate. rapidocr read "KL01" and the other line was lost.
* `sample_ap_scooter_italic_two_line`: italic scooter plate read as "AP97771".

**Truncation, caught by the gate:**

* `commons_31`: rapidocr read MH04CG1161 correctly, but fast-plate-ocr's "MH04CG116" won on confidence. Sent to review because it has fewer than 4 digits.
* `commons_25`: TN57BZ3949 read as "TN572394". Sent to review because it has no series letters.
* `sample_dl_two_wheeler_crop_worn`: DL02SN6252 read as "DL02SN625". Sent to review.

**Occlusion:**

* `commons_49`: a lorry plate partly hidden by chrome, read "D4257"; not a valid plate.

**Decals and stickers:**

* `sample_kl_car_after_flood`: rapidocr returned "IND", fast-plate-ocr "KLO3P979". No valid result.

**Selection issue (software):**

* `commons_4`: the plate KL 38 E 5180 is legible in the crop, and 3 of 4 engine readings agree on KL38E5180.
* The low-light pass's "KL38E51_0" won the cross-pass selection, which ranks by confidence and ignores agreement. The output was "KL38E510" → review.
* This plate was labelled *uncertain* before the run, so it is not counted in the scores. The finding is in the code path, not the score.

**Classification errors:**

* All autos and LCVs → LORRY.
* Fire engine → BUS.
* Jeep → LORRY.
* Taxi rank: one taxi → LORRY.

### No-readable-plate controls (H)

* No plate was invented on 13 images: rear views, loading lorries, side views, a painted side number, and an Indonesian plate (DK9829BO).
* The Indonesian plate was read by fast-plate-ocr. It was rejected by the Indian grammar and nothing was accepted.

---

## 8. Cropped plate results (test E)

| Image | Vehicle detected | Plate detected | Read | Decision |
|---|---|---|---|---|
| kl_plate_crop_kodungallur | no | yes (0.96) | KL47F7878 ✓ | review (rapidocr read "IND", so only 1 engine) |
| ka_bike_two_line_1991 | no | yes | KA29R8522 ✓ | review (1 engine) |
| wb_hsrp_closeup_angle | no | yes | WB06F5977 ✓ | review (1 engine) |
| bh_series_diagram (synthetic) | no | yes | 21BH2345AA ✓ | **accepted** |
| dl_two_wheeler_crop_worn | no | yes | DL02SN625 ✗ | review (truncated) |
| ap_scooter_italic_two_line | no | yes | AP97771 ✗ | no valid read |

The plate detector handles crops; the full-frame fallback was not needed. But a crop gives **no vehicle type, no vehicle box and no association**. Crop results must never be presented as vehicle-recognition results.

---

## 9. Multi-vehicle results (tests F and G)

* **Multiple vehicles are detected and typed in the same image:**
  * up to 6 buses in commons_4
  * 5 vehicles in tn_taxi_parking_two_cars
  * bus + car + bike in wb_ambassador_and_bus
* **Plates are read per vehicle.**
  * G: 10/10 labelled plates exact, 5 auto-accepted, 0 wrong.
  * F: 6/7 exact. The miss was the second bus in commons_7, read "L9182".
* **Association to vehicle type for the 42 exact reads:**

  | Category | Associated with |
  |---|---|
  | Bus | 14/14 with BUS |
  | Lorry | 4 LORRY, 1 BUS (fire engine) |
  | LCV | 6 LORRY, 1 BUS |
  | Car | 5 CAR, 2 LORRY, 3 none (close-ups) |
  | Auto | 1 LORRY, 1 none |
  | Two-wheeler | 1 BIKE, 1 none |
  | No-vehicle images | 2 none |

  There were no cross-vehicle mis-associations, such as a car's plate attached to a bus, among exact reads.
* **Weakness:** in dense rows, some plates get no vehicle (two plate boxes in commons_4) because the plate box is not ≥ 70 % inside one box.

---

## 10. Video and tracking

| Video | Real? | Frames (5 fps) | Processing speed | Outcome |
|---|---|---|---|---|
| kochi_traffic_cc0 | real, elevated, distant | 117 | 1.22 fps | 28 vehicle and 2 plate detections. 0 qualifying tracks; BUS and CAR skipped as too small or brief. **No plate readable at that distance.** |
| kurtc_volvo_bus_thiruvalla | real; one bus turning, a second bus partly visible from about 5 s | 74 | 0.95 fps | T1 **BUS**, 74 frames, **KL159914**, support 5. Plate-only fragments: T7 KL159914 (7 frames), T9 KL159914 (1), T6 "1175". T3 BUS (second bus), read "7404". |
| two_vehicles_in_sequence | synthetic | 50 | 2.15 fps | T1 auto KL07AA8514 typed **LORRY**; T4 car TS02EH8889 typed **CAR** |
| single_auto_KL07AA8514 | synthetic | 28 | 2.32 fps | KL07AA8514 typed **LORRY** |

**KURTC in OPERATIONAL mode** (source CAM-1, visits actually created):

| Event | Track | Result |
|---|---|---|
| 1 | T6 "1175" | spurious NEEDS_REVIEW visit with no plate and no type |
| 2 | T7 KL15 9914 | visit created, **vehicle_type = None**, NEEDS_REVIEW (no series letters) |
| 3, 4 | T9 and **T1 (the BUS track)** | DUPLICATE of event 2. Suppression worked. |
| 5 | T3 | unidentified **BUS** visit for the second bus. Plausible. |

**Result: 3 visits for 2 buses.**

* The plate is correct.
* The bus type was lost, because the plate-only fragment emitted before the full bus track.
* There is one false visit.

**This is the most important large-vehicle finding.** A long vehicle passing close to a camera repeatedly breaks plate-to-vehicle association. The app needs:

* track merging by plate, or
* "carry the type over when a duplicate has it"

before relying on it for buses and lorries.

**Not tested:**

* Lorry video (none available).
* Night, IR, wet or foamy plates.
* Live RTSP: the stream worker exists but was not run in this audit.
* Real two-wheeler video.

---

## 11. Application-level support

| Area | Finding | Evidence |
|---|---|---|
| Vehicle types | CAR, BIKE, LORRY, AUTO, BUS, VAN, OTHER in backend and frontend | [enums.py:14](../../backend/app/domain/enums.py#L14), `frontend/src/api/types.ts` `VEHICLE_TYPES` |
| Pricing | All 7 types priced by default (CAR 400, BIKE 150, LORRY 900, AUTO 250, BUS 1200, VAN 500, OTHER 400); owner can edit | `bootstrap.py`, [billing_service.py:49](../../backend/app/services/billing_service.py#L49) |
| Type on a visit | A known vehicle's stored type overrides the AI type; otherwise the AI type is used | [visit_service.py:142](../../backend/app/services/visit_service.py#L142) |
| Billing | Price is chosen from `visit.vehicle_type or "OTHER"` | [billing_service.py:127](../../backend/app/services/billing_service.py#L127) |
| Correction | Type editable in VisitDetail, Vehicles, Customers and manual check-in | `update_details` ([visit_service.py:543](../../backend/app/services/visit_service.py#L543)) |
| Analytics / search | Counts and filters by type | – |
| Restrictions | Nothing is restricted to cars or bikes | – |

**Consequences:**

* An auto, van or pickup recognised by AI on its first visit is typed LORRY and **priced ₹900** until staff change it.
* On repeat visits the stored, corrected type wins, so the error is a first-visit problem.
* A plate-only video event (no type) is priced as OTHER.

`KNOWN_LIMITATIONS.md` already mentions "Autos often car/truck; vans truck". This audit confirms it with measured cases.

---

## 12. Limitations of this audit

1. **Small samples.** 3–24 images per category. The figures show behaviour, not production accuracy. No confidence intervals are claimed.
2. **Images.** Wikimedia Commons street photography: daylight, mostly side-front angles, some plates large in the frame. None is car-wash CCTV.
3. **Labels.** Plates and categories were labelled by eye by the auditor. Unreadable plates were excluded (*uncertain*). Labels were corrected between runs (documented in `test_set.py`).
4. **Video.** Two real clips (one bus, one distant street scene) and two synthetic clips. No lorry or real two-wheeler video.
5. **Not measured.** Night, IR, rain, wet or foamy plates, live RTSP, or the effect of camera height.
6. **Bapatla classes are predictions.** Vehicle categories in the 847-image profile are YOLOX predictions, except the 29 images I checked by eye.

---

## 13. Required changes

These are recommendations only; none was made in this audit.

| Priority | Change | Why |
|---|---|---|
| 1 | **Carry the vehicle type over on duplicate merge.** When an event is suppressed as a duplicate of a visit with `vehicle_type = None`, copy its type. Consider merging plate-only tracks into an overlapping vehicle track with the same plate. | KURTC: bus type lost; spurious visit |
| 2 | **Do not price AI-typed LORRY without confirmation**, or flag "type unconfirmed" for first-visit LORRY/BUS. | Autos and vans billed as lorries |
| 3 | **Cross-pass OCR selection should respect agreement.** Prefer the reading that the most engine/pass readings agree on, then confidence. | commons_4: 3 readings said KL38E5180; output KL38E510 |
| 4 | **Policy option for series-less plates** (government buses, old commercial): accept when ≥ 2 engines over ≥ N frames agree. Measure on calibration data first. | Every KSRTC-style plate goes to review |
| 5 | **Vehicle class for AUTO/VAN** needs either a model with those classes or a small classifier on the vehicle crop (Sachin's research). | 0/17 autos and LCVs typed correctly |
| 6 | **Collect site footage** of each category at the Queen Wash camera position before any accuracy claim. | Everything is BLOCKED on this |

---

## 14. Research recommendations for Sachin (approaches A–D)

| Approach | Description | Assessment from this audit |
|---|---|---|
| **A. Common pipeline** (current) | One vehicle detector, one plate detector over the full frame, one OCR ensemble | Works for all categories' **plates**. Weak on **type** (COCO) and on large-vehicle association. Cheapest. Keep as the base. |
| **B. Category-specific detection logic** | Same models, but per-type rules: crop expansion, plate search region (e.g. bus front-bottom, lorry rear), association tolerance | Cheap, and targets measured failures (commons_18 corner plates, KURTC fragments). Recommended next step. |
| **C. Category-specific models** | Separate plate/OCR models per category | Not justified by the evidence. Plate reading failures were caused by format (two-line, green, italic), occlusion or decals, not by category. Higher maintenance. |
| **D. Vehicle-independent plate recognition** | Plate detector + OCR only; vehicle type from a separate classifier or staff | Already how the plate path works (plate-only observations exist). Only type needs a separate decision. A light **India-specific vehicle classifier** (auto, van, pickup, tractor, e-rickshaw) on the YOLOX crop is the gap. |

**Research priorities:**

1. A vehicle classifier that includes Indian categories, with licence-clean weights.
2. Indian two-line, green and yellow plate OCR evaluation (fast-plate-ocr is not trained on India).
3. Association for vehicles longer than the frame.
4. A site-footage test set covering every category, day and night, before and after a wash.

**Camera and physical considerations:**

* Mount the camera so plates are roughly frontal and at least about 100 px wide. Plates below 18 px are skipped. The Kochi clip shows distant plates are unreadable.
* Buses and lorries carry plates low at the front and rear, and sometimes at the corners (commons_18). A lane camera at bumper height, slightly angled, covers both cars and large vehicles better than a high, wide view.
* Long vehicles fill and exceed the frame. Put the trigger line where the plate, not the vehicle centre, is visible.
* Use IR illumination or a shutter speed suitable for night, and avoid aiming at the foam or wash area: water on plates was not tested.

---

## 15. Direct answers

1. **Does the app support full-vehicle images, or only cropped plates?**
   Full-vehicle images. The default path detects vehicles and plates on the full frame ([analyzer.py:96](../../backend/app/vision/analyzer.py#L96)). Crops also work, as plate-only reads.

2. **Was the previous evaluation on cropped plates?**
   No. It ran full phone photos through the same `FrameAnalyzer` (1018 detector reads vs 4 full-frame reads in the cache). But it scored only plate text, and 76 % of the images are two-wheelers by YOLOX prediction.

3. **Which models are used?**
   * YOLOX-S (COCO) for vehicles.
   * tinylens-license-plate-detector-small for plates.
   * fast-plate-ocr cct-s-v2 + RapidOCR PP-OCRv6 small for text.

   All were confirmed loaded via `/models` in the run.

4. **Which vehicle classes can the detector output?**
   COCO car, motorcycle, bus and truck, mapped to CAR, BIKE, BUS, LORRY. Nothing else. There is no auto, van, pickup or tractor class.

5. **Are lorries supported?**
   Partially verified.
   * Detected 11/12 and typed LORRY 10/12 (the fire engine → BUS).
   * Plates exact 5/8, 2 auto-accepted, 0 wrong.
   * No real lorry video was tested.

6. **Are buses supported?**
   Partially verified.
   * Detected and typed 22/24.
   * Plates exact 14/17, 5 auto-accepted, 0 wrong.
   * One real video: plate correct, but the visit lost the BUS type.

7. **Cars?**
   Partially verified.
   * Detected 10/12, typed CAR 8/12.
   * 10/13 plates exact.

8. **Two-wheelers?**
   Partially verified.
   * Best prior evidence: about 640 Bapatla photos, 85 % plate found, 45 % exact on the test split.
   * Only 2/4 exact in this small set (italic and two-line plates).

9. **Autos, vans, pickups?**
   * Plates are read (auto 2/2, LCV 7/7 exact).
   * Classification is **not supported**: all 17 were typed LORRY or BUS.

10. **Does model support equal application support?**
    No. The application has all 7 types and prices. The model can only produce 4. AUTO, VAN and OTHER can only come from staff or a stored vehicle record.

11. **Can it handle several vehicles in one image?**
    Yes.
    * Up to 6 detected and typed.
    * Plates read per vehicle; G was 10/10 exact.
    * Some plates in dense rows are left unassociated.

12. **Mixed categories in one image?**
    Yes. G: 12 images, all vehicles detected, 10/10 labelled plates exact, 0 wrong accepts.

13. **What happens when no plate is readable?**
    Nothing is invented: 13 images, 0 accepts.
    * In video, an "unidentified" visit is created only for a large, persistent vehicle.
    * The KURTC run also created one spurious unidentified visit from a fragment.

14. **Partial vehicles?**
    7 images: vehicle detected in 2; 4/7 plates exact. A plate can be read without the vehicle being detected.

15. **Does video tracking work for large vehicles?**
    Partly.
    * The bus track was continuous (74 frames) and the plate correct.
    * The plate also formed separate tracks; the first event carried no type, and one false visit was created.
    * Duplicate suppression worked.

16. **Wrong automatic identifications?**
    0 of 12 acceptances, across all categories. The strict policy sends everything else to review.

17. **What is the biggest risk for buses and lorries?**
    * Loss of vehicle type and extra visits in video (association).
    * Series-less government plates never auto-accept.
    * Corner-mounted or occluded plates.

18. **Biggest business risk?**
    Autos, vans and pickups typed LORRY and priced ₹900 on a first visit.

19. **Is the previous 85 % / 45 % figure valid for buses and lorries?**
    No. That set had about 14 bus and 1 lorry images. Even so, those buses were found 14/14 and read 13/14 exactly.

20. **What must be done before claiming support for all categories?**
    * Site footage per category.
    * Fix type carry-over.
    * A classifier for AUTO/VAN.
    * Re-run this audit's scripts on that footage.

21. **What is untested?**
    * Night, IR, wet or foamy plates.
    * Live RTSP.
    * Lorry video.
    * Real two-wheeler video.
    * Queen Wash camera geometry.

22. **What should be communicated to Sachin?**
    The draft is below, and it is also in the summary to the user:

> Hi Sachin, I ran the vehicle-category check. Summary:
> * The pipeline isn't car-only. It detects the whole vehicle and reads the plate on the full image, and it handles buses and lorries.
> * On 75 real Indian photos (Commons, not our CCTV), buses got 14/17 plates exact and lorries 5/8, with 0 wrong auto-accepts overall.
> * You were right about the earlier 847-image eval: it's about 76 % two-wheelers and scored plate text only, so it says nothing for buses or lorries.
> * Gaps:
>   * Autos, vans and pickups all come out as LORRY, because COCO has no class for them.
>   * Series-less govt bus plates always go to review.
>   * In the one bus video the plate was right, but the visit lost the BUS type and there was one extra visit.
> * Nothing has been tested on site footage or at night yet.
>
> Report: docs/evaluation/VEHICLE_CATEGORY_AND_ANPR_CAPABILITY_AUDIT.md

# Tracking evaluation (single-camera and multi-camera)

Audit date: 2026-12-16. Hardware: Intel i7-1165G7 laptop, Windows 11, CPU only.

## 1. What "tracking" means in Queen Wash

There are two different tracking problems. They are solved by different mechanisms.

| Problem | Mechanism | Code |
|---|---|---|
| **Within one camera:** keep one identity for a vehicle across frames, so its plate reads can be voted on and it is reported once | ByteTrack-style IoU tracker, two-stage (high/low confidence) association, constant-velocity prediction | `backend/app/vision/tracker.py`, `aggregator.py` |
| **Across cameras:** link "seen at entry", "entered Bay 1", "moved to Bay 2", "left Bay 2" to the same visit | **Plate identity**, not appearance. Each detection point has a role (ENTRY, BAY1_ENTRY, BAY1_TO_BAY2, BAY2_EXIT, PICKUP_EXIT). A read is matched to the open visit with the same canonical plate. | `backend/app/services/recognition_service.py` (`_handle_entry`, `_handle_bay`) |

No appearance re-identification model (Re-ID) is used across cameras. This is deliberate, and the audit **retains** it:

* Plates are a stronger identity than appearance. Many customer cars look alike (white hatchbacks), and appearance changes when the car is wet or covered in foam inside a wash bay.
* Re-ID models need training data from the actual cameras. None exists (see DATASET_EVALUATION.md).
* Ambiguity is cheap to resolve here. The candidate set is small (a few open visits at one branch), and staff are on site to confirm.

## 2. Within-camera tracker: method

There is no labelled multi-object tracking (MOT) footage of a car wash. MOT17/MOT20 are pedestrians, and UA-DETRAC is highway traffic under a non-commercial licence. The tracker's association logic was therefore measured in isolation on **synthetic trajectories with exact ground truth** (`scripts/eval_tracker.py`, 150 random seeds per cell):

* Scenarios:
  * **queue:** stop-and-go in one lane.
  * **side:** two lanes in parallel.
  * **overtake:** boxes overlap while one vehicle passes.
  * **crossing:** opposite directions.
* Sampling rates: 2 and 5 fps, the CPU-realistic range.
* Detection drop-out: 0, 20 and 40 %. Box jitter, low-confidence detections and false positives are included.
* Metrics:
  * ID switches per 100 ground-truth objects;
  * fragments per ground-truth object (1.0 is ideal);
  * an IDF1-like identity F1.

**Limitation:** synthetic results show *relative* behaviour of tracker variants. They are not an accuracy figure for real cameras. Real-camera tracking accuracy is **not measured**; it requires footage from the site.

## 3. Defect found and fixed

**Defect.** When a detection was missed for k frames, the old tracker had two faults:

* It predicted the vehicle only one frame ahead.
* On re-association, it computed velocity as the whole k-frame displacement treated as one frame.

At 2–5 fps with drop-outs, this lost the vehicle or created a new ID.

**Fix** (commit fc95292). The tracker is now "gap-aware": it predicts `velocity × (missed+1)` and divides the re-association displacement by `(missed+1)`. Because it is a fix to the motion model, there was nothing to tune.

Results from `docs/evaluation/tracker_eval.json` (2026-12-16, 150 seeds):

| Scenario | fps | drop-out | ID sw/100 GT before | after | IDF1 before | after | fragments/GT before | after |
|---|---|---|---|---|---|---|---|---|
| queue | 2 | 0 | 51.98 | 48.19 | 0.89 | 0.8935 | 1.388 | 1.338 |
| queue | 2 | 0.2 | 122.2 | 76.25 | 0.656 | 0.7186 | 2.111 | 1.671 |
| queue | 2 | 0.4 | 187.78 | 127.88 | 0.4473 | 0.5205 | 2.794 | 2.214 |
| side | 2 | 0 | 0.33 | 0.33 | 0.8665 | 0.8665 | 1.003 | 1.003 |
| side | 2 | 0.2 | 65.33 | 28.33 | 0.6546 | 0.7197 | 1.653 | 1.283 |
| side | 2 | 0.4 | 129.0 | 77.33 | 0.4344 | 0.5201 | 2.29 | 1.773 |
| overtake | 2 | 0 | 12.67 | 12.67 | 0.8692 | 0.8692 | 1.11 | 1.11 |
| overtake | 2 | 0.2 | 105.33 | 65.33 | 0.6257 | 0.6882 | 1.953 | 1.593 |
| overtake | 2 | 0.4 | 118.67 | 83.67 | 0.4739 | 0.5237 | 2.133 | 1.817 |
| crossing | 2 | 0 | 3.33 | 3.33 | 0.8491 | 0.8491 | 1.033 | 1.033 |
| crossing | 2 | 0.2 | 114.0 | 48.0 | 0.5715 | 0.6757 | 2.12 | 1.467 |
| crossing | 2 | 0.4 | 185.33 | 116.0 | 0.3514 | 0.4523 | 2.827 | 2.14 |
| queue | 5 | 0 | 23.06 | 3.27 | 0.9554 | 0.9621 | 1.227 | 1.03 |
| queue | 5 | 0.2 | 40.62 | 6.71 | 0.8213 | 0.8457 | 1.383 | 1.065 |
| queue | 5 | 0.4 | 74.01 | 18.76 | 0.6371 | 0.6983 | 1.717 | 1.194 |
| side | 5 | 0 | 0.33 | 0.33 | 0.941 | 0.941 | 1.003 | 1.003 |
| side | 5 | 0.2 | 4.67 | 1.33 | 0.8259 | 0.8322 | 1.047 | 1.013 |
| side | 5 | 0.4 | 33.0 | 8.0 | 0.6407 | 0.6842 | 1.33 | 1.08 |
| overtake | 5 | 0 | 21.67 | 21.67 | 0.9277 | 0.9277 | 1.15 | 1.15 |
| overtake | 5 | 0.2 | 43.33 | 27.67 | 0.7882 | 0.8141 | 1.34 | 1.197 |
| overtake | 5 | 0.4 | 97.0 | 49.0 | 0.6037 | 0.662 | 1.847 | 1.393 |
| crossing | 5 | 0 | 5.0 | 5.0 | 0.9312 | 0.9312 | 1.03 | 1.03 |
| crossing | 5 | 0.2 | 34.33 | 10.0 | 0.7934 | 0.8213 | 1.247 | 1.063 |
| crossing | 5 | 0.4 | 90.67 | 17.67 | 0.5618 | 0.6661 | 1.833 | 1.163 |

The fix improves or equals the old tracker in every cell; no cell regressed.

## 4. Failed experiment: Hungarian (optimal) assignment

The tracker uses greedy IoU matching. Optimal Hungarian assignment was tried as an alternative (`scripts/eval_tracker_hungarian_experiment.py`).

* **Result:** mixed. It was better in some overtake cells and worse in some queue cells, with no consistent gain.
* **Decision:** not adopted. It would add a SciPy dependency for no net benefit.
* **Reproducing it:** requires SciPy, which is not part of the runtime requirements.

## 5. Operational conclusions

1. **Sample at ≥ 5 fps on queue cameras.** At 2 fps, queue scenarios still have about 48 ID switches per 100 vehicles even with perfect detection: stop-and-go movement at low frame rates breaks IoU association. At 5 fps this falls to about 3. The input-source default `sample_fps` is 3.0; set it per camera to 5 where the CPU allows (see MULTI_CAMERA_PERFORMANCE.md for the CPU budget).
2. **ID switches inside one camera do not create duplicate visits by themselves.** Visits are keyed on the plate, and there is a debounce window: the same plate at the same detection point is marked DUPLICATE. An ID switch mainly costs plate-voting evidence, which means more reviews, not wrong records.
3. **Cross-camera matching by plate has these residual risks:**
   * A bay read that is *not* confident but exactly equals an open visit's plate is accepted as that visit (`_handle_bay`). This is safe when the open-visit set is small. It could mis-assign only if a misread happens to equal another open visit's plate exactly.
   * A vehicle whose plate is unreadable at every camera cannot be tracked across cameras. It becomes an UNIDENTIFIED visit, which staff merge, or a review item.
   * A confident first read at a bay camera with no entry read creates a *retroactive* visit plus a review item that suggests merging with unidentified waiting vehicles.
4. **Not measured** (needs site footage): real-world ID-switch rate, the rate of plates missed at each camera, and end-to-end visit-timeline accuracy across cameras. These are listed in KNOWN_LIMITATIONS.md.

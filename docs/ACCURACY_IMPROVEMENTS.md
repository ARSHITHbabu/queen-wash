# Accuracy and confidence improvements

Audit date: 2026-12-16.

**Goal (audit brief):** **no wrong automatic identification** and no aggressive character correction. Correct auto-accepts are maximised only after that.

**Data:** Bapatla dataset, 847 valid labels.
* 360 calibration, 487 test.
* Split by vehicle, so no vehicle appears in both splits.
* See DATASET_EVALUATION.md.

**Rule:** every threshold or rule below was chosen on the **calibration** split. The test split is reported, never tuned on.

## 1. Baseline problem found

With the pre-audit policy (yolo-v9 detector; accept at 0.85 with support from 2 readings, or ≥ 0.97 alone):

| Split | Correct auto-accepts | **Wrong auto-accepts** | 95 % upper bound (per image) |
|---|---|---|---|
| Calibration (360) | 37.8 % | **12** | 5.3 % |
| Test (487) | 36.8 % | **23** (4.7 %) | 6.6 % |

* **Wrong accept:** an accepted reading within 2 edits of the true plate.
* **Phase-1 claim did not hold:** phase 1 reported 0 wrong accepts on 29 images. The sample was too small, and the policy had been tuned on it.

## 2. Change 1: format gate for automatic acceptance (adopted)

**Calibration errors:** all 12 calibration wrong accepts were valid-looking **truncations**:
* last digit dropped, e.g. `AP27BY129` for `AP27BY1292`;
* series letters dropped, e.g. `AP135409` for `AP13K5409`.

**Rule:** `PlateAnalysis.auto_accept_issue` routes to review any standard plate whose serial has fewer than 4 digits or which has no series letters.
* Rationale: plates print 4-digit serials with leading zeros, and modern series carry letters.
* The text is never changed, and manual entry is unaffected.
* It is applied in one place, `recognition_policy.decide(auto_issue=…)`, for camera, upload and external-device events alike.

**Result** (same detector and thresholds): calibration wrong accepts 12 → 0 with no loss of correct accepts. Test wrong accepts 23 → 10.

**Cost:**
* 19 of 847 true labels (2.2 %) can never be auto-accepted.
* On the phase-1 Kerala sample, genuine older plates go to review: 3-digit serials such as `KL54C892`, and series-less government plates such as the KSRTC bus `KL159051`. That is one tap for staff.

**Disclosure:** I saw test-split error examples before calibration examples while debugging the harness. The rule has no fitted parameter.

## 3. Change 2: honest corroboration counting (adopted)

* **Bug:** "support" counted the same OCR engine twice when it re-read a low-light-enhanced copy of the same crop. That is not independent evidence.
* **Fix:** support now counts **distinct engines per frame**, summed over frames (`aggregator.py`, `recognition_jobs.py`).
* **Effect:** small on this data (test: −2 correct accepts, wrong accepts unchanged), but correct by construction.

## 4. Change 3: strict mode as the default (adopted)

After changes 1 and 2, the remaining errors were analysed by acceptance path, for both detectors and both splits:

| Path | Correct accepts | Wrong accepts |
|---|---|---|
| Two engines agree (corroborated) | 41 (yolo) / 36 (tinylens) | **0** |
| One engine (RapidOCR) at ≥ 0.97 | ≈ 270 / ≈ 280 | **10 + 0 (yolo); 10 + 3 (tinylens)** (test + calibration) |

* **Every wrong accept came from a single engine.** Examples: `AP07CS1431` for `…1434`, `TS08N6526` for `TS08D6526`, `AR39CD1876` for `AP39CD1876`.
* fast-plate-ocr is not trained on Indian plates, so it rarely provides the second vote. Most correct accepts therefore came through the weaker single-engine path.

**Calibration's choice:**
* For the adopted detector, calibration selects **no single-engine acceptance** (strict mode). With the gate on, it is the only zero-wrong option on its calibration split.
* For yolo-v9, calibration alone could not see the single-engine risk (0 such errors on its calibration split). The test split then showed 10.
* That disagreement is itself a finding: **360 images cannot certify a low wrong-accept rate for the single-engine path.**

**Default now:** `recognition.uncorroborated_threshold = 1.0`, meaning strict. A value of ≥ 1.0 is now defined to mean "never", so an engine reporting exactly 1.0 cannot slip through (regression test added).

**Result (test split, tinylens-small, shipped policy):**
* 0 wrong accepts (95 % upper bound 0.61 %);
* 4.1 % auto-accepted;
* 79.7 % sent to one-tap review.

**Owner's choice:** setting the threshold back to 0.97 gives about 37 % auto-accept with about 2.1 % of images wrongly identified (test). The Settings page explains the trade-off. Recommendation: stay strict until site data shows otherwise.

**On video:** support also accumulates across frames, so strict mode should auto-accept more on live cameras than on single photos. This is **not measured**; no labelled site video exists. Multi-frame agreement from the same engine is weaker evidence than two engines, and site calibration must check it.

## 5. Experiments not adopted

| Experiment | Result on calibration | Decision |
|---|---|---|
| Minimum per-character probability gate (0.5–0.9) | Without the format gate, 0.9 removes 1 of 12 wrong accepts at a cost of 10 correct ones. With the gate, it removes none. | Not adopted. Truncations are invisible to character probabilities, because the dropped character is never scored. |
| Higher confidence threshold (0.90–0.95) | Same wrong accepts as 0.85 once the other rules apply | Keep the PRD default 0.85 |
| Automatic character correction (O→0 etc.) | Not tried, by design | Corrections are suggestions to staff only |

## 6. Confidence semantics

* **fast-plate-ocr's confidence is a mean** of per-character probabilities.
* **Confidences are not calibrated probabilities.** Before the changes, accepted reads at ≥ 0.85 were wrong about 8 % of the time on calibration.
* **Proper calibration** (isotonic or temperature scaling) needs site data at plate level after fusion. It was not done; Bapatla's domain differs too much.

## 7. Next steps (need data; not done)

1. Fine-tune fast-plate-ocr on Kerala plate crops. This would make two-engine corroboration common, which is the real fix for the review rate.
2. Evaluate Awiros/anpr-ocr (Apache-2.0, Indian) as the second engine.
3. Collect at least 500 labelled site passages. Recalibrate, and relax strict mode only if the 95 % upper bound meets the owner's target.

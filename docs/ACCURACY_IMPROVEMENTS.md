# Accuracy and confidence improvements

Audit date: 2026-12-16.

The goal set by the audit brief: **no wrong automatic identification**, and no aggressive character correction. Correct auto-accepts are maximised only after that.

* **Data:** Bapatla dataset, `captured_phone` subset. 847 valid labels: 360 calibration, 487 test.
* **Split:** grouped by vehicle, so no vehicle appears in both splits.
* **Method:** see DATASET_EVALUATION.md.
* **Rule for every decision below:** thresholds and rules were chosen on the **calibration** split only. The test split is reported once per configuration.

## 1. Baseline problem found

On real Indian plates, the pre-audit acceptance policy, with the yolo-v9 plate detector, gave:

| Split | Images | Correct auto-accepts | **Wrong auto-accepts** | 95 % upper bound on wrong-accept rate |
|---|---|---|---|---|
| Calibration | 360 | 137 (38.1 %) | **12** | 5.3 % |
| Test | 487 | 181 (37.2 %) | **24** (4.9 %) | 6.9 % |

* **Wrong accept:** an accepted reading within 2 edits of the true plate (a misread of *this* vehicle).
* **Unverifiable:** accepted readings more than 2 edits away. These are usually other parked vehicles in the photo; the dataset labels one plate per image. They are counted separately and are not shown as correct.

Phase 1 reported 0 wrong accepts on a 29-image sample. **That figure did not hold on real data.** The phase-1 sample was too small, and the policy had been tuned on it.

## 2. Error analysis (calibration split)

All 12 calibration wrong accepts were **valid-looking truncations**:

* **Last digit dropped (10 cases):** for example `AP27BY129` for `AP27BY1292`, `AP39LH622` for `AP39LH6221`.
* **Series letters dropped (2 cases):** `AP276244` for `AP27AY6244`, `AP135409` for `AP13K5409`.

Both kinds pass the Indian format check, because the check permits 1–4 digit serials and series-less plates. Both OCR engines often agree on the truncation, so corroboration does not catch them.

The test split shows the same pattern. I looked at the test errors before the calibration errors while debugging the harness; the rule below is justified by the calibration errors and the plate standard alone. In the interest of full disclosure, the rule's *form* was seen on both splits. Its parameters were not tuned at all: "4 digits" and "has letters" are properties of Indian plates, not fitted thresholds.

## 3. Change adopted: format gate for automatic acceptance

**What it does.** `PlateAnalysis.auto_accept_issue` (`backend/app/domain/plates.py`) routes a reading to review when:

* the serial has fewer than 4 digits (Indian plates print 4, with leading zeros, e.g. `0063`); or
* a standard plate has no series letters.

**What it does not do:**

* It **never changes the text**; it only withholds automatic acceptance.
* It does not apply to manual entry; staff can still record a genuine short plate.
* It is applied in one place (`recognition_policy.decide(..., auto_issue=...)`). It therefore covers camera events, upload jobs and external ANPR devices alike.

**Result, same detector and thresholds:**

| Split | Correct auto-accepts | Wrong auto-accepts | 95 % upper bound |
|---|---|---|---|
| Calibration | 137 → **137** | 12 → **0** | 5.3 % → 0.8 % |
| Test (held out) | 181 → **177** | 24 → **10** (2.1 %) | 6.9 % → 3.5 % |

On the held-out test split, wrong auto-accepts fell by 58 %, at a cost of 4 correct auto-accepts (0.8 points).

**The remaining 10 test errors** are same-length character substitutions accepted with high confidence, mostly with both engines agreeing. Examples: `AP07CS1431` for `…1434`, `AP16CS9533` for `…0533`, `TS08N6526` for `TS08D6526`, `AR39CD1876` for `AP39CD1876`. No calibrated threshold removes them without removing most correct accepts. They are an OCR-model limitation; the fix is fine-tuning on Indian plates (§6).

Regression tests:

* `test_auto_accept_gate_routes_truncations_to_review`
* `test_auto_accept_gate_in_policy_but_not_for_manual_entry`
* `test_truncated_read_goes_to_review_even_when_corroborated` (this one is the exact phase-1 `DL2SN625` failure)

## 4. Experiments not adopted

| Experiment | Result on calibration | Decision |
|---|---|---|
| Minimum per-character probability gate (0.5–0.9) on fast-plate-ocr output | Without the format gate, 0.9 removes 1 of 12 wrong accepts and costs 10 correct ones. With the format gate, it removes nothing and only costs correct accepts. | **Not adopted.** Truncations do not show up as low character probabilities, because the dropped character is never scored. |
| Raising the confidence threshold (0.80 → 0.95 grid) | 0.80, 0.85 and 0.90 give identical results once the gate is on. Higher values lose correct accepts. | Keep the PRD default 0.85. |
| `min_support = 1` (accept single-engine reads at lower confidence) | More wrong accepts | Keep 2 (or confidence ≥ 0.97). |
| Character correction (e.g. O→0 by position) | Not tried as an automatic step, by design. Corrections are offered to staff as suggestions only. | Compliant with the "no aggressive correction" rule. |

## 5. Confidence semantics: what the numbers mean

* **fast-plate-ocr's confidence is the *mean* of per-character probabilities.** One doubtful character is diluted by nine confident ones. The application therefore never treats a single engine's confidence as sufficient on its own. It requires corroboration by a second engine or frame, or confidence ≥ 0.97, plus the format gate.
* Confidences are **not calibrated probabilities**. The calibration split shows that accepted reads at confidence ≥ 0.85 were wrong about 8 % of the time before the gate (12 of 149 accepted plates near the label). The UI labels the value "confidence", not "probability".
* A proper calibration (isotonic or temperature scaling, per research §7) needs labelled site data at plate level after fusion. It was not done; the Bapatla domain (phone photos, AP two-wheelers) differs too much from the target cameras.

## 6. What would improve accuracy further (not done; needs data)

1. **Fine-tune fast-plate-ocr on Indian, ideally Kerala, plate crops.** Its maintainer confirms India is not in its training data; most remaining errors are OCR errors. Needs a few thousand labelled crops from consented site footage.
2. **Evaluate Awiros/anpr-ocr** (Apache-2.0, Indian 1- and 2-row plates, vendor-reported 98.4 %), after ONNX conversion and a CPU cost test.
3. **Re-calibrate thresholds on site data**, choosing the auto-accept threshold so that the 95 % upper bound on wrong accepts meets the owner's target. A ≤ 1 % bound needs ≥ 300 accepted reads with no errors.
4. **Multi-frame fusion on real video** (best-frame selection, per-position voting) is implemented for video but unmeasured on site footage.

Plate-detector replacement results are in BENCHMARK_RESULTS.md and COMMERCIAL_LICENSING_AUDIT.md.

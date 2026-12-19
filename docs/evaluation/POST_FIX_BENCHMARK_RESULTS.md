# Post-fix benchmark results

Before/after measurements for the critical-issue fixes (branch `critical-fixes`), run on the same
inputs as the earlier audits:
- same images and labels;
- same models: YOLOX-S, tinylens-small plate detector, fast-plate-ocr cct-s-v2 + RapidOCR PP-OCRv6;
- same acceptance policy (threshold 0.85, at least 2 independent readings, strict format gate).

No labels were changed, and no difficult samples were removed. Every number below comes from a run
on this machine (Windows 11, CPU only) on 2026-12-19. Raw outputs are listed in each section.

## 1. OCR candidate selection: Bapatla/Zenodo split (n = 487 test, 360 calibration)

**What changed.** The reading kept for a plate crop is now chosen by agreement, not by the single
highest confidence. The original and low-light-enhanced passes over the same crop are no longer
treated as independent engines (`backend/app/vision/ocr_selection.py`).

**Method.** Same detector boxes and the same cached engine outputs
(`datasets/_cache/tinylens_small.jsonl`); only the selection step is replaced
(`scripts/post_fix_eval/rescore_ocr_selection.py`). This isolates the effect of the change.

| Test split, n = 487 | Before | After |
|---|---|---|
| Plate found | 85.2 % | 85.2 % (same boxes) |
| Exact read (any read of the image) | 44.97 % | **46.61 %** |
| Exact read (top read) | 39.63 % | **42.30 %** |
| Mean character accuracy | 65.10 % | **67.12 %** |
| Auto-accepted and correct | 20 (4.11 %, 95 % CI 2.7–6.3 %) | 20 (unchanged) |
| Wrong auto-accepts | 0 (95 % upper bound 0.61 %) | 0 |
| Unverifiable auto-accepts | 1 | 1 |
| Sent to manual review | 79.7 % | 79.7 % |

| Calibration split, n = 360 | Before | After |
|---|---|---|
| Exact read (any) | 47.78 % | 48.06 % |
| Exact read (top) | 42.22 % | 44.44 % |
| Mean character accuracy | 67.35 % | 69.05 % |
| Auto-accepted correct / wrong | 16 / 0 | 16 / 0 |

Reads changed across both splits:
- 203 reads changed in total;
- **10** changed *to* the label;
- **0** changed *away from* the label.

The remaining changes are between two wrong reads, now picked more plate-like.

**Why auto-accept did not move.** Acceptance needs two engines that agree *and* a confidence of at
least 0.85. The selection change makes the reading staff see better; it does not loosen acceptance.
Raising the auto-accept rate needs better OCR on this kind of footage, and is listed in
`AI_RESEARCH_DEPENDENCIES.md`.

Raw output: `docs/evaluation/post_fix/ocr_selection_rescore_tinylens_small.json`.

## 2. 75-image vehicle-category capability set

Full pipeline through the running application (`scripts/capability_audit/run_capability_tests.py`).
- Before: `docs/evaluation/vehicle_category_audit/`.
- After: `docs/evaluation/post_fix/capability/`.

| Category | Images | Vehicle detected (before → after) | Largest vehicle typed correctly | Labelled plates | Exact (before → after) | Char. accuracy (before → after) | Auto-accepted correct | Wrong accepts |
|---|---|---|---|---|---|---|---|---|
| Car | 13 | 10 → 10 | 8 → 8 | 13 | 10 → 10 | 0.769 → **0.829** | 2 → 2 | 0 |
| Two-wheeler | 4 | 2 → 2 | 2 → 2 | 4 | 2 → 2 | 0.600 → 0.600 | 0 → 0 | 0 |
| Auto-rickshaw | 3 | 2 → 2 | **0 → 0** | 2 | 2 → 2 | 1.000 → 1.000 | 1 → 1 | 0 |
| LCV / pickup / van | 14 | 14 → 14 | **0 → 0** | 7 | 7 → 7 | 1.000 → 1.000 | 1 → 1 | 0 |
| Lorry | 12 | 11 → 11 | 10 → 10 | 8 | 5 → **6** | 0.894 → 0.893 | 2 → 2 | 0 |
| Bus | 24 | 22 → 22 | 22 → 22 | 17 | 14 → 14 | 0.880 → **0.892** | 5 → 5 | 0 |
| No vehicle (plate only) | 5 | 0 → 0 | – | 3 | 2 → 2 | 0.967 → 0.967 | 1 → 1 | 0 |
| **Total** | **75** | 61 → 61 | 42 → 42 | **54** | **42 → 43** | | **12 → 12** | **0 → 0** |

**Unverifiable accept, Bus, Kottarakkara bus stand.**
- After the change, a second bus plate is read and auto-accepted as `KL38E5180`. Three of four readings from both engines agree on it.
- The human label for that plate is only partly readable (`??38??180`), so the scorer cannot confirm it, and it is reported as *unverifiable*, not correct. The read is consistent with the visible characters.
- Before the change, the same plate was read as `KL38E510` (a truncated single reading) and not accepted.
- The label was left as it is.

**Classification is unchanged, by design.**
- Autos are still typed LORRY by the detector (0/3 correct), and LCVs LORRY or BUS (0/14). The COCO-trained detector has no auto, van or pickup class.
- The fix is not a fake classifier. The AI type is now a **suggestion**, and a suggested or unknown category blocks billing until staff confirm it (section 4).

## 3. KURTC bus video, operational mode (CAM-1)

Real footage, 14.9 s, sampled at 5 fps. Two buses: one with a readable plate (KL 15 9914, a
series-less registration) and one whose plate cannot be read.

| | Before fixes | After fixes |
|---|---|---|
| Visits created | 3 (two for the readable bus, plus one spurious visit from plate-only text "1175") | **2** (one per bus) |
| Readable bus visit category | lost (created from a plate-only fragment, type empty) | **BUS (suggested)**: a later duplicate event enriched the visit |
| Second bus | visit, needs review | visit, needs review (plate unreadable), type BUS suggested |
| Spurious plate-only visit | yes ("1175") | **no** (invalid plate-only text now goes to review, not a visit) |
| Readable bus plate | needs review | needs review: series-less format; acceptance of series-less plates is off by default |

Event outcomes after the fixes (from `docs/evaluation/post_fix/capability/video_results.json`):
1. `visit V-…-002 created as NEEDS REVIEW (series-less registration …)`
2. `duplicate of event #2 (within debounce window)`
3. `duplicate of event #2 (within debounce window); visit enriched: category suggestion BUS`
4. `visit V-…-004 created as NEEDS REVIEW (does not match any supported Indian plate format)`

The same run also processed the two synthetic demo clips earlier, which account for the other two
visits listed in that file.

**Still open.** The tracker still splits the readable bus into a bus track and two plate-only
fragments, because the plate lies outside the bus box when the bus is detected. Enrichment and
debounce now make that harmless for visits. Removing the fragmentation needs site footage to tune
association (see `AI_RESEARCH_DEPENDENCIES.md`).

## 4. Application test suites

| Suite | Before (baseline) | After |
|---|---|---|
| Backend pytest, full | 121 passed | **179 passed**, 0 failed (final run, 2 min 42 s) |
| Critical-fix regressions (`test_critical_fixes.py`) | – | 35 passed |
| Bay scenarios A–J and extras (`test_bays.py`) | – | 16 passed (scenario J runs twice: two settings) |
| Association (`test_association.py`) | – | 7 passed |
| End-to-end demos against a real server (`scripts/run_demos.py`) | 33/33 | **34/34** (one new check: start refused while Bay 1 is occupied) |
| Browser tests, real Edge via Playwright (`scripts/browser_test.py`) | 146 passed / 0 failed / 1 not tested (147) | **146 passed / 0 failed / 1 not tested (147)**; 0 console, page or request errors |

One existing test was changed. `test_kpis_match_hand_computed_values` used vehicle type `"SUV"`,
which is not one of the business categories and is now rejected. It uses `"AUTO"` instead. The
expected KPI values were recomputed by hand for that type; the price matches the test's bill line.

## 5. Browser tests

Raw results: `docs/evaluation/browser_results.json`, with screenshots in
`docs/evaluation/browser_screens/`.

The first post-fix run found a **real defect**, and the run was not treated as flaky:
- **Result:** 134 passed, 1 failed.
- **Cause:** after staff registered a customer on the visit page, the bill section kept a cached draft from before registration. It still said "price pending" and disabled *Create bill*, even though the backend had already confirmed the category from the new vehicle record.

The fix:
- the visit page now refreshes the bill draft after any registration, plate, status or category change;
- a backend regression test covers the server side (`test_registering_customer_after_arrival_confirms_open_visit_category`).

The re-run passed 146/147. The one *not tested* check is the same as before: the upload progress bar
cannot be observed on localhost.

## 6. What was not measured

- **Real site CCTV.** No footage from the wash is available, so these results come from public images and one public video. Accuracy on the site's cameras, angles and lighting is unknown.
- **The two-line plate improvement.** No new two-line reader was added. The selection change prefers complete readings, which helps truncated two-line reads only partly.
- **Latency.** The selection step adds negligible time; full pipeline latency is unchanged (median 1.7 s per image, CPU).

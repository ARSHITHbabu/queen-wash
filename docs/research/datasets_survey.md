# Indian number-plate evaluation datasets: survey (2026-12-16)

**Goal:** find a larger evaluation set than the current 29 Wikimedia Commons plates. It must have plate-text labels, a licence that allows evaluating a commercial product, and a download that needs no login.

**Method:**
- Every candidate was checked on its primary page or through an API: the HF `api/datasets/<id>` endpoint and README, the datasets-server stats, the Zenodo `api/records`, the Mendeley `public-api`, figshare `v2/articles/search`, the GitHub search API and raw READMEs, and Wikimedia Commons `api.php`.
- Kaggle, IEEE DataPort and the Roboflow API were not logged into.
- Earlier research leads were re-verified rather than trusted.

## Result in one paragraph

One dataset meets all three requirements: the **Bapatla "Number Plate Number Identification Dataset"** on Zenodo, CC BY 4.0. It was downloaded and converted to a manifest:
- 1,700 images with one plate string each.
- Only **858 images (526 distinct plates, 521 near-duplicate groups)** are genuine phone captures. Almost all show parked two-wheelers registered in AP, in daylight, with **no Kerala plates**.
- The other 842 images look like web-scraped content: watermarks, foreign vanity plates. Treat them as licence-risky.

No other candidate passes. Each one fails on at least one count:
- no plate text (IURS-NPDS, thundarstrom);
- a non-commercial licence (witvix, Datacluster, siddagra);
- no licence at all (zenitsu09/Gamester03, overfitowl, many GitHub repos);
- a login or form wall (IEEE DataPort, Kaggle, Roboflow, Google Form);
- the data was never released (Indian_LPR "in the wild").

## Candidate table

| # | Candidate | Licence (exact) | Commercial use? | OK for evaluating a commercial product? | Size | Plate text? | Boxes? | Two-line | Vehicles / lighting | Provenance | Duplicate risk | Downloaded? Why / why not |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **Zenodo 13954136**: "Number Plate Number Identification Dataset" (Bapatla Engg. College, 2024-10-19) https://zenodo.org/records/13954136 | `cc-by-4.0` | Yes, with attribution | **Yes** for the `captured_phone` subset. The web subsets carry third-party rights risk. | 1,700 images, 1,700 labels; 1.47 GB zip | **Yes**: xlsx `Image → GroundTruthNumber` | No | Not flagged; joined top line first. About half the captured sample is two-line. | Captured: mostly parked scooters and motorbikes, daylight. Web: cars, mixed. | 858 phone captures (AP). 596 + 246 small web images, some watermarked (Team-BHP, stock), including foreign vanity plates. | High: the same vehicle appears in up to 7 photos; 9 exact-duplicate pairs and 17 near-duplicate pairs | **Yes**: `datasets/bapatla_zenodo/` |
| 2 | Mendeley **sxrnr7hwtk** "Indian Number Plate Dataset (IURS) – NPDS" v1 (2026-09-15) | `CC BY 4.0`. Licence text: "further permission may be required for any content … belonging to a third party" | Yes in name | Questionable. The method says "web scraping … from diverse online sources", so the depositor may not own the image rights. | 19,309 images (each source image expanded ×3 by augmentation), 640×640; 1.23 GB zip | **No**: COCO plate boxes only | Yes | n/a | Unknown | Web-scraped | Very high: ×3 augmentation with flips, 90° rotations and shear | **No**: no plate text, and augmented images are unusable for OCR evaluation |
| 3 | Mendeley **znghtgfnnf** "Indian Number Plate Character Dataset (IURS) – ANPRINR" | `CC BY 4.0` | Same caveat as #2 | Questionable | 8,168 images (×3 augmentation), grayscale 640×640; 430 MB | Character boxes only; no plate string | Character boxes | n/a | Unknown | Web-scraped | Very high: H/V flips and 90° rotations | **No**: flipped and rotated plates; text would have to be inferred by ordering character boxes |
| 4 | HF **thundarstrom/indian-license-plate-detection** | `license:cc-by-4.0` | Yes | Would be, but there is no data | README claims 3,742 images | No (YOLO boxes) | — | — | — | Says it merges "DashCop 2K" and other sets | — | **No**: the repo contains only `README.md` and `data.yaml` (`usedStorage: 0`). Sister repos `indian-anpr-ocr-benchmark`, `indian-anpr-ocr-corpus` and `synthetic-indian-anpr-ocr` are also README-only. |
| 5 | HF **zenitsu09/indian-number-plate** (same as **Gamester03/indian-number-plate**: identical parquet size and schema) | **No licence** tag or text | Unknown, so all rights reserved | **No** | 1,709 rows | Yes (`plate_text`) | Yes (`xmin…ymax`) | Unknown | Plate crops, median 126 px wide | Aggregated from Roboflow exports (`*.rf.<hash>.jpg` file names) and others | High: Roboflow augmentation copies of the same plate, e.g. 3× `MH01DE2780` | **No**: no licence; re-hosted third-party data |
| 6 | HF **witvix/indian-truck-license-plates-sample** (also on Kaggle and GitHub `witvix/indian-truck-license-plates`) | `cc-by-nc-4.0` | **No** | **Grey to no.** The HF access form requires ticking "I agree to use this sample for non-commercial purposes only", even though "Evaluating for a commercial product" is one of the intended-use options. | 470 images, 589 plates, 1 photo per vehicle | Yes (top line first) | Yes | 69% two-line | Mostly trucks, some buses and vans; 43% night | Own phone captures at logistics-yard gates (Aug–Sep 2026); 58% of labels checked by a person | Low (perceptual-hash deduplicated) | **No**: NC licence plus a click-through NC agreement. Best label quality found, so ask witvix for written permission or a commercial licence. |
| 7 | HF **Dataclusterlabspvtltd/indian-number-plates-dataset** (sample; Kaggle `dataclusterlabs/indian-number-plates-dataset`) | `cc-by-nc-nd-4.0`. README: "Free to download and evaluate … ❌ No commercial use without a license" | **No** | **Grey.** "Evaluate" probably means evaluating the dataset, not a commercial model. | About 47 images in the sample (15k in the paid set) | Partly: the `number_plate_text` attribute is present on only some XMLs (e.g. 1 of 5 checked) | Yes (VOC) | Unknown | Mixed, including two-wheelers, autos and tractors | Own crowdsourced phone captures | Low | **No**: NC-ND, tiny sample, incomplete text |
| 8 | **siddagra/Indian-Commercial-Truck-License-Plates-Dataset** (GitHub; arXiv 2211.13194) | CC BY-NC-SA (README) | No | No | Not stated | "Will be updated" | — | — | Trucks | Own captures (weighbridge) | — | **No**: Google Form required, NC |
| 9 | **sanchit2843/Indian_LPR** "Indian Licence Plate Dataset in the wild" (arXiv 2111.06054) | Paper is CC BY 4.0; data has no licence | — | — | 16,192 images, 21,683 plates | Yes (4-point boxes plus characters) | Yes | — | Mixed | Captured | — | **No**: README says "We can't make dataset public because of legalities" |
| 10 | **IEEE DataPort** "Indian License Plate Recognition Dataset (YOLO & OCR)" (2026-08-10) | CC BY 4.0 | Yes | Yes in principle | Not stated | Unclear (YOLO boxes plus single-character folders) | Yes | — | — | Not stated | — | **No**: "requires an IEEE DataPort Subscription", so a login is needed |
| 11 | **Kaggle** `kedarsai/indian-license-plates-with-labels`, `saisirishan/indian-vehicle-dataset`, `sunrajbishnolia/license-plate-detection` | Not verified (Kaggle needs an API key) | — | — | — | Varies | — | — | — | — | **No**: Kaggle login. GitHub `ChSatyaSavith/NumberPlate_Annotated_Dataset` re-hosts `saisirishan` (boxes only, no licence). No licensed mirror found on HF, Zenodo or figshare. |
| 12 | **Roboflow Universe** Indian plate projects (e.g. `datacluster-labs-agryi/indian-number-plates-9oobq`, `tanay-patel-lqdou/indian-license-plates-state-wis`) | Search snippets say CC BY 4.0 (not verified) | — | — | ~488 images (snippet) | Mostly boxes only | Yes | — | — | Often scraped | High (augmentation) | **No**: pages return HTTP 403 to scripts and the export API returns 401 (API key needed) |
| 13 | HF **overfitowl/synthetic-indian-licenseplates-dataset** | **No licence** | Unknown | No | 18,000 synthetic 512×128 crops | Yes (`ocr_text`) | — | Synthetic | Synthetic | Synthetic | — | **No**: no licence, and synthetic data is not useful as real-world evaluation |
| 14 | HF **abtExp/synthetic_license_plates** ("abtexp synthetic") | `license:mit`. The earlier lead said CC0, which is wrong. | Yes | Synthetic only | README is empty; no data files on `main` | — | — | — | — | Synthetic | — | **No**: no files published; synthetic |
| 15 | HF **adityamangal98/HR-LR-images-of-the-Indian-License-plates** | No licence | — | No | 2 zips, 1.16 GB | Unknown | — | — | — | Unknown | — | **No**: no licence |
| 16 | HF **atul10/numberplate_ocr_v2** | No licence | — | No | 2,503 crops | No (YOLO box string in `labels`) | Yes | — | — | Unknown | — | **No** |
| 17 | GitHub **huhreenee/DIAT-Indian-Number-Plate-Dataset** | No LICENSE file | — | No | Sample | Unknown | — | Includes Devanagari | Day and night | Own captures (military gate) | — | **No**: no licence |
| 18 | Wikimedia Commons, `Category:License plates of India` and subcategories | Per file (CC BY / BY-SA / PD) | Yes per file | Yes, with per-file attribution | Very small: 22 files in the top category, 18 under Kerala, 2 motorcycle | No; would need manual transcription | No | — | Mixed | User uploads | Low | **No** (already used for the current 29-plate set; the source is too small to scale) |
| 19 | Zenodo / figshare search ("indian license/number plate", "ANPR", "vehicle number") | — | — | — | — | — | — | — | — | — | — | Nothing else Indian with plate text. The figshare "Indian Heterogeneous Traffic Dataset" (Kozhikode, Kerala) has **plates blurred**. Other hits were Bangladeshi, Nepali, Cambodian or other non-Indian sets. |

## Download results

| Short name | Folder | Licence | Archive size / checksum | Images | Labelled plates | Usable for commercial evaluation |
|---|---|---|---|---|---|---|
| `bapatla_zenodo` | `datasets/bapatla_zenodo/` (`raw/number_plate.zip`, `raw/extracted/`, `manifest.jsonl`, `SOURCE.md`) | CC BY 4.0 | 1,468,393,969 B; MD5 `e0a3d1e121f52806abb65248c8b86149` (matches Zenodo); SHA-256 `81e36e18…f5f4e` | 1,700 | 1,700 (1 per image) | **858 images / 526 plates / 521 groups** (`subset == "captured_phone"`) |

Total downloaded: 1.47 GB. The extracted copy adds 1.5 GB on disk.

### Label quality observations

**What the labels contain**
- Plate strings are upper case with no separators, one per image. There are no boxes, no two-line flag and no vehicle type.
- Two-line plates are joined top line first, e.g. `AP39CQ9032`.
- In multi-vehicle photos only one plate is labelled. A full-image detector will read extra unlabelled plates, so score these images on "was the labelled plate read" rather than counting other reads as false positives.

**Errors found**
- The spreadsheet names do not match the files: `Y12.png` is actually `y (12).jpg` and `C12.png` is `C (12).png`. There are also 4 typos, which were checked by eye and fixed as name mappings only.
- Captured subset: 11 labels break the Indian format and 23 more have a 1-digit RTO code or fewer than 4 final digits. Some of these are partial or old-style plates transcribed as seen; others look like typos (`AP727AF2883`, `AP07BY53685`). There are also inconsistent same-vehicle labels (`AP7K2043` / `AP1K2043`).
- Web subsets: 4 + 165 non-Indian-format labels, including vanity plates and 11 integer-typed cells.
- None of these labels were changed. Each line carries a `label_format_ok` flag.

**Domain fit for a Kerala car wash: poor.** The captured subset has 0 KL plates and is about 97% AP two-wheelers, parked, in daylight, with phone close-ups. It suits OCR robustness testing: font variety, two-line plates, dirt and wear. It does not represent cars at wash-bay camera angles. The `web_state` subset has 13 KL images and the `web_misc` subset has 6, but both carry provenance risk.

## Recommendations / blockers

1. Use `bapatla_zenodo` with `subset == "captured_phone"` and split or bootstrap by `group`. Report it separately from the Commons set.
2. Ask **witvix** for a written OK or a commercial licence. Their truck set has the best labels found: plate text, boxes, a two-line layout field, night images and one photo per vehicle.
3. The real gap is Kerala cars at wash-bay angles. No public dataset covers it. A small consented capture at the site would be worth more than any public set: a few hundred cars, labelled with plate text, two-line flag and day/night.
4. The Kaggle, IEEE DataPort and Roboflow leads need an account, and the Indian_LPR data is unreleased. None was attempted.

## Tools written (`datasets/_tools/`)

- `inspect_zip.py`: lists archive contents and checks for unsafe paths.
- `dump_xlsx.py`: read-only dump of an xlsx file.
- `analyse_bapatla.py`: label, format and duplicate statistics.
- `convert_bapatla.py`: builds `manifest.jsonl`, including name mapping and union-find grouping.

Run them with `backend\.venv\Scripts\python.exe -I`. Nothing from the downloads was executed.

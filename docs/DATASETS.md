# Datasets and test media

Audience: anyone evaluating or retraining the recognition models. Licences were read from the dataset pages on 2026-12-16. Where a page could not be read, the entry says **unverified**. This is not legal advice; confirm licences before commercial training.

## 1. What this project uses today (evaluation only — no training was done)

`sample_media/` holds the media used by tests, the evaluation script and the demos. Nothing in it was used to train or tune a model; the acceptance thresholds were chosen by looking at evaluation results on this same small set, so treat the reported numbers as optimistic (see section 4).

| Set | Content | Licence | Notes |
|---|---|---|---|
| `sample_media/images/` (30 files) | Photos of Indian vehicles from Wikimedia Commons: Kerala cars, autos, lorries, buses, two-line bike plates, EV green plates, BH-series diagram, multi-vehicle scenes | Per file: CC BY 2.0 / 3.0 / 4.0, CC BY-SA 3.0 / 4.0, public domain — recorded with author and source page in `sample_media/manifest.json` | **Ground-truth plates were transcribed by eye** and are approximate. Images show real vehicles: internal test fixtures only, do not republish. Attribution required. |
| `sample_media/videos/kochi_traffic_cc0.webm` | Real Kochi street traffic | CC0 (Wikimedia Commons) | Plates too distant to read; used for tracking/ROI tests only. |
| `sample_media/videos/kurtc_volvo_bus_thiruvalla.webm` | KSRTC bus | CC BY-SA 4.0 | No verified plate text. |
| `sample_media/demo_videos/*.webm` | **SYNTHETIC** 10 fps clips made by `scripts/make_demo_videos.py`, which pans/zooms the CC photos above | Inherits the source photo's licence (listed in `sample_media/demo_videos/manifest.json`) | Not CCTV footage. Used for lifecycle demos and the video test. |

Download/regenerate with `setup.ps1` (or `scripts/fetch_sample_media.py` and `scripts/make_demo_videos.py`).

## 2. Survey of public Indian plate datasets

| Dataset | Licence (as labelled) | Size / content | Usable for a commercial model? |
|---|---|---|---|
| **Indian Number Plate Dataset (IURS) – NPDS**, Mendeley — https://data.mendeley.com/datasets/sxrnr7hwtk/1 | **CC BY 4.0** | 19,309 images (may include 3× augmentation), COCO annotations | **Best candidate** for fine-tuning. Verify image provenance; vehicle/plate types not stated. |
| **thundarstrom/indian-license-plate-detection** (Hugging Face) | CC BY 4.0 | 3,742 real images, YOLO boxes, 2,993/374/375 split | Possibly; merges other sources whose licences are **unverified**. Detection boxes only. |
| **abtexp/synthetic-indian-license-plates** (Kaggle) | CC0 | 18,000 generated 512×128 single-line plates, 36 states/UTs, white/yellow/black/green | Yes for OCR pre-training; no two-line plates; synthetic. |
| **witvixsystem/indian-truck-license-plates-sample** (Kaggle; also HF witvix/...) | CC BY-NC 4.0 | 470 truck/bus/van photos, 589 plates with text, 69 % two-line, 43 % night | **No** (non-commercial). Good **evaluation** set for two-line plates. |
| **DataCluster Labs "Indian Number Plates"** — https://www.kaggle.com/datasets/dataclusterlabs/indian-number-plates-dataset and https://huggingface.co/datasets/Dataclusterlabspvtltd/indian-number-plates-dataset | Kaggle says CC0; Hugging Face says **CC BY-NC-ND 4.0**, "evaluation purposes only" | Free sample of a commercial 15k-image set | **No** — the two copies' licences conflict; treat as evaluation-only. Same for the EV sibling set (https://www.kaggle.com/datasets/dataclusterlabs/electric-vehicle-number-plate-image-dataset). |
| saisirishan/indian-vehicle-dataset (Kaggle) | CC BY-NC-ND 4.0 | ~1.5k images, VOC XML | No. |
| kedarsai/indian-license-plates-with-labels, tkm22092/indian-number-plate-images, santoshvishwakarma99/indian-license-plate-dataset (Kaggle) | CC0 (self-declared) | Web-scraped / gate-camera images | Doubtful provenance; avoid for a commercial model. |
| umar1103/final-licence (Kaggle) | CC BY 4.0 | ~30k mixed synthetic/real/"external" crops | Provenance unclear. |
| zenitsu09/indian-number-plate (Hugging Face) | No licence tag | 1,709 rows with plate text | No (all rights reserved by default). |
| Roboflow Universe Indian plate sets (e.g. licenceplatedetection-i880o/indian-plate-detection-object-detection) | Search snippets say CC BY 4.0 — **unverified** (pages returned HTTP 403) | ~1,000 images each | Unverified. |
| **IDD – India Driving Dataset**, IIIT Hyderabad — https://idd.insaan.iiit.ac.in/ | **Unverified** (shown only after login) | 10k segmentation + 46.6k detection images; **no plate class** | Vehicle-detection scenes only, licence permitting. |
| **UFPR-ALPR** — https://github.com/raysonlaroca/ufpr-alpr-dataset | Academic, non-commercial, signed agreement | 4,500 images, Brazilian plates | No. |
| **CCPD** — https://github.com/detectRecog/CCPD | README says MIT | 300k+ Chinese parking-lot images | Detector pre-training ideas only; not Indian OCR. |
| **OpenALPR benchmarks** — https://github.com/openalpr/benchmarks | AGPL-3.0 repo; image licence unstated | ~450 US/EU/BR images | No Indian plates; sanity checks only. |
| **andrewmvd/car-plate-detection** — https://www.kaggle.com/datasets/andrewmvd/car-plate-detection | CC0 | 433 images, boxes only, mostly non-Indian | Detector smoke test only. |

**Conclusion.** No public dataset combines a clean commercial licence with Kerala-specific coverage, two-line plates and BH plates. The realistic plan is IURS-NPDS + abtexp synthetic for a first fine-tune, then the branch's own captured and labelled footage.

## 3. Rules for data handling in this project

- **Keep training and evaluation data separate.** Put training data under a separate folder (e.g. `datasets/train/`) and never evaluate on it. `sample_media/` is evaluation/demo only.
- Record licence, source URL and author for every file (the manifests do this).
- Branch CCTV footage is customer personal data (DPDP Act 2023): collect only with signage/notice, store encrypted, apply the retention settings, and do not use it for training without a documented legal basis.

## 4. Caveats about the current evaluation

- 30 images / 29 labelled plates is far too small for reliable accuracy figures; the confidence intervals are wide.
- The acceptance policy was tuned while looking at the same images — the reported 0 wrong accepts is optimistic.
- Wikimedia photos are mostly well-lit, close and frontal; fixed CCTV at a wash entrance will differ (angle, motion blur, night IR, water spray).
- Next step: evaluate on the witvix two-line sample (non-commercial evaluation is permitted) and on real branch footage before go-live.

# Commercial licensing audit

* **Audit date:** 2026-12-16.
* **Not legal advice.** This records verifiable facts and the conservative position they support. A lawyer should confirm it before commercial delivery.
* **Sources:** cited in [research/models_and_licences.md](research/models_and_licences.md).
* **Package inventory:** [SOFTWARE_AND_MODEL_BILL_OF_MATERIALS.md](SOFTWARE_AND_MODEL_BILL_OF_MATERIALS.md).

## 1. Principles applied

* A source-code licence is **not** assumed to cover pretrained weights.
* A model's licence tag is **not** taken as decisive when its training framework is copyleft. Ultralytics-trained models are AGPL-3.0 whatever their Hugging Face tag says.
* A downloadable model or dataset is **not** assumed to be commercially usable.
* Training-data licences matter for weights.
* Where provenance cannot be established, the item is treated as **not cleared**.

## 2. AI models: decision per component

| Stage | Model | Code licence | Weights licence | Training data | Status | Decision |
|---|---|---|---|---|---|---|
| Vehicle detection | YOLOX-S (Megvii), `yolox_s.onnx` | Apache-2.0 | Apache-2.0 (released in the same repo) | COCO (annotations CC BY 4.0; images under Flickr terms; widely used commercially, but image rights are a residual industry-wide risk) | **Cleared** | RETAIN |
| Plate detection (**pre-audit default**) | open-image-models `yolo-v9-t-640-license-plate-end2end` | MIT | **Unclear.** The maintainer declines to state a licence (issues #14, #20, #22, #32; most recently 2026-11-13). Trained with a fork of GPL-3.0 WongKinYiu/yolov9. | About 11k web-scraped images, sources undisclosed | **Not cleared: critical commercial blocker** | **REPLACED.** No longer the default and no longer downloaded by default. Available only with `download_models.py --include-unlicensed`, for evaluation, and labelled "NOT CLEARED" in the UI. |
| Plate detection (**new default**) | `tinylens/license-plate-detector-small` (pinned to HF commit `1b6f82f3…`, SHA-256 `c30c931b…`) | D-FINE (Apache-2.0); base checkpoint `ustc-community/dfine-nano-coco` (Apache-2.0) | Apache-2.0 | Open Images V7 only: boxes CC BY 4.0 (Google), images CC BY 2.0 (Flickr) | **Cleared, with a provenance caveat** | **ADOPTED.** Attribution is in LICENCES.md. Caveat: the publisher account is new (model published 2026-12-05, few downloads). The documented chain is entirely permissive, but nobody has independently confirmed that these weights were trained as described. Mitigation: pinned hash, local copy, and a recommendation to fine-tune on owned data (which also improves accuracy). |
| Plate detection (alternative) | `tinylens/license-plate-detector-base` | Same | Apache-2.0 | Same | Cleared (same caveat) | Evaluated; not the default (see MODEL_COMPARISON.md). |
| OCR 1 | fast-plate-ocr `cct-s-v2-global-model` | MIT | MIT. The maintainer stated it repeatedly (#97–#99, 2026-10). The README statement is promised in #109 (open). | Private set of about 600k plates, pseudo-labelled; sources undisclosed | **Cleared** (residual data-provenance risk, lower) | RETAIN. Ask the maintainer for a written confirmation to file with the release. |
| OCR 2 | PP-OCRv6 small det/rec + PP-OCR v2 cls (bundled in rapidocr 3.10.1) | Apache-2.0 | Apache-2.0 | PaddleOCR datasets | **Cleared** | RETAIN |

**Result:** every model in the **default** configuration now has a permissive licence (Apache-2.0 or MIT) for both code and weights. The detector's training-data chain is documented as CC BY, which requires attribution.

## 3. Rejected or flagged alternatives (do not use in a closed product)

* **Ultralytics YOLOv5/8/11/26 and their HF derivatives:** AGPL-3.0. This includes models tagged MIT or Apache but trained with `ultralytics`, e.g. Koushim/yolov8, Intel/license-plate-recognition, and morsetechlab/yolov11.
* **DEIMv2:** its licence prohibits commercial use, including of the weights.
* **RF-DETR Atto, Femto, Pico, XL and 2XL:** PML-1.0, which needs a Roboflow Enterprise licence. N, S, M and L are Apache.
* **Models trained on CCPD** (research-only) **or cc-by-nc data**, e.g. songhieng/anpr-sea-dfine, Rickkosse/rfdetr.
* **Re-ID models trained on VeRi-776:** the dataset is non-commercial.
* **OpenALPR open-source:** AGPL-3.0.
* **boxmot:** AGPL-3.0.
* **Original SORT and StrongSORT:** GPL-3.0.

## 4. Datasets

| Dataset | Licence | Use in this audit | Commercial note |
|---|---|---|---|
| Bapatla (Zenodo 13954136), `captured_phone` subset | CC BY 4.0 | Evaluation only (nothing trained on it) | Attribution given in DATASET_EVALUATION.md. Web-scraped subsets excluded. |
| Phase-1 sample media (Wikimedia Commons) | CC BY / BY-SA / CC0 per file | Demos and tests | Real vehicles; internal testing only. Do not republish. |
| Open Images V7 | CC BY 4.0 / CC BY 2.0 | Training data of the adopted detector (by its publisher) | Attribution |
| witvix, Datacluster, siddagra, Indian_LPR, etc. | NC, ND, or unreleased | Not used | — |

No dataset was used to train anything in this project.

## 5. Software packages

Generated by `scripts/generate_bom.py` → `evaluation/bom.json`:

* **Python:** 69 packages; no GPL or AGPL.
* **Weak copyleft (Python):** two packages with MPL-2.0 file-level terms, `certifi` and `tqdm` (installed transitively). Using them unmodified creates no obligation beyond keeping notices and pointing to the source.
* **npm:** 79 packages, 47 shipped in the bundle (all MIT, ISC, BSD or Apache). `lightningcss` (MPL-2.0) is a build tool and is not shipped.
* **`msvc-runtime` (Windows):** Microsoft Visual C++ redistributable, packaged as a wheel. Redistribution is allowed under Microsoft's redistributable terms. Alternative: install the official VC++ Redistributable on the server and drop the package.
* **Cleanup during the audit:** the development environment contained orphan packages not in `requirements.txt`, including `av` with GPL x264/x265 DLLs. They were removed. Shipped installs are built from `requirements.txt`, which never contained them.

## 6. Commercial services (not used)

* **WhatsApp Cloud API:** Meta's terms, business verification and template approval are needed before go-live. The integration is written but simulated.
* **Optional commercial ANPR:** Plate Recognizer, Rekor, Sighthound or ANPR cameras would bring their own licences and fees (ANPR_APPROACH_COMPARISON.md).

## 7. Status of the critical commercial blocker

| Requirement | Status |
|---|---|
| Plate-detector weights with a clear commercial licence | **Resolved** by replacement (tinylens-small, Apache-2.0), measured to be no worse on the evaluation data (BENCHMARK_RESULTS.md) |
| All default models permissive | Yes |
| No copyleft code shipped | Yes. MPL-2.0 files are used unmodified. |
| Attribution notices | Listed in LICENCES.md. They must be included in the delivered product's notices file or about screen. |
| Legal confirmation | **Outstanding.** Recommended before signing a commercial contract, especially for (a) the tinylens publisher provenance and (b) the general question of web-image training data. |

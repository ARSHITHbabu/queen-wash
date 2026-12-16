# Models and licences: ANPR pipeline audit (Queen Wash)

- **Research date:** 2026-12-16. Every fact below was checked against the cited primary source on that date unless it is marked **UNVERIFIED**.
- **Scope:** the licence and fitness of each model in the current CPU/onnxruntime/Windows pipeline, plus alternatives.
- **Not legal advice.** Whether a GPL licence on training code reaches the trained weights is legally unsettled. This report records facts and the risk posture they support.

Current pipeline under audit:

| Stage | Component | Version | Code licence | Weights licence |
|---|---|---|---|---|
| Vehicle detection | YOLOX-S (Megvii) | repo `main` | Apache-2.0 | Apache-2.0 (released in the same repo) |
| Plate detection | open-image-models `yolo-v9-t-640-license-plate-end2end` | 0.6.0 (PyPI, 2026-07-27) | MIT | **Unclear.** Trained with a fork of GPL-3.0 WongKinYiu/yolov9. Training data is a roughly 11k-image web-scraped set whose licence is undocumented. |
| OCR #1 | fast-plate-ocr `cct-s-v2-global-model` | 1.1.0 (PyPI, 2026-03-14) | MIT | MIT (stated by the maintainer). Training data is private and pseudo-labelled. India is not covered. |
| OCR #2 | RapidOCR + PP-OCRv6 small rec | rapidocr 3.10.1 (PyPI, 2026-12-08) | Apache-2.0 | Apache-2.0 |

---

## 1. Plate detector licence status (open-image-models / fast-alpr)

### 1.1 What the maintainer has said, in date order

| Date | Where | Maintainer statement (ankandrew) |
|---|---|---|
| 2025-12-16 | [open-image-models #14](https://github.com/ankandrew/open-image-models/issues/14) | Dataset is "around 11k size, scrapped from the web (mostly from free/open datasets)". "the repo itself is MIT, I don't know if GPL applies to weights". |
| 2025-12-18 | [fast-alpr #30](https://github.com/ankandrew/fast-alpr/issues/30) | Code is MIT. "The only doubt ("grey zone") are the YOLOv9 models of open-image-models, which were trained with WongKinYiu/yolov9. I'm not sure whether the exported weights have such license." |
| 2026-06-08 | [open-image-models #20](https://github.com/ankandrew/open-image-models/issues/20) | Everything is MIT on his side, including the fast-plate-ocr weights. "However, the YOLOv9 models here I guess depends if wongkinyiu/yolov9 license applies to exported `.onnx` weights data, you would need to check that." |
| 2026-06-14 | [open-image-models #22](https://github.com/ankandrew/open-image-models/issues/22) | Trained with [ankandrew/yolov9](https://github.com/ankandrew/yolov9), "based on `WongKinYiu/yolov9`" with modifications. "I'm no legal expert". |
| 2026-07-05 | [fast-alpr #47](https://github.com/ankandrew/fast-alpr/issues/47) (via WebFetch) | "I used a fork derived from WongKinYiu to export." "If you have doubts just re-train a detector and swap it for the YOLOv9 one". |
| 2026-07-13 | [open-image-models #24](https://github.com/ankandrew/open-image-models/issues/24) | "I haven't used `UFPR-ALPR` for the training data." The data sources are still not named. |
| 2026-08-05 to 2026-12-04 | open-image-models [#27](https://github.com/ankandrew/open-image-models/issues/27), [#29](https://github.com/ankandrew/open-image-models/issues/29), [#30](https://github.com/ankandrew/open-image-models/issues/30), [#31](https://github.com/ankandrew/open-image-models/issues/31), [#34](https://github.com/ankandrew/open-image-models/issues/34), [#35](https://github.com/ankandrew/open-image-models/issues/35), [#36](https://github.com/ankandrew/open-image-models/issues/36); fast-alpr [#48](https://github.com/ankandrew/fast-alpr/issues/48), [#49](https://github.com/ankandrew/fast-alpr/issues/49) | Each was closed as a duplicate or with a pointer to #14, #20 and #22. In #29 (2026-10-06): "On my end code is MIT and data no problem, check the dupe issues regarding the license of the YOLO weights." |
| 2026-11-13 | [open-image-models #32](https://github.com/ankandrew/open-image-models/issues/32) | On the licence: "I really don't know, all the information in the other GH issues is out there for you to take the decision". He will "probably release (can't give ETA) license plate models based on RF-DETR arch". |
| 2026-12-14 | open-image-models #14 | A new commercial request (dtoduong) had no maintainer reply as of 2026-12-16. |

**Conclusion (2026-12-16):** the licence has **not** been clarified since 2026-06. The maintainer still declines to state a licence for the YOLOv9 detector weights. He confirms they were trained with a GPL-3.0-derived fork. The training data sources are not disclosed beyond "web-scraped, mostly free/open datasets" (about 11k images), and he excludes only UFPR-ALPR. The README still has no weights-licence statement. The repo `LICENSE` is MIT and covers code only by its own terms. Treat these weights as **not commercially clear**.

### 1.2 Detectors in the current open-image-models release

Source: [`hub.py` on `main`](https://raw.githubusercontent.com/ankandrew/open-image-models/main/open_image_models/detection/core/hub.py), last commit 2026-07-27. The [v0.6.0 release notes](https://github.com/ankandrew/open-image-models/releases/tag/v0.6.0) say "add support for RF-DETR" and "make COCO pre-trained RF-DETR obj detectors available". Metrics come from the [README](https://github.com/ankandrew/open-image-models/blob/main/README.md).

| Model name | Task | Input | Training framework | Weights licence | Reported metrics (maintainer's own validation set) |
|---|---|---|---|---|---|
| `yolo-v9-s-608-license-plate-end2end` | Plate | 608 | Fork of WongKinYiu/yolov9 (GPL-3.0) | Unclear | P 0.957, R 0.917, mAP50 0.966, mAP50-95 0.772 |
| `yolo-v9-t-640-license-plate-end2end` (**in use**) | Plate | 640 | Same | Unclear | P 0.966, R 0.896, mAP50 0.958, mAP50-95 0.758 |
| `yolo-v9-t-512-license-plate-end2end` | Plate | 512 | Same | Unclear | mAP50 0.948, mAP50-95 0.724 |
| `yolo-v9-t-416-license-plate-end2end` | Plate | 416 | Same | Unclear | mAP50 0.94, mAP50-95 0.702 |
| `yolo-v9-t-384-license-plate-end2end` | Plate | 384 | Same | Unclear | mAP50 0.92, mAP50-95 0.687 |
| `yolo-v9-t-256-license-plate-end2end` | Plate | 256 | Same | Unclear | mAP50 0.858, mAP50-95 0.606 |
| `rf-detr-nano-384-coco` | COCO 80 classes | 384 | Roboflow RF-DETR | Apache-2.0 upstream (RF-DETR N is Apache) | Not stated in the README |
| `rf-detr-small-512-coco` | COCO | 512 | RF-DETR | Apache-2.0 upstream | Not stated |
| `rf-detr-medium-576-coco` | COCO | 576 | RF-DETR | Apache-2.0 upstream | Not stated |
| `rf-detr-large-704-coco` | COCO | 704 | RF-DETR | Apache-2.0 upstream | Not stated |

**Is any open-image-models *plate* detector trained with a permissive framework?** **No.** All six plate models are YOLOv9 trained with the GPL-derived fork. The RF-DETR models (Apache-2.0) are generic COCO detectors. They can replace YOLOX for vehicles, but not the plate detector. RF-DETR plate models are only "probably" coming, with no ETA (#32, 2026-11-13). No MultimediaTechLab/YOLO, RF-DETR or D-FINE plate model exists in the release.

---

## 2. Commercially usable plate detectors with downloadable weights

Hugging Face was surveyed with the `/api/models?search=` API (terms: license-plate, licence-plate, number-plate, anpr, alpr) on 2026-12-16. The table lists the relevant candidates. Licence = the HF card `license:` tag plus the card text.

| Model | Framework (licence) | Weights licence | Training data (licence) | Input | Reported accuracy | ONNX | Verdict |
|---|---|---|---|---|---|---|---|
| [tinylens/license-plate-detector-small](https://huggingface.co/tinylens/license-plate-detector-small) (created 2026-12-05) | D-FINE nano via HF `transformers` (Apache-2.0); base `ustc-community/dfine-nano-coco` (Apache-2.0) | Apache-2.0 | Open Images V7 train only: 8,144 images, 6,668 plate boxes. Boxes are CC BY 4.0 (Google); only CC BY 2.0 Flickr images were used. | 640x640 (squashed, no letterbox) | Open Images V7 test (2,541 images): AP 57.86, AP50 83.38, AP-small 19.84. About 22 ms/image on CPU (fp32 ONNX). Int8: AP 57.80, 7 MB. Evaluated by the author, with a home-test-set advantage. | Yes: `onnx/model.onnx` (18 MB), `onnx/model_quantized.onnx` (7 MB) | **Best clean candidate.** Every link in the provenance chain is permissive and documented. Training code is linked. |
| [tinylens/license-plate-detector-base](https://huggingface.co/tinylens/license-plate-detector-base) (2026-12-05) | D-FINE small (Apache-2.0) | Apache-2.0 | Same Open Images data | 640 | AP 61.38, AP50 85.34, AP-small 22.46. About 54 ms/image on CPU (fp32). | Yes: fp32 45 MB, int8 30 MB | **Clean**, more accurate, about 2.5x slower |
| [autolane/yolox-s-alpr](https://huggingface.co/autolane/yolox-s-alpr) (2026-02-20) | YOLOX-S (Apache-2.0), pretrained from COCO `yolox_s.pth` | Apache-2.0 (card) | `Autolane/us-license-plates`, about 20k US images. **Dataset licence UNVERIFIED** (the dataset is gated or private, and the API returned an auth error). | 640 | AP50 98.9, AP50:95 90.1 on its own US validation split | Yes: `yolox_plates_s.onnx` (35 MB) | Architecturally ideal (same as the current YOLOX code path). Data provenance is unverified and it is US-only. |
| [autolane/rfdetr-alpr](https://huggingface.co/autolane/rfdetr-alpr) (2026-01-08) | RF-DETR Medium (Apache-2.0) | Apache-2.0 (card) | "custom". **UNVERIFIED** | 576 | None reported | Yes: fp32 117 MB, int8 34 MB | Data unknown; heavy |
| [Topurrra/rtdetr-license-plate-detection-onnx](https://huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx) (2026-06-07) | RT-DETRv2-R18 (Apache-2.0) | Apache-2.0 | About 3,000 Open Images plate images (CC BY 4.0 / CC BY 2.0 by implication) | 640 | Mean IoU 0.74 (no AP reported) | Yes: `plate_rtdetr.onnx` | Clean-ish; weakly documented |
| [justjuu/rtdetr-v2-license-plate-detection](https://huggingface.co/justjuu/rtdetr-v2-license-plate-detection) | RT-DETRv2-R50 (Apache-2.0) | Apache-2.0 | `justjuu/license-plate-detection`, CC BY 4.0 (a Roboflow export; the upstream image licences are **UNVERIFIED**) | 640 | mAP 0.97 on its own test split. tinylens measured AP 46.75 on Open Images. | No ONNX (safetensors; exportable) | Heavy (42.7M parameters, about 259 ms on CPU per tinylens) |
| [merve/license-plates-rtdetrv2](https://huggingface.co/merve/license-plates-rtdetrv2) | RT-DETRv2-R18 | Apache-2.0 | `merve/license-plates`: **no licence tag** | 640 | mAP 0.5436, mAP50 0.8543 | No | Dataset licence missing |
| [Rickkosse/rfdetr_licences_plate_detector](https://huggingface.co/Rickkosse/rfdetr_licences_plate_detector) | RF-DETR-Large | Apache-2.0 tag | The card says the training data was **cc-by-nc / synthetic** and "not a certified production model" | 768 | – | Yes | **Reject** (non-commercial data) |
| [songhieng/anpr-sea-dfine-s-corners](https://huggingface.co/songhieng/anpr-sea-dfine-s-corners) | D-FINE-S + corner keypoints | Apache-2.0 tag | Mix including **CCPD (research-only)** per the card | 640 | AP 0.713, AP50 0.950 | Yes | **Reject** for commercial use (data); "proof of concept" |
| [Porameht/thai-license-plate-rfdetr-nano](https://huggingface.co/Porameht/thai-license-plate-rfdetr-nano) | RF-DETR Nano | Apache-2.0 | keremberke / Roboflow sets. **Licences UNVERIFIED** (no tag) | 640 | Val mAP50 0.905 | No (`.pth`) | Thai-tuned; data unclear |

**Flagged: Ultralytics-derived (AGPL-3.0) or no licence. Do not use in a closed product.**
- **AGPL-3.0, Ultralytics:** [morsetechlab/yolov11-license-plate-detection](https://huggingface.co/morsetechlab/yolov11-license-plate-detection) (74k downloads), Akash7579, DavidDrill69 and Umar250 YOLOv11, ishaqinu/yolo26n, RodrigoRRC/yolo26s, joker5914/yolov8n.
- **Licence tags that cannot override AGPL:** these are tagged MIT or Apache but trained with `ultralytics`, so the tag does not override the framework's AGPL. Examples: [Koushim/yolov8-license-plate-detection](https://huggingface.co/Koushim/yolov8-license-plate-detection) (MIT tag, library `ultralytics`), Babblu2821, 66777yui, love671, manitriesCV, kenantabak, zeyadtarek03, yasirfaizahmed, Zeeshan12Haider and PrasannaBAImodel. The Intel [license-plate-recognition](https://huggingface.co/Intel/license-plate-recognition) card says "Source Framework: PyTorch (Ultralytics YOLOv8)", although its tag is MIT.
- **No licence tag:** keremberke/yolov5m-license-plate and -n (yolov5, GPL/AGPL lineage), nickmuchi/yolos-small-finetuned-license-plate-detection, orcrist-anpr/rfdetr-plate-detector, coolroman/*, manako/* and others.

**India-specific data note:**
- [thundarstrom/indian-license-plate-detection](https://huggingface.co/datasets/thundarstrom/indian-license-plate-detection) is tagged CC BY 4.0 (3,742 Indian images). Its upstream sources ("Perfect Indian Plates", "DashCop 2K") have **UNVERIFIED** licences.
- [Dataclusterlabspvtltd/indian-number-plates-dataset](https://huggingface.co/datasets/Dataclusterlabspvtltd/indian-number-plates-dataset) is CC BY-NC-ND (unusable).
- [witvix/indian-truck-license-plates-sample](https://huggingface.co/datasets/witvix/indian-truck-license-plates-sample) is CC BY-NC (unusable).
- **Safest route:** fine-tune tinylens-small or base on Queen Wash's own consented site footage.

---

## 3. Plate OCR / recognition

### 3.1 fast-plate-ocr

- **Latest version:** 1.1.0. PyPI upload 2026-03-14 ([PyPI JSON](https://pypi.org/pypi/fast-plate-ocr/json)). The latest commit on `master` is 2026-11-17 (Windows ONNX-export fix, PR #105). There has been no new release since 1.1.0.
- **Models in `hub.py`** ([source](https://raw.githubusercontent.com/ankandrew/fast-plate-ocr/master/fast_plate_ocr/inference/hub.py)):
  - `cct-s-v2-global-model`, `cct-xs-v2-global-model`
  - `cct-s-v1-global-model`, `cct-xs-v1-global-model`
  - `cct-s-relu-v1-global-model`, `cct-xs-relu-v1-global-model`
  - `argentinian-plates-cnn-model`, `argentinian-plates-cnn-synth-model`
  - `european-plates-mobile-vit-v2-model`, `global-plates-mobile-vit-v2-model`
- **New architecture:** none released. On 2026-11-13 ([#104](https://github.com/ankandrew/fast-plate-ocr/issues/104)) the maintainer said: "I'm releasing new models soon, different architecture (same spirit/style, no CTC, no auto-regressive) … can't give an ETA". **UNVERIFIED / not yet available.**
- **Region support:** v2 models have a region head with 66 labels ([`cct_s_v2_global_plate_config.yaml`](https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_s_v2_global_plate_config.yaml)). **India is not in the list.** Config details: 10 slots; alphabet `0-9A-Z_`; 64x128 RGB input. In [#89](https://github.com/ankandrew/fast-plate-ocr/issues/89) (2026-05-02): "I didn't include Indian license plate, so I expect the performance to be poor … you need to fine-tune". Only synthetic length-10 plates were included.
- **Country regex filter:** none found in the README or the inference API. Region classification is the only country signal, so Indian format validation (for example `^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$` and BH-series) must stay in application code.
- **Confidence output:** `LicensePlateRecognizer.run(..., return_confidence=True)` returns `PlatePrediction.char_probs`, which are **per-character probabilities**. It also returns `region_prob` when a region head exists ([`plate_recognizer.py`](https://raw.githubusercontent.com/ankandrew/fast-plate-ocr/master/fast_plate_ocr/inference/plate_recognizer.py)).
- **Weights licence:** MIT, stated repeatedly by the maintainer: [#97](https://github.com/ankandrew/fast-plate-ocr/issues/97) (2026-10-05): "all code and as well as .keras/.onnx artifacts/models are MIT, no restrictions"; [#98](https://github.com/ankandrew/fast-plate-ocr/issues/98), [#99](https://github.com/ankandrew/fast-plate-ocr/issues/99) (2026-10-20). Issue [#109](https://github.com/ankandrew/fast-plate-ocr/issues/109) (2026-12-12) is still open; the maintainer: "I will make it explicit … Will update readme within next release". The README does not yet state it.
- **Training data:** a "private collected dataset around 600k plates pseudo-labeled" ([#104](https://github.com/ankandrew/fast-plate-ocr/issues/104)). Later: "I didn't use any existing dataset. It's private collected dataset, pseudo-labeled" ([#108](https://github.com/ankandrew/fast-plate-ocr/issues/108), 2026-12-12). The image sources and rights are **undocumented**, a residual (lower) data-provenance risk.

### 3.2 PaddleOCR PP-OCRv6 (official ONNX on Hugging Face)

All are by PaddlePaddle, tagged `license:apache-2.0`, created 2026-06-09 and modified 2026-06-18 ([HF API](https://huggingface.co/api/models?author=PaddlePaddle&search=PP-OCRv6)). paddleocr on PyPI is 3.8.0 (2026-12-03), Apache-2.0.

| Rec model | ONNX download | Params | Languages | Rec accuracy (W-Avg on the PaddleOCR internal benchmark, vendor-reported) |
|---|---|---|---|---|
| PP-OCRv6_tiny_rec | https://huggingface.co/PaddlePaddle/PP-OCRv6_tiny_rec_onnx/resolve/main/inference.onnx | 1.1M | 49 | 73.5 (Printed EN 88.4) |
| PP-OCRv6_small_rec (**in use via RapidOCR**) | https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx/resolve/main/inference.onnx | 5.2M | 50 | 81.3 (Printed EN 93.3) |
| PP-OCRv6_medium_rec | https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx/resolve/main/inference.onnx | 19M | 50 | 83.2 (Printed EN 94.1) |

Architecture: LCNetV4 backbone, EncoderWithLightSVTR neck, CTC+NRTR heads ([small card](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx)).

**Per-character probabilities:** the CTC head emits per-timestep softmax, so per-character probabilities can be extracted from the raw ONNX output. RapidOCR returns a line score and, since 3.10.1, word scores computed "from its own characters" ([RapidOCR releases](https://github.com/RapidAI/RapidOCR/releases)). A public per-char API in RapidOCR is **UNVERIFIED**. RapidOCR's `config.yaml` has `return_word_box` and `return_single_char_box` options. PP-OCRv6 support has existed since RapidOCR v3.9.0 (default det/rec small).

### 3.3 Indian-plate OCR with a commercial-friendly licence

**[Awiros/anpr-ocr](https://huggingface.co/Awiros/anpr-ocr)** (created 2026-03-05; Apache-2.0 `LICENSE` file in the repo):
- **Model:** PP-OCRv5 server architecture (PPHGNetV2_B4, CTC+NRTR), 37.3M parameters. Input 3x48x320. Charset: 0-9, A-Z, a-z, space. Handles 1-row and 2-row Indian plates end-to-end.
- **Accuracy (vendor-reported, own held-out set):** 98.42% overall, 98.83% 1-row, 96.91% 2-row. The same table puts PP-OCRv5 pretrained at 57.96% overall and 0.24% on 2-row.
- **Format:** weights ship as `model.safetensors` for PaddlePaddle inference. **No ONNX**: conversion via Paddle, then paddle2onnx, is required. Feasibility is **UNVERIFIED**.
- **Data:** grown from "6,839 publicly available labeled samples" with synthetic data and pseudo-labelling. The licences of those public samples are **UNVERIFIED**.
- **Mirrors:** identical copies exist at `surendran0m07/anpr-ocr` and `arihant3704/anpr-ocr`. Use the Awiros original.
- **CPU cost:** 37M parameters at 48x320 is far heavier than fast-plate-ocr. Benchmark it before adopting.

**[sreekar12/truewatch-anpr-devanagari](https://huggingface.co/sreekar12/truewatch-anpr-devanagari)** (Apache-2.0): Nepali Devanagari plates. Not relevant to Kerala's Latin plates.

### 3.4 Generic scene-text recognisers

| Model | Code licence | Weights licence | Notes |
|---|---|---|---|
| PARSeq ([baudm/parseq](https://github.com/baudm/parseq)) | Apache-2.0 (ABINet parts BSD, CRNN parts MIT) | Weights are loaded via `torch.hub`. The weights' own licence and training-data mix are **UNVERIFIED** (README benchmark datasets include MJSynth/SynthText plus real sets with mixed licences). ONNX export is supported (FAQ, issue #12). | Per-character probabilities are available from the decoder. |
| MGP-STR ([alibaba-damo/mgp-str-base](https://huggingface.co/alibaba-damo/mgp-str-base)) | – | **No licence tag** on HF (API, 2026-12-16) | Treat as unlicensed. |
| TrOCR ([microsoft/trocr-small-printed](https://huggingface.co/microsoft/trocr-small-printed)) | unilm repo MIT (**UNVERIFIED** for these weights) | **No licence tag** on HF | Autoregressive and slow on CPU. |

---

## 4. End-to-end open-source ANPR projects

| Project | Version / date | Licence | India support | Notes |
|---|---|---|---|---|
| [fast-alpr](https://github.com/ankandrew/fast-alpr) | 0.4.0 (PyPI 2026-03-15) | MIT (code) | No (OCR not trained on India) | Defaults are `yolo-v9-t-384-license-plate-end2end` (licence unclear, see §1) and `cct-xs-v2-global-model` (MIT). Detector and OCR are swappable. |
| [open-image-models](https://github.com/ankandrew/open-image-models) | 0.6.0 (2026-07-27) | MIT code; plate weights unclear | n/a | Also ships Apache RF-DETR COCO ONNX. |
| [fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr) | 1.1.0 (2026-03-14) | MIT code and weights | No (fine-tune needed) | Has a training pipeline for fine-tuning on Indian plates. |
| [openalpr/openalpr](https://github.com/openalpr/openalpr) | No GitHub releases | **AGPL-3.0** (LICENSE file); "Commercial-friendly licensing available" | No mention | Legacy, now part of Rekor. Avoid in a closed product. |
| [HyperLPR](https://github.com/szad670401/HyperLPR) / hyperlpr3 | hyperlpr3 0.1.3 (PyPI 2023-02-28) | Apache-2.0 | **Chinese plates only** | Not applicable. |
| [Intel/license-plate-recognition](https://huggingface.co/Intel/license-plate-recognition) | modified 2026-12-14 | Tagged MIT, but the detector is Ultralytics YOLOv8 (AGPL) | – | Flagged. |

---

## 5. Commercial ANPR SDKs and services (reference points)

All accuracy claims in this section are **vendor-reported**.

| Vendor | Product / deployment | Published pricing (USD, checked 2026-12-16) | India support claim | Privacy notes |
|---|---|---|---|---|
| **Plate Recognizer** ([pricing](https://platerecognizer.com/pricing/), [LPR page](https://platerecognizer.com/lpr/)) | **Snapshot:** Cloud API or on-prem SDK ("no Internet required"). **Stream:** on-prem video on Linux, Windows, Jetson and Mac. | **Snapshot** (same price for Cloud and SDK): Free 2,500 lookups/mo; Small 50k for $50/mo; Medium 250k for $150/mo; Large 500k for $250/mo. Make/model/colour adds 50%. **Stream:** $35/camera/mo ($45 with MMC); free trial of 3 cameras for 1 month. | India is listed among "over 90 countries"; two-row plates are supported. No India accuracy figure is published. | Cloud sends images to the vendor. On-prem keeps images local, but subscription licences "need internet once every 30 days for license validation". |
| **Rekor Scout** (formerly OpenALPR) ([docs](https://docs.rekor.ai/scout/getting-started/subscriptions-and-licensing)) | Cloud. Pro and Enterprise also self-hosted or on-prem. | Basic $12/camera/mo (cloud only, 5-day retention). Pro $72/camera/mo. Enterprise by contract. 14-day trial. | No region statement on the page. | Cloud data retention runs 5 to 60 days depending on tier. |
| **Sighthound ALPR+** ([FAQ](https://www.sighthound.com/faqs), [2020 launch post](https://www.sighthound.com/blog/sighthound-launches-automatic-license-plate-recognition-products)) | On-prem container, private cloud or air-gapped. SDK available. | "$29 per camera per month" Pro, from the **2020** launch post. Current pricing is **UNVERIFIED** (quote-based). | "over 100 countries, states, and territories" (generic). India **UNVERIFIED**. | Runs offline after licence activation (FAQ). |
| **Hikvision DeepinView ANPR cameras**, e.g. [iDS-2CD7A26G0/P-IZHS(Y)](https://www.hikvision.com/en/products/IP-Products/Network-Cameras/DeepinView-Series/ids-2cd7a26g0-p-izhs-y-/) | On-camera (edge) ANPR | No official India price. An unnamed-model IndiaMART listing shows ₹42,900 ex-tax (**UNVERIFIED** model). UK retail is about £608 for the IZHSY 8-32mm (ertech.co.uk via search). | "recognition rate ≥98%, capture rate ≥99%" under recommended installation (vendor). Indian-format tuning **UNVERIFIED**. | Edge processing, but the camera vendor carries supply-chain and security considerations. |
| **Dahua ANPR cameras** | Edge | **UNVERIFIED** (not researched in depth) | **UNVERIFIED** | – |
| **Videonetics** (Indian vendor) ([VIVOTEK partnership](https://www.securityinformed.com/news/vivotek-videonetics-license-plate-recognition-india-co-4403-ga-co-1795-ga.20402.html), [IndiaAI listing](https://indiaai.gov.in/startup/videonetics-technology-pvt-ltd)) | ANPR inside its traffic-management suite (ANPR, RLVD, e-challan). City deployments include Nagpur (120 junctions). | Not published | India-native | City and government focus; likely over-scoped for a car wash. |
| **Awiros** (Indian vendor) | Publishes an Apache-2.0 Indian-plate OCR model (see §3.3) | – | India-native (98.42% vendor-reported) | Self-hosted model. |

**India privacy context:**
- The DPDP Rules 2025 were notified in **November 2025** (13 or 14 November depending on the source) with phased commencement over about 18 months. One law-firm source puts the final stage at 2027-05-12 ([Tribune](https://www.tribuneindia.com/news/business/govt-notifies-digital-personal-data-protection-rules-rollout-in-phases-specified-obligations-for-data-fiduciaries), [AZB](https://www.azbpartners.com/bank/indias-digital-personal-data-protection-act-phased-rollout-and-key-compliance-milestones/)). The PIB page returned 403, so exact per-phase dates are **UNVERIFIED**.
- No source found addresses number plates specifically. However, a plate linked to a customer's visit and contact record is plausibly personal data about an identifiable individual. This is an inference, not a sourced ruling.
- Cloud ANPR adds a cross-party data processor. On-prem or edge options (local models, Plate Recognizer SDK or Stream, Sighthound) keep images on site.

---

## 6. Vehicle detectors (permissive, CPU-suitable)

Latency figures are publisher-reported, usually T4 GPU with TensorRT FP16. **No publisher reports desktop-CPU latency** except where noted. Benchmark on the target PC.

| Model | Repo licence | Weights licence | COCO AP50:95 (val) | Params | Input | Published latency | ONNX availability |
|---|---|---|---|---|---|---|---|
| **YOLOX** (current) ([README](https://github.com/Megvii-BaseDetection/YOLOX)) | Apache-2.0 | Apache-2.0 (repo releases) | Nano 25.8; Tiny 32.8 (416); **S 40.5**; M 46.9; L 49.7 (640) | 0.91M / 5.06M / 9.0M / 25.3M / 54.2M | 416 / 640 | S 9.8 ms (V100) | Prebuilt: `https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx` (also `yolox_tiny.onnx`, nano) |
| **RF-DETR** ([README](https://github.com/roboflow/rf-detr), rfdetr **1.13.2**, PyPI 2026-12-12) | Apache-2.0 | **N, S, M, L detection = Apache-2.0.** Atto, Femto, Pico, XL and 2XL detection = **PML-1.0** (`rfdetr[plus]`; commercial self-hosting needs Roboflow Enterprise). All Seg sizes are Apache. | N 48.4 (384); S 53.0 (512); M 54.7 (576); L 56.5 (704) | 30.5M / 32.1M / 33.7M / 33.9M (DINOv2 backbone) | 384 to 704 | N 2.3 ms, S 3.5 ms (T4 TRT FP16) | Prebuilt via open-image-models: `https://github.com/ankandrew/open-image-models/releases/download/assets/rf-detr-nano-384-coco.onnx` (also small-512, medium-576, large-704) |
| **D-FINE** ([Peterande/D-FINE](https://github.com/Peterande/D-FINE)) | Apache-2.0 | Apache-2.0 (also tagged on HF for ustc-community) | N 42.8; S 48.5; M 52.3; L 54.0; X 55.8. Obj365-to-COCO: S 50.7, M 55.1. | 4M / 10M / 19M / 31M / 62M | 640 | N 2.12 ms, S 3.49 ms (T4) | Prebuilt: `onnx-community/dfine_n_coco-ONNX`, `dfine_s_coco-ONNX`, etc. on HF |
| **DEIM** (v1) ([ShihuaHuang95/DEIM](https://github.com/ShihuaHuang95/DEIM)) | Apache-2.0 (LICENSE header: "DEIM is licensed under the Apache License") | Apache-2.0 (same repo). Per-model table not re-checked. | **UNVERIFIED** (table not parsed) | – | 640 | – | Export scripts in repo |
| **DEIMv2** ([Intellindust-AI-Lab/DEIMv2](https://github.com/Intellindust-AI-Lab/DEIMv2)) | **DEIMv2 License, non-commercial** (`LICENSE.md`: "Commercial Use of the DEIMv2 Materials is **not permitted**", covers model weights) | **Non-commercial** | Atto 23.8 … N 43.0, S 50.9, X 57.8 | 0.5M to 50.3M | – | – | **Reject** without a commercial licence |
| **RT-DETRv2** ([lyuwenyu/RT-DETR](https://github.com/lyuwenyu/RT-DETR)) | Apache-2.0 | Apache-2.0 (HF `PekingU/rtdetr_v2_r18vd` tagged apache-2.0) | S (R18) 48.1; M 49.9 | 20M / 31M | 640 | 217 FPS (T4) | Export via HF `transformers` / optimum |
| **RT-DETRv3** ([clxia12/RT-DETRv3](https://github.com/clxia12/RT-DETRv3)) | Apache-2.0 | Apache-2.0 (repo); weights on Baidu or Google Drive | R18: 48.1 per README row | 20M | 640 | – | PaddleDetection-based; export via paddle2onnx |
| **MultimediaTechLab/YOLO** ([repo](https://github.com/MultimediaTechLab/YOLO)) | MIT ("official YOLO model implementation with an MIT License") | Weights (e.g. `https://github.com/MultimediaTechLab/YOLO/releases/download/v1.0-alpha/v9-s.pt`) have **no stated origin or licence** in the release notes. Whether they were trained in this repo or converted from GPL yolov9 checkpoints is **UNVERIFIED**. | Not stated in the README | – | – | – | `task.fast_inference=onnx` |
| **PicoDet** (PaddleDetection, [README](https://github.com/PaddlePaddle/PaddleDetection/tree/release/2.8/configs/picodet)) | Apache-2.0 | Apache-2.0 | S-320 29.1; S-416 32.5; M-416 37.5; L-640 42.6 | 1.18M / 3.46M / 5.80M | 320 to 640 | **CPU-reported:** S-416 6.6 ms and 15.2 ms; L-640 62.5 ms and 108.1 ms (the two latency columns in the README) | Prebuilt ONNX: `https://paddledet.bj.bcebos.com/deploy/third_engine/picodet_s_320_coco_lcnet.onnx` etc. |
| **NanoDet-Plus** ([RangiLyu/nanodet](https://github.com/RangiLyu/nanodet)) | Apache-2.0 | Apache-2.0 (Google Drive weights) | m-320 27.0; m-416 30.4; m-1.5x-416 34.1 | 1.17M / 2.44M | 320 / 416 | – | Export script in repo |
| Ultralytics YOLOv8/11/26 | **AGPL-3.0** | AGPL-3.0 | – | – | – | – | **Avoid** (the RF-DETR README notes this as well) |

---

## 7. Recommendations

1. **Plate detector:** replace `yolo-v9-t-640-license-plate-end2end` with **tinylens/license-plate-detector-small** (or `-base` if CPU allows). They are Apache-2.0 end to end: D-FINE (Apache), the ustc-community base (Apache), Open Images CC BY 4.0 boxes and CC BY 2.0 images, with attribution required. Input is 640x640 squashed with sigmoid scores, so the YOLOv9 end2end post-processing needs to be swapped.
   - Small: https://huggingface.co/tinylens/license-plate-detector-small/resolve/main/onnx/model.onnx
   - Base: https://huggingface.co/tinylens/license-plate-detector-base/resolve/main/onnx/model.onnx
   - Run it on vehicle crops, which mitigates its weak small-plate AP. Validate on Kerala footage, then fine-tune on owned data.
2. **OCR:**
   - **Keep fast-plate-ocr.** It has MIT weights and per-char `char_probs`. Fine-tune `cct-s-v2` on owned Kerala plate crops.
   - **Keep PP-OCRv6 small** (Apache) as the second voter.
   - **Evaluate Awiros/anpr-ocr** (Apache-2.0, Indian 1- and 2-row, 98.42% vendor-reported) as an India-specific recogniser. It is heavy (37M) and needs ONNX conversion.
   - **Keep Indian-format regex validation** in application code.
3. **Vehicle detector:** YOLOX-S stays licence-clean.
   - If an upgrade is wanted, RF-DETR N or S (Apache) ONNX is already hosted by open-image-models. D-FINE-N or S ONNX is on `onnx-community`. Benchmark CPU latency, since RF-DETR's DINOv2 backbone is about 30M parameters even at Nano.
   - Do **not** use DEIMv2 (non-commercial) or Ultralytics (AGPL).

---

## Sources (all accessed 2026-12-16)

**PyPI JSON API:**
- https://pypi.org/pypi/open-image-models/json
- https://pypi.org/pypi/fast-plate-ocr/json
- https://pypi.org/pypi/fast-alpr/json
- https://pypi.org/pypi/rapidocr/json
- https://pypi.org/pypi/rfdetr/json
- https://pypi.org/pypi/onnxruntime/json (1.32.0, 2026-11-13)
- https://pypi.org/pypi/paddleocr/json
- https://pypi.org/pypi/hyperlpr3/json

**open-image-models:**
- Issues: https://github.com/ankandrew/open-image-models/issues/14, /20, /22, /24, /27, /29, /30, /31, /32, /33, /34, /35, /36
- Releases: https://github.com/ankandrew/open-image-models/releases
- Source: https://raw.githubusercontent.com/ankandrew/open-image-models/main/open_image_models/detection/core/hub.py
- README: https://github.com/ankandrew/open-image-models/blob/main/README.md
- LICENSE: https://github.com/ankandrew/open-image-models/blob/main/LICENSE

**fast-alpr:**
- Issues: https://github.com/ankandrew/fast-alpr/issues/30, /47, /48, /49
- README: https://github.com/ankandrew/fast-alpr

**fast-plate-ocr:**
- Issues: https://github.com/ankandrew/fast-plate-ocr/issues/89, /97, /98, /99, /102, /104, /106, /108, /109
- Releases: https://github.com/ankandrew/fast-plate-ocr/releases
- Source: https://raw.githubusercontent.com/ankandrew/fast-plate-ocr/master/fast_plate_ocr/inference/hub.py
- Source: https://raw.githubusercontent.com/ankandrew/fast-plate-ocr/master/fast_plate_ocr/inference/plate_recognizer.py
- Plate config: https://github.com/ankandrew/cnn-ocr-lp/releases/download/arg-plates/cct_s_v2_global_plate_config.yaml

**Hugging Face model cards and API:**
- Plate detectors:
  - https://huggingface.co/tinylens/license-plate-detector-small
  - https://huggingface.co/tinylens/license-plate-detector-base
  - https://huggingface.co/autolane/yolox-s-alpr
  - https://huggingface.co/autolane/rfdetr-alpr
  - https://huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx
  - https://huggingface.co/justjuu/rtdetr-v2-license-plate-detection
  - https://huggingface.co/merve/license-plates-rtdetrv2
  - https://huggingface.co/Rickkosse/rfdetr_licences_plate_detector
  - https://huggingface.co/songhieng/anpr-sea-dfine-s-corners
  - https://huggingface.co/Porameht/thai-license-plate-rfdetr-nano
  - https://huggingface.co/morsetechlab/yolov11-license-plate-detection
  - https://huggingface.co/Koushim/yolov8-license-plate-detection
- Recognisers and pipelines:
  - https://huggingface.co/Intel/license-plate-recognition
  - https://huggingface.co/Awiros/anpr-ocr
  - https://huggingface.co/sreekar12/truewatch-anpr-devanagari
  - https://huggingface.co/PaddlePaddle/PP-OCRv6_tiny_rec_onnx
  - https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx
  - https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx
  - https://huggingface.co/alibaba-damo/mgp-str-base
  - https://huggingface.co/microsoft/trocr-small-printed
- Base models: https://huggingface.co/ustc-community/dfine-nano-coco, https://huggingface.co/PekingU/rtdetr_v2_r18vd
- Model search: https://huggingface.co/api/models?search=license-plate (and the other search terms above)

**Datasets:**
- https://huggingface.co/datasets/justjuu/license-plate-detection
- https://huggingface.co/datasets/thundarstrom/indian-license-plate-detection
- https://huggingface.co/datasets/Dataclusterlabspvtltd/indian-number-plates-dataset
- https://huggingface.co/datasets/witvix/indian-truck-license-plates-sample

**Other repositories:**
- https://github.com/RapidAI/RapidOCR/releases
- https://github.com/baudm/parseq
- https://github.com/openalpr/openalpr
- https://github.com/szad670401/HyperLPR
- https://github.com/roboflow/rf-detr (README on the `develop` branch)
- https://github.com/Megvii-BaseDetection/YOLOX
- https://github.com/Peterande/D-FINE
- https://github.com/ShihuaHuang95/DEIM
- https://github.com/Intellindust-AI-Lab/DEIMv2/blob/main/LICENSE.md
- https://github.com/lyuwenyu/RT-DETR
- https://github.com/clxia12/RT-DETRv3
- https://github.com/MultimediaTechLab/YOLO and its /releases page
- https://github.com/PaddlePaddle/PaddleDetection/tree/release/2.8/configs/picodet
- https://github.com/RangiLyu/nanodet

**Vendors:**
- https://platerecognizer.com/pricing/
- https://platerecognizer.com/lpr/
- https://docs.rekor.ai/scout/getting-started/subscriptions-and-licensing
- https://www.sighthound.com/faqs
- https://www.sighthound.com/blog/sighthound-launches-automatic-license-plate-recognition-products
- https://www.hikvision.com/en/products/IP-Products/Network-Cameras/DeepinView-Series/ids-2cd7a26g0-p-izhs-y-/
- https://www.securityinformed.com/news/vivotek-videonetics-license-plate-recognition-india-co-4403-ga-co-1795-ga.20402.html
- https://indiaai.gov.in/startup/videonetics-technology-pvt-ltd

**DPDP:**
- https://www.tribuneindia.com/news/business/govt-notifies-digital-personal-data-protection-rules-rollout-in-phases-specified-obligations-for-data-fiduciaries
- https://www.azbpartners.com/bank/indias-digital-personal-data-protection-act-phased-rollout-and-key-compliance-milestones/
- https://pib.gov.in/PressReleasePage.aspx?PRID=2190655 (returned HTTP 403; not read)

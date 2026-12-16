# Software and model bill of materials

* **Generated data:** [evaluation/bom.json](evaluation/bom.json), produced by `scripts/generate_bom.py` (2026-12-16) from the installed package metadata (`importlib.metadata`) and `frontend/node_modules/*/package.json`. Regenerate it before every release.
* **Model files:** `models/MANIFEST.json` (written by `scripts/download_models.py`) records the bytes and SHA-256 of each file. Setup refuses to continue if a pinned hash differs.
* **Licence analysis:** COMMERCIAL_LICENSING_AUDIT.md.

## 1. AI models (default configuration)

| Role | Model | Version / pin | File | Size | SHA-256 | Licence |
|---|---|---|---|---|---|---|
| Vehicle detector | YOLOX-S | Megvii release 0.1.1rc0 | `models/vehicle/yolox_s.onnx` | 35.9 MB | `c5c2d13e59ae883e…` | Apache-2.0 |
| Vehicle detector (optional, lighter) | YOLOX-tiny | 0.1.1rc0 | `models/vehicle/yolox_tiny.onnx` | 20.2 MB | `427cc366d34e27ff…` | Apache-2.0 |
| **Plate detector (default)** | tinylens license-plate-detector-small (D-FINE nano) | HF commit `1b6f82f3be16c1fa1214576807721202275357e7` | `models/plate_detector/tinylens-license-plate-detector-small/model.onnx` | 18.0 MB | `c30c931be34b0ac0…` | Apache-2.0 |
| Plate detector (optional) | tinylens license-plate-detector-base (D-FINE small) | HF commit `ed709402b28728add4d6a39d64850ad4ba4b4865` | `…/tinylens-license-plate-detector-base/model.onnx` | 44.7 MB | `7d39a2fb552c5c36…` | Apache-2.0 |
| Plate detector (evaluation only; `--include-unlicensed`) | open-image-models yolo-v9-t-640 / -384 | open-image-models 0.6.0 | `models/plate_detector/yolo-v9-t-*/…onnx` | 7.8 MB each | `c3c1026c…` / `888397b9…` | **Unclear: not for commercial use** |
| OCR 1 | fast-plate-ocr cct-s-v2-global-model | fast-plate-ocr 1.1.0 | `models/ocr/fast_plate_ocr/cct-s-v2-global-model/cct_s_v2_global.onnx` (+ yaml) | 5.3 MB | `384bbbd2cea3ef54…` | MIT |
| OCR 2: text detection | PP-OCRv6 det small | rapidocr 3.10.1 wheel | `PP-OCRv6_det_small.onnx` | 9.9 MB | `090f04abcd9d9a74…` | Apache-2.0 |
| OCR 2: recognition | PP-OCRv6 rec small | rapidocr 3.10.1 wheel | `PP-OCRv6_rec_small.onnx` | 21.2 MB | `6f327246b50388f3…` | Apache-2.0 |
| OCR 2: orientation | PP-OCR mobile v2.0 cls | rapidocr 3.10.1 wheel | `ch_ppocr_mobile_v2.0_cls_mobile.onnx` | 0.6 MB | `e47acedf663230f8…` | Apache-2.0 |

* **Inference runtime:** onnxruntime 1.32.0 (MIT), CPU execution provider.
* **Model size:** the default set (YOLOX-S + tinylens-small + fast-plate-ocr) is about 59 MB, plus about 32 MB bundled in the rapidocr wheel. The setup script also fetches YOLOX-tiny and tinylens-base (about 124 MB downloaded in total).

## 2. Python runtime (backend/requirements.txt, Python 3.12.10)

* **Total installed:** 69 packages: 22 direct runtime, 44 transitive or tooling, 3 dev-only.
* **Copyleft flags:**
  * `certifi` 2026.11.20 (MPL-2.0);
  * `tqdm` 4.70.1 (MPL-2.0 AND MIT).
  * Both are transitive, used unmodified, and file-level weak copyleft.
* **Unknown licences:** none.
* **Proprietary:** `msvc-runtime` 14.51 (Windows only; Microsoft VC++ redistributable).

Direct runtime dependencies:

| Package | Version | Licence |
|---|---|---|
| fastapi | 0.168.1 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| uvicorn | 0.57.0 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | MIT |
| SQLAlchemy | 2.1.10 | MIT |
| alembic | 1.20.1 | MIT |
| PyJWT | 2.15.1 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| openpyxl | 3.1.5 | MIT |
| tzdata | 2026.6 | Apache-2.0 |
| numpy | 2.5.5 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0 parts) |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 (bundles FFmpeg LGPL build) |
| onnxruntime | 1.32.0 | MIT |
| open-image-models | 0.6.0 | MIT (code only; contains no weights) |
| fast-plate-ocr | 1.1.0 | MIT |
| rapidocr | 3.10.1 | Apache-2.0 |
| pillow | 13.0.0 | MIT-CMU |
| msvc-runtime (Windows) | 14.51.36231 | Proprietary redistributable |

Development tools only, not shipped: pytest, playwright 1.65.3, psutil 7.2.2.

**Note on FFmpeg:** OpenCV's wheels bundle an FFmpeg build. The OpenCV project distributes it under LGPL terms as a dynamically loaded library. Keep it as shipped, unmodified and replaceable, to stay within LGPL.

## 3. Web front end (frontend/package.json)

* **Total:** 79 npm packages.
  * **Shipped in `frontend/dist`:** 47. All MIT, ISC or BSD-3-Clause, e.g. react 19.3.1, react-router 7.18.7, @tanstack/react-query 5.108.7, recharts 3.11.3, lucide-react 1.92.0 (ISC), d3-* (ISC).
  * **Build tools only:** 32, e.g. vite 8.4.4, typescript 5.9.3 (Apache-2.0), tailwindcss 4.3.5, rolldown 1.5.0, lightningcss 1.33.0 (MPL-2.0, not shipped).
* **Unknown licences:** none.

## 4. Platform

| Item | Version | Notes |
|---|---|---|
| Windows | 11 Pro (tested) | – |
| Python | 3.12.10 | PSF licence |
| Browser (tested) | Microsoft Edge 159.0.4402.55 | Any current Chromium, Firefox or Safari expected; only Edge tested |
| Database | SQLite (bundled with Python) | Public domain |

## 5. Not yet done (must be done before release)

* **Vulnerability scan:** `pip-audit -r backend/requirements.txt` and `npm audit --omit=dev`. Neither was run (they need network access to advisory databases).
* **Notices file:** generate a third-party notices file from `bom.json` plus the model attributions in LICENCES.md, and include it in the delivered package.

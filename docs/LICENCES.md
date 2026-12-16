# Third-party licences

Audience: whoever approves the software for commercial use. Package licences below were read from the installed package metadata on 2026-12-16 (`importlib.metadata` / `package.json`); model and media licences are documented in [MODEL_SELECTION.md](MODEL_SELECTION.md) and [DATASETS.md](DATASETS.md). Not legal advice.

## Items needing a decision

| Item | Licence | Issue |
|---|---|---|
| Plate detector weights (open-image-models YOLOv9) | **Unclear** | **No longer the default** (2026-12 audit). Downloaded only with `--include-unlicensed` for evaluation; must not be used in commercial production. See COMMERCIAL_LICENSING_AUDIT.md. |
| tinylens plate detector provenance | Apache-2.0 | New publisher (2026-12); training chain documented as permissive but not independently corroborated. Pinned by commit and SHA-256. |
| `msvc-runtime` 14.51 (Windows only) | Proprietary (Microsoft Visual C++ Redistributable, repackaged as a wheel) | Microsoft permits redistribution of the VC++ runtime with applications under its redistributable terms; confirm those terms cover this wheel, or install the official VC++ Redistributable on the server instead and drop the package. |
| Sample photos/videos | CC BY / CC BY-SA / CC0 / public domain per file | Attribution required; real vehicles — internal testing only, do not republish. Listed in `sample_media/manifest.json`. |

## AI models

| Model | Licence |
|---|---|
| YOLOX-S / YOLOX-tiny (Megvii) | Apache-2.0 |
| fast-plate-ocr `cct-s-v2-global-model` | MIT (code; weights MIT per maintainer statement) |
| RapidOCR PP-OCRv6 det/rec/cls (bundled in the rapidocr wheel) | Apache-2.0 |
| **tinylens/license-plate-detector-small** (default plate detector; D-FINE) | Apache-2.0 weights; D-FINE code Apache-2.0 |
| tinylens/license-plate-detector-base (optional) | Apache-2.0 |
| open-image-models YOLOv9 plate detector (evaluation only, not downloaded by default) | Code MIT; weights **unclear** |

### Required attribution (include in the delivered product's notices)

- Plate detector: "tinylens/license-plate-detector-small", Apache-2.0, https://huggingface.co/tinylens/license-plate-detector-small — fine-tuned from D-FINE (Apache-2.0, https://github.com/Peterande/D-FINE) on Open Images V7 plate annotations © Google, CC BY 4.0 (https://storage.googleapis.com/openimages/web/index.html), images CC BY 2.0 by their Flickr authors.
- YOLOX © Megvii, Apache-2.0. PaddleOCR / RapidOCR models, Apache-2.0. fast-plate-ocr © ankandrew, MIT.
- Evaluation data (not shipped): "Number Plate Number Identification Dataset", Bhuma C.M. et al., Zenodo 2024, doi:10.5281/zenodo.13954136, CC BY 4.0.

No AGPL/GPL code or weights (Ultralytics, boxmot, YOLOv9 training code) are included in the application.

## Python packages (`backend/requirements.txt`)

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
| numpy | 2.5.5 | BSD-3-Clause (bundled components: 0BSD, MIT, Zlib, CC0-1.0) |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 |
| onnxruntime | 1.32.0 | MIT |
| open-image-models | 0.6.0 | MIT (package code only; used for the optional evaluation download) |
| fast-plate-ocr | 1.1.0 | MIT |
| rapidocr | 3.10.1 | Apache-2.0 |
| pillow | 13.0.0 | MIT-CMU |
| msvc-runtime (Windows) | 14.51.36231 | Proprietary — see above |

Transitive dependencies are not listed; run `pip-licenses` in the venv for the full tree before release.

## Web app packages (`frontend/package.json`)

| Package | Version | Licence |
|---|---|---|
| react / react-dom | 19.3.1 | MIT |
| react-router | 7.18.7 | MIT |
| @tanstack/react-query | 5.108.7 | MIT |
| recharts | 3.11.3 | MIT |
| lucide-react | 1.92.0 | ISC |
| clsx | 2.1.1 | MIT |
| tailwindcss / @tailwindcss/vite | 4.3.5 | MIT |
| vite | 8.4.4 | MIT |
| @vitejs/plugin-react | 6.3.1 | MIT |
| typescript | 5.9.3 | Apache-2.0 (build-time only) |

Run `npx license-checker --production` in `frontend/` for the full tree.

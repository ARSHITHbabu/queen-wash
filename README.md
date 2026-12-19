# Queen Wash — vehicle wash tracking with number-plate recognition

Queen Wash tracks every vehicle through a wash branch — **entrance → waiting → Bay 1 → Bay 2 → wash complete → ready → billing/delivery** — using number-plate recognition (ANPR) on camera images, with staff screens for the counter, the bays and the owner.

This build runs entirely on one Windows PC: a local SQLite database, local file storage, uploaded images/videos or "virtual cameras" instead of CCTV, real pretrained AI models on the CPU, and a **simulated** WhatsApp provider (messages are stored and clearly labelled SIMULATED — nothing is sent). Each of these is replaceable; see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

> **Before commercial use:** the plate-detector model weights do not have a clear commercial licence, and recognition accuracy on Indian plates has only been measured on a small set of photos. Read [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md).

## Requirements

- Windows 10/11 (PowerShell). Linux/macOS scripts (`setup.sh`, `start.sh`) are included but untested.
- Python **3.11 or newer** (tested with 3.12) — from python.org or the Microsoft Store.
- Node.js **20 or newer** (tested with 24) — only needed to build the web app.
- About 2 GB of disk space (Python packages ~1 GB, models ~110 MB, sample media).
- Internet access during setup (packages, models, sample media). Nothing is installed system-wide.

## Install

```powershell
cd queen-wash
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1`:
1. creates a virtual environment in `backend\.venv` and installs the pinned packages;
2. creates `.env` with freshly generated `QW_SECRET_KEY` and `QW_ENCRYPTION_KEY` (never commit this file);
3. downloads the AI models into `models\` and checks each file's SHA-256 against the hashes pinned in `scripts\download_models.py` (the exact files that were evaluated); setup stops on a mismatch;
4. downloads the openly licensed sample photos/videos and generates the synthetic demo clips;
5. installs and builds the web app (`frontend\dist`).

Options: `-SkipModels`, `-SkipSamples`, `-SkipFrontend`. Re-running is safe; an existing `.env` is kept.

## Run

```powershell
.\start.ps1            # http://127.0.0.1:8000  (this PC only)
.\start.ps1 -Lan       # also reachable from tablets on the same network (see security note)
.\start-dev.ps1        # developers: API with auto-reload + Vite dev server on http://localhost:5173
```

The database and uploaded media live in `data\` and survive restarts. On first start the app creates the branch, default prices (illustrative — change them in Settings → Prices), message templates, four virtual cameras and these **development accounts**:

| Role | Login | Password | Can do |
|---|---|---|---|
| Owner | owner@queenwash.local | Owner@2026 | everything, settings, analytics, staff |
| Counter | counter@queenwash.local | Counter@2026 | check-in, registration, billing, review queue |
| Bay | bay@queenwash.local | Bay@2026 | live board and bay status buttons only; masked phone numbers |

Change these passwords (key icon next to your name) before letting anyone else use the system. Development accounts are never created when `QW_ENVIRONMENT=production`.

**`-Lan` note:** over plain HTTP on a shared network, passwords and session cookies travel unencrypted. Use it only on a trusted private network until HTTPS is set up (DEPLOYMENT.md).

## Try it

1. Sign in as the owner and open **AI Recognition**.
2. Upload `sample_media\images\kl_car_pink_patrol_kollam.jpg` in *Recognition only* mode to see detections, OCR readings, model confidences and why each reading was or was not accepted.
3. Switch to *Operational*, pick **CAM-1 (entry)** and upload `sample_media\demo_videos\two_vehicles_in_sequence.webm`. Two visits appear on the **Live board**.
4. Open the KL07AA8514 visit and register the customer with WhatsApp consent. Then upload `single_auto_KL07AA8514.webm` to CAM-2, CAM-2B and CAM-3 (set "captured at" a few minutes apart) and watch the auto move Bay 1 → Bay 2 → Ready; the visit page then shows the "ready" WhatsApp message labelled SIMULATED.
5. Bill and deliver from the visit page; print the receipt.

`scripts\run_demos.py` performs all the spec's demonstrations (A–K) automatically against a separate `demo_data\` folder and writes [docs/evaluation/DEMO_RESULTS.md](docs/evaluation/DEMO_RESULTS.md).

## Tests

```powershell
.\run-tests.ps1         # all backend tests incl. real-model tests (~2 min) + TypeScript check
.\run-tests.ps1 -Fast   # skip slow video tests
.\run-tests.ps1 -Eval   # also re-run the ANPR accuracy evaluation
```

Results: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Components, recognition pipeline, camera roles, consistency, real-time, replaceable parts |
| [TECH_STACK](docs/TECH_STACK.md) | Technology choices and alternatives, Windows-specific decisions |
| [MODEL_SELECTION](docs/MODEL_SELECTION.md) | AI models, licences, acceptance policy, alternatives |
| [DATASETS](docs/DATASETS.md) / [LICENCES](docs/LICENCES.md) | Test media, dataset survey, third-party licences |
| [API](docs/API.md) / [DATABASE](docs/DATABASE.md) | Endpoint and schema reference |
| [REQUIREMENTS_TRACEABILITY](docs/REQUIREMENTS_TRACEABILITY.md) | Every PRD requirement → code → test |
| [DEPLOYMENT](docs/DEPLOYMENT.md) | Moving to PostgreSQL, HTTPS, real cameras, WhatsApp Cloud API, backups |
| [CRITICAL_ISSUE_RESOLUTION_REPORT](docs/CRITICAL_ISSUE_RESOLUTION_REPORT.md) | Category-safe billing, visit enrichment, OCR selection, bays: issue matrix and status |
| [WASH_BAY_WORKFLOW_AND_CONCURRENCY](docs/WASH_BAY_WORKFLOW_AND_CONCURRENCY.md) | Bay capacity, conflicts, waiting to transfer, concurrency, restart |
| [AI_RESEARCH_DEPENDENCIES](docs/AI_RESEARCH_DEPENDENCIES.md) | What needs new models or site data (auto/van classes, two-line OCR, calibration) |
| [POST_FIX_BENCHMARK_RESULTS](docs/evaluation/POST_FIX_BENCHMARK_RESULTS.md) | Before/after measurements of the fixes |
| [KNOWN_LIMITATIONS](docs/KNOWN_LIMITATIONS.md) | What does not work yet, honestly |
| [PRODUCTION_READINESS](docs/PRODUCTION_READINESS.md) | Go-live checklist |
| [TEST_REPORT](docs/TEST_REPORT.md) | Automated tests, ANPR evaluation, demo results |
| [TROUBLESHOOTING](docs/TROUBLESHOOTING.md) | Common setup and runtime problems |

## Project layout

```
backend/        FastAPI app (app/), Alembic migrations, tests
frontend/       React + TypeScript web app
models/         downloaded ONNX models (not committed)
sample_media/   openly licensed test photos/videos + synthetic demo clips (manifests list licences)
scripts/        model download, media fetch, demo clip generator, ANPR evaluation, demo runner
docs/           documentation and measured results
data/           database, media, logs (created at runtime; not committed)
```

## Vehicle category and billing (since 2026-12-19)

The camera's vehicle type is a **suggestion**. The detector cannot tell autos, vans or pickups from
lorries. For an unregistered vehicle, staff confirm the category (on the visit page, in the bill
dialog, or in the review queue) before a bill can be created; washing continues meanwhile.
Registered vehicles use the category on their vehicle record. Details:
[docs/CRITICAL_ISSUE_RESOLUTION_REPORT.md](docs/CRITICAL_ISSUE_RESOLUTION_REPORT.md).

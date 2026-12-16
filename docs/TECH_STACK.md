# Technology selection

Audience: developers and the owner's technical advisor. Exact versions are pinned in `backend/requirements.txt` and `frontend/package.json`. Tested with Python 3.12.10 and Node 24.21 on Windows 11.

## Backend

| Need | Chosen | Why | Alternatives considered |
|---|---|---|---|
| Language | **Python 3.12** | The whole computer-vision ecosystem (onnxruntime, OpenCV, OCR packages) is Python-first; one language for API and AI avoids a second service. | Node/TypeScript backend + Python AI microservice (two runtimes to install and operate); Go (weak CV ecosystem). |
| Web framework | **FastAPI 0.168** on **uvicorn** | Async WebSocket support, Pydantic validation, generated OpenAPI docs, mature. | Django (heavier ORM/admin we would not use, weaker async story for WS), Flask (no built-in validation/async). |
| ORM / migrations | **SQLAlchemy 2.1** + **Alembic 1.20** | Same code runs on SQLite now and PostgreSQL later; Alembic gives versioned migrations (the app upgrades the schema at start-up). | Django ORM, SQLModel (thin layer over SQLAlchemy, adds little), raw SQL. |
| Local database | **SQLite** (WAL mode) | Zero install, single file, transactional, fine for one branch's volume. | PostgreSQL locally (needs a server install — excluded by the brief), DuckDB (analytics-oriented, weak concurrent writes). |
| Validation / settings | **Pydantic 2**, **pydantic-settings** | Typed request models and `QW_*` environment config with a `.env` file. | marshmallow, attrs. |
| Auth | **argon2-cffi** (Argon2id), **PyJWT** session tokens backed by a sessions table, **cryptography** (Fernet) | Modern password hashing; server-side revocation; encrypted secrets at rest. | Passlib (unmaintained), opaque random tokens only (equivalent; JWT kept for Bearer clients). |
| Inference runtime | **onnxruntime 1.32** (CPU) | One ~16 MB runtime for every model; no PyTorch in production; fast on CPU. | PyTorch (≈1 GB+, slower to start), OpenVINO (good on Intel, a later optimisation option), TensorRT (needs NVIDIA GPU). |
| Image/video I/O | **opencv-python-headless 5.1**, **numpy 2.5** | Decoding, drawing, VP8 WebM writing; headless avoids GUI deps on servers. | PyAV/ffmpeg (needed for H.264 output — see limitations), Pillow (images only). |
| ANPR models | **open-image-models 0.6**, **fast-plate-ocr 1.1**, **rapidocr 3.10** | See [MODEL_SELECTION.md](MODEL_SELECTION.md). | Ultralytics (AGPL), EasyOCR, PaddleOCR full. |
| Exports | **openpyxl** (XLSX), stdlib csv | No external service; CSV includes a BOM for Excel and guards against formula injection. | pandas (large dependency for little gain). |
| Tests | **pytest 9** + FastAPI TestClient + httpx | Unit, service, API and real-model tests in one runner. | unittest. |

## Frontend

| Need | Chosen | Why | Alternatives |
|---|---|---|---|
| Framework | **React 19** + **TypeScript 5.9** | Large ecosystem, easy to hire for; strict typing against the API shapes. | Vue, Svelte (fine, smaller hiring pool), server-rendered templates (poor fit for a live board). |
| Build | **Vite 8** | Fast dev server with API/WS proxy; static build served by FastAPI. | Next.js (needs a Node server; unnecessary here). |
| Routing | **React Router 7** | Standard. | TanStack Router. |
| Server state | **TanStack Query 5** | Caching, refetch on WebSocket notifications, retries. | Redux Toolkit Query, SWR. |
| Styling | **Tailwind CSS 4** | Consistent spacing/colour tokens, light/dark, print styles for receipts; no component-library lock-in. | MUI / Ant Design (heavier, harder to make 48 px touch targets on tablets look right). |
| Charts | **Recharts 3** | Declarative, adequate for KPI charts; heatmap is plain CSS grid. | Chart.js, ECharts (bigger). |
| Icons | **lucide-react** | Tree-shakeable, consistent. | Heroicons. |

## Platform and operations

| Concern | Now (local) | Later |
|---|---|---|
| OS | Windows 11 (PowerShell scripts); `setup.sh`/`start.sh` provided for Linux/macOS but **not tested** | Linux server or mini-PC at the branch |
| Process | `start.ps1` → one uvicorn process | systemd/NSSM service, reverse proxy with HTTPS |
| Storage | `data/` folder | Object storage + backups |
| Containers | none (brief excludes them) | Optional Docker image; not written |

## Windows-specific decisions

- **SQLAlchemy without C extensions.** On the development machine, Windows Smart App Control blocked SQLAlchemy's compiled `.pyd` modules ("Application Control policy has blocked this file"). `setup.ps1` installs SQLAlchemy from source with `DISABLE_SQLALCHEMY_CEXT=1` (pure Python, slightly slower, functionally identical).
- **Visual C++ runtime inside the venv.** The system's `msvcp140.dll` was too old for onnxruntime 1.32 (import crashed). The `msvc-runtime` wheel puts current DLLs in the venv and `app/vision/runtime.py` preloads them — no system-wide install.
- **VP8 WebM for annotated videos.** OpenCV's H.264 encoder needs an `openh264` DLL that is not shipped; VP8 WebM plays in every modern browser.
- **UTF-8 without BOM for `.env`.** Windows PowerShell 5.1 writes a BOM with `-Encoding utf8`; `setup.ps1` writes the file with .NET to avoid it.

# Architecture

Audience: developers maintaining Queen Wash or moving it onto production infrastructure.

## Shape: a modular monolith with replaceable edges

One Python process (FastAPI + uvicorn) serves the API, the WebSocket, the built React app, runs recognition jobs on a thread pool and runs a scheduler loop. Everything the brief calls "temporary infrastructure" sits behind a small interface so it can be swapped without touching business rules.

```
 Browser (React SPA)  ──HTTP /api/v1──►  FastAPI routes ──► services ──► domain rules (pure)
      ▲                                    │                 │
      └──── WebSocket /api/v1/ws ◄── hub ◄─┴── event bus ◄───┤ (post-commit)
                                                             ▼
   Uploads / RTSP / webcam / edge devices ──► RecognitionEventIn ──► RecognitionService ──► VisitService
            │                                                              │
            ▼                                                              ▼
   vision pipeline (onnxruntime)                                   SQLite (SQLAlchemy) · local file storage
   YOLOX → plate detector → 2 OCR engines → tracker → aggregator   · notification outbox → provider (mock)
```

### Layers (`backend/app/`)

| Layer | Folder | Rule |
|---|---|---|
| Domain | `domain/` — `plates.py` (Indian plate parser/validator), `visit_rules.py` (status transition matrix), `recognition_policy.py` (auto-accept rule), `phone.py`, `enums.py` | Pure Python, no I/O; unit-tested directly. |
| Services | `services/*_service.py` | Business operations. Take an `Actor` (branch, user, role) instead of a request, so they run identically from HTTP, jobs, the scheduler and tests. They **do not commit**; the caller does (exception: `auth_service`). |
| API | `api/routes/*.py`, `api/deps.py`, `api/serialize.py`, `api/ws.py` | Thin: auth/RBAC, validation (Pydantic), call a service, commit, serialise. Errors are RFC 9457 problem+json (`api/errors.py`). |
| Infrastructure | `core/db.py`, `storage/backend.py`, `notifications/providers.py`, `jobs/runner.py`, `jobs/scheduler.py`, `ingest/`, `vision/registry.py`, `realtime/hub.py` | Each behind an interface; see "Replaceable parts". |

### The recognition event contract

Every detection, whatever produced it, becomes a `RecognitionEventIn` (`schemas/events.py`): source, event type, method (model/manual), origin (automatic/uploaded/manual/simulated), plate text, **model-reported** confidences (or `null` when a model gives none), agreement, support, track id, capture time (timezone-aware), snapshot/crop media ids and an idempotency key `event_uid`. `RecognitionService.ingest()` is idempotent on `event_uid`, so producers can retry safely.

Producers today: image/video upload jobs (`jobs/recognition_jobs.py`), live stream workers for RTSP/webcam/file sources (`ingest/stream_manager.py`), the manual "record detection" form, and the external `/api/v1/ingest/events` endpoint (API key per source) for future edge devices.

### What a camera "role" does

Sources are configured, not hard-coded. Each has a role; the role decides the effect of a confident read:

| Role | Effect |
|---|---|
| `ENTRY` | Open a visit (or mark a duplicate within `dedup.entry_seconds`). Unknown plate → visit flagged NEW_VEHICLE/UNREGISTERED. |
| `BAY1_ENTRY` | WASH_STARTED, location BAY_1 |
| `BAY1_TO_BAY2` | location BAY_2 |
| `BAY2_EXIT` | WASH_COMPLETED, then READY_FOR_PICKUP after `workflow.ready_delay_minutes` (READY triggers the WhatsApp message) |
| `PICKUP_EXIT` | location EXITED for a ready/completed/delivered visit (no status change); not configured in the default setup |
| `DIAGNOSTIC` | never changes visits |

Bay events only match **open** visits; an unmatched or near-matched plate goes to the review queue instead of guessing. Late events back-fill timestamps but never move a visit backwards.

### Recognition pipeline (`vision/`)

1. `yolox_detector.py` — vehicles (COCO car/motorcycle/bus/truck).
2. `plate_detector.py` — plates inside each vehicle crop (and whole frame), with a full-frame fallback for close-ups that reports `confidence = null` rather than inventing one.
3. `ocr.py` — fast-plate-ocr and RapidOCR both read each crop; CLAHE retry in low light; plate colour and sharpness measured.
4. `domain/plates.py` — validates against Indian formats (standard, BH, temporary). Characters are never changed; possible fixes are offered to staff as suggestions.
5. Video: `tracker.py` (IoU tracker) + `aggregator.py` (votes across frames, weighted by confidence; computes agreement and support) + `processor.py` (ROI / trigger line, emits one event per track).
6. `recognition_policy.py` decides auto-accept vs review (see MODEL_SELECTION.md).

Model files are loaded by `vision/registry.py` from `models/`; names are settings, and the owner can reload models from the UI.

### Consistency and concurrency

- SQLite in WAL mode; every transaction starts with `BEGIN IMMEDIATE` so concurrent writers serialise instead of failing mid-transaction.
- Partial unique indexes enforce "one open visit per plate" and "one active bill per visit" in the database, not just in code.
- Visits carry a `version`; staff actions send `expected_version` and get HTTP 409 if someone else changed the visit (the board refreshes).
- Domain events are queued on the DB session and published **only after commit** (`core/events.py`), so the UI never sees changes that were rolled back.
- Notifications use a **transactional outbox**: the message row is written in the same transaction as the status change; the scheduler delivers it later with retries and re-checks consent at send time.
- Jobs are persisted (`processing_jobs`) and re-queued on restart.

### Real-time updates

`realtime/hub.py` keeps one bounded queue per WebSocket client. Messages are `{seq, topic, data, ts}`; on overflow the client gets `resync`. The frontend (`src/lib/realtime.ts`) maps topic prefixes (`visit.`, `review.`, `bill.` …) to TanStack Query keys and refetches, with reconnect back-off.

### Security model (summary — details in PRODUCTION_READINESS.md)

- Argon2id passwords, login lockout, session rows revocable server-side, httpOnly SameSite=Strict cookie, CSRF header check, role-based access (OWNER / COUNTER / BAY) enforced in routes **and** services.
- BAY tablets see masked phone numbers and no bills.
- Stream URLs encrypted at rest (Fernet); ingest API keys stored as hashes and shown once.
- Uploaded files are sniffed by content, size-limited and decoded before acceptance; media is served only to logged-in staff.
- Security headers (CSP, frame-deny, nosniff, referrer policy); API docs disabled in production; in production mode the app refuses to start without `QW_SECRET_KEY`, `QW_ENCRYPTION_KEY` and `QW_COOKIE_SECURE=true` (`core/config.py` `validate_for_runtime()`), and bootstrap refuses to create the development accounts.
- Audit log of every staff change with before/after values.

## Replaceable parts

| Concern | Today | Interface | Production replacement |
|---|---|---|---|
| Database | SQLite file `data/queen_wash.db` | SQLAlchemy + Alembic; `QW_DATABASE_URL` | PostgreSQL (see DEPLOYMENT.md) |
| File storage | `data/media/` | `storage/backend.py` `StorageBackend` | S3-compatible object storage |
| Camera input | uploads, virtual sources, RTSP/webcam workers | `RecognitionEventIn` + `/ingest/*` API | Edge box per camera posting events |
| AI models | ONNX files in `models/` | `vision/types.py` protocols + registry | Fine-tuned / licence-cleared models |
| WhatsApp | `MockProvider` (every message marked SIMULATED) | `notifications/providers.py` | `WhatsAppCloudProvider` (written, not tested against Meta) |
| Background jobs | in-process thread pool | `jobs/runner.py` `JobRunner` | Separate worker process / queue |
| Scheduler | asyncio loop in the web process | `jobs/scheduler.py` `tick()` | Single dedicated worker or cron |
| Real-time | in-process hub | `realtime/hub.py` | Redis pub/sub when running more than one web process |

## Frontend (`frontend/src/`)

React 19 + TypeScript + Vite, TanStack Query for server state, Tailwind CSS. `api/client.ts` adds the CSRF header and turns problem+json into readable errors. Pages: Login, Dashboard, Live board, Visit detail, Review queue, AI Recognition & Testing (+ job page), Sources, Customers, Vehicles, Visit history, Billing (+ printable 80 mm / A4 receipt), Notifications, Analytics, Settings, System Health. Navigation is filtered by role. In production the built app is served by FastAPI from `frontend/dist`.

---

## Vehicle category, enrichment and bays (2026-12-19)

- **`services/vehicle_category_service.py`.** The only place a visit's category changes.
  - Precedence: vehicle record > staff > AI suggestion > unknown.
  - AI output is stored separately (`ai_vehicle_*`) and is only ever a suggestion.
  - Confirmation propagates to the vehicle record, that vehicle's open visits and any unpaid bill, and every step is audited.
  - `BillingService` refuses to create a bill while the category is pending.
- **Enrichment.** `RecognitionService` no longer discards a debounced duplicate. `VisitService.enrich_from_event` adds what the duplicate knows that the visit lacks (a category suggestion, or a snapshot or crop). It never overrides staff or vehicle-record data.
- **OCR selection.** `vision/ocr_selection.py` picks one reading per crop by agreement across distinct engines, then completeness, then confidence. Original and enhanced passes count as one engine. The candidates and the reason travel with the detection.
- **Association.** `vision/analyzer.py` (`_associate_near`) and `vision/processor.py` (`_anchor`) attach a plate to a vehicle only when exactly one vehicle is plausible. Otherwise the plate is marked ambiguous.
- **Bays.** `VisitService` owns bay capacity (setting), the bay guard inside the write transaction, conflict review items, per-bay timestamps and the `occupancy()` view. See WASH_BAY_WORKFLOW_AND_CONCURRENCY.md.
- **Frontend.**
  - `CategoryBadge` and a category card on the visit page.
  - Category confirmation inside the bill section.
  - A bay strip on the live board.
  - In the review queue, plate and category can be confirmed in one step.

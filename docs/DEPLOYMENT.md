# Deployment and migration to production infrastructure

Audience: the engineer who moves Queen Wash from a single development PC to the branch's production setup. Steps marked **untested** were designed from the code but never executed in this project.

## 1. Target layout for one branch

```
 [IP cameras: entry, bay 1, bay 1→2, bay 2 exit]
        │ RTSP (branch LAN / VLAN, cameras not reachable from the internet)
        ▼
 [Branch server or mini-PC]  ── Queen Wash (uvicorn behind Caddy/nginx with HTTPS)
        │                     ── PostgreSQL (or SQLite for a single small branch)
        │                     ── media folder / object storage, nightly backups
        ▼
 Staff tablets & counter PC (browser, branch Wi-Fi)        Meta WhatsApp Cloud API (outbound HTTPS + webhook)
```

A single process is enough for one branch. Keep exactly **one** process running the scheduler (it promotes READY, sends messages, checks cameras, applies retention).

## 2. Configuration for production

Set in `.env` (or real environment variables / a secrets manager):

```
QW_ENVIRONMENT=production          # refuses to start without the three settings below
QW_SECRET_KEY=<64+ random chars>   # setup.ps1 generates one
QW_ENCRYPTION_KEY=<Fernet key>     # keep stable and backed up: it decrypts stored camera URLs
QW_COOKIE_SECURE=true              # requires HTTPS
QW_CORS_ORIGINS=["https://wash.example.in"]
QW_NOTIFICATION_PROVIDER=whatsapp_cloud
QW_WHATSAPP_PHONE_NUMBER_ID=...
QW_WHATSAPP_ACCESS_TOKEN=...       # long-lived system-user token
QW_WHATSAPP_APP_SECRET=...         # verifies webhook signatures
QW_WHATSAPP_VERIFY_TOKEN=...       # random string, also entered in Meta's webhook setup
```

In production mode development accounts are never created. Create the first owner (prompts for the password; tested in production mode on an empty database):

```powershell
backend\.venv\Scripts\python.exe scripts\create_owner.py --email owner@example.in --name "Owner Name"
```

The owner then creates counter and bay accounts in Settings → Staff accounts. If you are converting a database that was used in development, disable the three `@queenwash.local` accounts there.

## 3. HTTPS and reverse proxy (untested)

Run uvicorn on 127.0.0.1 and put a TLS-terminating proxy in front. Example Caddyfile:

```
wash.example.in {
    reverse_proxy 127.0.0.1:8000
}
```

Caddy handles certificates automatically when the host is reachable from the internet; for a LAN-only name use an internal CA and install its root on the tablets. WebSockets pass through without extra configuration. `start.ps1` already passes `--proxy-headers`; also set uvicorn's `--forwarded-allow-ips` to the proxy address so client IPs in the audit log are correct.

Run as a service: NSSM or the Windows Task Scheduler on Windows; a systemd unit on Linux.

## 4. Database: SQLite → PostgreSQL (untested)

The code uses SQLAlchemy 2 and Alembic, with no SQLite-only SQL in services. Steps:

1. `pip install "psycopg[binary]"` in the venv and set `QW_DATABASE_URL=postgresql+psycopg://user:pass@host/queenwash`.
2. Start the app once on an empty database; Alembic creates the schema (`backend/migrations`).
3. Copy data: stop the app, export each table from SQLite in dependency order and insert into PostgreSQL (e.g. a small SQLAlchemy script reading both engines), then reset each table's id sequence (`SELECT setval(...)`).
4. Run the full test suite against PostgreSQL by pointing the test fixture at a scratch database, and run `scripts/run_demos.py`.

Points to check: the partial unique indexes (`uq_visits_open_plate`, `uq_bills_active_visit`) use `sqlite_where` / `postgresql_where`; JSON columns map to `JSON` (consider `JSONB`); `BEGIN IMMEDIATE` is applied only for SQLite; the bill sequence uses `SELECT … FOR UPDATE`, which becomes a real row lock on PostgreSQL.

## 5. Real cameras

Two options; both feed the same `RecognitionEventIn` contract.

**A. Server pulls RTSP.** On the Sources page add a source of kind RTSP with its role (ENTRY, BAY1_ENTRY, BAY1_TO_BAY2, BAY2_EXIT), the stream URL (stored encrypted), detection region and trigger line, then press Start. Each stream runs a worker thread on the server CPU; budget roughly 0.4 s CPU per processed frame on an i7-class CPU, and set the per-source sample rate accordingly (2–5 fps is usually enough at a wash entrance). **Not tested with a physical camera.**

**B. Edge device per camera** (recommended beyond 2–3 cameras). Run detection/OCR on the device (or use an ANPR camera), and post results to `POST /api/v1/ingest/events` with the source's API key (`X-API-Key`), optional snapshot via `/ingest/media`, and `/ingest/heartbeat` every minute. Events are idempotent on `event_uid`, so devices can retry. See API.md.

Camera placement: plates should be at least ~120 px wide in the image, frontal within ~30°, lit at night (IR), and protected from spray. Test with the AI Recognition page in *Recognition only* mode before switching a source to operational use.

## 6. WhatsApp Cloud API (untested)

1. Meta Business account, verified business, a WhatsApp Business phone number.
2. Create and get approval for the templates listed on the Notifications → Templates page (names and variables must match).
3. Set the environment variables above and `QW_NOTIFICATION_PROVIDER=whatsapp_cloud`.
4. Configure the webhook URL `https://<host>/api/v1/webhooks/whatsapp` with the verify token; subscribe to `messages`. The app verifies `X-Hub-Signature-256` with the app secret.
5. Send a test to a staff number and confirm the status moves SENT → DELIVERED → READ **without** the SIMULATED label.

## 7. Storage and backups

- Media and the SQLite file are in `QW_DATA_DIR` (default `data/`). For object storage implement the `StorageBackend` protocol (`backend/app/storage/backend.py`: `save_bytes`, `save_stream`, `open`, `local_path`, `exists`, `delete`, `usage_bytes`) for S3/MinIO. `local_path` may return `None`; check that video processing and media serving handle that (today they assume local files) — **untested**.
- Back up nightly: the database (`sqlite3 queen_wash.db ".backup backup.db"` or `pg_dump`), the media folder, and `.env` (separately, encrypted — it contains the keys). Test a restore before go-live.

## 8. Scaling beyond one process

If more than one web process is needed: move jobs to a separate worker (`JobRunner` interface), run the scheduler in exactly one worker, and replace the in-process WebSocket hub with Redis pub/sub. None of this is needed for a single branch.

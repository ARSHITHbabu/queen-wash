# Infrastructure migration plan

This plan **keeps the current temporary infrastructure**: one on-site Windows PC running one Python process, with SQLite, local files and in-process jobs. It sets out what would have to change, and in what order, when the business outgrows that set-up. Nothing here has been implemented, and no containers, orchestration or cloud services were introduced. Every "replaceable" claim was checked against the code on 2026-12-16; [TECHNOLOGY_INVENTORY.md](TECHNOLOGY_INVENTORY.md) gives the file references.

## What is genuinely swappable today

| Seam | Interface | Swap effort | Caveats found while auditing |
|---|---|---|---|
| Database URL | SQLAlchemy engine from `QW_DATABASE_URL` | Low (configuration plus a one-off data copy) | **Not tested on PostgreSQL.** (1) `_next_visit_no` counts and checks visit numbers without a lock. SQLite's `BEGIN IMMEDIATE` serialises writers, but under PostgreSQL READ COMMITTED two concurrent check-ins could compute the same number and one would fail on the unique constraint. Fix before migrating: a per-day counter row locked `FOR UPDATE`, as bill numbers already use (`billing_service._allocate_number`). (2) The read/write session split (`core/db.py`) and its `sqlite_begin` option are SQLite-only. Under PostgreSQL both factories are ordinary sessions, which is correct. |
| File storage | `StorageBackend` protocol | Medium (write an S3/MinIO or network-share class) | Media URLs are served through the API (auth-checked), so the storage location is never exposed to the browser. |
| Job runner | `JobRunner` protocol (`submit`, `shutdown`) | Medium | Jobs are persisted rows, so a different runner (separate worker process) can pick them up. Progress is written to the DB per step. |
| WhatsApp provider | `NotificationProvider` protocol | Low | The Cloud API class was never run against Meta (no credentials). |
| Live updates | In-process event bus to WebSocket hub | **High** | Needs a broker (e.g. Redis pub/sub or PostgreSQL `LISTEN/NOTIFY`) as soon as there is more than one server process. |
| Scheduler | Thread inside the web process | Medium | Must move to exactly one process (or take a DB lease) before running two web workers; otherwise WhatsApp dispatch would run twice. The SENDING claim added in this audit prevents double sends within one process, but two schedulers would race for the same QUEUED rows. Use `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL. |

## Triggers for migration (measured, not guessed)

| Trigger | Measured on the audit laptop (i7-1165G7) | Action |
|---|---|---|
| More cameras than one CPU can analyse in real time | See [MULTI_CAMERA_PERFORMANCE.md](MULTI_CAMERA_PERFORMANCE.md) | Faster CPU or iGPU (OpenVINO EP), or a second analysis PC posting to the ingest API (already supported, with an API key per device) |
| Several branches | Single-branch UI; webhook uses the first branch; IST hard-coded in reports ([KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)) | Fix the multi-branch items first, then a central PostgreSQL server |
| Off-site access by the owner | Plain HTTP on the LAN only | Reverse proxy with TLS (Caddy or IIS) on the same PC, or a VPN. Do not expose port 8000 directly. |
| Data loss risk | No automated backup | Nightly `sqlite3 .backup` (online-safe) plus a copy of `data/media` to an external disk or NAS. This is a configuration task, not a migration. |

## Recommended order (when needed)

1. **Backups and TLS on the existing PC.** No architectural change, and both are needed for go-live anyway.
2. **Fix the visit-number counter** (above) so the code is PostgreSQL-safe, then run the test suite against PostgreSQL in CI or locally.
3. **Separate the analysis worker** (camera streams and jobs) into its own process on the same or a second PC. It talks to the server through the existing ingest API, so no new protocol is needed.
4. **PostgreSQL** when there is more than one branch or more than one server process.
5. **Broker for live events** only when there is more than one web process.

Steps 3 to 5 are not justified for one branch with two to six cameras.

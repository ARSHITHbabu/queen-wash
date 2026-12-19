# Queen Wash database reference

This reference is for developers who maintain or migrate the data layer. It was written from
`backend/app/core/db.py`, `backend/app/models/*.py`, `backend/migrations/` and the services that
write the data. When this document and the code disagree, the code is correct. Places where the
behaviour is unclear or looks inconsistent are marked **Note**.

- ORM: SQLAlchemy 2 (declarative, `Mapped[...]`)
- Migrations: Alembic. There is one revision, `0001_initial_schema`, which creates 27 tables.
- Default engine: SQLite, in the file `<QW_DATA_DIR>/queen_wash.db` (default `./data/queen_wash.db`).
  Set `QW_DATABASE_URL` to use another database.

---

## 1. Engine and conventions

### 1.1 SQLite tuning (`core/db.py`)

SQLite-specific code is kept in `_configure_sqlite` and `_configure_sqlite_isolation`, which
run only when the URL starts with `sqlite`.

| Setting | Why |
|---|---|
| `PRAGMA foreign_keys=ON` | SQLite does not enforce foreign keys unless this is set on each connection. |
| `PRAGMA journal_mode=WAL` | Readers do not block the writer. This matters because the API, the job worker threads and the scheduler all share the same file. |
| `PRAGMA synchronous=NORMAL` | The usual setting to pair with WAL. |
| `PRAGMA busy_timeout=10000`, plus `connect_args timeout=30`, `check_same_thread=False` | Wait for locks instead of failing. Lets connections be used from more than one thread. |
| `dbapi_conn.isolation_level = None`, then `BEGIN IMMEDIATE` on every transaction begin | pysqlite's own transaction handling is turned off, and every transaction takes the write lock at the start. The comment in the code says this makes writers queue up cleanly (for bill numbers and dedup checks) instead of failing late with "database is locked". In practice every transaction, including read-only request sessions, is a writer, so all transactions run one after another. |

Sessions: `sessionmaker(expire_on_commit=False, autoflush=False)`.

- **API requests** get one session from `get_db`. The service or route calls `db.commit()`
  itself. Anything not committed is rolled back on error and discarded when the session closes.
- **Background work** (the job runner, the stream workers and the scheduler) uses
  `session_scope()`, which commits on success and rolls back on any exception.

### 1.2 Naming convention

`Base.metadata` sets a naming convention: `ix_%(column_0_label)s`, `uq_%(table_name)s_%(column_0_name)s`,
`fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `pk_%(table_name)s`. Many
constraints and indexes also have explicit names (`uq_visits_open_plate`, `ix_review_open`, and
so on). Because every constraint has a predictable name, Alembic batch operations on SQLite can
refer to them.

### 1.3 Datetimes: `UTCDateTime`

Every timestamp column uses `UTCDateTime` (a `TypeDecorator` over `DateTime(timezone=True)`):

- On write it **rejects naive datetimes** (`ValueError`) and converts the value to UTC.
- On SQLite it stores the value as **naive UTC** text, because SQLite has no timezone type, and
  re-attaches `tzinfo=UTC` on read.
- On other databases it passes the aware value through. On PostgreSQL that maps to `timestamptz`.
- Code uses `app.core.clock.utcnow()`. Business dates (visit numbers, bill financial years,
  report ranges) use the branch timezone, which defaults to `Asia/Kolkata`.

Note that the migration file imports `app.core.db` to use this type. Migrations therefore depend
on application code being importable.

### 1.4 Multi-branch design

Almost every table has `branch_id INTEGER NOT NULL REFERENCES branches(id) ON DELETE RESTRICT`
with an index (`BranchMixin`). The model calls this "multi-branch ready". The exceptions are:

- `branches` itself;
- `user_sessions` (scoped through `user_id`);
- `bill_lines` (scoped through `bill_id`).

Services filter by the actor's `branch_id`. Records from another branch are treated as not found.
Most uniqueness rules are per branch: customer phone, vehicle plate, source code, bill number,
setting key and template code/language.

Uniqueness rules that are **global**, not per branch:

- `users.email` and `users.phone`: login identifiers are global.
- `recognition_events.event_uid`
- `notifications.dedup_key` and `notifications.provider_message_id`
- `inbound_messages.provider_message_id`
- `media_files.storage_key`

Today there is one branch. `bootstrap.py` creates it on first start, and some code paths just
use "the first branch". The WhatsApp webhook and model warm-up both pick
`ORDER BY branches.id LIMIT 1`.

### 1.5 Money

All amounts are **integers in paise** (`*_paise` columns). There are no floats and no DECIMAL
columns. Tax rate is stored as basis points (`bills.tax_rate_bp`, where 1800 means 18%).

### 1.6 Enumerations stored as strings

Statuses, roles, kinds and similar values are `StrEnum`s in `domain/enums.py`. They are stored
in `VARCHAR` columns. The database has **no CHECK constraints** for them; only the application
validates them.

### 1.7 Defaults are client-side only

The migration has **no `server_default`**. Every default (`status='QUEUED'`, `version=1`,
`created_at=utcnow()`, and so on) is a Python-side ORM default. A row inserted with raw SQL or by
another tool must supply every `NOT NULL` column itself.

### 1.8 JSON columns

Columns typed `sa.JSON` include: `branches.opening_hours`, `app_settings.value`,
`audit_logs.old_value/new_value`, `visits.flags`, `visit_status_events.details`,
the `recognition_events.*` JSON fields (`plate_issues`, `plate_candidates`, `char_confidences`,
`alternatives`, `engine`), `plate_reads` bounding boxes, `review_items.suggestions/details`,
`input_sources.roi/trigger_line`, `processing_jobs.params/summary`,
`message_templates.params`, `notifications.params` and `notification_events.payload`.
On SQLite these are stored as TEXT.

**Note:** `visits.flags` is a JSON array, and the code filters on it in Python or with
string/JSON operations. There is no index on individual flags. The `needs_review` boolean exists
as a separate, filterable column.

### 1.9 The soft reference `visits.entry_event_id`

`visits.entry_event_id` is a plain `INTEGER` with an index but **no foreign key**. The comment in
`models/visits.py` explains why:

> Soft reference (no FK) to avoid a visits <-> recognition_events FK cycle; events link back via visit_id.

`recognition_events.visit_id → visits.id` is the real foreign key. Because nothing enforces
`entry_event_id`, it can point to an event that no longer exists. Code that reads it must allow
for that.

---

## 2. Tables

The legend for "FK" columns is: `→ table (on delete)`. Every table with `branch_id` also has
`→ branches (RESTRICT)`, which is not repeated below.

### 2.1 Organisation, auth, settings, audit, alerts (`models/org.py`)

#### `branches`
A site or business unit.

| Column | Notes |
|---|---|
| `name` | Required. |
| `address`, `phone`, `gstin` | Optional. |
| `timezone` | Default `Asia/Kolkata`. Used for visit numbers and financial years. |
| `bill_prefix` | Default `QW`. |
| `opening_hours` | JSON. |
| `active` | The scheduler only processes active branches. |
| `created_at`, `updated_at` | Timestamps. |

#### `users`
Staff accounts.

| Column | Notes |
|---|---|
| `name` | |
| `email` | Unique across all branches. Stored lower-cased. |
| `phone` | Unique across all branches. Stored in E.164 format. |
| `role` | `OWNER`, `COUNTER` or `BAY`. Indexed. |
| `password_hash` | Argon2id. |
| `active` | |
| `failed_logins`, `locked_until` | Login lockout. |
| `last_login_at` | |
| `must_change_password` | |

The `NULL`s in `email` and `phone` do not collide with each other: SQLite allows many `NULL`s in
a unique constraint, and so does PostgreSQL by default.

#### `user_sessions`
Server-side session records. The JWT's `sid` claim refers to one of these rows. Has **no `branch_id`**.

| Column | Notes |
|---|---|
| `id` | `VARCHAR(64)` primary key, random. |
| `user_id` | → users (CASCADE) |
| `created_at`, `expires_at`, `revoked_at` | A session is valid only if it is not revoked and not expired. |
| `ip`, `user_agent` | |

#### `app_settings`
Business settings that the owner can change. The keys and their typed defaults are in
`services/settings_service.py` (`DEFAULTS`). A row exists only for a key that has been changed
from its default.

| Column | Notes |
|---|---|
| `key` | |
| `value` | JSON. |
| `updated_by` | → users (SET NULL) |
| `updated_at` | |

Unique: `uq_app_settings_branch_key (branch_id, key)`.

#### `audit_logs`
Insert-only record of manual changes (see 3.3).

| Column | Notes |
|---|---|
| `user_id` | → users (SET NULL) |
| `actor_label` | Snapshot of the user's name, or `system` / `device:<code>`. |
| `action` | Indexed. |
| `entity`, `entity_id` | `entity_id` is a string. |
| `old_value`, `new_value` | JSON. |
| `reason` | |
| `ip` | |
| `created_at` | Indexed. |

Index: `ix_audit_entity (entity, entity_id)`.

#### `system_alerts`
Operational alerts.

| Column | Notes |
|---|---|
| `kind` | `SOURCE_DOWN`, `OVERSTAY`, `NOTIFICATION_FAILED` or `JOB_FAILED`. |
| `severity` | |
| `status` | `OPEN`, `ACKNOWLEDGED` or `RESOLVED`. |
| `message` | |
| `entity`, `entity_id` | |
| `dedup_key` | Indexed, **not unique**. |
| `resolved_at` | |
| `acknowledged_by` | → users |

Index: `ix_alert_open (branch_id, status, kind)`.

Deduplication happens in the application: `AlertService.raise_alert` returns the existing alert
if one with the same `dedup_key` is not yet `RESOLVED`.

### 2.2 Customers and vehicles (`models/customers.py`)

#### `customers`

| Column | Notes |
|---|---|
| `phone` | E.164. Becomes `NULL` when the customer is anonymised. |
| `name` | Indexed. |
| `whatsapp_consent` | |
| `consent_at`, `consent_source` | |
| `opted_out_at` | |
| `marketing_consent` | |
| `notes` | |
| `anonymised_at` | |
| `created_by` | → users |

Unique: `uq_customers_branch_phone (branch_id, phone)`. `NULL` phones of anonymised customers do
not collide.

#### `consent_records`
Append-only consent ledger. `customer_id` → customers (CASCADE).

| Column | Values |
|---|---|
| `purpose` | `WHATSAPP_SERVICE` or `MARKETING` |
| `action` | `GRANT` or `WITHDRAW` |
| `method` | `COUNTER_VERBAL`, `COUNTER_WRITTEN`, `WHATSAPP_STOP`, `WHATSAPP_START` or `ANONYMISATION` |
| `notice_version` | Taken from the setting `business.consent_notice_version`. |
| `user_id` | |
| `created_at` | |

Staff can only record `COUNTER_VERBAL` / `COUNTER_WRITTEN`; the rest are written by the system.

#### `vehicles`
The plate register.

| Column | Notes |
|---|---|
| `customer_id` | → customers (SET NULL). Nullable: an unregistered vehicle has no customer. |
| `plate_canonical` | Normalised plate, no spaces. |
| `plate_display` | Plate as displayed. |
| `plate_format` | Default `STANDARD`. |
| `vehicle_type` | |
| `make`, `model`, `colour`, `plate_colour` | |
| `notes` | |
| `created_by` | |

Unique: `uq_vehicles_branch_plate (branch_id, plate_canonical)`.

#### `vehicle_ownerships`
Ownership history, kept so that transfers do not change who earlier visits are attributed to.

| Column | Notes |
|---|---|
| `vehicle_id` | → vehicles (CASCADE) |
| `customer_id` | → customers (SET NULL) |
| `valid_from`, `valid_to` | `valid_to` is `NULL` for the current owner. |
| `reason` | |
| `changed_by` | |

Index: `ix_ownership_vehicle_period (vehicle_id, valid_to)`.

### 2.3 Visits (`models/visits.py`)

#### `visits`
One vehicle's stay on site, from arrival to delivery or cancellation. The module docstring says
**"StatusEvent is the source of truth; visit timestamps are copies."**

| Group | Columns |
|---|---|
| Identity | `visit_no`: indexed, not unique. The code generates `V-YYMMDD-NNN`, numbered within the visit's own local day (back-dated uploads are numbered in their day). |
| Links | `vehicle_id` → vehicles (SET NULL), `customer_id` → customers (SET NULL), `entry_source_id` → input_sources (SET NULL), `entry_event_id` (soft reference, see 1.9), `merged_into_visit_id` → visits (SET NULL), `created_by` → users |
| Plate | `plate_canonical`, `plate_display`, `vehicle_type` |
| State | `status` (default `ARRIVED`), `location` (default `WAITING_AREA`), `status_before_cancel`, `status_changed_at`, `location_changed_at` |
| Stage timestamps | `arrived_at`, `wash_started_at`, `bay2_entered_at`, `wash_completed_at`, `ready_at`, `delivered_at`, `cancelled_at`, `exited_at`, `ready_due_at` (indexed; the scheduler sets READY when this time passes) |
| Review | `needs_review` (bool), `flags` (JSON list of `VisitFlag` values) |
| Provenance | `created_via` (`CAMERA`, `STAFF` or `SYSTEM`), `origin` (`AUTOMATIC`, `UPLOADED`, `MANUAL` or `SIMULATED`) |
| Media | `snapshot_media_id`, `plate_crop_media_id`, `latest_snapshot_media_id` → media_files (SET NULL) |
| Other | `cancel_reason`, `overstay_alerted_status`, `notes`, `version` (integer for optimistic locking, compared with `expected_version` from the API) |

Indexes:

- `ix_visits_status (branch_id, status)`
- `ix_visits_arrived (branch_id, arrived_at)`
- **`uq_visits_open_plate`**: a UNIQUE partial index on `(branch_id, plate_canonical)`
  `WHERE plate_canonical IS NOT NULL AND status NOT IN ('DELIVERED', 'CANCELLED')`.
  This means **at most one open visit per plate per branch**, enforced by the database. Visits
  without a plate are not restricted.

#### `visit_status_events`
Append-only history of status changes.

| Column | Notes |
|---|---|
| `visit_id` | → visits (CASCADE) |
| `from_status`, `to_status` | |
| `source` | `CAMERA`, `STAFF` or `SYSTEM` |
| `origin` | |
| `is_override` | |
| `is_backfill` | A late event that fills in a missing timestamp. |
| `source_id` | → input_sources |
| `recognition_event_id` | → recognition_events (SET NULL) |
| `user_id` | |
| `reason` | |
| `occurred_at` | When it happened. |
| `recorded_at` | When it was written. |
| `details` | JSON. |

#### `visit_location_events`
Same idea as `visit_status_events`, for locations: `from_location`, `to_location`, `source`,
`origin`, `source_id`, `recognition_event_id`, `user_id`, `reason`, `occurred_at` and
`recorded_at`. `visit_id` → visits (CASCADE).

### 2.4 Recognition and review (`models/recognition.py`)

#### `recognition_events`
One standard observation of one vehicle at one detection point. It does not depend on which
model or which input produced it. The local pipeline, staff (manual events) and external devices
(`/ingest/events`) all produce these.

| Group | Columns |
|---|---|
| Identity | `event_uid`: **UNIQUE**, the idempotency key. For ingest it is stored as `src{source_id}:{uid}`. Local jobs use their own prefix. |
| Source | `source_id` → input_sources (SET NULL), `source_role` (copied from the source at the time of the event), `event_type`, `method`, `origin`, `mode` |
| Plate | `plate_raw`, `plate_canonical` (indexed), `plate_display`, `plate_format`, `plate_valid`, `plate_ambiguous`, `plate_issues` (JSON), `plate_candidates` (JSON), `vehicle_type` |
| Confidence | `detection_confidence`, `plate_detection_confidence`, `ocr_confidence`, `char_confidences` (JSON), `observations`, `agreement`, `support`, `alternatives` (JSON), `track_id`, `direction` |
| Time | `captured_at` (indexed), `received_at`, `processed_at` |
| Links | `snapshot_media_id`, `plate_crop_media_id` → media_files; `job_id` → processing_jobs (SET NULL); `visit_id` → visits (SET NULL); `matched_vehicle_id` → vehicles; `duplicate_of_id` → recognition_events (self-reference) |
| Result | `processing_status` (`PENDING`, `APPLIED`, `DUPLICATE`, `NEEDS_REVIEW`, `IGNORED` or `FAILED`), `outcome` (readable text) |
| Correction | `corrected_plate`, `corrected_by`, `corrected_at`: a staff correction stored next to the original read, so accuracy can be measured. `created_by`. |
| Other | `engine` (JSON) |

Indexes:

- `ix_recog_plate_source_time (plate_canonical, source_id, captured_at)`
- `ix_recog_status (processing_status, received_at)`

#### `plate_reads`
Per-frame detection detail from the local pipeline, used for diagnostics and model evaluation.

| Column | Notes |
|---|---|
| `job_id` | → processing_jobs (**CASCADE**) |
| `recognition_event_id` | → recognition_events (SET NULL) |
| `frame_index`, `frame_time_seconds` | |
| `track_id` | |
| `vehicle_type`, `vehicle_class_name`, `vehicle_bbox`, `vehicle_confidence` | |
| `plate_bbox`, `plate_detection_confidence` | |
| `raw_text`, `plate_canonical`, `plate_valid` | |
| `ocr_confidence`, `char_confidences` | |
| `sharpness` | |
| `crop_media_id` | |
| `created_at` | |

These rows are deleted by retention (see 3.2).

#### `review_items`
The manual review queue.

| Column | Notes |
|---|---|
| `kind` | |
| `status` | `OPEN`, `RESOLVED` or `REJECTED` |
| `priority` | 1 = high, 3 = low. |
| `visit_id` | → visits (**CASCADE**) |
| `recognition_event_id` | → recognition_events (SET NULL) |
| `related_visit_id` | → visits (SET NULL). For example, the other visit in a possible duplicate. |
| `summary` | |
| `suggestions` | JSON |
| `details` | JSON |
| `resolution`, `resolved_by`, `resolved_at` | |

Index: `ix_review_open (branch_id, status, created_at)`.

### 2.5 Sources, jobs and media (`models/sources.py`)

#### `input_sources`
A logical detection point.

| Column | Notes |
|---|---|
| `code` | |
| `name` | |
| `role` | Indexed. `ENTRY`, `BAY1_ENTRY`, `BAY1_TO_BAY2`, `BAY2_EXIT`, `PICKUP_EXIT` or `DIAGNOSTIC`. |
| `kind` | `VIRTUAL`, `RTSP`, `WEBCAM`, `FILE` or `EXTERNAL`. |
| `enabled` | |
| `status` | `IDLE`, `ONLINE`, `OFFLINE`, `DISABLED` or `ERROR`. |
| `status_message` | |
| `stream_url_encrypted` | Fernet-encrypted. Never returned by the API. |
| `device_index` | |
| `roi` | JSON polygon. |
| `trigger_line` | JSON. |
| `dedup_window_seconds`, `min_confidence` | Override the defaults for this source. |
| `sample_fps` | |
| `api_key_hash` | SHA-256 of the `qwk_...` key, indexed. **Not unique.** |
| `last_seen_at`, `last_event_at` | |
| `notes` | |

Unique: `uq_input_sources_branch_code (branch_id, code)`.

`bootstrap.py` creates the virtual sources `CAM-1`, `CAM-2`, `CAM-2B`, `CAM-3` and `TEST`.

**Note:** `DEFAULT_SOURCES` in `bootstrap.py` lists dedup windows (600/120), but the code inserts
`dedup_window_seconds=None`. The settings defaults `dedup.entry_seconds` (600) and
`dedup.bay_seconds` (120) apply instead, so the result is the same.

#### `media_files`
Any stored binary: uploads, snapshots, crops, annotated output and exports. The file content
lives in the storage backend (`QW_STORAGE_DIR`, default `<data_dir>/storage`) under
`storage_key`.

| Column | Notes |
|---|---|
| `kind` | Indexed. |
| `storage_key` | UNIQUE. Format `<kind>/YYYY/MM/DD/<uuid><ext>`. |
| `original_filename`, `content_type` | |
| `size_bytes` | BIGINT. |
| `sha256` | Indexed. |
| `width`, `height`, `duration_seconds`, `fps`, `frame_count` | |
| `source_id` | → input_sources |
| `retention_class` | `OPERATIONAL`, `UNREGISTERED`, `UPLOAD`, `EXPORT` or `KEEP`. |
| `expires_at` | Set when the file is stored. |
| `deleted_at` | Soft delete; the file itself is removed. |
| `created_by` | |
| `created_at` | **Has no ORM default.** The service sets it. |

Index: `ix_media_expiry (expires_at, deleted_at)`.

#### `processing_jobs`
Inference jobs for uploaded images and videos.

| Column | Notes |
|---|---|
| `kind` | `IMAGE_RECOGNITION` or `VIDEO_RECOGNITION` |
| `mode` | |
| `status` | `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED` or `CANCELLED` |
| `source_id` | |
| `media_id`, `annotated_media_id` | → media_files (SET NULL) |
| `params`, `summary` | JSON |
| `progress`, `frames_total`, `frames_processed` | |
| `error` | |
| `cancel_requested` | |
| `media_started_at`, `started_at`, `finished_at` | |
| `created_by` | |

Index: `ix_jobs_status (status, created_at)`.

### 2.6 Billing (`models/billing.py`)

#### `price_list`
Prices with an effective date. For each vehicle type, the latest entry with
`effective_from <= now` applies. Rows are only ever added.

| Column | Notes |
|---|---|
| `vehicle_type` | |
| `amount_paise` | |
| `effective_from` | |
| `note` | |
| `created_by` | |
| `created_at` | |

Index: `ix_price_type_from (branch_id, vehicle_type, effective_from)`.

#### `bill_sequences`
The bill number counter for each branch and financial year.

| Column | Notes |
|---|---|
| `financial_year` | For example `2026-27`. |
| `last_number` | |

Unique: `uq_bill_seq_branch_fy (branch_id, financial_year)`.

`_allocate_number` selects the row with `with_for_update()`, which SQLite ignores. On SQLite,
`BEGIN IMMEDIATE` is what serialises it.

#### `bills`

| Column | Notes |
|---|---|
| `visit_id` | → visits (**RESTRICT**): a visit that has bills cannot be deleted. |
| `bill_no` | `<prefix>/<FY>/<NNNNNN>` |
| `financial_year`, `sequence` | |
| `status` | `UNPAID`, `PAID` or `CANCELLED`. |
| `subtotal_paise`, `tax_rate_bp`, `tax_paise`, `total_paise` | |
| `gst_enabled`, `gstin`, `sac_code` | Copied when the bill is created. |
| `payment_mode` | `CASH`, `UPI` or `CARD`. |
| `paid_at` | |
| `plate_snapshot`, `vehicle_type_snapshot`, `customer_name_snapshot` | Copies that keep receipts correct after anonymisation or a vehicle transfer. |
| `customer_id` | → customers (SET NULL) |
| `notes` | |
| `cancelled_reason`, `cancelled_at`, `cancelled_by` | |
| `created_by` | |

Unique:

- `uq_bills_branch_no (branch_id, bill_no)`
- `uq_bills_branch_fy_seq (branch_id, financial_year, sequence)`
- **`uq_bills_active_visit`**: a UNIQUE partial index on `(visit_id)` `WHERE status <> 'CANCELLED'`.
  This means **at most one active bill per visit**. The service catches the resulting
  `IntegrityError` and returns 409 `bill_exists`.

Bills are never deleted; they are only cancelled.

#### `bill_lines`
Has no `branch_id`.

| Column | Notes |
|---|---|
| `bill_id` | → bills (CASCADE) |
| `position` | |
| `kind` | `BASE`, `EXTRA` or `ADJUSTMENT`. |
| `description` | |
| `quantity` | |
| `unit_paise` | Can be negative only for `ADJUSTMENT`. |
| `amount_paise` | |
| `note` | |
| `from_price_list` | |

### 2.7 Notifications (`models/notifications.py`)

#### `message_templates`
WhatsApp templates for each language.

| Column | Notes |
|---|---|
| `code` | `CHECK_IN`, `READY`, `RECEIPT`, `OPT_OUT_CONFIRM` or `DAILY_SUMMARY`. |
| `language` | |
| `provider_template_name` | The template name Meta approved. |
| `category` | |
| `body` | Preview text with `{{name}}`-style variables. |
| `params` | JSON. Ordered variable names that map to `{{1}}..{{n}}`. |
| `enabled` | |

Unique: `uq_templates_code_lang (branch_id, code, language)`.

`bootstrap` creates the default templates.

#### `notifications`
The **transactional outbox** for WhatsApp messages (see 3.1).

| Column | Notes |
|---|---|
| `visit_id` | → visits (SET NULL) |
| `customer_id` | → customers (SET NULL) |
| `bill_id` | → bills (SET NULL) |
| `template_code`, `language` | |
| `to_phone` | Cleared when the customer is anonymised. |
| `params` | JSON. |
| `rendered_body` | |
| `provider`, `is_simulated` | |
| `provider_message_id` | UNIQUE. |
| `status` | `QUEUED`, `SENT`, `DELIVERED`, `READ`, `FAILED` or `CANCELLED`. |
| `error`, `error_permanent` | |
| `attempts`, `max_attempts`, `next_attempt_at` | |
| `send_group` | |
| `dedup_key` | **UNIQUE**, for example `visit:12:READY:g1`. |
| `queued_at`, `sent_at`, `delivered_at`, `read_at`, `failed_at` | |
| `created_by` | |

Index: `ix_notifications_due (status, next_attempt_at)`.

#### `notification_events`
Delivery history, from provider responses and webhooks.

| Column | Notes |
|---|---|
| `notification_id` | → notifications (CASCADE) |
| `status` | Can also be `RETRY_SCHEDULED`. |
| `detail` | |
| `payload` | JSON. |
| `created_at` | |

#### `inbound_messages`
Customer replies.

| Column | Notes |
|---|---|
| `provider_message_id` | UNIQUE. |
| `from_phone` | |
| `body` | |
| `matched_customer_id` | → customers (SET NULL) |
| `action` | `OPT_OUT`, `OPT_IN` or `NONE`. |
| `is_simulated` | |
| `received_at` | |

A reply that is a STOP word withdraws consent. A reply that is a START word grants it again.

### 2.8 Relationship overview

```
branches ─┬─< users ─< user_sessions
          ├─< customers ─┬─< consent_records
          │              └─< vehicles ─< vehicle_ownerships
          ├─< input_sources ─┬─< processing_jobs ─< plate_reads
          │                  └─< media_files
          ├─< visits ─┬─< visit_status_events
          │           ├─< visit_location_events
          │           ├─< review_items
          │           ├─< bills ─< bill_lines
          │           └─< notifications ─< notification_events
          ├─< recognition_events  (→ visits, input_sources, processing_jobs, media_files, vehicles, self)
          └─ app_settings, audit_logs, system_alerts, price_list, bill_sequences,
             message_templates, inbound_messages
```

Delete behaviour:

- `branch_id` is `RESTRICT` everywhere.
- History and child rows are `CASCADE` from their parent: status and location events, review
  items, bill lines, notification events, consent records, ownerships, plate reads and sessions.
- Most other links are `SET NULL`.
- `bills.visit_id` is `RESTRICT`.

In practice the application does not delete visits, customers or bills. It anonymises customers
and cancels visits and bills instead.

---

## 3. Data lifecycle

### 3.1 Transactional outbox (notifications)

`services/notification_service.py`:

1. When a business change triggers a message (a visit arrives or becomes ready, or a bill is
   paid), `enqueue()` inserts a `notifications` row with status `QUEUED` **in the same
   transaction** as the change. If the transaction rolls back, nothing is sent. If the process
   crashes after the commit, the queued row is still there.
2. **Eligibility** is checked when the message is queued and again just before it is sent. A
   message is not sent if the customer is not registered, is anonymised, has no phone number,
   has no consent or has opted out, or if the visit needs review, is unidentified or is
   cancelled, or (for `READY`) is not `READY_FOR_PICKUP`.
3. **Deduplication:** `dedup_key = "<anchor>:<code>:g<send_group>"`, which is unique in the
   database. An automatic trigger is skipped if any group already exists for that anchor and
   code. A manual resend creates the next group (`g2`, ...).
4. **Dispatch:** the scheduler (`jobs/scheduler.py`, every tick, default every 5 s) calls
   `dispatch_due()`. It sends up to 20 rows per branch per tick where `status='QUEUED'` and
   `next_attempt_at <= now`.
   - On success the row becomes `SENT`. With the mock provider it immediately becomes
     `DELIVERED` and is marked as simulated.
   - On failure `attempts` is incremented. If the error is permanent, or `attempts` reaches
     `max_attempts`, the row becomes `FAILED` and a `NOTIFICATION_FAILED` alert is raised.
     Otherwise `next_attempt_at` is set using `notifications.retry_backoff_seconds`
     (default `[30, 120, 600]`).
5. Webhook status updates only move a message forward: `SENT → DELIVERED → READ`. `FAILED` can
   be set at any point. Every change adds a row to `notification_events`.

The scheduler commits after **each** message (`dispatch_due(commit_each=True)`). If the process
dies after the provider accepted a message but before that commit, that one message stays `QUEUED`
and is sent again: delivery is at-least-once, with at most one duplicate per crash.

Realtime events (the WebSocket topics in API.md) are a separate mechanism. They are kept in
`session.info` and published by an `after_commit` listener (`core/events.py`). They are
in-memory only and are not stored.

### 3.2 Retention

`services/retention_service.py` runs from the scheduler **once an hour per active branch**, only
when `QW_SCHEDULER_ENABLED=true`. The relevant settings, with their defaults, come from
`settings_service.py` and are described in the code as "DPDP; pending legal review".

| Setting | Default | Effect in code |
|---|---|---|
| `retention.media_days` | 90 | Sets `media_files.expires_at` for `retention_class='OPERATIONAL'` (snapshots and crops that had a plate reading). |
| `retention.unregistered_read_days` | 30 | Sets `expires_at` for `UNREGISTERED` media (no plate read). It is also the cutoff for the two clean-ups described below. |
| `retention.upload_days` | 30 | Sets `expires_at` for `UPLOAD` media (test uploads, annotated output, job crops). |
| `retention.inactive_customer_years` | 3 | **Not used anywhere in the code.** No inactive-customer purge is implemented. |

`EXPORT` media expire after 1 day, which is hard-coded. `KEEP`, and any other class, never
expires.

Each run does the following:

1. **Expired media:** for every `media_files` row with `deleted_at IS NULL` and
   `expires_at < now`, it deletes the stored file and sets `deleted_at`. The row is kept.
2. **Images of unregistered reads:** for `recognition_events` with
   `received_at < now - unregistered_read_days`, where the linked visit has no customer **or**
   there is no linked visit, it deletes the event's snapshot and crop media. The event row is
   kept.
3. **Plate reads:** it deletes **all** `plate_reads` rows older than the same cutoff, whether
   or not the plate was registered.
4. **Sessions:** it deletes `user_sessions` rows that expired more than 7 days ago, for all
   branches.

What retention does **not** touch: bills ("never deleted (tax law)"), visits and their event
history, recognition event rows, notifications, audit logs and customers. Erasure of an
individual customer is a separate manual action, `POST /customers/{id}/anonymise`. It clears the
customer's name, phone and notes, and their phone and message text in `notifications` and
`inbound_messages`. It removes the name from bill snapshots, ends their vehicle ownerships and
unlinks the vehicles.

**Notes:**

- `expires_at` is calculated when the file is stored. Changing a retention setting later does
  not change the expiry of existing files.
- Step 2 checks every matching event on every run, including events whose media were already
  deleted, so it will get slower as `recognition_events` grows.
- The setting name `retention.unregistered_read_days` suggests it applies only to unregistered
  data, but step 3 uses it for all plate reads.

### 3.3 Audit log

`services/audit_service.record()` adds an `audit_logs` row **in the same transaction** as the
change it records. If the change rolls back, so does the audit row.

Actions written by the code include:

- auth: `user.login`, `user.locked`, `user.create`, `user.update`
- customers: `customer.create`, `customer.update`, `customer.consent`, `customer.anonymise`,
  `customer.export`
- vehicles: `vehicle.create`, `vehicle.update`, `vehicle.transfer`
- visits: `visit.create`, `visit.status`, `visit.override`, `visit.location`,
  `visit.correct_plate`, `visit.update`, `visit.merge`
- review: `review.approve`, `review.assign`, `review.confirm_plate`, `review.reject`
- billing: `bill.create`, `bill.update`, `bill.pay`, `bill.cancel`, `price.set`
- notifications and templates: `notification.resend`, `notification.receipt`,
  `template.create`, `template.update`
- sources and jobs: `source.create`, `source.update`, `source.rotate_key`, `job.create`
- admin: `settings.update`, `branch.update`, `report.export`

The log is "insert-only" by convention: no code updates or deletes these rows. The database does
**not** enforce this; there are no triggers or permissions to stop it. Secrets are never written
to it: a password change is recorded as `"(changed)"` and a stream URL as `"(hidden)"` /
`"(changed)"`. The owner can read the log with `GET /api/v1/audit`.

### 3.4 Other derived or maintained state

- The **scheduler** (`jobs/scheduler.py`) runs these tasks for each active branch:
  - every tick: ready promotion (`ready_due_at`) and notification dispatch;
  - every 30 s: overstay alerts (`workflow.overstay_minutes`) and source health checks
    (`SOURCE_DOWN`);
  - every hour: retention.
  The interval timers live in process memory, so they reset when the app restarts.
- `bootstrap()` runs on every start. Each step only creates what is missing: the first branch,
  the development users (in non-production environments, and only if there are no users at
  all), the default virtual sources, the illustrative prices (only if the price list is empty)
  and the default templates.

---

## 4. Migrations

### 4.1 Running

The application migrates itself. `lifespan()` in `backend/app/main.py` calls `migrate_database()`
on every start, which runs `alembic upgrade head`. It uses `backend/alembic.ini` with
`script_location=backend/migrations` and `sqlalchemy.url` set to the resolved database URL.
Starting the app on an empty data directory creates the database.

To run the migrations by hand from `backend/`:

```bash
cd backend
.venv/Scripts/python.exe -m alembic upgrade head      # Windows venv; use .venv/bin/python on Linux
.venv/Scripts/python.exe -m alembic current
.venv/Scripts/python.exe -m alembic history
```

`migrations/env.py` reads the URL from the Alembic config if one is set. Otherwise it uses
`get_settings().resolved_database_url`, which comes from `QW_DATABASE_URL` or the default SQLite
file. It connects through `app.core.db.build_engine` with `NullPool`, so the SQLite pragmas and
`BEGIN IMMEDIATE` also apply while migrating.

### 4.2 Creating a new revision

1. Change the models in `backend/app/models/`. New model modules must be imported in
   `app/models/__init__.py` so they are registered on `Base.metadata`.
2. Generate a revision from `backend/`:
   ```bash
   .venv/Scripts/python.exe -m alembic revision --autogenerate -m "short description"
   ```
   `compare_type=True` is set, so column type changes are detected. The template
   (`script.py.mako`) imports `app.core.db` so that `UTCDateTime` columns render correctly.
3. **Review the generated file.** Pay particular attention to:
   - Partial indexes. They need both `sqlite_where=` and `postgresql_where=`, as in
     `uq_visits_open_plate`.
   - Renamed columns. Autogenerate sees a rename as a drop plus an add.
   - Data migrations.
   - New `NOT NULL` columns on tables that already have rows. There are no server defaults, so
     you must add a `server_default` or backfill the data first.
4. On SQLite, `render_as_batch=True` is used, so `ALTER` operations are emitted as
   "copy table, recreate it" batch operations. The explicit constraint names (section 1.2) are
   needed for this to work.
5. Run `pytest`. The test `test_alembic_migration_matches_models`
   (`tests/test_policy_and_migrations.py`) upgrades a fresh SQLite database and then checks
   that the table names and column names match the models and that `uq_visits_open_plate`
   exists. It then downgrades to base. It does **not** compare column types or the other
   indexes. To check those, run `alembic check` or inspect the autogenerate output.

### 4.3 Notes for a move to PostgreSQL

**The application has not been tested on PostgreSQL.** The points below come from reading the
code. They are not a verified procedure.

- **Driver and URL:** set `QW_DATABASE_URL`, for example
  `postgresql+psycopg://user:pass@host/db`. No PostgreSQL driver is listed in
  `requirements.txt` or `requirements-dev.txt`, so one has to be added. `build_engine` only applies the SQLite tuning to
  `sqlite` URLs. For other URLs it creates a plain engine with `pool_pre_ping=True`.
- **Batch mode:** `env.py` sets `render_as_batch` only when the dialect is `sqlite` during an
  online migration. Offline (`--sql`) mode always sets `render_as_batch=True`, whatever the
  dialect.
- **Transactions and locking:** PostgreSQL does not get `BEGIN IMMEDIATE`, so its default
  isolation level (READ COMMITTED) applies. The bill number allocation uses
  `SELECT ... FOR UPDATE` on `bill_sequences`, which PostgreSQL does honour. When a branch and
  financial year has no row yet, two transactions could both try to insert it. The unique
  constraint `uq_bill_seq_branch_fy` would reject one of them, but that `IntegrityError` is not
  caught specifically. Other checks that relied on SQLite running one writer at a time may need
  review:
  - visit-number generation (`count + 1`, then checking that the number is free);
  - debounce/duplicate lookups;
  - the "already sent" check for notifications.
- **Partial indexes:** both partial unique indexes are declared with `postgresql_where`, so
  PostgreSQL gets `CREATE UNIQUE INDEX ... WHERE ...`.
- **JSON columns:** these use the generic `sa.JSON`, which becomes `json` on PostgreSQL, not
  `jsonb`. No JSON operators are used in indexes. Any query that filters on JSON content would
  need to be checked.
- **Datetimes:** `UTCDateTime` maps to `timestamp with time zone` and passes aware values
  through. Existing SQLite data is stored as naive UTC text and needs to be converted when it is
  copied.
- **Booleans:** SQLite stores 0/1. PostgreSQL has a real `boolean` type, so a data copy must
  convert these values.
- **Case-sensitive search:** the code uses `ilike` in some places (for example, bill search)
  and `like` in others. On SQLite, `LIKE` ignores case for ASCII text. On PostgreSQL it does
  not, so searches written with `like` may behave differently. This includes the audit `action`
  prefix filter and the recognition `plate` filter, although the latter is upper-cased first.
- **Unique constraints with NULLs:** PostgreSQL, like SQLite, allows many `NULL`s in a unique
  constraint by default. The anonymised `customers.phone` and the nullable `users.email`/`phone`
  therefore behave the same.
- **Copying the data:** there is no export or import tool in the repository. Copy the tables in
  foreign-key order. `bootstrap.py` and `0001_initial_schema.py` show an order that works.
  Afterwards, reset each table's identity sequence to `MAX(id)`.
- **Realtime and the scheduler** are separate from the database question, but they matter for
  scaling. The WebSocket hub and the scheduler both run inside one process (`realtime/hub.py`
  mentions Redis or PostgreSQL LISTEN/NOTIFY as a future replacement). Running more than one API
  process against PostgreSQL would also run more than one scheduler, unless
  `QW_SCHEDULER_ENABLED` is turned off on all but one of them.

---

## 5. Revision 0002: vehicle category, per-bay timestamps, raw detector class (2026-12-19)

`migrations/versions/0002_category_bays_raw_class.py` is additive, with batch mode for SQLite, and has a downgrade.

**`visits`, new columns**

| Column | Type | Notes |
|---|---|---|
| `vehicle_type_status` | VARCHAR, not null, default `UNKNOWN` | `CONFIRMED` / `SUGGESTED` / `UNKNOWN` |
| `vehicle_type_source` | VARCHAR, null | `VEHICLE_RECORD` / `STAFF` / `AI` |
| `vehicle_type_confirmed_by` | INTEGER, FK `users.id` | `fk_visits_vehicle_type_confirmed_by_users` |
| `vehicle_type_confirmed_at` | UTC datetime | |
| `ai_vehicle_class` | VARCHAR | Raw detector class, e.g. `truck` |
| `ai_vehicle_type` | VARCHAR | Business category the class maps to |
| `ai_vehicle_confidence` | FLOAT | |
| `bay1_entered_at`, `bay1_completed_at`, `bay2_completed_at` | UTC datetime | Per-bay stage times (first observation wins). `bay2_entered_at` already existed. |

**`recognition_events`, new column:** `vehicle_class`, the raw detector class reported with the event.

**Backfill on upgrade**

| Existing visits | New value |
|---|---|
| Linked to a vehicle | CONFIRMED / VEHICLE_RECORD |
| Staff-created, with a type | CONFIRMED / STAFF |
| Other typed visits | SUGGESTED / AI |
| Bay times | `bay1_entered_at` from `wash_started_at`; `bay2_completed_at` set for visits that reached Bay 2 and completed |

**New settings** (JSON in `settings`, validated):
- `workflow.bay_capacity`, default `{"BAY_1": 1, "BAY_2": 1}`, integers 1–10;
- `billing.require_confirmed_vehicle_type`, default `true`;
- `vehicle_category.ai_auto_confirm_types`, default `[]`;
- `recognition.accept_series_less_registered`, default `false`.

**New enum values** (stored as strings, so no schema change):
- visit flag `BAY_CONFLICT`;
- review kinds `BAY_CONFLICT` and `PLATE_ONLY_READ`.

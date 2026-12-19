# Queen Wash API reference

This reference is for developers who maintain or migrate the backend. It was written from the
code in `backend/app` (FastAPI). When this document and the code disagree, the code is correct.
Places where the behaviour is unclear or looks inconsistent are marked **Note**.

The endpoint list matches `create_app().openapi()["paths"]` (77 paths) plus the WebSocket at
`/api/v1/ws`, which is not part of the OpenAPI document.

---

## 1. Conventions

### 1.1 Base path and OpenAPI

- Every endpoint is mounted under `settings.api_prefix`, which defaults to **`/api/v1`**
  (`QW_API_PREFIX`). Paths below are relative to this prefix unless shown in full.
- Interactive docs are served at **`/api/docs`** and the schema at **`/api/openapi.json`**.
  Both are turned off when `QW_ENVIRONMENT=production` (`backend/app/main.py`). ReDoc is
  turned off in every environment.
- If `frontend/dist` exists, the same process also serves the single-page app. Any unknown
  path that starts with `api/` returns a 404 problem+json body. Other unknown paths return
  `index.html`.

### 1.2 Authentication

Staff endpoints use `get_current` in `backend/app/api/deps.py`. It accepts a session token from
one of two places, checked in this order:

1. `Authorization: Bearer <token>`: for scripts and integrations.
2. The cookie **`qw_session`**: used by the browser app.

`POST /auth/login` returns the token in the JSON body (`token`). It also sets the cookie with
`HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age = QW_SESSION_HOURS * 3600` (default 12 h),
and `Secure` when `QW_COOKIE_SECURE=true`.

The token is an HS256 JWT signed with `QW_SECRET_KEY`. Its claims are `sub` (user id), `sid`
(the `user_sessions.id` row), `exp`, `iat` and `typ="session"`. A valid signature is not
enough on its own: the `user_sessions` row must also exist, must not be revoked and must not
be expired, and the user must be active. Logging out, changing a password or deactivating a
user revokes sessions on the server side.

Machine endpoints do not use sessions:

- `/ingest/*` uses the `X-API-Key` header (see section 3).
- `/webhooks/whatsapp` uses Meta's verify token (GET) or the `X-Hub-Signature-256` HMAC (POST).
- `GET /health` has no authentication.

### 1.3 CSRF rule

This is enforced in `deps.get_current` and applies only to staff endpoints. A request needs
the header

```
X-Requested-With: queen-wash
```

when **both** of these are true:

- the token came from the **cookie**, not from a Bearer header; and
- the method is not `GET`, `HEAD` or `OPTIONS`.

If the header is missing or has another value, the response is `403` with `code: "csrf"`.
Bearer requests do not need the header. `POST /auth/login` has no auth dependency, so it does
not need the header either. CORS allows the headers `Content-Type`, `X-Requested-With`,
`Authorization` and `X-API-Key`, and the origins in `QW_CORS_ORIGINS`, with credentials.

### 1.4 Roles

Roles (`backend/app/domain/enums.py`, `Role`):

| Role | Intended user |
|---|---|
| `OWNER` | Administrator. Can do everything. |
| `COUNTER` | Front desk. |
| `BAY` | Wash crew tablet. |

The route dependency aliases in `deps.py` are:

| Alias | Allowed roles |
|---|---|
| `AnyStaff` | OWNER, COUNTER, BAY |
| `CounterUp` | OWNER, COUNTER |
| `Owner` | OWNER |

A role that is not allowed gets `403` ("Your role does not allow this action"). Services add
their own rules on top of these, for example owner-only visit overrides, counter staff
cancelling only same-day bills, or BAY users not being able to cancel visits. These rules are
listed with each endpoint.

**Data minimisation:** in serialised output (`backend/app/api/serialize.py`), users with the
`BAY` role see **masked phone numbers**. BAY users also get `bill: null` in visit views.
Responses never include `password_hash`, `stream_url_encrypted`, `api_key_hash` or `branch_id`.

**Branch scoping:** every staff request runs as the caller's `branch_id`. Records from other
branches return 404.

### 1.5 Errors (RFC 9457 problem+json)

All errors use `Content-Type: application/problem+json` (`backend/app/api/errors.py`):

```json
{
  "type": "about:blank#open_visit_exists",
  "title": "KL07AB1234 already has an open visit (V-261216-003)",
  "status": 409,
  "code": "open_visit_exists",
  "instance": "/api/v1/visits",
  "details": {"visit_id": 42}
}
```

`details` is present only when the error carries it. Request-validation errors (pydantic) look
like this:

```json
{
  "type": "about:blank#validation_failed",
  "title": "Some fields are not valid",
  "status": 422,
  "code": "validation_failed",
  "instance": "/api/v1/customers",
  "details": [{"field": "phone", "message": "Field required"}]
}
```

When exactly one field is invalid, `title` is that field's message.

| Exception (`backend/app/core/errors.py`) | Status | Default `code` |
|---|---|---|
| `ValidationFailed` | 422 | `validation_failed` |
| `Unauthorized` | 401 | `unauthorized` |
| `Forbidden` | 403 | `forbidden` (`csrf` for the CSRF check) |
| `NotFound` | 404 | `not_found` |
| `Conflict` | 409 | `conflict`, or a specific code such as `open_visit_exists`, `stale_version`, `bill_exists`, `bill_unpaid`, `duplicate_phone`, `duplicate_plate`, `ai_disabled` |
| `InvalidTransition` | 409 | `invalid_transition` |
| `ServiceUnavailable` | 503 | `service_unavailable` |
| Starlette `HTTPException` | as raised | `http_error` |
| Any other exception | 500 | `internal_error` (logged) |

### 1.6 Response shapes

- **Paged lists** return `{"items": [...], "total": <int>}` and take `limit` and `offset`
  query parameters. Each endpoint has its own maximum `limit`. Some list endpoints return a
  plain JSON array without `total`: `/users`, `/sources`, `/recognition/jobs`,
  `/recognition/jobs/{id}/reads`, `/templates`, `/alerts` and `/system/logs`.
- **Money** is an integer number of **paise** (1 rupee = 100 paise) in every field that ends in
  `_paise`. Tax rates are stored in basis points (`tax_rate_bp`, where 1800 means 18%).
- **Datetimes** are stored in UTC and serialised as ISO-8601 with an offset (`+00:00`). Inputs
  that take a datetime (`occurred_at`, `recorded_at`, `captured_at`) must include a timezone
  offset. Naive datetimes are rejected.
- **Date filters** (`date_from`, `date_to`, `start`, `end`) are local calendar dates
  (`YYYY-MM-DD`). They are converted to a `[start, end)` UTC range using **Asia/Kolkata**
  (`core/clock.py`).
  **Note:** the routes call `range_bounds_utc` without the branch's `timezone`, so the
  `branches.timezone` column has no effect on these filters.
- `GET /visits/board` returns `server_time` in UTC.
- Most entity views are generated from all table columns (`serialize.cols`), so they follow the
  database schema closely. See `docs/DATABASE.md` for the fields.
- Media is never served from a static directory. Views contain URLs such as
  `/api/v1/media/{id}` (`snapshot_url`, `plate_crop_url`, `media_url`, `annotated_url`,
  `crop_url`), and fetching them needs a staff session.

### 1.7 Security headers

Every response gets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: same-origin` and a restrictive `Permissions-Policy`. Responses also get a CSP,
except under `/api/docs`. Responses under `/api/` get `Cache-Control: no-store` unless the
endpoint sets its own value. When `QW_COOKIE_SECURE=true`, responses also get HSTS.

---

## 2. Endpoints by router

Body fields come from the pydantic models in each router file. "opt" means the field is
optional.

### 2.1 auth (`routes/auth.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/login` | none | Log in with an email or mobile number and a password. Sets the `qw_session` cookie and returns `{user, expires_at, token}`. |
| POST | `/auth/logout` | AnyStaff | Revoke the current session and delete the cookie. |
| GET | `/auth/me` | AnyStaff | Return `{user, expires_at}`. |
| POST | `/auth/password` | AnyStaff | Change your own password. Revokes your other sessions. |
| GET | `/users` | Owner | List the staff accounts in the branch (array). |
| POST | `/users` | Owner | Create a staff account (201). |
| PATCH | `/users/{user_id}` | Owner | Update a staff account. |

Request bodies:

- `LoginIn`: `login` (str, 3-254, email or mobile), `password` (str, 1-200).
- `PasswordIn`: `current_password` (str), `new_password` (str, 8-200).
- `UserIn`: `name` (1-120), `email` (opt, ≤254), `phone` (opt, ≤20), `role`
  (`OWNER`/`COUNTER`/`BAY`), `password` (8-200).
- `UserPatch`: `name`, `role`, `active`, `password` (all optional).

Rules:

- The login identifier is lower-cased and matched against `users.email`. It is also normalised
  as an Indian mobile number and matched against `users.phone`.
- After `QW_LOGIN_MAX_FAILURES` (default 5) failed logins, the account is locked for
  `QW_LOGIN_LOCKOUT_MINUTES` (default 15). Locked, disabled and unknown accounts all return 401.
- Passwords must be at least 8 characters and must not be all digits or all letters.
- When creating a user, an email or a phone number is required. Email and phone must each be
  unique across **all** branches.
- The owner cannot change their own role or deactivate themselves. Deactivating a user revokes
  all of that user's sessions.

### 2.2 customers and vehicles (`routes/customers.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/customers` | CounterUp | Search customers. Query: `q`, `inactive_days` (≥1), `limit` (≤200, default 50), `offset`. Each item adds `visit_count`, `last_visit_at`, `total_spend_paise`, `plates` and `vehicle_count`. |
| POST | `/customers` | CounterUp | Create a customer (201). |
| GET | `/customers/{id}` | CounterUp | Customer plus `vehicles`, the last 100 `visits`, `visit_count` and `consent_history`. |
| PATCH | `/customers/{id}` | CounterUp | Update phone, name or notes. |
| POST | `/customers/{id}/consent` | CounterUp | Grant or withdraw WhatsApp consent. Appends a row to `consent_records`. |
| POST | `/customers/{id}/anonymise` | Owner | DPDP erasure: clears the name, phone and notes, unlinks vehicles, and scrubs the customer's notifications and inbound messages. Visit and bill totals are kept. |
| GET | `/customers/{id}/export` | Owner | Data-access export of everything held about the customer. The export is audited. |
| GET | `/vehicles` | AnyStaff | Search vehicles. Query: `q`, `vehicle_type`, `limit` (≤200), `offset`. Each item includes a `customer` summary. |
| POST | `/vehicles` | CounterUp | Register a vehicle (201). |
| POST | `/registrations` | CounterUp | Register a walk-in: find or create the customer by phone, then register the vehicle. Returns `{customer, vehicle, customer_created}` (201). |
| GET | `/vehicles/{id}` | AnyStaff | Vehicle plus `visits` (last 100), `visit_count` and `ownership_history`. |
| PATCH | `/vehicles/{id}` | CounterUp | Update vehicle details or correct the plate. |
| POST | `/vehicles/{id}/transfer` | CounterUp | Transfer the vehicle to another customer. Closes the old row in `vehicle_ownerships`. |

Request bodies:

- `CustomerIn`: `phone` (≤20), `name` (opt), `whatsapp_consent` (bool, default false), `notes`
  (opt, ≤2000).
- `CustomerPatch`: `phone`, `name`, `notes`. Only the fields you send are applied
  (`exclude_unset`).
- `ConsentIn`: `granted` (bool), `method` (str, default `COUNTER_VERBAL`), `reason` (opt, ≤500).
- `ReasonIn` (anonymise): `reason` (3-500).
- `VehicleIn`: `plate` (2-24), `vehicle_type` (`CAR`/`BIKE`/`LORRY`/`AUTO`/`BUS`/`VAN`/`OTHER`),
  `customer_id` (opt), `make`, `model`, `colour`, `plate_colour` (opt).
- `VehiclePatch`: `plate`, `vehicle_type`, `make`, `model`, `colour`, `plate_colour`, `notes`.
- `TransferIn`: `customer_id`, `reason` (3-500).
- `WalkInIn`: `phone`, `name`, `whatsapp_consent`, `plate`, `vehicle_type`, `make`, `model`,
  `colour`.

Rules and errors:

- Phone numbers must be valid Indian mobile numbers (10 digits starting with 6-9). They are
  stored in E.164 format.
- A phone number that is already in use returns 409 `duplicate_phone`. A plate that is already
  registered in the branch returns 409 `duplicate_plate`.
- An anonymised customer cannot be updated, have consent changed, or receive a transferred
  vehicle (409).
- `ConsentIn.method` must be `COUNTER_VERBAL` or `COUNTER_WRITTEN`; the other `ConsentMethod` values are system-generated.

### 2.3 visits (`routes/visits.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/visits/board` | AnyStaff | Live board. Returns `{items, statuses, server_time}`, where `items` holds every open visit, oldest first. |
| GET | `/visits/rules` | AnyStaff | The transition matrix (`transitions[from][to] = NORMAL / FORWARD_SKIP / OVERRIDE / INVALID`), `override_reasons` and `cancel_reasons`. |
| GET | `/visits` | AnyStaff | List visits. Query: `status` (repeatable), `q`, `date_from`, `date_to`, `needs_review`, `flag`, `customer_id`, `vehicle_id`, `vehicle_type`, `limit` (≤500), `offset`. |
| POST | `/visits` | AnyStaff | Manual check-in (201). Works whether AI recognition is on or off. |
| GET | `/visits/{id}` | AnyStaff | One visit plus its `timeline` (status and location events). |
| POST | `/visits/{id}/status` | AnyStaff | Staff status change. |
| POST | `/visits/{id}/location` | AnyStaff | Staff location change. |
| POST | `/visits/{id}/plate` | AnyStaff | Correct the visit's plate. |
| PATCH | `/visits/{id}` | AnyStaff | Update `vehicle_type` or `notes`. |
| POST | `/visits/merge` | CounterUp | Merge two visits. Returns the visit that was kept. |
| GET | `/plates/analyse` | AnyStaff | Validate typed plate text for instant UI feedback. Query: `text` (≤40), `allow_other` (default true). Returns `canonical`, `display`, `format`, `is_valid`, `is_ambiguous`, `issues` and `candidates`. |

Request bodies:

- `ManualVisitIn`: `plate` (opt), `vehicle_type` (opt), `notes` (opt), `occurred_at` (opt,
  must include a timezone).
- `StatusIn`: `status` (a `VisitStatus` value), `reason` (opt), `override` (bool, default false),
  `expected_version` (opt int, used for optimistic locking).
- `LocationIn`: `location` (`WAITING_AREA`/`BAY_1`/`BAY_2`/`PICKUP_AREA`/`EXITED`/`UNKNOWN`),
  `reason` (opt).
- `PlateIn`: `plate` (2-24), `reason` (opt).
- `DetailsIn`: `vehicle_type`, `notes`.
- `MergeIn`: `keep_id`, `remove_id`, `reason` (3-500).

Rules (`domain/visit_rules.py`, `services/visit_service.py`):

- Statuses are `ARRIVED`, `WASH_STARTED`, `WASH_COMPLETED`, `READY_FOR_PICKUP`, `DELIVERED` and
  `CANCELLED`. The first four are "open".
- Only one open visit is allowed per plate. Manual check-in for a plate that already has an open
  visit returns 409 `open_visit_exists` with `details.visit_id`.
- A plate that is invalid or ambiguous returns 422 with `details.candidates`.
- If `expected_version` does not match `visits.version`, the response is 409 `stale_version`.
- Setting the status the visit already has is a no-op. This makes double-taps idempotent.
- `INVALID` transitions return 409 `invalid_transition`.
- `OVERRIDE` transitions need `override: true` and a `reason`. Without them the response is 409
  `invalid_transition` with `details.requires_reason`.
- Cancelling always needs a reason.
- These transitions are owner-only: `DELIVERED → READY_FOR_PICKUP`,
  `READY_FOR_PICKUP → CANCELLED`, and `CANCELLED →` any open status.
- BAY users can only set `ARRIVED`, `WASH_STARTED`, `WASH_COMPLETED` or `READY_FOR_PICKUP`.
- When `workflow.require_paid_bill_for_delivery` is on (the default), `DELIVERED` needs a `PAID`
  bill. Otherwise the response is 409 `bill_unpaid`. The owner can deliver without a paid bill
  if they give a reason.
- A visit cannot be cancelled while it has an active (not cancelled) bill. This returns 409
  `bill_exists`.
- On a closed visit, the location can only be set to `EXITED`. Moving an `ARRIVED` visit into
  `BAY_1` or `BAY_2` also sets it to `WASH_STARTED`.
- Only the owner can correct the plate of a closed visit.
- Merge requires two different visits with the same plate. The visit being removed must not be
  `DELIVERED` and must not have a bill.

### 2.4 recognition (`routes/recognition.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/recognition/jobs` | CounterUp | Upload an image or video (multipart) and queue model inference (201). Returns the job. |
| GET | `/recognition/jobs` | CounterUp | List jobs (array). Query: `status`, `limit` (≤200). |
| GET | `/recognition/jobs/{id}` | CounterUp | The job plus its `events` and `frame_read_count`. |
| GET | `/recognition/jobs/{id}/reads` | CounterUp | Raw per-frame readings (`plate_reads`), including invalid ones. Query: `limit` (≤5000, default 500), `offset`. |
| POST | `/recognition/jobs/{id}/cancel` | CounterUp | Ask the runner to cancel the job. |
| GET | `/recognition/events` | AnyStaff | List recognition events, newest received first. Query: `source_id`, `status` (`processing_status`), `job_id`, `visit_id`, `plate` (substring), `mode`, `limit` (≤500), `offset`. |
| GET | `/recognition/events/{id}` | AnyStaff | One event. |
| POST | `/recognition/manual-event` | AnyStaff | Record what a detection point should have read, for when the camera is down or AI is off. Uses the same business path as camera events (201). |
| GET | `/recognition/models` | CounterUp | Model registry info plus `recognition_enabled`. |
| POST | `/recognition/models/reload` | Owner | Reload the models using the current settings. |

`POST /recognition/jobs` form fields:

| Field | Type | Notes |
|---|---|---|
| `file` | file | Required. JPEG/PNG/WebP image or MP4/WebM/MOV/AVI/MKV video. Checked by magic bytes and extension. Size limits are `QW_MAX_IMAGE_UPLOAD_MB` (25) and `QW_MAX_VIDEO_UPLOAD_MB` (500). |
| `mode` | `RECOGNITION_ONLY` (default) or `OPERATIONAL` | `RECOGNITION_ONLY` never changes visits. `OPERATIONAL` treats the upload as if the chosen source had captured it. |
| `source_id` | int, opt | Required when `mode` is `OPERATIONAL`. The source must be enabled and must not be `DIAGNOSTIC`. |
| `recorded_at` | datetime, opt | When the footage was captured. Must include a timezone. Defaults to the upload time. |
| `sample_fps` | float 0.5-30, opt | Frame sampling rate for video. |

If `recognition.enabled` is false, `OPERATIONAL` uploads return 409 `ai_disabled`
(`SourceService.create_job`).

`ManualEventIn`: `source_id` (int), `plate` (2-24), `vehicle_type` (opt).

### 2.5 sources (`routes/sources.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/sources` | AnyStaff | List sources (array). Each item includes `event_count`, `latest_event`, `stream` status, `stream_url_masked` and `has_api_key`. |
| POST | `/sources` | Owner | Create a source (201). For `kind=EXTERNAL`, the response contains `api_key` **once**. Only its SHA-256 hash is stored. |
| GET | `/sources/{id}` | AnyStaff | One source. |
| PATCH | `/sources/{id}` | Owner | Update a source. Disabling it also stops its stream worker. |
| POST | `/sources/{id}/api-key` | Owner | Rotate the API key. Returns `{api_key, note}`. The old key stops working immediately. |
| POST | `/sources/{id}/start` | Owner | Start the stream worker. Only for `RTSP`, `WEBCAM` and `FILE` sources, and only when the source is enabled. Otherwise returns 409. |
| POST | `/sources/{id}/stop` | Owner | Stop the stream worker. |

`SourceIn`:

| Field | Type | Notes |
|---|---|---|
| `code` | str, 1-30, `^[A-Za-z0-9_\-]+$` | Unique within the branch (409 if taken). |
| `name` | str, 1-120 | |
| `role` | `ENTRY`, `BAY1_ENTRY`, `BAY1_TO_BAY2`, `BAY2_EXIT`, `PICKUP_EXIT` or `DIAGNOSTIC` | Which logical detection point this source represents. |
| `kind` | `VIRTUAL` (default), `RTSP`, `WEBCAM`, `FILE` or `EXTERNAL` | |
| `enabled` | bool, default true | |
| `stream_url` | str ≤500, opt | Stored encrypted with Fernet. The API only ever returns a masked copy. |
| `device_index` | int 0-16, opt | Webcam index. |
| `roi` | `[[x,y],...]`, opt | Normalised 0..1 polygon with at least 3 points. |
| `trigger_line` | `{"start":[x,y],"end":[x,y],"direction":"any\|in\|out"}`, opt | Normalised. |
| `dedup_window_seconds` | int 0-86400, opt | Overrides the role default (`dedup.entry_seconds` or `dedup.bay_seconds`). |
| `min_confidence` | float 0-1, opt | Overrides `recognition.confidence_threshold`. |
| `sample_fps` | float 0.5-30, opt | |
| `notes` | str ≤2000, opt | |

`SourcePatch` has the same fields except `code`, and all of them are optional. Sending
`stream_url: "********"` leaves the stored URL unchanged.

`role` and `kind` are validated against `SourceRole` / `SourceKind` on create and update.
Changing `kind` to `EXTERNAL` in a PATCH does not issue an API key; call `/sources/{id}/api-key`
afterwards. `rotate_api_key` works on a source of any kind.

### 2.6 ingest (`routes/ingest.py`)

These are the machine-to-machine endpoints. See section 3.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/ingest/events` | `X-API-Key` | Post one recognition event. Returns `RecognitionEventResult`. |
| POST | `/ingest/media` | `X-API-Key` | Upload a snapshot or crop image (201). Returns `{media_id}`. |
| POST | `/ingest/heartbeat` | `X-API-Key` | Liveness and status report. Returns `{ok: true}`. |

### 2.7 media (`routes/media.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/media/{media_id}` | AnyStaff | Stream a stored file using `FileResponse`, which supports HTTP Range requests for video seeking. Sent with `Cache-Control: private, max-age=3600` and `Content-Disposition: inline`. Returns 404 if the file belongs to another branch, has been soft-deleted (`deleted_at`) or is missing from storage. |

### 2.8 review (`routes/review.py`)

This is the manual review queue: uncertain reads, unmatched bay events and possible duplicate
visits.

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/review` | AnyStaff | List items. Query: `status` (default `OPEN`; send an empty value for all statuses), `kind`, `limit` (≤500, default 100), `offset`. Each item includes `event`, `visit` and `related_visit`. |
| GET | `/review/count` | AnyStaff | `{open: <int>}` |
| GET | `/review/{id}` | AnyStaff | One item. |
| POST | `/review/{id}/confirm-plate` | AnyStaff | Confirm or correct the plate for the item. Applies it to the event and the visit. |
| POST | `/review/{id}/assign` | AnyStaff | Attach the item's event to an existing visit. |
| POST | `/review/{id}/merge` | CounterUp | Merge two visits and close the item. |
| POST | `/review/{id}/approve` | AnyStaff | Accept as-is, for example a correct retroactive visit or a false duplicate warning. |
| POST | `/review/{id}/reject` | AnyStaff | Mark a false detection: the event becomes `IGNORED`. Can also cancel the visit. |

Request bodies:

- `ConfirmIn`: `plate` (2-24), `reason` (opt).
- `AssignIn`: `visit_id`, `reason` (opt).
- `MergeIn`: `keep_visit_id`, `remove_visit_id`, `reason` (opt; if omitted it defaults to
  `"review: <kind>"`).
- `ApproveIn`: `note` (opt).
- `RejectIn`: `reason` (3-500), `cancel_visit` (bool, default false).

Rules:

- Acting on a closed item returns 409.
- You cannot approve `UNIDENTIFIED_VEHICLE` or `INVALID_PLATE` items while the visit has no
  plate (422).
- `confirm-plate` returns 409 if no open visit exists for the plate.
- `reject` with `cancel_visit=true` goes through the normal staff status rules, so a BAY user
  cannot cancel a visit this way.

Review kinds are `LOW_CONFIDENCE`, `INVALID_PLATE`, `AMBIGUOUS_PLATE`, `NEAR_MATCH`,
`UNIDENTIFIED_VEHICLE`, `RETROACTIVE_VISIT`, `POSSIBLE_DUPLICATE_VISIT`, `CONFLICTING_READS` and
`UNMATCHED_BAY_EVENT`. Statuses are `OPEN`, `RESOLVED` and `REJECTED`.

### 2.9 billing (`routes/billing.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/prices` | CounterUp | `{current: {vehicle_type: entry}, history: [...]}` |
| POST | `/prices` | Owner | Add an effective-dated price entry (201). |
| GET | `/visits/{visit_id}/bill-draft` | CounterUp | Suggested lines from the price list, plus the existing active bill if there is one. |
| POST | `/bills` | CounterUp | Create a bill (201). If `lines` is omitted, the draft lines are used. |
| GET | `/bills` | CounterUp | List bills. Query: `status`, `q` (bill number or plate), `date_from`, `date_to`, `payment_mode`, `limit` (≤500), `offset`. |
| GET | `/bills/{id}` | CounterUp | The bill with its `lines`. |
| PUT | `/bills/{id}/lines` | CounterUp | Replace the lines. Only allowed on `UNPAID` bills. |
| POST | `/bills/{id}/pay` | CounterUp | Mark the bill paid. Can queue a WhatsApp receipt. |
| POST | `/bills/{id}/cancel` | CounterUp | Cancel the bill. Bills are never deleted. |
| GET | `/bills/{id}/receipt` | CounterUp | Receipt data: `{business: {name, address, phone, gstin}, bill, cgst_paise, sgst_paise}`. When GST applies, the tax is split into two halves (CGST and SGST). |

Request bodies:

- `LineIn`: `kind` (`BASE`/`EXTRA`/`ADJUSTMENT`, default `BASE`), `description` (1-200),
  `quantity` (1-100, default 1), `unit_paise` (−10,000,000 to 10,000,000; only `ADJUSTMENT`
  lines can be negative), `from_price_list` (opt bool), `note` (opt; required when a `BASE`
  price differs from the price list).
- `BillIn`: `visit_id`, `lines` (opt list), `notes` (opt).
- `LinesIn`: `lines` (at least 1), `notes` (opt).
- `PayIn`: `payment_mode` (`CASH`/`UPI`/`CARD`), `send_receipt` (opt bool).
- `CancelIn`: `reason` (3-500).
- `PriceIn`: `vehicle_type`, `amount_paise` (0-10,000,000), `note` (opt).

Rules (`services/billing_service.py`):

- Bill numbers look like `<branch.bill_prefix>/<FY>/<NNNNNN>`, for example `QW/2026-27/000001`.
  They are allocated from `bill_sequences` per branch and Indian financial year (April-March).
- Only one active (not cancelled) bill is allowed per visit. A second one returns 409
  `bill_exists`. The database also enforces this with a partial unique index.
- A cancelled visit cannot be billed.
- Non-owners can only bill a visit that is `WASH_COMPLETED`, `READY_FOR_PICKUP` or `DELIVERED`.
- A bill total cannot be negative.
- When `billing.counter_cancel_same_day_only` is on, counter staff can only cancel bills created
  on the same local day.
- Only the owner can cancel a paid bill for a delivered vehicle.
- GST is applied according to the `billing.gst_*` settings. The rate, GSTIN and SAC code are
  copied onto the bill when it is created.

### 2.10 notifications (`routes/notifications.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/notifications` | CounterUp | The outbox. Query: `status`, `visit_id`, `customer_id`, `limit` (≤500, default 100), `offset`. Also returns `provider: {name, is_simulated}`. Each item has a `delivery_label`, which is prefixed `SIMULATED` for the mock provider. |
| GET | `/notifications/{id}` | CounterUp | The notification plus its delivery `events`. |
| POST | `/notifications/{id}/resend` | CounterUp | Queue a manual resend as a new send group (201). |
| POST | `/notifications/simulate-inbound` | Owner | Mock provider only: simulate a customer reply such as `STOP` or `START`. Returns 409 with any other provider. |
| GET | `/templates` | CounterUp | List message templates (array). |
| POST | `/templates` | Owner | Create a template (201). |
| PATCH | `/templates/{id}` | Owner | Update a template. |
| GET | `/webhooks/whatsapp` | none | Meta webhook verification. Query: `hub.mode`, `hub.verify_token`, `hub.challenge`. Returns the challenge as text/plain, or 403. |
| POST | `/webhooks/whatsapp` | `X-Hub-Signature-256` | WhatsApp Cloud status updates and inbound messages. Returns 409 unless `QW_NOTIFICATION_PROVIDER=whatsapp_cloud`, and 403 if the signature is invalid. |

Request bodies:

- `InboundIn`: `phone` (≤20), `body` (1-500).
- `TemplateIn`: `code` (2-40), `language` (default `en`, ≤10), `provider_template_name` (2-100),
  `category` (default `UTILITY`), `body` (1-1024), `params` (list of str), `enabled` (default
  true).
- `TemplatePatch`: `provider_template_name`, `body`, `params`, `enabled`.

**Note:** the webhook handler always runs as the **first branch** (`ORDER BY branches.id LIMIT
1`). This works with one branch. A multi-branch deployment would need to route webhooks to the
correct branch.

### 2.11 analytics (`routes/analytics.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/analytics/live` | AnyStaff | Live counters for the open visits on site: `on_site`, `waiting`, `in_wash`, `bay1`, `bay2`, `wash_completed`, `ready_not_collected`, and other fields. |
| GET | `/analytics/kpis` | Owner | KPIs for `start`..`end` (both default to today), compared with a previous period. |
| GET | `/analytics/charts` | Owner | Chart series. `start` defaults to 29 days before today. |
| GET | `/analytics/export` | Owner | File download. Query: `dataset` (`visits` or `bills`), `fmt` (`csv` or `xlsx`), `start`, `end`. The export is audited as `report.export`. |

A date range where `start` is after `end`, or that is longer than 366 days, returns 422. This
document does not describe the exact KPI and chart fields; see
`services/analytics_service.py`.

### 2.12 admin (`routes/admin.py`)

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/settings` | AnyStaff | `{values, defaults}` for every business setting. |
| PUT | `/settings` | Owner | Body `{values: {key: value}}`. Returns `{values, changed}`. Unknown keys, wrong types and out-of-range values return 422. Changes are audited as `settings.update`. |
| GET | `/branch` | AnyStaff | The branch profile. |
| PATCH | `/branch` | Owner | Body `BranchPatch`: `name` (≤120), `address` (≤500), `phone` (≤20), `gstin` (empty, or matching the GSTIN regex). |
| GET | `/audit` | Owner | The audit log, newest first. Query: `action` (prefix match), `entity`, `entity_id`, `user_id`, `date_from`, `date_to`, `limit` (≤500, default 100), `offset`. |
| GET | `/alerts` | AnyStaff | Alerts that are not resolved (array). Query: `limit` (≤200). |
| POST | `/alerts/{id}/ack` | AnyStaff | Body `{resolve: bool}`. Sets the alert to `ACKNOWLEDGED`, or to `RESOLVED` when `resolve` is true. |
| GET | `/health` | none | Liveness probe: `{status: "ok"}` after a `SELECT 1`. |
| GET | `/system/health` | Owner | Server, database, storage, models, jobs, notifications, scheduler, sources, open alerts and configuration problems. |
| GET | `/system/logs` | Owner | Recent in-memory log records. Query: `limit` (≤500), `level` (default `INFO`). |

Settings keys and defaults are listed in `services/settings_service.py` (`DEFAULTS`).

`PATCH /branch` stores an empty string as `NULL` (`v or None`) for optional fields; `name` has
`min_length=1`, so `"name": ""` is rejected with 422.

### 2.13 WebSocket (`/api/v1/ws`, `api/ws.py`)

- **Auth:** the `qw_session` cookie only. The code says Bearer tokens in URLs are deliberately
  not supported because they would leak into logs.
- **Origin check:** the `Origin` header, if present, must be in `QW_CORS_ORIGINS` or be
  `http(s)://<Host>`. Otherwise the server closes the connection with code **4403**. An invalid
  or missing session closes it with code **4401**.
- **After connecting**, the server sends `{"seq":0,"topic":"hello","data":{"user_id":N}}`.
- **Client to server:** the text `ping` gets the reply `{"topic":"pong"}`. Anything else is
  ignored.
- **Server to client:** messages look like
  `{"seq": <int>, "topic": "<topic>", "data": {...}, "ts": "<UTC ISO>"}`. `seq` is a process-wide
  counter. Messages are filtered to the client's branch.
- **Delivery:** events are published only **after the database transaction commits**
  (`core/events.py`). A rolled-back change is never broadcast.
- **Backpressure:** each client has a queue of 500 messages. When it overflows, the oldest
  message is dropped and `{"topic":"resync","data":{}}` is queued. The client should then reload
  its state over REST.
- **Scaling:** the hub runs in a single process (`realtime/hub.py`). Running several API
  processes would need a shared pub/sub behind the same `publish()` signature.

Topics emitted (found by searching for `emit(` in `backend/app`):

| Topic | Emitted from | `data` |
|---|---|---|
| `visit.created` | visit_service | `id, visit_no, status, location, plate, new_vehicle` |
| `visit.updated` | visit_service, customer_service, review_service | `id` plus, from visit_service, `visit_no, status, location, plate`. Status changes also include `from_status`. |
| `recognition.event` | recognition_service | `id, source_id, source_role, plate, status, outcome, visit_id, mode, job_id` |
| `review.created` | review_service | `id, kind, visit_id` |
| `review.resolved` | review_service | `id, visit_id` |
| `customer.created` / `customer.updated` | customer_service, notification_service | `id` |
| `vehicle.created` | customer_service | `id, plate` |
| `vehicle.updated` | customer_service | `id` |
| `bill.created` | billing_service | `id, visit_id, bill_no` |
| `bill.updated` | billing_service | `id, visit_id` and sometimes `status` |
| `notification.created` | notification_service | `id, visit_id, status` |
| `notification.updated` | notification_service | `id, status` and sometimes `visit_id` |
| `source.updated` | source_service | `id` |
| `source.status` | source_service, ingest/stream_manager | `id, status` and sometimes `message` |
| `job.updated` | source_service, jobs/recognition_jobs | `id, status` and sometimes `error` |
| `job.progress` | jobs/recognition_jobs | `id, progress, frames_processed, frames_total`, plus extra fields |
| `alert.raised` | alert_service | `id, kind, message, severity` |
| `alert.updated` / `alert.resolved` | alert_service | `id` |
| `hello`, `pong`, `resync` | ws.py / hub.py | Control messages; see above. |

---

## 3. External producers (edge devices, ANPR cameras, future CCTV)

These endpoints let an on-site edge box or an ANPR camera send recognition events into the same
business pipeline as the local AI. They are in `backend/app/api/routes/ingest.py`.

### 3.1 Setup

1. The owner creates a source with `kind: "EXTERNAL"` and the right `role`, for example `ENTRY`
   or `BAY1_ENTRY`, using `POST /api/v1/sources`. The response contains `api_key`, which starts
   with `qwk_` and is **shown only once**. The server stores only its SHA-256 hash.
2. To replace a lost or leaked key, call `POST /api/v1/sources/{id}/api-key`.
3. The ingest API can be switched off with `QW_INGEST_API_ENABLED=false`. While it is off, every
   ingest call returns 503.

### 3.2 Authentication

Every request sends `X-API-Key: qwk_...`. The key identifies **one source**.

| Condition | Response |
|---|---|
| Ingest API disabled | 503 `service_unavailable` |
| Header missing, not starting with `qwk_`, or unknown | 401 `unauthorized` |
| Source disabled | 403 `forbidden` |

Ingest endpoints do not use cookies, so the CSRF header is not needed.

### 3.3 `POST /api/v1/ingest/media`

This endpoint uploads a snapshot or plate crop **before** the event that refers to it.

- Multipart field `file`. The maximum size is 10 MB, and the file must be an image that OpenCV
  can decode.
- The server re-encodes the image as JPEG (quality 90), which strips metadata and anything
  embedded in the file. It stores it as `MediaKind.SNAPSHOT` with retention class `OPERATIONAL`
  and links it to the calling source.
- The response is `201 {"media_id": <int>}`. Use this id as `snapshot_media_id` or
  `plate_crop_media_id` in the event.

### 3.4 `POST /api/v1/ingest/events`

The body is `RecognitionEventIn` (`backend/app/schemas/events.py`):

| Field | Type | Default | Meaning |
|---|---|---|---|
| `event_uid` | str, 4-64 (**at most 52 for ingest**) | random hex | Idempotency key generated by the producer. See 3.5. Always send it, because the random default gives you no idempotency. |
| `source_id` | int, opt | – | **Ignored for ingest:** it is replaced with the source bound to the API key. |
| `source_code` | str, opt | – | **Ignored for ingest:** it is set to null. |
| `event_type` | `PLATE_READ`, `VEHICLE_NO_PLATE` or `MANUAL_ENTRY` | `PLATE_READ` | The kind of observation. If no usable plate text is present, the server stores `VEHICLE_NO_PLATE` whatever you send. |
| `method` | `ANPR_PIPELINE`, `EXTERNAL_DEVICE`, `MANUAL` or `SIMULATED` | `ANPR_PIPELINE` | How the reading was produced. External devices should send `EXTERNAL_DEVICE`. See the note below about `MANUAL`. |
| `origin` | `AUTOMATIC`, `MANUAL`, `UPLOADED` or `SIMULATED` | `AUTOMATIC` | Shown in the UI so simulated data is not mistaken for live data. `MANUAL` is rewritten to `AUTOMATIC` for ingest. |
| `mode` | `OPERATIONAL` or `RECOGNITION_ONLY` | `OPERATIONAL` | `RECOGNITION_ONLY` events are stored but never change visits. |
| `plate_raw` | str ≤40, opt | – | Plate text as read. The server normalises and validates it against Indian plate formats. |
| `vehicle_type` | str, opt | – | For example `CAR` or `BIKE`. |
| `detection_confidence` | float 0-1, opt | – | Vehicle detector confidence. |
| `plate_detection_confidence` | float 0-1, opt | – | Plate detector confidence. |
| `ocr_confidence` | float 0-1, opt | – | OCR confidence. The acceptance gate uses this value. If it is missing, the read is **not** auto-accepted. |
| `char_confidences` | list[float], opt | – | Confidence for each character. |
| `observations` | int ≥1 | 1 | Number of frames aggregated into this event. |
| `agreement` | float 0-1, opt | – | Share of the readings that agree with the chosen text. If it is below `recognition.min_agreement`, the event goes to review. |
| `support` | int ≥0, opt | – | Number of independent readings (engines × frames) of exactly this plate. Leave it out if you do not know it. If it is present and below `recognition.min_support`, the stricter `recognition.uncorroborated_threshold` applies. |
| `alternatives` | list[object], opt | – | Other candidate readings. Stored as JSON. |
| `track_id` | str ≤40, opt | – | The producer's tracker id. |
| `direction` | str ≤10, opt | – | Direction of travel, if known. |
| `captured_at` | datetime, **required** | – | When the vehicle was observed. **Must include a timezone offset.** Deduplication and visit timestamps use this time. |
| `snapshot_media_id` | int, opt | – | The id from `/ingest/media`. It must belong to the same source, otherwise 422. |
| `plate_crop_media_id` | int, opt | – | Same rule as `snapshot_media_id`. |
| `job_id` | int, opt | – | **Ignored for ingest:** it is set to null. |
| `engine` | object, opt | – | Model names and versions, stored as JSON. |

Response (`RecognitionEventResult`):

```json
{"id": 812, "event_uid": "src7:cam1-000123", "processing_status": "APPLIED",
 "outcome": "...", "visit_id": 305, "plate_canonical": "KL07AB1234", "duplicate": false}
```

`processing_status` is one of the following:

| Value | Meaning |
|---|---|
| `APPLIED` | Created or changed a visit. |
| `DUPLICATE` | Suppressed by the debounce window. |
| `NEEDS_REVIEW` | A review item was created. |
| `IGNORED` | No visit change, for example a recognition-only event or a diagnostic source. |
| `FAILED` | Processing error. The event is kept and `outcome` holds the error. |
| `PENDING` | Not processed yet. |

The HTTP status is 200 for every one of these.

What happens next depends on the source role (`services/recognition_service.py`): an `ENTRY`
source creates a visit, while bay roles advance an open visit or create a retroactive one.
Reads that are not confident go to the review queue. An event for the same plate at the same
role within `dedup_window_seconds` is marked `DUPLICATE`; the default window is 600 s for entry
and 120 s for bays.

### 3.5 Idempotency

- `recognition_events.event_uid` is **unique across the whole table**.
- For ingest, the server prefixes the producer's key with the source:
  `event_uid = "src{source_id}:{your_uid}"`. Two devices can therefore use the same raw uid
  without colliding, and one device cannot find out about another device's events. Your uid
  must be 52 characters or fewer, so that the prefixed value fits in 64 (422 otherwise).
- If you post the same `event_uid` again, nothing is processed a second time. The server returns
  the stored event with `duplicate: true`. Devices can therefore safely retry or replay events
  from a buffer after a network outage.
- Note the difference between the response's `duplicate: true`, which means "this exact event
  was already received", and `processing_status: "DUPLICATE"`, which means "a different event
  for the same plate was seen within the debounce window".

### 3.6 `POST /api/v1/ingest/heartbeat`

Body `HeartbeatIn`: `status` (opt str), `message` (opt, ≤500).

The server updates `last_seen_at` and sets the source status to `status` if it is a valid
`SourceStatus` (`IDLE`, `ONLINE`, `OFFLINE`, `DISABLED`, `ERROR`), otherwise to `ONLINE`. It
also resolves any open `SOURCE_DOWN` alert for the source.

For non-virtual sources, the scheduler raises a `SOURCE_DOWN` alert when no heartbeat, frame or
event has arrived for `health.source_offline_seconds` (default 120). A posted event also updates
`last_seen_at`.

### 3.7 curl example

```bash
KEY="qwk_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
BASE="https://wash.example.local/api/v1"

# 1. optional: upload the snapshot
MEDIA_ID=$(curl -s -X POST "$BASE/ingest/media" -H "X-API-Key: $KEY" \
  -F "file=@snapshot.jpg" | python -c "import sys,json;print(json.load(sys.stdin)['media_id'])")

# 2. post the event
curl -s -X POST "$BASE/ingest/events" \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{
        "event_uid": "cam1-20261216-000123",
        "method": "EXTERNAL_DEVICE",
        "plate_raw": "KL 07 AB 1234",
        "vehicle_type": "CAR",
        "ocr_confidence": 0.93,
        "observations": 6,
        "agreement": 0.83,
        "captured_at": "2026-12-16T09:41:07+05:30",
        "snapshot_media_id": '"$MEDIA_ID"'
      }'

# 3. heartbeat (e.g. every 30-60 s)
curl -s -X POST "$BASE/ingest/heartbeat" -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" -d '{"status":"ONLINE"}'
```

### 3.8 Notes for producer implementers

- Devices cannot claim staff authority: the route rewrites `origin: MANUAL` to `AUTOMATIC` and
  `method: MANUAL`/`SIMULATED` to `EXTERNAL_DEVICE`, so device reads always go through the
  confidence/corroboration policy (`test_api.py::test_external_ingest_with_api_key`).
- A device can also send `mode: "RECOGNITION_ONLY"`. Such events are stored but do not affect
  visits.
- `captured_at` is used for deduplication and for visit timestamps, so the device clock must be
  synchronised (NTP).

---

## 4. Additions on branch `critical-fixes` (2026-12-19)

All endpoints require a staff session and the `X-Requested-With` header on mutations, as above.

### Vehicle category

`POST /api/v1/visits/{id}/category`, body `{"vehicle_type": "AUTO", "reason": "optional"}`.
- Confirms or corrects the category.
- Sets status `CONFIRMED`, source `STAFF`, and records who confirmed it and when.
- Updates the registered vehicle (if any) and that vehicle's other open visits.
- Reprices an unpaid bill.
- If the bill is **paid** and the type changes: owner only, with a reason (`409 bill_paid` otherwise). The paid bill itself is never edited.

Visit objects now include:
- `vehicle_type_status`, `vehicle_type_source`, `vehicle_type_confirmed_by`, `vehicle_type_confirmed_at`;
- `ai_vehicle_class`, `ai_vehicle_type`, `ai_vehicle_confidence`;
- `bay1_entered_at`, `bay1_completed_at`, `bay2_completed_at`.

### Billing

- `GET /api/v1/visits/{id}/bill-draft` adds `price_pending`, `pending_reason`, `vehicle_type`, `vehicle_type_status`, `vehicle_type_source`, `ai_vehicle_class` and `prices` (price list, in paise). The draft has no BASE line while the type is unknown.
- `POST /api/v1/bills` accepts `confirm_vehicle_type`, which confirms the category in the same request. If the category is still unconfirmed, it returns `409 vehicle_type_unconfirmed` with `details.vehicle_type` and `details.vehicle_type_status`.

### Bays

- **`POST /api/v1/visits/{id}/bay-done`**, body `{"bay": "BAY_1"}`: Bay 1 work finished. The vehicle stays in Bay 1 as *waiting to transfer*. Idempotent.
- **`POST /api/v1/visits/{id}/location`**, body `{"location": "BAY_2", "reason": null, "force": false, "expected_version": 7}`:
  - A move into a full bay returns `409 bay_occupied`, with `details.occupants` (`visit_id`, `visit_no`, plate).
  - `force: true` requires a reason. It records the move without evicting the occupant, flags both visits `BAY_CONFLICT` and opens a review item.
- **`GET /api/v1/bays/occupancy`** returns:
  - `bays`: a list of `{bay, capacity, occupants, free, over_capacity}`;
  - id lists: `waiting`, `waiting_to_transfer`, `wash_completed`, `ready_for_pickup`, `conflicts`, `unknown_location`, `category_unconfirmed`, `needs_review`;
  - `visits`: a map from id to visit object;
  - `logical: true`, meaning occupancy is derived from events, not sensed.

### Recognition

- `POST /api/v1/recognition/events` accepts an optional `vehicle_class` (raw detector class, up to 24 characters).
- Event outcomes may end with `; visit enriched: …` when a duplicate added missing data to the visit.
- Detection JSON includes per-reading `variant` (`original` / `enhanced`), a `selection` object (candidates and the reason for the choice) and `plate_analysis.registration_form`.

### Review

- New kinds: `BAY_CONFLICT` (resolve with `approve`, which clears the flags) and `PLATE_ONLY_READ`.

# Security and privacy audit

Audit date: 2026-12-16. Branch `audit-improvements`; the baseline is tag `baseline-pre-audit` (915a11a).

## 1. Method

* **Read-only code review** of `backend/app` by an independent reviewer. The reviewer did not open `.env` files and did not run the server. Python checks confirmed:
  * the installed Starlette multipart limits;
  * the Argon2 parameters (t=3, m=64 MiB, p=4);
  * phone masking and URL masking.
* `git log -p` was scanned for secret patterns. It found only placeholders.
* Each finding was re-checked against the code. Fixed findings have a regression test that fails on the baseline.
* **Browser checks** of role restrictions with Playwright: see BROWSER_TEST_RESULTS.md.
* **Not done:**
  * No dependency CVE scan. `pip-audit` and `npm audit` need network access to advisory databases and were not run.
  * No penetration test of a deployed instance.
  * No load or DoS testing beyond the specific tests listed below.

No Critical findings. Two High, six Medium, twelve Low and seven Informational findings.

## 2. Findings and status

| ID | Sev | Finding | Status | Fix / evidence |
|---|---|---|---|---|
| H1 | High | BAY users could rebuild customers' full phone numbers by digit search, and saw customer names | **Fixed** | BAY gets no name and no phone; "registered: yes/no" only (`serialize.name_for`/`phone_for`). BAY search is by plate only. BAY visit list is limited to today. Tests: `test_bay_role_sees_no_customer_name_or_phone`, `test_bay_visit_history_is_limited_to_today`, plus the browser BAY flow. |
| H2 | High | Development accounts with published passwords survive a switch to production | **Fixed** | In production, bootstrap disables every dev account whose password still verifies and revokes its sessions. Test: `test_production_disables_dev_accounts_that_keep_the_published_password`. |
| M1 | Med | Lockout reveals which accounts exist; no per-IP throttle; owner can be locked out | **Fixed / residual** | One generic message for unknown, wrong, locked and disabled accounts. Per-IP throttle: 20 failures per 15 min → 429. An owner password reset unlocks an account. **Residual:** an attacker on the LAN using many IP addresses can still keep one account locked; the throttle is in memory and per process. Test: `test_login_failures_are_indistinguishable_and_throttled_per_ip`, `test_owner_password_reset_unlocks_a_locked_account`. |
| M2 | Med | Login held the SQLite write lock during Argon2 | **Fixed** | Lookup and verify run in a read session; a short write follows. GETs use DEFERRED read sessions. Test: `test_reads_and_websocket_not_blocked_by_a_long_write` (the baseline waited about 10 s). |
| M3 | Med | No request-body limits; bodies read before auth | **Fixed (app layer)** | `BodyLimitMiddleware`: 1 MiB default; upload routes get the configured maximum + 1 MB, and require credentials *before* the body is read. Limits are enforced while streaming (no Content-Length needed). Test: `test_request_body_limits_apply_before_parsing_and_auth`. A reverse-proxy limit is still recommended (deployment). |
| M4 | Med | Customer erasure left personal data behind | **Mostly fixed / residual** | Also redacted: `NotificationEvent.payload/detail`, inbound messages matched to the customer or sent from their phone. **Residual (legal decision needed):** plate history on visits and bills, bill and visit notes, vehicle snapshots, and backups. Bills may need to be kept for GST (CGST Act s.36: 72 months). Test: `test_erasure_removes_phone_from_status_payloads_and_unmatched_replies`. |
| M5 | Med | No retention for non-customer plates | **Fixed (partial)** | Plate text of passer-by events (no visit, no matched vehicle) is cleared after `unregistered_read_days`. Inactive customers are erased after the configured years. **Residual:** audit-log IPs and notification history have no retention limit. Test: `test_passerby_plate_text_is_removed_after_the_retention_period`. |
| M6 | Med | COUNTER could discount a bill to ₹0 with no reason | **Fixed** | `from_price_list` is computed on the server. Negative adjustments need a note (≥ 3 characters). Non-owners are capped at `billing.max_counter_discount_percent` (default 20 %). Test: `test_discounts_need_a_reason_and_counter_limit`. |
| L1 | Low | Image decompression bomb decoded before the size check | **Fixed** | Header-only PIL check (≤ 60 MP) before `cv2.imdecode`, for uploads and ingest snapshots. Test: `test_image_decompression_bomb_is_refused_before_decoding`. |
| L2 | Low | Camera credentials in URL query strings not masked, visible to BAY | **Fixed** | `mask_secret_url` masks userinfo and every query value. Test: URL-masking cases. |
| L3 | Low | WebSocket not re-checked after logout or disable | **Fixed** | Session re-validated every 30 s (on ping) → close 4401. The UI returns to sign-in. Test: `test_websocket_closes_after_logout`. |
| L4 | Low | Device ingest could post far-future events; heartbeat could hide outages | **Fixed** | `captured_at` more than now + 5 min → 422. Heartbeat accepts only ONLINE/ERROR and cannot clear DISABLED. Tests in `test_api`. **Residual:** no per-key rate limit, no HMAC request signing. |
| L5 | Low | Data-access export incomplete | **Fixed** | Export now includes notes, marketing consent, ownership history, received messages, camera sightings and image references. Test: `test_customer_export_covers_all_personal_data_categories`. |
| L6 | Low | CSV formula injection: tab, CR and full-width prefixes | **Fixed** | `_cell_safe` covers `= + - @ \t \r`, their full-width forms, and leading whitespace (CSV and XLSX). |
| L7 | Low | Session token returned in the login JSON | **Fixed** | Returned only when `return_token: true` (API clients). The browser relies on the httpOnly cookie. |
| L8 | Low | Weak password policy; `must_change_password` never enforced | **Open** | Minimum is 8 characters with letters and digits. Recommend ≥ 12 characters, forcing the change on first login, and a breached-password check. |
| L9 | Low | Placeholder secret accepted; dev CORS origins in production | **Fixed** | Production refuses a secret key that starts `dev-only`, contains `change-me`, or is under 32 characters, and refuses localhost CORS origins. Test: config placeholder cases. **Residual:** CSP `connect-src ws: wss:` is broader than needed. |
| L10 | Low | Media cacheable on shared tablets | **Fixed** | `Cache-Control: private, no-store`. |
| L11 | Low | Payment and bill-sequence races on PostgreSQL | **Open (PostgreSQL only)** | Safe on SQLite (serialised writers). Must be fixed before any PostgreSQL deployment; see INFRASTRUCTURE_MIGRATION_PLAN.md. |
| L12 | Low | SQL parameters (phone numbers) in tracebacks | **Fixed** | `hide_parameters=True` in production. |
| I1 | Info | Stream URLs give SSRF and local-file reach through FFmpeg | **Fixed (scheme)** | RTSP sources allow only rtsp, rtsps, http and https. FILE sources reject URLs and the FFmpeg `concat:`, `data:`, `pipe:` and `subfile:` protocols. **Residual:** the owner can still point at any LAN host. |
| I2 | Info | Untrusted video decoded in-process by FFmpeg | **Open (risk accepted for now)** | Recommend a sandboxed decode subprocess with resource limits. Keep opencv updated. |
| I3 | Info | Model names allow path traversal; models path disclosed | **Fixed** | Names must match `[A-Za-z0-9][A-Za-z0-9._-]{0,99}` with no `..`. |
| I4 | Info | Disabled account confirmed a correct password | **Fixed** | Same generic message (see M1). |
| I5 | Info | Security headers missing on unhandled 500 responses | **Open** | Minor. A pure-ASGI header middleware would cover it. |
| I6 | Info | .gitignore gaps | **Fixed** | `.env.*` (except `.env.example`) and `*.db` added. |
| I7 | Info | Consent is asserted by staff only | **Open (process)** | Recommend a WhatsApp double opt-in, or a signed or recorded notice acknowledgement. |

## 3. Checked and found adequate

* **Passwords and sessions:**
  * Argon2id with rehash on login, and a dummy-hash verify for unknown users to equalise timing.
  * A server-side session id is checked on every request.
  * Logout, password change and disable revoke sessions.
  * JWT algorithm pinned to HS256.
* **Cookie and CSRF:**
  * Cookie is HttpOnly, SameSite=Strict, and Secure is enforced in production.
  * The CSRF header is required on every cookie-authenticated unsafe method.
  * CORS uses an explicit origin list.
* **WebSocket:** Origin is checked, auth is cookie-only, broadcasts are branch-filtered, and payloads contain no names or phone numbers.
* **RBAC:**
  * Every route has a role dependency, and branch scoping is applied in every service.
  * Customer endpoints are COUNTER and above; erasure and export are OWNER only.
* **Ingest:**
  * 256-bit API keys stored as SHA-256 hashes.
  * The source is taken from the key, never from the request.
  * MANUAL origin is downgraded, and `event_uid` is namespaced per source.
* **WhatsApp webhook:** HMAC-SHA256 with `compare_digest`, verified before JSON parsing. Inbound messages are de-duplicated.
* **Uploads:**
  * File type comes from magic bytes and must match the extension.
  * Storage keys are server-generated UUIDs, with a path-escape guard.
  * Media is served only to authenticated users, with `nosniff`.
* **SQL:** ORM only, with bound parameters.
* **Templates:** no template engine, so no server-side template injection.
* **Errors and docs:** generic error messages; OpenAPI docs are disabled in production.
* **Secrets:** stream URLs are Fernet-encrypted at rest. `.env` files are git-ignored, and no secrets were found in the git history.

## 4. Controls that cannot be validated without the real deployment

These are **not tested**. They are the operator's responsibility and are listed in DEPLOYMENT.md:

* **Transport:** HTTPS termination and certificates; reverse-proxy body-size limits; `--proxy-headers` / `FORWARDED_ALLOW_IPS` so client IPs (throttle, audit) are correct.
* **Environment:** that `QW_ENVIRONMENT=production` is actually set. Development mode keeps the dev accounts and the API docs.
* **Network:** firewalling of port 8000, a camera VLAN, Wi-Fi security for the tablets, and LAN exposure when using `start.ps1 -Lan`.
* **Data at rest:** backup encryption, rotation and restore testing; removing erased customers from backups.
* **Host hardening:** Windows account rights, disk encryption for `data/` and `.env`, patching, and BAY tablet kiosk lockdown with auto-logout.
* **WhatsApp:** Meta app-secret handling and public exposure of the webhook.
* **Dependencies:** a CVE scan (`pip-audit -r backend/requirements.txt`, `npm audit`). OpenCV/FFmpeg, Pillow and onnxruntime parse untrusted input and matter most.

## 5. Verdict

The application-level security controls are adequate for a single-site LAN deployment once the deployment controls in §4 are in place.

Open before commercial delivery:

* L8 (password policy);
* M4 residual (a legal decision on retaining plates, bills and images after erasure);
* I7 (consent evidence);
* L11, only if PostgreSQL is used;
* a dependency CVE scan.

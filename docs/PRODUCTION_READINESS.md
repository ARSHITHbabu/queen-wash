# Production readiness checklist

Audience: the owner and the engineer signing off go-live. Status key: ✅ done and verified in this build · 🟡 implemented, needs verification in the real environment · ❌ not done (blocker or required task) · ➖ decision for the business.

## Blockers (must be resolved before commercial use)

| # | Item | Status | Notes |
|---|---|---|---|
| B1 | Plate-detector weights licence | ❌ | Weights licence unclear (MODEL_SELECTION.md). Obtain clarification or replace. |
| B2 | Recognition accuracy on the branch's own cameras | ❌ | Only measured on ~30 internet photos. Collect and label real footage, evaluate on a held-out set, set the acceptance thresholds from that wrong-accept rate. |
| B3 | HTTPS | ❌ | Required for `QW_COOKIE_SECURE=true`; the app refuses to start in production without it set. |
| B4 | Real WhatsApp provider tested | ❌ | Cloud API code exists, untested. Templates need Meta approval. |
| B5 | Legal review: DPDP consent notice, retention periods, CCTV signage | ➖ | Placeholders in Settings. |
| B6 | Backups configured and a restore tested | ❌ | See DEPLOYMENT.md §7. |

## Security controls

| Control | Status | Evidence |
|---|---|---|
| Passwords hashed with Argon2id; strength check; lockout after 5 failures | ✅ | `core/security.py`, `services/auth_service.py`; tests `test_lockout_after_repeated_failures`, `test_wrong_password_is_generic` |
| Server-side sessions, revocable; logout revokes; password change revokes other sessions | ✅ | `test_logout_revokes_session`, `test_password_change_revokes_other_sessions` |
| httpOnly, SameSite=Strict session cookie; `Secure` flag in production | ✅ / 🟡 | `test_session_cookie_flags`; Secure only meaningful behind HTTPS |
| CSRF defence for cookie-authenticated writes | ✅ | `test_csrf_header_required_for_cookie_writes` |
| Role-based access in API and services (OWNER/COUNTER/BAY) | ✅ | `test_role_permissions`, `test_bay_staff_cannot_deliver` and others |
| Data minimisation: BAY sees masked phones and no bills | ✅ | `test_bay_role_sees_masked_phone` |
| Secrets never returned by the API (password hashes, API key hashes, stream URLs) | ✅ | `test_secrets_never_returned` |
| Camera stream URLs encrypted at rest | ✅ | Fernet, `QW_ENCRYPTION_KEY` |
| Upload validation (content sniffing, size limit, decode check) | ✅ | `test_media_requires_auth_and_rejects_fake_images` |
| Media only served to logged-in staff, `private` caching | ✅ | same test |
| Security headers (CSP, X-Frame-Options, nosniff, Referrer-Policy) | ✅ | `test_security_headers` |
| WebSocket requires a session and checks Origin | ✅ | `test_websocket_requires_session` |
| Edge ingest: per-source API keys, stored hashed, shown once, rotatable | ✅ | `test_external_ingest_with_api_key` |
| WhatsApp webhook signature verification (HMAC-SHA256) and constant-time verify token | 🟡 | Implemented; not exercised against Meta |
| Production start refuses missing secret/encryption key or insecure cookies; dev accounts refused | ✅ | `core/config.py validate_for_runtime`, `bootstrap.py`; owner creation script tested in production mode |
| Model files verified against pinned SHA-256 on setup | ✅ | `scripts/download_models.py` |
| Audit log of staff changes (before/after, user, IP) | ✅ | Settings → Audit log; `test_correct_plate_records_audit` |
| Rate limiting beyond login lockout | ❌ | Add at the reverse proxy (e.g. Caddy/nginx limits) |
| TLS, firewall, OS hardening, disk encryption on the server | ❌ | Deployment environment |
| Camera network isolation (VLAN, no internet exposure, changed default camera passwords) | ❌ | Deployment environment |
| Penetration test / dependency vulnerability scan | ❌ | Run `pip-audit` and `npm audit` in CI; external test before go-live |
| Secrets in a secrets manager instead of `.env` | ➖ | `.env` is acceptable on a locked-down single server |

## Reliability and operations

| Item | Status | Notes |
|---|---|---|
| Data persists across restarts | ✅ | `test_data_persists_across_restart`; demo scenario K |
| Schema migrations run automatically and are reversible | ✅ | `test_policy_and_migrations.py` (upgrade/downgrade matches models) |
| Jobs survive restarts (re-queued) | 🟡 | Implemented in `jobs/runner.py`; not covered by a test |
| Notification outbox with retries; consent re-checked at send time | ✅ | `test_notifications.py`; demo scenario I |
| Camera offline alerts (no events/heartbeat for 2 min) | 🟡 | Implemented; only tested with virtual/external sources |
| Health page (DB latency, storage, models, jobs, scheduler, sources, alerts) | ✅ | System Health page; `/api/v1/system/health` |
| Run as a service with automatic restart | ❌ | NSSM / systemd (DEPLOYMENT.md §3) |
| External monitoring / alerting (uptime, disk space) | ❌ | e.g. uptime check on `/api/v1/health` |
| Log rotation / shipping | ❌ | Logs go to stdout and an in-memory buffer shown on the Health page |
| PostgreSQL tested | ❌ | Optional for one branch |
| Load test with the real number of cameras | ❌ | Measure CPU per camera on the branch hardware |

## Business configuration before go-live

| Item | Status |
|---|---|
| Real prices per vehicle type | ➖ (defaults are illustrative) |
| GSTIN, business name/address, receipt footer | ➖ |
| Whether GST applies; receipt format reviewed by an accountant | ➖ |
| Message template wording (English/Malayalam) and Meta approval | ➖ |
| Overstay thresholds, ready delay, opening hours | ➖ |
| Staff accounts created; development accounts disabled; owner password ≥12 chars | ❌ |
| Staff training: review queue, manual check-in when cameras/AI are down | ❌ |

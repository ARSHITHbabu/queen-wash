# Changelog

All changes on branch `audit-improvements`, relative to tag `baseline-pre-audit` (commit 915a11a). To roll back any change, `git revert <commit>`. To roll back everything, `git checkout baseline-pre-audit`. Every commit passed the fast test suite when it was made.

## Audit release (2026-12-16)

### Recognition accuracy
* **Probably-truncated plate reads go to review** (809de7a). A reading whose serial has fewer than 4 digits, or which has no series letters, is no longer auto-accepted. Staff confirm it instead. The text is never changed, and manual entry is unaffected.
  * Measured on the Bapatla test split: wrong auto-accepts 24 → 10 of 487 images; correct auto-accepts 181 → 177.
  * See ACCURACY_IMPROVEMENTS.md.
* **Plate detector:** see "Model changes" below.

### Tracking and video
* **Gap-aware tracker prediction** (fc95292). Fewer ID switches when detections drop out. No cell regressed in the synthetic evaluation (TRACKING_EVALUATION.md).
* **RTSP timeouts** (5fe1a47). A dead camera now fails in about 5 s instead of 30 s per attempt. TCP transport by default.

### Reliability
* **SQLite lock contention fixed** (26f61ad). Reads use DEFERRED read-only sessions, and no blocking database calls run on the event loop. Removes the HTTP 500 "database is locked" errors seen under concurrent use.
* **WhatsApp sends are never automatically repeated when the outcome is unknown** (3d221a4). New SENDING and UNCERTAIN states, with an owner alert for UNCERTAIN.

### Security and privacy
* **BAY role:**
  * No customer names or phone numbers; plate-only search; visit list limited to today (eebd901, 711ae98).
* **Accounts and login:**
  * Production disables development accounts that still use their published passwords (eebd901).
  * Placeholder secrets and dev CORS origins are rejected in production (eebd901).
  * Login: one generic failure message, a per-IP throttle (429), and password verification outside the database write lock (8e4e4f0).
  * An owner password reset also unlocks a locked account (5104050).
  * The login token is returned only on explicit request (6b41460).
* **Request and input hardening** (4c10f2d):
  * request body limits enforced before parsing and authentication;
  * image header check before decoding;
  * camera URL query masking;
  * spreadsheet-cell hardening.
* **Billing controls:** media `no-store`, discount reasons, and a cap on counter discounts (4c10f2d).
* **Erasure and retention** (267bfc4, b1732ed):
  * Erasure also covers WhatsApp status payloads and unmatched replies.
  * Plate text of passers-by expires.
  * Inactive customers are erased after the configured period.
* **Device ingest:** devices cannot post future-dated events or disable a source through a heartbeat (b1732ed).
* **Allow-lists** (6b41460):
  * camera URL scheme allow-list;
  * model-name validation;
  * no SQL parameters in production logs.
* **Sessions:** WebSocket sessions are re-validated every 30 s (7f6f2b4).
* **Data export:** the DPDP data-access export is complete (711ae98).

### Tooling and evidence
* `scripts/eval_dataset.py`: a leakage-free dataset evaluation on separate calibration and test splits (grouped by vehicle), with confidence intervals (83e93e5).
* `scripts/eval_tracker.py`: a synthetic tracking evaluation (fc95292).
* `scripts/bench_streams.py`: a multi-camera throughput benchmark.
* `scripts/generate_bom.py`: a software and model bill of materials (472321c).
* `scripts/download_models.py`: fetches the tinylens detectors pinned to a Hugging Face commit and SHA-256 (da40765).
* `scripts/browser_test.py`: 11 browser flows across all 14 pages (eebd901).
* Development environment: 15 orphan packages removed, including `av` with GPL x264/x265 DLLs (472321c).

### Experiments not adopted (negative results)
* **Hungarian assignment** in the tracker: mixed results, no net gain (TRACKING_EVALUATION.md §4).
* **Minimum per-character confidence gate:** never selected by the calibration search. Once the format gate is on, it removes no wrong accepts without also removing correct ones (ACCURACY_IMPROVEMENTS.md).

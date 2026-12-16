# Known limitations

Audience: the owner and whoever takes this to production. This lists what is missing, unverified or weak **as of this build**. "Not tested" means no automated or manual test exercised it.

## Recognition accuracy and models

| Limitation | Impact | What to do |
|---|---|---|
| **Plate-detector weights have no clear commercial licence** (open-image-models YOLOv9; author unsure, trained with GPL-3.0 code on web-scraped data). | Legal risk in commercial production. Shown in red on the AI Recognition and System Health pages. | Get written clarification or train a replacement (MODEL_SELECTION.md). |
| **No model was trained on Indian plates.** fast-plate-ocr's maintainer says India was not in its training data; it often drops the last character. | Measured on 29 labelled plates in 28 photos: 83 % of plates read correctly, 76 % auto-accepted, 0 wrong auto-accepts under the current policy, mean character accuracy 0.88 (docs/evaluation/ANPR_EVALUATION.md). Real CCTV will differ. | Fine-tune on Indian data; re-evaluate on held-out branch footage. |
| Evaluation set is small (≈30 photos) and the acceptance policy was tuned on it. | Accuracy figures are optimistic and have wide uncertainty. | Build a held-out test set of ≥500 real branch reads. |
| Two-line plates rely on RapidOCR line detection; fast-plate-ocr has no multi-row support. | Two-line bike/auto/lorry plates fail more often (see failures in the evaluation). | Fine-tuning; possibly a row-splitting step. |
| CPU latency ~1.4 s median per image (p90 2.7 s); video ~2.4 processed frames/s at the default sampling on an i7-1165G7. | One CPU can handle a few cameras at low sample rates, not many cameras at full frame rate. | Lower `video_sample_fps`, use YOLOX-tiny, OpenVINO, or an edge device per camera. |
| Distant plates in wide street shots are not read (Kochi traffic video: 11 vehicle detections, 0 plates). | Cameras must be positioned for plates (close, frontal). | Camera placement guidance in DEPLOYMENT.md. |
| Vehicle type comes from COCO classes: autos are often detected as "truck"/"car", vans as "truck". | Wrong default price picked for a vehicle type. | Staff correct the type on the visit (one tap); a fine-tuned classifier later. |
| Tracker is a simple IoU tracker (no appearance features). | Occluding/overlapping vehicles can swap or split tracks; mitigated by per-plate de-duplication windows. | ByteTrack/OC-SORT with Kalman filter, or edge-device tracking. |
| A NumPy "Mean of empty slice" RuntimeWarning appears during some OCR runs; source not identified (probably inside RapidOCR). | Cosmetic in logs so far; results unaffected in tests. | Investigate. |

## Cameras and input

- **No real CCTV/RTSP camera was connected.** RTSP, webcam and looping-file sources are implemented (`backend/app/ingest/stream_manager.py`) but only uploads and virtual sources were exercised end to end.
- Live stream workers are **not restarted automatically** after the server restarts; the owner presses Start on the Sources page.
- Annotated videos are written as VP8 WebM because OpenCV's H.264 encoder is unavailable on Windows without an extra DLL.
- External edge-device ingestion (`/api/v1/ingest/*`) is tested with the API but not with a real device.

## Messaging

- **WhatsApp is simulated.** The mock provider stores messages and marks every status "SIMULATED"; nothing is sent. Phone numbers ending in `0000` simulate failures.
- The WhatsApp Cloud API provider and webhook (signature check, status updates, STOP/START replies) are written but **not tested against Meta** — no credentials were available. Message templates must be approved by Meta before use.

## Data, privacy and compliance

- Retention purges expired media, images of unregistered vehicles and their plate reads, and old sessions. **Inactive-customer purging (`retention.inactive_customer_years`) is not implemented** — the setting exists but nothing acts on it; customers can be anonymised manually by the owner.
- Retention periods and the consent notice text are placeholders pending legal review under the DPDP Act 2023.
- GST receipt format (CGST/SGST split, SAC 999799, invoice numbering per financial year) follows common practice but **has not been reviewed by an accountant**. GST is off by default.
- Default prices are illustrative.

## Platform and operations

- Single process: web server, jobs and scheduler share one Python process. Running several web workers would duplicate the scheduler and split the WebSocket hub (see DEPLOYMENT.md).
- SQLite is fine for one branch; PostgreSQL is supported by the code (SQLAlchemy/Alembic) but **not tested**.
- No HTTPS, backups, monitoring or log shipping are set up (local run). `-Lan` exposes plain HTTP.
- `setup.sh` / `start.sh` (Linux/macOS) are untested.
- One branch per installation in the UI; the data model has `branch_id` everywhere, but multi-branch screens and per-branch staff assignment are not built.
- The web app is one ~1 MB JavaScript bundle (≈280 kB gzipped); no route-level code splitting yet.

## PRD features not built or only partly built

From the requirements review ([REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md)):

- **Offline buffering (CAM-08):** no edge-side outbox and no offline queue for tablet taps; the PRD's edge/cloud split is replaced by one on-site server. WhatsApp sends give up after 3 attempts (back-offs 30 s and 120 s, so about 2.5 minutes) — an internet outage longer than that needs a manual Resend. Raise `notifications.max_attempts` (and extend `retry_backoff_seconds`) for branches with unreliable internet.
- **Camera-down alerts (CAM-07)** appear in the app for the owner only; nothing is pushed to a phone, and counter/bay screens show no alert.
- **Personal PINs on shared bay tablets (blueprint D19)** are not built: overrides are attributed to the logged-in tablet account, not the person.
- **Bay occupancy detection (CAM-06)**, ONVIF discovery, OTP login, the owner's daily WhatsApp summary (NOT-08) and the WhatsApp auto-reply (D21) are not implemented.
- No check-in/welcome message is sent when a customer is registered after the visit started.
- Visit merge is only reachable from review-queue suggestions; exports cover visits and bills only; the bay board does not show the customer's visit count.
- **Customer erasure** removes name and phone everywhere (including audit-log values) but keeps plate text and images on past visits — needs a legal decision.
- Plate text of unregistered vehicles' reads stays on events/visits after their images are purged.
- Date filters and reports always use Asia/Kolkata, ignoring the branch timezone column; the WhatsApp webhook acts on the first branch; staff email/phone and event ids are unique across branches. All fine for one Kerala branch, must change for multi-branch.
- KPI calculations are only smoke-tested (endpoints return 200), not checked against known values. Vehicle transfer, merge, overstay alerts, camera health, retention, signed webhooks and the owner's delivery override have no dedicated tests.

## UI gaps reported during development

- Vehicle ownership history shows customer ids, not names.
- The customer page has no bills list (the bills API has no customer filter).
- Region/trigger-line editing is done on the latest snapshot, not on a live frame.
- Message templates are editable by the owner, but there is no preview with real visit data.

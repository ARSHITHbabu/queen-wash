# Known limitations

**Audience:** the owner and whoever takes this to production.
**Updated:** 2026-12-19 (critical-issue fixes, branch `critical-fixes`; see CRITICAL_ISSUE_RESOLUTION_REPORT.md).
**"Not tested"** means no automated or manual test exercised it.

Every limitation is classified:

| Class | Meaning |
|---|---|
| **BLOCKER** | Prevents commercial delivery until resolved. |
| **GO-LIVE** | Must be done on site before real customers depend on it (it needs the real site, accounts, or a legal or accounting decision, so it could not be done here). |
| **SHOULD** | Real weakness with a workaround. Fix when practical. |
| **ACCEPTED** | Deliberate trade-off for one branch on one PC. Revisit only if the stated trigger occurs. |

Items fixed during the audit are listed in CHANGELOG.md, not here.

## Recognition

| Class | Limitation | Evidence / impact | What to do |
|---|---|---|---|
| **BLOCKER** (unless the replacement is adopted) | **Plate-detector licence.** `yolo-v9-t-640` weights have no stated licence (GPL-derived training, undisclosed data). | See COMMERCIAL_LICENSING_AUDIT.md for the measured replacement decision and its status. | Ship only an Apache-licensed detector, or obtain written terms. |
| **GO-LIVE** | **Accuracy on Kerala plates at the wash is unmeasured.** The only usable public Indian dataset is Andhra Pradesh two-wheelers photographed with phones. | Measured on that dataset (test split): exact read in about 43 % of images; about 36 % auto-accepted; **2.1 % of images had a wrong auto-accept** (95 % upper bound 3.5 %) after the audit's gate. That is about 1 in 18 auto-accepted plates (ACCURACY_IMPROVEMENTS.md). | Collect about 500 or more consented, labelled site reads. Re-measure. Calibrate the auto-accept policy to the owner's wrong-accept target. Until then, set *Uncorroborated read threshold* = 1.00 (strict mode) if wrong auto-identification must be near zero. Strict mode accepts only reads where two engines agree. Measured with the yolo-v9 detector: 0 wrong accepts on either split, but only about 5 % of images auto-accepted (41 of 847). |
| SHOULD | **OCR is not trained on Indian plates.** India is absent from fast-plate-ocr's training data; it often truncates or misreads. RapidOCR carries most correct reads alone. | Single-engine accepts produced all 10 remaining wrong accepts on the test split. | Fine-tune fast-plate-ocr (MIT, training pipeline published) on site crops. Evaluate Awiros/anpr-ocr (Apache-2.0, Indian). |
| SHOULD | Two-line plates (bikes, autos, lorries) depend on RapidOCR line detection; fast-plate-ocr has no multi-row support. | About half of the Bapatla bikes are two-line. Their errors are included in the measured figures. Agreement-based selection (2026-12-19) now prefers complete reads over truncated ones, but no two-line reader was added. | Two-line-aware OCR (AI_RESEARCH_DEPENDENCIES.md R4). |
| SHOULD | Confidence values are model scores, not calibrated probabilities. fast-plate-ocr's score is the mean over characters. | The policy compensates (format gate + corroboration), but the numbers must not be read as "% chance correct". | Calibrate on site data (isotonic or temperature scaling). |
| SHOULD | Vehicle type comes from COCO classes. Autos are typed LORRY (0/3 correct); vans, pickups and LCVs are typed LORRY or BUS (0/14 correct). | **No longer affects prices.** Since 2026-12-19 the AI type is only a *suggestion*: bills cannot be created until staff confirm the category, analytics count it as UNCONFIRMED, and customer messages say "vehicle". The cost is one extra tap per unregistered vehicle. | A classifier with AUTO / VAN / LCV classes (AI_RESEARCH_DEPENDENCIES.md R1/R2). |
| SHOULD | Distant plates in wide shots are not read. | Kochi traffic video: 0 plates. | Camera placement (DEPLOYMENT.md): close, frontal, plate at least about 25 px tall. |
| SHOULD | Real-camera tracking accuracy is unmeasured. Synthetic tests only. | 2 fps sampling causes ID switches in stop-and-go queues (TRACKING_EVALUATION.md). | Sample queue cameras at ≥ 5 fps where the CPU allows. Measure on site footage. |
| ACCEPTED | A NumPy "Mean of empty slice" RuntimeWarning appears during some OCR runs (inside RapidOCR). | Cosmetic. Results are unaffected. | – |

## Performance and hardware

| Class | Limitation | Evidence | What to do |
|---|---|---|---|
| GO-LIVE | CPU capacity limits the number of cameras. | See MULTI_CAMERA_PERFORMANCE.md and HARDWARE_REQUIREMENTS.md for measured streams per CPU. | Size the PC per HARDWARE_REQUIREMENTS.md. Options: sub-streams, motion gating, INT8 or OpenVINO (research required), a second analysis PC, or ANPR cameras. |
| SHOULD | One global inference lock serialises all camera streams. | Measured: locked vs parallel (MULTI_CAMERA_PERFORMANCE.md). | Change only if the measurements show a gain. |

## Cameras and input

* **GO-LIVE:** **No real CCTV or RTSP camera was connected.** RTSP, webcam and file sources are implemented. A dead-camera timeout (5 s) is tested against an unreachable address, but no real camera stream was exercised.
* SHOULD: Live stream workers are not restarted automatically after a server restart; the owner presses Start on the Sources page.
* ACCEPTED: Annotated videos are VP8 WebM. OpenCV's H.264 encoder needs an extra DLL on Windows.
* GO-LIVE: External edge-device ingestion is tested through the API, not with a real device.

## Messaging

* **GO-LIVE:** **WhatsApp is simulated.** The mock provider stores messages and marks them "SIMULATED"; nothing is sent.
* **GO-LIVE:** The Cloud API provider and webhook are **not tested against Meta** (no credentials). Templates need Meta approval.
* ACCEPTED: Delivery semantics are at-most-once automatic sending. Outcomes that cannot be confirmed become UNCERTAIN with an owner alert, and a person decides whether to resend. **Exactly-once delivery is not claimed.**

## Data, privacy and compliance

* **GO-LIVE (legal):** Retention periods, the consent notice text and what erasure must remove are placeholders pending legal review under the DPDP Act 2023 / Rules 2025. Specifically:
  * whether plates, bills (GST record-keeping) and vehicle images may be kept after erasure;
  * whether erased customers must be removed from backups.
* **GO-LIVE (accounting):** The GST receipt format has not been reviewed by an accountant. GST is off by default.
* SHOULD: Consent is recorded by staff ("counter verbal") with a notice version, but with no customer-side evidence. Consider a WhatsApp opt-in confirmation.
* SHOULD: Audit-log IP addresses and notification history have no retention limit.
* SHOULD: Password policy is 8 characters with letters and digits. `must_change_password` is not enforced at first login.
* ACCEPTED: Default prices are illustrative.

## Platform and operations

* **GO-LIVE:** No HTTPS, backups, monitoring or firewall configuration (local build). `-Lan` exposes plain HTTP. See DEPLOYMENT.md and SECURITY_AUDIT.md §4.
* **GO-LIVE:** Dependency CVE scan not run (`pip-audit`, `npm audit` need network access to advisory databases).
* ACCEPTED (trigger: second process or branch): single process; SQLite; in-memory login throttle and WebSocket hub. PostgreSQL is supported by the code but **not tested**, and has known row-locking gaps (INFRASTRUCTURE_MIGRATION_PLAN.md).
* ACCEPTED (trigger: second branch): one branch per installation in the UI; reports use Asia/Kolkata; the webhook acts on the first branch.
* SHOULD: `setup.sh` / `start.sh` (Linux/macOS) are untested.
* SHOULD: The web app is one ~1 MB bundle (≈ 284 kB gzipped).

## PRD features not built or only partly built

See [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md). In summary, all SHOULD:

* offline buffering (CAM-08);
* camera-down alerts pushed to phones (CAM-07);
* personal PINs on shared bay tablets (D19);
* bay occupancy *sensing* (CAM-06). Logical occupancy from camera and staff events, with capacity, conflicts and "waiting to transfer", exists since 2026-12-19 (WASH_BAY_WORKFLOW_AND_CONCURRENCY.md). Sensing a vehicle without a readable plate does not.
* ONVIF discovery;
* OTP login;
* the owner's daily WhatsApp summary (NOT-08);
* WhatsApp auto-reply (D21);
* a welcome message for late registration;
* visit merge outside the review queue;
* ownership history showing names;
* a bills list on the customer page;
* live-frame region editing;
* template preview with real data.

## After the critical-issue fixes (2026-12-19)

| Class | Limitation | Evidence / impact | What to do |
|---|---|---|---|
| SHOULD | Large vehicles can still split into a vehicle track and plate-only fragments when the plate lies outside the vehicle box (KURTC bus). | No extra visits any more (enrichment and debounce), but the fragments still appear in diagnostics. | Tune association on site footage (AI_RESEARCH_DEPENDENCIES.md R6). |
| SHOULD | Series-less plates (e.g. KL 15 9914) always go to review unless `recognition.accept_series_less_registered` is switched on, and even then only for exactly registered plates with no lookalike. | One review tap per such vehicle. | Switch on after checking how common these plates are at the site. |
| SHOULD | Bay occupancy is **logical**: derived from events, not sensed. A missed camera event leaves the board wrong until staff correct it. | Conflicts and missing steps are flagged and sent to review; nothing is evicted automatically. | Validate camera coverage on site; consider presence sensing (CAM-06). |
| SHOULD | Stream disconnect handling (flushing open tracks, backoff) has no automated test against a real camera. | Code reviewed only. | Test with a real RTSP camera during the pilot. |
| ACCEPTED (trigger: PostgreSQL) | Bay capacity checks rely on SQLite's single writer. `SELECT … FOR UPDATE` is in the query but only takes effect on PostgreSQL. | Verified with a 4-thread test on SQLite. | Re-run `test_bays.py` against PostgreSQL before switching. |

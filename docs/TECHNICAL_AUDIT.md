# Queen Wash: technical audit

* **Audit date:** 2026-12-16.
* **Scope:** the full application in this repository (backend, frontend, AI pipeline, data, security, operations).
* **Baseline:** tag `baseline-pre-audit` (commit 915a11a).
* **Changes:** branch `audit-improvements`; every change is a separate commit (CHANGELOG.md).
* **Hardware for all measurements:** Intel i7-1165G7 laptop (4C/8T), 31.7 GB RAM, Windows 11, CPU only.

## Index of audit documents

| Topic | Document |
|---|---|
| Technology inventory and baseline | TECHNOLOGY_INVENTORY.md |
| Fresh research (December 2026) | STATE_OF_THE_ART_RESEARCH.md, research/*.md |
| Models per stage | MODEL_COMPARISON.md |
| ANPR approaches A–F | ANPR_APPROACH_COMPARISON.md |
| Licensing (mandatory) | COMMERCIAL_LICENSING_AUDIT.md |
| BOM | SOFTWARE_AND_MODEL_BILL_OF_MATERIALS.md |
| Datasets and leakage control | DATASET_EVALUATION.md |
| Before/after numbers | BENCHMARK_RESULTS.md |
| Accuracy and confidence | ACCURACY_IMPROVEMENTS.md |
| Tracking | TRACKING_EVALUATION.md |
| Multiple cameras | MULTI_CAMERA_PERFORMANCE.md, HARDWARE_REQUIREMENTS.md |
| Architecture | ARCHITECTURE_REVIEW.md, INFRASTRUCTURE_MIGRATION_PLAN.md |
| Security and privacy | SECURITY_AUDIT.md |
| Browser testing | BROWSER_TEST_RESULTS.md |
| Readiness and limitations | PRODUCTION_READINESS.md, KNOWN_LIMITATIONS.md |
| Changes | CHANGELOG.md |

## 1. Baseline (before the audit)

| Item | Baseline |
|---|---|
| Tests | 82 backend tests passing. Demos 33/33. |
| Recognition evidence | 29 plates in 28 photos: 24 read exactly, 22 auto-accepted, 0 wrong. The policy had been tuned on the same images. |
| Plate detector | open-image-models YOLOv9-t (weights licence unclear) |
| Known issues found during the audit | See §4 |

## 2. Technical decision matrix

Legend:

* **Measured:** in this repository.
* **Published:** by the vendor or authors, not reproduced.
* **Effort to change:** L / M / H.

| Component | Existing (version) | Modern alternatives considered | Measured | Published | Licence | Hardware | Reliability / maintainability | Integration and migration effort | **Decision** | Reason |
|---|---|---|---|---|---|---|---|---|---|---|
| Backend framework | FastAPI 0.168.1, Starlette 1.10, uvicorn 0.57 | Django, Litestar | 118 tests; no framework faults | – | MIT/BSD | Any | Mature; typed | H to change | **RETAIN** | Fits; no evidence for a change |
| Database access | SQLAlchemy 2.1.10 + Alembic, SQLite WAL | PostgreSQL | "database is locked" under concurrency (fixed) | – | MIT / public domain | Local disk | Good after the fix | M (migration plan) | **OPTIMISE** (done) | Read/write session split and threadpool. PostgreSQL only when there is a second process or branch. |
| Frontend | React 19, Vite 8, TanStack Query 5, Tailwind 4 | – | 146/147 browser checks; 0 console errors | – | MIT | Any browser | Good | – | **RETAIN** | Works; current versions |
| Inference runtime | onnxruntime 1.32 CPU EP | OpenVINO EP plugin 1.9, INT8 QDQ, DirectML | about 2 analysed fps total on 4C | INT8 benefits from VNNI (vendor docs) | MIT / Apache | CPU (VNNI) / iGPU | Stable | M | **RETAIN + RESEARCH REQUIRED** (acceleration) | No measurements of the alternatives yet |
| Vehicle detector | YOLOX-S (Apache) | RF-DETR N/S, D-FINE, RT-DETRv2, PicoDet, YOLOX-tiny | about 250 ms per image stage | COCO AP 40.5 (alternatives 42–53) | Apache-2.0 | CPU | Stable | L (registry) | **RETAIN** | Not the bottleneck; licence clean |
| Plate detector | yolo-v9-t-640 (open-image-models 0.6.0) | tinylens-small/base (D-FINE, Apache), autolane yolox-s (data unverified), RT-DETRv2 HF models | Test split: found 77.8 → **85.2 %**, exact 42.9 → **45.0 %**; stage 394 → 419 ms; Kerala sample −1 plate of 29 | tinylens AP50 83.4 (Open Images) | **yolo: UNCLEAR → BLOCKED.** tinylens: Apache-2.0 | CPU | tinylens publisher is new (provenance caveat) | L (factory added; hashes pinned) | **REPLACE** → tinylens-small | Licence blocker; replacement measured no worse on the larger dataset |
| OCR 1 | fast-plate-ocr 1.1.0 cct-s-v2 | Awiros/anpr-ocr (Indian, Apache), PARSeq, TrOCR | Rarely right alone on Indian plates | Maintainer: India not in training data | MIT | CPU | Good | – | **RETAIN; fine-tune = RESEARCH REQUIRED** | Licence clean. Needs Kerala data. |
| OCR 2 | RapidOCR 3.10.1, PP-OCRv6 small | PP-OCRv6 medium | Carries most reads; source of all single-engine errors | W-Avg 81.3 (vendor) | Apache-2.0 | CPU | Good | – | **RETAIN** | Best available; risk handled by policy |
| Acceptance policy | conf ≥ 0.85 + (support 2 or ≥ 0.97) | Format gate, distinct-engine support, strict mode, min-char gate | Test wrong accepts 23 → **0**; auto-accept 36.8 → 4.1 % | – | own | – | Tested | L | **OPTIMISE** (done) | Wrong identification is the top priority |
| Tracker | In-house ByteTrack-style | OC-SORT, boxmot (AGPL), norfair (numpy < 2), Hungarian | ID switches reduced in all drop-out cells (synthetic) | OC-SORT reference | own | CPU (negligible) | Good | L | **OPTIMISE** (done) | Gap-aware prediction. Hungarian: mixed results, not adopted. |
| Cross-camera identity | Plate + role sequence | Vehicle Re-ID (VeRi-776 is non-commercial) | Logic tested | – | own | – | Good | – | **RETAIN** | Plates are stronger; Re-ID data unusable |
| Video ingest | OpenCV FFmpeg (opencv 5.1) | PyAV (GPL builds), GStreamer, DL Streamer | Dead camera 30.0 → 5.1 s | – | Apache / LGPL FFmpeg | CPU | Good after the fix | L | **OPTIMISE** (done) | Timeouts and TCP; motion gating added |
| Multi-stream scheduling | Global inference lock | Parallel sessions | Parallel +13–36 % throughput at 100 % CPU | – | – | – | Lock is safer | L | **RESEARCH REQUIRED** | Small gain; thread-safety unverified |
| Notifications | Outbox + retries | Exactly-once (impossible without provider idempotency) | Crash and timeout tests | – | – | – | Good after the fix | – | **OPTIMISE** (done) | SENDING and UNCERTAIN states; no blind resend |
| Jobs and scheduler | DB-persisted jobs on a thread pool; in-process scheduler | Separate worker; Celery/RQ | Tests | – | own | – | Good for one process | M | **RETAIN** | One branch, one PC |
| Auth and sessions | Cookie JWT + server sessions, Argon2 | – | Security tests | – | MIT | – | Good after the fixes | – | **OPTIMISE** (done) | Throttle, generic errors, WebSocket revalidation |
| Commercial ANPR (alternative) | – | Plate Recognizer, Rekor, Sighthound, ANPR cameras | Not measured | ≥ 98 % (Hikvision, vendor) | Commercial | Camera or cloud | – | L via ingest API | **RESEARCH REQUIRED** (site trial) | Viable option for 4–6 cameras |

## 3. What was implemented

See CHANGELOG.md for the commit list. In short:

* **Recognition:**
  * licence-clean plate detector;
  * format gate;
  * distinct-engine support;
  * strict acceptance;
  * gap-aware tracker;
  * RTSP timeouts;
  * motion gating.
* **Reliability:**
  * SQLite concurrency fix;
  * notification at-most-once with an UNCERTAIN state.
* **Security and privacy:**
  * BAY data minimisation;
  * dev-account disabling;
  * login throttling;
  * body limits;
  * decompression-bomb guard;
  * URL masking;
  * WebSocket revalidation;
  * erasure, retention and export completeness;
  * discount controls;
  * owner unlock.
* **Evidence tooling:**
  * dataset harness with leakage-free splits;
  * tracker evaluation;
  * stream benchmark;
  * BOM generator;
  * browser suite.

## 4. Problems found and fixed

| Problem | Severity | Fixed by |
|---|---|---|
| Plate-detector weights not commercially licensed | Critical (commercial) | Replacement |
| Wrong automatic identifications on real Indian plates (4.7 % of images) | Critical (business) | Format gate + strict mode |
| Phase-1 accuracy claims based on 29 tuned images | High (evidence) | Leakage-free evaluation on 847 images |
| "database is locked" HTTP 500s under concurrent use | High | Session split, threadpool |
| Possible duplicate WhatsApp sends after a crash or timeout | High | SENDING/UNCERTAIN |
| BAY users could recover customer phone numbers | High | Data minimisation |
| Dev accounts with published passwords survive into production | High | Auto-disable |
| Six Medium and twelve Low security issues | Medium/Low | SECURITY_AUDIT.md |
| Tracker loses vehicles across missed detections | Medium | Gap-aware prediction |
| Dead camera blocks 30 s per attempt | Medium | 5 s timeouts |
| Same engine counted twice as corroboration | Medium | Distinct engines |
| Idle cameras consume full CPU | Medium | Motion gating |
| Raw validation error for an invalid URL | Low | UI fix |
| GPL `av` and orphan packages in the dev venv | Low | Removed |

**Follow-up, 2026-12-19 (branch `critical-fixes`).** The vehicle-category capability audit found further issues. They are resolved or mitigated in CRITICAL_ISSUE_RESOLUTION_REPORT.md:
* AI vehicle type setting the price;
* a duplicate event dropping the vehicle type;
* plate-only text creating visits;
* the OCR selection preferring a lone confident read;
* no bay capacity model.

Measurements: evaluation/POST_FIX_BENCHMARK_RESULTS.md.

## 5. Answers to the final-deliverable questions

**1. Original technologies and models.**
* Application stack: FastAPI, SQLAlchemy and SQLite; React and Vite.
* AI stack: onnxruntime CPU running YOLOX-S (vehicles), open-image-models YOLOv9-t-640 (plates), fast-plate-ocr cct-s-v2 and RapidOCR PP-OCRv6 small (OCR), and an in-house IoU tracker.
* Details: TECHNOLOGY_INVENTORY.md.

**2. Still competitive?**
* The application stack is current.
* YOLOX-S is older than RF-DETR or D-FINE, but it is adequate and not the bottleneck.
* The OCR models are current but **not trained on Indian plates**. That, not model age, is the main accuracy limit.
* The tracker was competitive in design but had a motion-model defect, now fixed.

**3. Commercially licensed?**
* Before: everything except the **plate detector**, whose weights licence is unclear (GPL-derived training, undisclosed data). That was a critical blocker.
* After: every default model is Apache-2.0 or MIT.

**4. Better alternatives identified.**
* tinylens D-FINE plate detectors (Apache).
* Awiros Indian OCR (Apache, needs conversion).
* RF-DETR, D-FINE or RT-DETRv2 for vehicles.
* OpenVINO EP and INT8 for speed.
* ANPR cameras and SDKs as approach F.
* Many popular alternatives were rejected for licence reasons (Ultralytics AGPL, DEIMv2 non-commercial, CCPD-trained models).

**5. Actually benchmarked.**
* Plate detectors: yolo-v9-t-640 against tinylens-small on 847 Bapatla images; tinylens-base on the same images (it was worse than tinylens-small: test exact 37.6 % vs 45.0 %, plate found 71.5 % vs 85.2 %; rejected).
* Acceptance policies: the full calibration grid.
* Tracker variants, including the Hungarian experiment.
* Locked against parallel multi-stream inference.
* Gated against ungated streams.
* Before against after on the 29-image sample.

**6. Retained:** FastAPI, SQLAlchemy/SQLite, React, YOLOX-S, fast-plate-ocr, PP-OCRv6, onnxruntime CPU, plate-based cross-camera matching, the job runner, and the modular monolith.

**7. Replaced or upgraded:**
* Plate detector replaced.
* Optimised: acceptance policy, tracker, RTSP ingest, database session handling, notification state machine, security controls, and motion gating.
* No dependency upgrades were needed; versions are current.

**8. Why.** Licence (plate detector), measured wrong identifications (policy), and measured defects (tracker, locks, timeouts, duplicate-send risk, data exposure). Nothing was replaced merely for being newer. Three alternatives were tested and rejected: Hungarian assignment, lock-free parallel inference, and the larger tinylens-base detector.

**9. Final recommended AI pipeline.**
1. Motion gating.
2. YOLOX-S vehicles and tinylens-small plates (full frame, plus a vehicle-crop fallback).
3. fast-plate-ocr and PP-OCRv6 on each plate, with a low-light second pass.
4. Indian format validation, never auto-correcting.
5. Per-track multi-frame voting.
6. Acceptance: confidence ≥ 0.85, confirmed by two engines or frames (strict), and the truncation gate. Everything else goes to one-tap review with suggestions.
7. Next step: fine-tune the OCR on Kerala crops, and recalibrate on site data.

**10. Final recommended architecture.** The existing modular monolith on one on-site Windows PC: FastAPI with SQLite (WAL), local storage, in-process jobs and scheduler, and React served as static files. Scale-out path:
* a second analysis PC or ANPR cameras through the existing ingest API;
* PostgreSQL and a broker only when there is a second process or branch (INFRASTRUCTURE_MIGRATION_PLAN.md).

**11. How accurate?** On the held-out Bapatla test split (Andhra Pradesh phone photos):
* the plate is found in 85 % of images;
* exact text in 45 %;
* character accuracy 0.65;
* **0 wrong automatic identifications** (95 % upper bound 0.61 %), with 4 % auto-accepted and the rest sent to staff confirmation.

On the 29-image Kerala sample: 79 % read exactly. **Accuracy on Queen Wash's cameras is unknown until measured on site.**

**12. Tracking reliability.**
* Synthetic tests show few ID switches at 5 fps and good recovery from missed detections after the fix.
* At 2 fps, stop-and-go queues cause frequent ID switches. Duplicates are limited by plate debounce, so they do not become wrong records.
* Cross-camera linking relies on plates.
* **Real-camera tracking accuracy is unmeasured.**

**13. Multiple continuous streams?**
* Functionally yes: concurrent workers, timeouts, reconnection, motion gating.
* **Not at 5 fps per camera on the reference laptop**, which sustains about 2–3.4 analysed frames/s in total. Practical capacity is 1–2 cameras on that hardware; 3–6 need more compute.

**14. Hardware.**
* Uploads or 1–2 cameras: a 4-core/8-thread PC with 16 GB RAM and an SSD (measured).
* 3–4 cameras: a desktop with ≥ 8 performance cores (estimate; must be benchmarked).
* 6 cameras: a second analysis PC, ANPR cameras, or an iGPU with OpenVINO, after benchmarking.
* Details: HARDWARE_REQUIREMENTS.md.

**15. Problems identified and fixed:** §4.

**16. Requirements still incomplete.**
* Offline buffering (CAM-08), pushed camera alerts (CAM-07), personal PINs (D19), bay occupancy (CAM-06), ONVIF, OTP login, the owner's daily summary (NOT-08), auto-reply (D21).
* Password policy; consent evidence.
* A notices file.
* PostgreSQL row locks (only if PostgreSQL is used).

**17. To validate with actual Queen Wash footage.**
* Plate detection and OCR accuracy per camera, by day, night, rain and foam.
* Wrong-accept and review rates in strict mode, and the threshold calibration.
* Multi-frame voting gains on video.
* Tracking ID switches in real queues.
* Cross-camera timeline correctness.
* Motion-gating savings at the site's idle time.
* Real RTSP decode cost.
* Camera placement and plate pixel size.
* Staff workload from the review queue.

**18. Remaining commercial blockers.**
* The licensing blocker is resolved.
* Remaining:
  * site validation of recognition;
  * a live WhatsApp integration test, with Business verification and templates;
  * a real camera and hardware soak test;
  * DPDP legal review and GST accountant review;
  * deployment security (TLS, firewall, backups, CVE scan);
  * a legal confirmation of the new detector's provenance (recommended).

**19. Suitable for delivery to a commercial client?** **Not yet as a finished product.** It is suitable for a **supervised on-site pilot**. The commercial blockers above must be closed first, and the pilot is how most of them get closed.

**20. Exact steps before going live:** PRODUCTION_READINESS.md, "Steps to commercial readiness":
1. Cameras plus a hardware benchmark.
2. A supervised pilot with labelled passages.
3. Calibration and possibly an OCR fine-tune.
4. A live WhatsApp setup.
5. Legal and accounting review, password policy, notices file.
6. TLS, firewall, backups with a tested restore, a CVE scan and a soak test.
7. A go-live review.

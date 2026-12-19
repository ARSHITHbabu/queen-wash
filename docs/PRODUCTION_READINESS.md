# Production readiness

* **Assessed:** 2026-12-16, after the technical audit (branch `audit-improvements`). **Updated 2026-12-19** after the critical-issue fixes (branch `critical-fixes`, uncommitted; CRITICAL_ISSUE_RESOLUTION_REPORT.md).
* **Status values:**
  * **READY:** verified by tests or measurement in this repository.
  * **CONDITIONAL:** implemented, but proof depends on the site, an account or a decision.
  * **NOT READY:** missing, failing or unvalidated.
* **Passing automated tests is not production acceptance.** Nothing here has run at Queen Wash.

## Overall verdict

**Not ready for commercial delivery.**

* **Resolved in this audit:** the critical licensing blocker. Every default model is now permissively licensed.
* **Still open, and these are critical for a paying client:**
  1. **Site-specific validation:** recognition has never been measured on Queen Wash cameras, Kerala plates in the bays, night, or foam.
  2. **WhatsApp** has never been run against Meta; it is simulated.
  3. **No real CCTV camera** has been connected.
  4. **Legal and accounting review:** the DPDP notice, retention and erasure scope, and the GST receipt.
  5. **Deployment security:** TLS, firewall, backups and a CVE scan.
* **Pilot:** the application **is suitable for a supervised on-site pilot.** Strict mode means staff confirm reads, so a wrong automatic identification is very unlikely (0 of 487 held-out images). The pilot is how items 1–3 get closed.

## 1. Application readiness

| Item | Status | Evidence |
|---|---|---|
| Frontend: 14 pages, 3 roles, mobile layout, session expiry, reconnection | READY | Browser suite: 146 passed / 0 failed / 1 not tested, with 0 console, page or request errors (BROWSER_TEST_RESULTS.md) |
| Backend and business logic: visits, bays, billing, review queue, customers, analytics | READY | Backend suite and demos (TEST_REPORT.md; post-fix numbers in evaluation/POST_FIX_BENCHMARK_RESULTS.md) |
| Category-safe billing: an AI vehicle type never prices a bill; staff confirmation required; every category tested | READY | `test_critical_fixes.py` |
| Bay capacity, conflicts, waiting to transfer, restart recovery, concurrency | READY (logical, single process) | `test_bays.py` scenarios A–J; physical accuracy needs site cameras |
| Architecture | READY for one branch | ARCHITECTURE_REVIEW.md. Modular monolith with replaceable seams. |
| PRD features not built (offline buffering, OTP, PINs, bay presence sensing, owner summary, etc.) | NOT READY | KNOWN_LIMITATIONS.md |

## 2. AI readiness

| Item | Status | Evidence |
|---|---|---|
| Licensed, local, CPU pipeline with real confidences; no fabricated or corrected plates | READY | COMMERCIAL_LICENSING_AUDIT.md; tests |
| Wrong automatic identification | READY on available data | Strict default: 0 of 487 held-out images (95 % upper bound 0.61 %) |
| Auto-accept rate | CONDITIONAL | About 4 % on single phone photos. Most vehicles need one-tap staff confirmation. Video is expected to be higher; unmeasured. |
| Read accuracy on Indian plates | CONDITIONAL | Exact read in 45 % of Bapatla test images; the plate is found in 85 % |
| Efficiency | CONDITIONAL | About 2 analysed frames/s per 4-core laptop CPU (MULTI_CAMERA_PERFORMANCE.md) |

## 3. Infrastructure readiness

| Item | Status | Evidence |
|---|---|---|
| Actual CCTV (RTSP) | NOT READY | Code and timeout tests only. No real camera connected. |
| Production database | READY for one branch (SQLite WAL) | PostgreSQL supported by the code but untested, with known locking gaps (INFRASTRUCTURE_MIGRATION_PLAN.md) |
| Production storage | CONDITIONAL | Local disk via `StorageBackend`. Backups not automated or tested. |
| Deployment (TLS, firewall, service supervision, monitoring) | NOT READY | DEPLOYMENT.md lists the steps; none performed |
| Hardware for 3–6 cameras | NOT READY | The reference laptop handles about 1–2 cameras (HARDWARE_REQUIREMENTS.md) |

## 4. Operational readiness

| Item | Status | Evidence |
|---|---|---|
| Real staff workflows: counter check-in, bay tablets, review queue, billing, delivery | READY (tested in browser) | Not yet tried by real staff |
| Multiple vehicles at once | READY | Concurrency fix and regression test; per-plate debounce; open-visit matching |
| Manual fallbacks: AI off, unreadable plates, manual entry, merges | READY | Tests; recognition can be switched off |
| Business failures: camera down (5 s detection, alert), internet down (WhatsApp retry, UNCERTAIN state), server restart (persisted jobs) | READY (code) | No real outage rehearsed. Camera workers need a manual restart after a server restart. |
| Review workload under strict mode | CONDITIONAL | About 80 % of reads need a tap on photo data. Needs measurement on site. |

## 5. Security and privacy readiness

| Item | Status | Evidence |
|---|---|---|
| Application security controls | READY | SECURITY_AUDIT.md: 2 High and 6 Medium findings fixed or mitigated, with regression tests |
| DPDP mechanics: consent record, opt-out, export, erasure, retention | READY (code) | Tests |
| DPDP legal scope (notice text, retention periods, what erasure must remove, backups) | NOT READY | Legal review |
| Open items: password policy (L8), consent evidence (I7), PostgreSQL races (L11, PostgreSQL only), CVE scan | NOT READY | SECURITY_AUDIT.md |
| Deployment controls (TLS, firewall, disk encryption, kiosk tablets) | NOT READY | Cannot be validated without the site |

## 6. Commercial licensing readiness

| Item | Status | Evidence |
|---|---|---|
| Every default model has a permissive licence for code and weights | READY | YOLOX Apache-2.0, tinylens-small Apache-2.0, fast-plate-ocr MIT, PP-OCRv6 Apache-2.0 |
| Unclear-licence model excluded from the default and from default downloads | READY | Test `test_defaults_ship_only_commercially_cleared_models_and_strict_policy` |
| Software packages: no GPL/AGPL shipped; MPL used unmodified | READY | SOFTWARE_AND_MODEL_BILL_OF_MATERIALS.md |
| Datasets: only CC BY 4.0 data used, for evaluation only | READY | DATASET_EVALUATION.md |
| Notices file in the delivered product | NOT READY | Generate from bom.json plus LICENCES.md |
| Legal confirmation (tinylens provenance from a new publisher) | NOT READY | Recommended before contract |

## 7. Site-specific readiness

| Item | Status |
|---|---|
| Validation with actual Queen Wash footage | **NOT READY: none exists** |
| Camera placement, plate size, angles | NOT READY. Guidance in DEPLOYMENT.md and HARDWARE_REQUIREMENTS.md. |
| Lighting: night, IR, glare; water and foam on plates | NOT READY |
| Real traffic patterns: queue lengths, idle time (motion-gating benefit), peak load | NOT READY |
| Staff acceptance of the review workload | NOT READY |

## Steps to commercial readiness

1. Install the cameras per the placement guidance. Run `bench_streams.py` on the chosen PC.
2. Run a supervised pilot of 2–4 weeks with consented capture. Label at least 500 passages and run `eval_dataset.py` on them.
3. Calibrate the acceptance policy to the owner's wrong-accept target. Fine-tune the OCR on Kerala crops if the review rate is too high.
4. Get WhatsApp Business verification and template approval. Test sends, the webhook and STOP live.
5. Complete the legal review (DPDP) and the accountant review (GST). Raise the password policy. Add the notices file.
6. Set up TLS, the firewall, automated backups with a tested restore, and a CVE scan. Soak-test for several days.
7. Hold a go-live review against this document.

## Update after the critical-issue fixes (2026-12-19)

The verdict is unchanged: **not ready for commercial delivery.** What changed:

* The two commercial risks found by the capability audit are closed by safe fallbacks:
  * wrong prices from the detector's vehicle type;
  * duplicate or false visits from fragmented tracks.
* Bay occupancy is now enforced and visible.

Still open:
* auto, van and LCV classification (AI research);
* the low auto-accept rate (AI research);
* site CCTV validation;
* model licence confirmation;
* real WhatsApp delivery;
* production infrastructure.

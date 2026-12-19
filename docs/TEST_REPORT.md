# Test report

Audience: reviewers deciding how far the current build can be trusted. All numbers below come from runs on 2026-12-16 on the development PC (Windows 11, Intel i7-1165G7, 32 GB RAM, no GPU, Python 3.12.10, Node 24.21).

## 00. After the critical-issue fixes (2026-12-19, branch `critical-fixes`, uncommitted)

| Suite | Result |
|---|---|
| Backend pytest, full | **179 passed, 0 failed** (2 min 42 s). New: `test_critical_fixes.py` (35), `test_bays.py` (16), `test_association.py` (7) |
| Demonstrations A–K against a real server | **34 / 34** (new check: a wash start into an occupied Bay 1 is refused) |
| Browser tests (Edge, Playwright) | **146 passed / 0 failed / 1 not tested** (147); 0 console, page or request errors |
| OCR selection re-score, Bapatla test split, n = 487 | exact 44.97 → 46.61 %, character 65.1 → 67.1 %, wrong accepts 0 → 0 |
| 75-image capability set | exact plates 42 → 43 of 54; auto-accepted 12 → 12, wrong 0 → 0 |
| KURTC bus video, operational | 3 visits → 2 visits for 2 buses; BUS category kept |

Details: [evaluation/POST_FIX_BENCHMARK_RESULTS.md](evaluation/POST_FIX_BENCHMARK_RESULTS.md).

## 0. After the technical audit (2026-12-16, branch `audit-improvements`)

Final verification run after all audit changes (same development PC):

| Check | Result |
|---|---|
| Backend tests, full suite including real-model `slow` tests (`pytest -q`) | **121 passed, 0 failed** (330 s). `pytest -m slow` alone: 3 passed. |
| Demonstrations A–K (`scripts/run_demos.py`, real server, tinylens plate detector, strict policy) | **33 / 33** passed |
| Browser suite (`scripts/browser_test.py`, Edge 159, all 14 pages, 3 roles, mobile, reconnection) | **146 passed, 0 failed, 1 not tested** (upload progress bar); 0 console, page or request errors (BROWSER_TEST_RESULTS.md) |
| Frontend type-check and build | pass |
| Recognition on 847 real labelled images (leakage-free split) | DATASET_EVALUATION.md, BENCHMARK_RESULTS.md |
| Multi-stream throughput, 1/2/3/4/6 streams | MULTI_CAMERA_PERFORMANCE.md |

The new tests cover the format gate, distinct-engine support, strict mode, default models being licence-cleared, the motion gate, DPDP export completeness, the BAY today-only history and the owner unlock. Sections 1–5 below are the **phase-1 record** and are kept unchanged for comparison. The sample-29 accuracy in §2 was tuned on the same images; the held-out results replace it.

Still not tested: real CCTV/RTSP cameras, the live WhatsApp Cloud API, PostgreSQL, an HTTPS deployment, Linux/macOS scripts, and long soak runs (KNOWN_LIMITATIONS.md).

## 1. Automated backend tests — 82 passed, 0 failed (133 s)

Command: `.\run-tests.ps1` (or `cd backend; .venv\Scripts\python -m pytest -q`). No mocks of the AI models: `test_ai_pipeline.py` runs the real ONNX models and is skipped only if the models are missing.

| File | Tests | Covers |
|---|---|---|
| `test_plates.py` | 8 | Indian plate parsing (standard, BH, temporary formats), unknown state codes, partial reads not completed, phone normalisation/masking; ambiguous characters are **never** silently replaced — only offered as suggestions |
| `test_recognition_flow.py` | 16 | Recognition events → visits: new and returning customers, de-duplication, idempotent event ids, full camera lifecycle, several active vehicles, low confidence → review, invalid reads never become plates, no-plate vehicles, recognition-only and diagnostic modes, retroactive visits, late back-fill, manual events with AI disabled, re-entry duplicates |
| `test_workflow_billing.py` | 13 (+1 parametrised) | Status transitions, skips and overrides, optimistic concurrency, bay staff cannot deliver, delivery needs a paid bill, GST and financial-year bill numbering, one active bill per visit, review confirmation, audited plate corrections, visit numbering for back-dated visits, the Bay-1-only setting |
| `test_notifications.py` | 6 | Simulated provider labelling, consent gate, STOP/START, simulated failures and retries, anonymised customers never messaged, erasure removes personal data from the audit log |
| `test_api.py` | 18 | Login, generic errors, lockout, cookie flags, CSRF, logout, password change revoking other sessions, RBAC, BAY phone masking, readable validation errors, secrets never returned, edge-device API keys (including forged MANUAL reads), fake image rejection, security headers, persistence across restart, WebSocket auth, bill price-change notes |
| `test_api_endpoints.py` | 1 | Every read endpoint returns 200 and valid JSON with data present; CSV/XLSX exports |
| `test_policy_and_migrations.py` | 8 | Auto-accept policy cases; uncorroborated reads go to review; Alembic upgrade/downgrade produces the same tables and columns as the models |
| `test_ai_pipeline.py` | 6 (2 slow) | Real inference: single image (KL01BY8401), operational upload creates a visit (KL07AA8514), unreadable plate not invented, every confidence comes from a model (`null` when a model gives none), synthetic two-vehicle video tracked once per vehicle and re-run idempotent, real Kochi traffic video (tracking only) |

Warnings in the run: Starlette's deprecation notice about `httpx` in the test client, and the unexplained NumPy "Mean of empty slice" RuntimeWarning from the OCR stack (KNOWN_LIMITATIONS.md).

**Frontend:** `tsc --noEmit` (strict) passes with zero errors and `npm run build` succeeds. There are **no automated UI tests**, and the pages have **not been exercised in a browser** in this project; only the API behind them and the static serving (deep links, assets, security headers) were checked.

## 2. ANPR accuracy — [evaluation/ANPR_EVALUATION.md](evaluation/ANPR_EVALUATION.md)

`scripts/evaluate_anpr.py` on 30 Wikimedia Commons photos (28 labelled, 29 plates; labels transcribed by eye):

| Metric | Value |
|---|---|
| Plates read exactly | 24 / 29 (0.83) |
| Auto-accepted under the app policy | 22 / 29 (0.76) |
| Wrong plates auto-accepted under the app policy | **0** (threshold-only would have accepted 1: a truncated read at 0.92) |
| Mean character accuracy | 0.88 |
| Latency per image, median / p90 | 1.39 s / 2.69 s (first image includes ~2.4 s model load) |

Failures: a two-line plate read as a partial "KL11K"; two plates not detected; one two-line plate read as "9"; one truncated read. Small set, thresholds tuned on it — optimistic (DATASETS.md §4).

Video: synthetic two-vehicle clip — 50 frames, 2 tracks, 2 events, ~2.4 processed frames/s (417 ms/frame). Real Kochi CC0 traffic clip — 11 vehicle detections, 0 plates read (too distant), correctly emits nothing.

## 3. Demonstrations A–K — 33 / 33 checks passed — [evaluation/DEMO_RESULTS.md](evaluation/DEMO_RESULTS.md)

`scripts/run_demos.py` starts a real server (real models, SQLite, scheduler, mock WhatsApp) on a fresh `demo_data/` folder, drives it over HTTP like the web app, and restarts it for K.

| Scenario | Observed |
|---|---|
| A single image | KL01BY8401 read and accepted (support 2); recognition-only created no visit |
| B multi-vehicle | 3 vehicles / 2 plates (both labelled plates read); 5 vehicles / TN59AQ1515 read correctly but **held for review** (one engine only, 0.96 < 0.97) — no invented plates |
| C video + dedup | 50 frames → 2 events → 2 visits; same clip re-uploaded → both events DUPLICATE, no new visits |
| D new customer | Unknown-plate visit; walk-in registration linked the open visit |
| E returning customer | Later entry of KL07AA8514 opened a new visit linked to the existing customer |
| F lifecycle | CAM-2 → Bay 1, CAM-2B → Bay 2, CAM-3 → wash complete → READY; delivery refused while unpaid (409); paid by UPI; delivered |
| G several active | KL07AA8514 in Bay 2, TN09AV1872 in Bay 1, TS02EH8889 waiting — simultaneously |
| H failure → review | Partial read of a two-line plate → visit with **no plate**, NEEDS_REVIEW, review item; staff confirmed KL11K432 → flag cleared |
| I notification | READY and RECEIPT messages, all labelled "SIMULATED DELIVERED"; number ending 0000 → simulated failure recorded with error and retry scheduled, never shown as delivered |
| J AI disabled | Upload refused (409); manual check-in progressed through the wash without AI |
| K persistence | 7 visits, 2 customers, 1 bill identical after restart; delivered visit still DELIVERED |

Inputs are openly licensed photos and **synthetic** clips (animated photos), not CCTV footage; phone numbers are synthetic; WhatsApp is simulated.

## 4. Other checks performed

- `setup.ps1` run on the development PC (packages, `.env` with generated secrets, models verified against pinned SHA-256).
- `scripts/create_owner.py` run in production mode on an empty database: one OWNER created, no development accounts.
- Built web app served by FastAPI: `/`, deep links, assets → 200; unknown `/api/...` → 404 problem+json; CSP, X-Frame-Options and nosniff headers present.

## 5. Not tested

Real CCTV/RTSP cameras and webcams; WhatsApp Cloud API and signed webhooks against Meta; PostgreSQL; HTTPS deployment; Linux/macOS scripts; browser UI flows; load with several live cameras; KPI values against known data; vehicle transfer, merge, overstay and camera-health alerts, retention runs (no dedicated tests). See KNOWN_LIMITATIONS.md.

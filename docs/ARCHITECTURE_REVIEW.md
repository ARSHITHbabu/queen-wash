# Architecture review

Audit date: 2026-12-16. This review challenges the phase-1 design instead of defending it. Each decision gets a verdict:

* **RETAIN:** keep as is.
* **UPGRADE:** move to a newer version or variant.
* **OPTIMISE:** keep, but improve.
* **REPLACE:** swap for something else.
* **RESEARCH REQUIRED:** cannot be decided without more evidence.
* **BLOCKED:** cannot proceed until an outside condition is met.

The descriptive architecture is in [ARCHITECTURE.md](ARCHITECTURE.md); infrastructure seams are in [INFRASTRUCTURE_MIGRATION_PLAN.md](INFRASTRUCTURE_MIGRATION_PLAN.md).

## 1. Overall shape: modular monolith, one process, one PC

**Verdict: RETAIN.**

* **Why:**
  * One branch, two to six cameras, a handful of staff tablets.
  * One Python process (FastAPI + scheduler + jobs + camera workers) with SQLite and local files is the simplest thing that works, and the owner can run it without IT staff.
  * Microservices, containers or a message broker would add operational failure modes with no measured benefit at this scale.
* **Challenged and confirmed:**
  * **Worst-case write contention:** this audit found and fixed a real defect, "database is locked" under concurrent use (see §3).
  * **CPU saturation by video analysis:** this is the real scaling limit (MULTI_CAMERA_PERFORMANCE.md), and the first remedy is a second *analysis* process posting to the existing ingest API, not a new architecture.

## 2. Layering and domain rules

**Verdict: RETAIN.**

* Pure domain functions (`domain/plates.py`, `visit_rules.py`, `recognition_policy.py`) are shared by the business flow and the diagnostics page, so the UI and the workflow cannot disagree about acceptance.
* This made the audit's accuracy change a one-place edit: the truncation gate in `PlateAnalysis.auto_accept_issue` applies to camera events, uploaded jobs and external ANPR devices alike.

## 3. Database access and concurrency

**Verdict: OPTIMISE (done).**

* **Defect found:**
  * Every transaction, including reads, began with `BEGIN IMMEDIATE`.
  * Several routes ran blocking database calls on the asyncio event loop.
  * During the browser test, concurrent requests produced HTTP 500 "database is locked", and one long write stalled reads and WebSocket handshakes for the full 10 s busy timeout.
* **Fix:**
  * GET/HEAD/OPTIONS use DEFERRED read-only sessions; a flush guard makes accidental writes fail loudly.
  * Writes keep `BEGIN IMMEDIATE`.
  * WebSocket auth, webhook processing and login moved off the event loop.
  * A regression test proves that reads are not blocked by a long write (the baseline waited about 10 s).
* **Still SQLite-specific:**
  * The visit-number counter is not PostgreSQL-safe.
  * Bill payment and sequence allocation need row locks on PostgreSQL.
  * Both are documented in the migration plan and are not needed while SQLite is used.

## 4. Notification delivery

**Verdict: OPTIMISE (done). Honest semantics, not exactly-once.**

* **Defect found:** a crash or timeout *after* the WhatsApp API accepted a message, but before the database commit, made the message look unsent, so it was retried. Duplicate messages to customers were possible.
* **Fix:**
  * A `SENDING` claim is committed before the provider call.
  * Connect-phase failures (nothing was sent) are retried.
  * Ambiguous outcomes (read timeouts, 5xx, a crash while SENDING) become `UNCERTAIN`. They are **not** retried automatically, and an owner alert is raised.
* **Guarantee:** the system provides **at-most-once automatic sending, with explicit uncertainty**. It does not claim exactly-once delivery, which cannot be guaranteed against an external API without provider-side idempotency keys.

## 5. Recognition pipeline

| Component | Verdict | Reason |
|---|---|---|
| Pipeline shape (full-frame plate detection + vehicle association + crop fallback + two OCR engines + format validation + corroboration) | RETAIN | See ANPR_APPROACH_COMPARISON.md. |
| Plate detector `yolo-v9-t-640` | **REPLACE (done)** with tinylens-license-plate-detector-small (Apache-2.0). yolo-v9 is kept for evaluation only and is not downloaded by default. | Weights licence unclear (GPL-derived training, undisclosed data). On the held-out test split the replacement found more plates (85.2 % vs 77.8 %) at similar latency (COMMERCIAL_LICENSING_AUDIT.md, BENCHMARK_RESULTS.md). |
| OCR engines | RETAIN; fine-tuning is RESEARCH REQUIRED | Licences OK. India is not in fast-plate-ocr's training data, which is the main accuracy limit. |
| Acceptance policy | **OPTIMISE (done)** | The real-data evaluation showed 4.7 % wrong auto-accepts on the test split under the pre-audit policy. The format gate, distinct-engine support and strict corroboration bring this to 0 measured (ACCURACY_IMPROVEMENTS.md). |
| Model loading (registry, by name, from local files) | RETAIN + hardened | Model names are validated (path traversal). A detector factory lets models be swapped without code changes. |
| Global inference lock | **OPTIMISE: RESEARCH REQUIRED** | It serialises all streams. It is safe and predictable on 4 cores, but caps throughput. See MULTI_CAMERA_PERFORMANCE.md for the measured locked vs parallel comparison. |
| Tracker | OPTIMISE (done) | Gap-aware prediction fixes drop-out ID switches (TRACKING_EVALUATION.md). |
| Cross-camera identity by plate + role sequence | RETAIN | Re-ID datasets are non-commercial, and plate identity is stronger in this domain. |
| RTSP ingest | OPTIMISE (done) | OpenCV's default 30 s timeouts → 5 s, with TCP transport. Measured 30.0 s → 5.1 s to fail on a dead camera. |

## 6. Security architecture

**Verdict: RETAIN the model; OPTIMISE the controls (done).**

* Cookie sessions with server-side revocation, a CSRF header, role-based access with branch scoping in services, and device API keys stored hashed are a sound base.
* The audit closed gaps rather than redesigning. See SECURITY_AUDIT.md:
  * BAY data minimisation;
  * dev-account removal;
  * login throttling;
  * body limits;
  * a decompression-bomb guard;
  * WebSocket revalidation;
  * erasure, retention and export completeness;
  * discount controls.

## 7. Frontend

**Verdict: RETAIN.**

* React + TanStack Query, served as static files by the same process, is a single deployable unit with no Node server in production.
* The browser test (BROWSER_TEST_RESULTS.md) found no console, page or request errors across all 14 pages.

## 8. What would justify a bigger change

| Signal | Change |
|---|---|
| More than about 4 cameras at ≥ 5 fps on this class of CPU (measured limit in MULTI_CAMERA_PERFORMANCE.md) | Separate analysis process or PC, posting through the ingest API; or the OpenVINO EP on the iGPU; or ANPR cameras (approach F) |
| Second branch | Fix the multi-branch items, then central PostgreSQL |
| More than one web process | Broker for live events; single scheduler lease; PostgreSQL row locks (L11) |

None of these signals is present today, so none of these changes was made.

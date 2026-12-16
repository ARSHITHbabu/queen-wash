# Requirements traceability: Queen Wash vehicle tracking system

This document maps every requirement in the PRD/SRS (5 Dec 2026) to the code that implements it and to the evidence that it works. It also covers the Project Blueprint (7 Dec 2026) items that the code cites, such as D20 and Q14. It is written for the project owner and for reviewers checking coverage.

**How this was produced.** The code was read, not run: no application or test run was made for this document. "Verified" means a named test in `backend/tests` exercises the code path, or a measured result exists in `docs/evaluation/`. Paths are relative to the project root (`queen-wash/`).

**Status values**

| Status | Meaning |
| --- | --- |
| Implemented | The code path exists end to end and does what the requirement says |
| Partial | Some of the requirement is done; the note says what is missing |
| Not implemented | No code does it (a setting or enum on its own does not count) |
| Needs deployment environment | Can only be done or proven on site or on a server: real CCTV/RTSP cameras, real WhatsApp Cloud delivery, HTTPS, server backups, site footage |

**Architecture note.** The PRD proposes an on-site edge box that posts events to a cloud backend (§6.2). The built system is a single FastAPI process with SQLite by default. It reads cameras, runs ANPR, holds the business rules, serves the web app and sends WhatsApp, all from one place. An optional API (`/api/v1/ingest/*`, one API key per source) lets a future edge box or ANPR camera post events. No edge box or cloud split has been built. Several requirements about buffering and offline operation are rated with this in mind.

**Evidence available**

- Unit and integration tests: `backend/tests/*.py`. The test functions are named in the tables below.
- ANPR measurement: [docs/evaluation/ANPR_EVALUATION.md](evaluation/ANPR_EVALUATION.md). It covers 30 Wikimedia images and 29 labelled plates, on CPU. Plate recall was 0.828; mean character accuracy was 0.884. There was 1 wrong auto-accept at the threshold alone, and 0 under the app's corroboration policy. Median latency was 1.39 s per image. This is a sanity set, **not** site footage.
- End-to-end demo run: [docs/evaluation/DEMO_RESULTS.md](evaluation/DEMO_RESULTS.md), produced by `scripts/run_demos.py`. It ran a real server process with real ANPR models on CPU, SQLite and the mock WhatsApp provider. Inputs were openly licensed photos and **synthetic** clips (animated stills, not CCTV). It reports **33 of 33 checks passed** across scenarios A–K. WhatsApp delivery in that run is simulated.

---

## §1 Goals and success metrics

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §1 Goal 1 | Identify arriving vehicles from the plate; no manual entry for returning customers | Partial | `backend/app/services/recognition_service.py` (`_handle_entry`), `backend/app/services/visit_service.py` (`create_visit` links vehicle and customer) | `test_recognition_flow.py::test_returning_customer_is_linked`; DEMO_RESULTS E. The logic is done; accuracy on site cameras has not been measured (see §6.1 ANPR accuracy) |
| §1 Goal 2 | Timestamped status changes; cameras first, staff buttons as fallback | Implemented | `backend/app/domain/visit_rules.py`, `backend/app/services/visit_service.py` (`_apply_status` writes `VisitStatusEvent`) | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras`, `test_workflow_billing.py::test_manual_visit_and_normal_transitions` |
| §1 Goal 3 | WhatsApp in English when the vehicle is ready | Needs deployment environment | `backend/app/services/notification_service.py`, `backend/app/notifications/providers.py` (`WhatsAppCloudProvider`) | `test_notifications.py::test_ready_message_queued_once_and_simulated`; DEMO_RESULTS I (mock provider only). No real Cloud API send has been made |
| §1 Goal 4 | Live owner dashboard of KPIs | Implemented | `backend/app/services/analytics_service.py`, `frontend/src/pages/Dashboard.tsx`, `frontend/src/pages/Analytics.tsx` | `test_api_endpoints.py::test_all_get_endpoints` (endpoints respond). The KPI values themselves are not tested |
| §1 Goal 5 | One bill per visit, no packages | Implemented | `backend/app/services/billing_service.py` | `test_workflow_billing.py::test_one_active_bill_per_visit_and_cancel_needs_reason` |
| §1 SM-1 | ≥90% of visits read correctly without staff correction | Needs deployment environment | KPI `recognition.auto_read_rate_pct` / `correction_rate_pct` in `analytics_service.py` | Not verified. Needs 3 months of live data |
| §1 SM-2 | ≥98% of visits with a complete timeline | Needs deployment environment | KPI `complete_timeline_pct` in `analytics_service.py` | Not verified |
| §1 SM-3 | ≥95% of ready WhatsApp messages sent within 2 min | Needs deployment environment | KPI `notifications.ready_send_latency_seconds`; the scheduler dispatches every 5 s (`backend/app/jobs/scheduler.py`) | Not verified with real WhatsApp |
| §1 SM-4 | ≥95% of returning customers recognised | Needs deployment environment | KPI `customers.repeat` plus auto-link logic | Not verified |
| §1 SM-5 | New-customer registration in under 60 s | Needs deployment environment | One-screen registration: `POST /registrations` (`customer_service.register_walk_in`), `frontend/src/pages/VisitDetail.tsx` (`RegisterModal`), `frontend/src/pages/Customers.tsx` (`WalkInModal`) | Manual (not timed with staff) |

## §2 Scope

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §2 In-scope | ANPR from existing IP CCTV at entry and bays | Needs deployment environment | `backend/app/ingest/stream_manager.py`, `backend/app/ingest/sources.py` (`StreamFrameSource` over RTSP via OpenCV/FFmpeg), `backend/app/vision/*` | Pipeline tested on images and synthetic video (`test_ai_pipeline.py`). Never run against a real RTSP camera |
| §2 In-scope | Customer and vehicle register; returning-vehicle recognition; visit tracking; billing; dashboard; staff web app; RBAC; audit; retention | See §4–§6 | — | — |
| §2 Out-of-scope | Packages, booking, multi-branch UI, Malayalam, SMS/email, payment links, GST e-invoicing | Not built (correct) | Only `branch_id` columns and a language key on templates were added for later use | — |

## §3 Site setup and user roles

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §3 Camera plan | CAM-1 entry, CAM-2 Bay 1 entry, CAM-3 Bay 2 exit; works with 2 cameras (wash completion from the tablet) | Implemented | Source roles `ENTRY`, `BAY1_ENTRY`, `BAY1_TO_BAY2`, `BAY2_EXIT`, `PICKUP_EXIT` in `backend/app/domain/enums.py` and `visit_rules.py` (`SOURCE_ROLE_STATUS`); virtual CAM-1/2/2B/3 seeded in `backend/app/bootstrap.py` | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras` |
| §3 Camera specs | RTSP/ONVIF, ≥1080p, plate ≥120 px, ≤30°, IR, shielded | Needs deployment environment | Site survey item; the software scales frames to ≤1920 px | Not verified |
| §3 Role: Owner | Everything, including prices, users, settings, export and deletion | Implemented | `backend/app/api/deps.py` (`Owner`), owner-only checks in services | `test_api.py::test_role_permissions` |
| §3 Role: Counter | Register, fix misreads, bill, deliver, resend | Implemented | `CounterUp` dependency; `ROLE_TARGETS` in `visit_rules.py` | `test_api.py::test_role_permissions` |
| §3 Role: Bay | Bay queue, start/done/ready, override camera status | Implemented | `ROLE_TARGETS[Role.BAY]`; `frontend/src/pages/Board.tsx` | `test_workflow_billing.py::test_bay_staff_cannot_deliver`, `test_api.py::test_bay_role_sees_masked_phone` |
| §3 Role: Customer | Gets WhatsApp; STOP to opt out; no login | Implemented | `notification_service.handle_inbound` | `test_notifications.py::test_stop_reply_withdraws_consent_and_cancels_queue` |
| §3 Role: System (camera service) | Creates visits and status events from detections | Implemented | `backend/app/jobs/emitter.py`, `recognition_service.py`; device API keys in `backend/app/api/routes/ingest.py` | `test_api.py::test_external_ingest_with_api_key` |

## §4 Workflows

### §4.1 Visit statuses

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §4.1 | Each change is stored as a timestamped event with source (camera/staff/system) | Implemented | `VisitStatusEvent` in `backend/app/models/visits.py` (`occurred_at`, `recorded_at`, `source`, `user_id`, `reason`); `visit_service._status_event` | `test_workflow_billing.py::test_manual_visit_and_normal_transitions` |
| §4.1 ARRIVED | CAM-1 read creates the visit; counter can create it manually | Implemented | `recognition_service._handle_entry`; `visit_service.create_manual` (`POST /visits`); "Manual check-in" in `Board.tsx` | `test_recognition_flow.py::test_new_vehicle_creates_visit_flagged_new`, `test_workflow_billing.py::test_manual_visit_and_normal_transitions` |
| §4.1 WASH_STARTED | CAM-2 sees vehicle enter Bay 1; "Start wash" button | Implemented | `visit_service.camera_observed`; `Board.tsx` `nextAction` | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras` |
| §4.1 WASH_COMPLETED | CAM-3 sees vehicle leave Bay 2; "Wash done" button | Implemented | Same as above | Same as above |
| §4.1 READY_FOR_PICKUP | Automatic after WASH_COMPLETED plus a configurable delay (default 0); "Ready" button | Implemented | `visit_service._schedule_ready`, `promote_due_ready` (scheduler); setting `workflow.ready_delay_minutes` | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras` (delay 0 only; a non-zero delay is not tested) |
| §4.1 DELIVERED | Bill paid and staff marks it handed over | Implemented | `visit_service._check_delivery_payment` (blueprint D20: blocked unless paid; owner can override with a reason) | `test_workflow_billing.py::test_delivery_requires_paid_bill`; DEMO_RESULTS F2 |
| §4.1 CANCELLED | Never automatic; counter only, with a reason | Implemented | `REASONS_REQUIRED_FOR`, `CANCEL_REASONS` in `visit_rules.py`; camera events cannot cancel (`check_camera_transition`) | Not verified by a dedicated test |
| §4.1 Overrides | Staff can override any camera status; the override records who and why; no backward moves except by override | Partial | `TRANSITIONS` matrix and `check_staff_transition` in `visit_rules.py`; audit entry `visit.override` | `test_workflow_billing.py::test_backward_move_requires_override_reason`. "Who" is the logged-in account. A shared bay-tablet login cannot identify the person (blueprint D19 personal PIN not built) |

### §4.2 First visit (new customer)

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §4.2 step 1 | CAM-1 reads plate and creates the visit in ARRIVED | Implemented | `recognition_service._handle_entry` | `test_recognition_flow.py::test_new_vehicle_creates_visit_flagged_new` |
| §4.2 step 2 | "New vehicle" alert on the counter screen with the plate photo | Implemented | `NEW_VEHICLE` flag; `Board.tsx` flags and click-through to `VisitDetail.tsx`; snapshot via `Media` component | Manual |
| §4.2 step 3 | Staff enters mobile number, optional name, vehicle type and consent tick | Implemented | `RegisterModal` in `VisitDetail.tsx` calls `POST /registrations` with a vehicle-type field pre-filled from the camera. The configured consent notice (`ConsentNotice` in `components/domain.tsx`) is shown in this modal, `WalkInModal`, the new-customer form and the record-consent dialog | `test_api.py::test_bay_role_sees_masked_phone` (calls `/registrations`); DEMO_RESULTS scenario D |
| §4.2 step 4 | WhatsApp welcome/check-in message after registration | Not implemented | The check-in message is queued only when the visit is created (`notification_service.on_visit_arrived`). Registering afterwards (`customer_service._link_open_visits`) sends nothing, and check-in is off by default | Not verified |
| §4.2 steps 5–7 | Wash proceeds, ready message, bill, payment, DELIVERED, WhatsApp receipt | Implemented | See §4.1, NOT-01, BIL-* | See those rows |

### §4.3 Repeat visit

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §4.3 steps 1–2 | Match existing vehicle; link customer automatically; counter screen shows name and visit count | Partial | Auto-link in `visit_service.create_visit`. The board card shows the customer name (`Board.tsx`); the **visit count is not shown** on the board (only on the customer page) | `test_recognition_flow.py::test_returning_customer_is_linked` |
| §4.3 step 3 | Check-in message, configurable on/off | Implemented | Setting `notifications.checkin_enabled` (default off, per blueprint) read in `on_visit_arrived` | Not verified by a test |
| §4.3 | One phone can own several vehicles; staff can transfer a vehicle to a new owner | Implemented | `Vehicle.customer_id` plus `VehicleOwnership` history; `customer_service.transfer_vehicle`; `frontend/src/pages/Vehicles.tsx` | Not verified by a test |

### §4.4 Misreads and unknown plates

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §4.4 rule 1 | Confidence ≥ threshold (0.85) and exact match: auto-link | Implemented (stricter) | `backend/app/domain/recognition_policy.py` adds two rules: frames must agree, and a reading with fewer than 2 independent reads needs ≥0.97 | `test_policy_and_migrations.py::test_policy_*`, `test_recognition_flow.py::test_returning_customer_is_linked` |
| §4.4 rule 2 | Low confidence or failed format: create a "Needs review" visit with the photo | Implemented | `_handle_entry` (low-confidence branch); `ReviewService.create`; `frontend/src/pages/Review.tsx` | `test_recognition_flow.py::test_low_confidence_creates_review_not_a_guess`, `::test_invalid_read_never_invents_a_plate`, `test_policy_and_migrations.py::test_uncorroborated_event_goes_to_review` |
| §4.4 rule 3 | Close match (1 character, or a 0/O, 1/I, 8/B, 5/S swap): suggest the known vehicle; one-tap confirm | Implemented | `plates.near_match`, `find_near_matches`, `suggest_corrections` in `backend/app/domain/plates.py`; `recognition_service._suggestions`; `ReviewService.confirm_plate` | `test_workflow_billing.py::test_review_confirm_plate_resolves_and_links`. The near-match function itself has no direct unit test |
| §4.4 rule 4 | No plate visible: create an "Unidentified vehicle" visit with snapshot; staff enters the plate | Implemented | `recognition_service._handle_no_plate`; `visit_service.correct_plate` | `test_recognition_flow.py::test_no_plate_creates_unidentified_visit`, `test_workflow_billing.py::test_manual_visit_without_plate_is_allowed` |
| §4.4 rule 5 | Same plate at CAM-1 within 10 min: same visit, no duplicate | Implemented | `recognition_service._find_duplicate` (`dedup.entry_seconds` = 600) plus the open-visit check | `test_recognition_flow.py::test_duplicate_entry_within_window_is_suppressed`; DEMO_RESULTS scenario C |
| §4.4 rule 6 | Read at CAM-2/CAM-3 with no open visit: create the visit retroactively with a warning flag | Implemented | `recognition_service._handle_bay` (`RETRO_STATUS`, `RETROACTIVE` flag, review item) | `test_recognition_flow.py::test_bay_read_without_entry_creates_retroactive_visit` |
| §4.4 rule 7 | Unregistered and not registered: visit continues, no WhatsApp, appears in an "Unregistered" report | Partial | `UNREGISTERED` flag; message gate in `notification_service.eligibility`; flag filter in `frontend/src/pages/Visits.tsx`; KPI `unregistered_visits`. There is no dedicated report or "skip registration" action, only the visit filter and the CSV `flags` column | `test_notifications.py::test_no_message_without_consent` (covers the consent gate, not the unregistered case directly) |
| §4.4 | Corrections stored with the original read and photo | Implemented | `RecognitionEvent.corrected_plate/corrected_by/corrected_at` keep `plate_raw` and media ids (`visit_service.correct_plate`) | `test_workflow_billing.py::test_correct_plate_records_audit` |

### §4.5 Indian plate formats

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §4.5 Standard | KL 07 AB 1234, all state codes | Implemented | `backend/app/domain/plates.py` (`_STANDARD`, `STATE_CODES`) | `test_plates.py::test_valid_formats`, `::test_unknown_state_rejected_unless_manual_other` |
| §4.5 Old single-digit RTO | KL 7 A 123 is normalised to KL07A123; ambiguous series-less reads are not guessed | Implemented | `_standard()` pads the RTO; ambiguity rule | `test_plates.py::test_valid_formats` (`kl7a123`), `::test_ambiguous_series_less_plate` |
| §4.5 BH series | 22 BH 1234 AB | Implemented | `_BH` | `test_plates.py::test_valid_formats`; ANPR_EVALUATION (`bh_series_diagram.png` read correctly) |
| §4.5 Two-line plates | Read both lines and join | Partial | The OCR layer splits rows (`backend/app/vision/ocr.py`); `plates.clean` joins them | ANPR_EVALUATION: 4 of 6 two-line samples read exactly (`kl_car_two_line_old` and `ap_scooter_italic_two_line` failed). No site bike footage |
| §4.5 Yellow/green plates | Read equally well | Partial | `classify_plate_colour` in `ocr.py` is a display hint only; no colour-specific handling | ANPR_EVALUATION: `ts_nexon_ev_green` correct; `kl_ev_bus_green` not read (unlabelled). No yellow commercial plate was measured separately |
| §4.5 Temporary/dealer | Allow manual entry; do not reject | Implemented | `_TEMPORARY`; `analyse(allow_other=True)` for manual entry (`OTHER` format) | `test_plates.py::test_temporary_plate`, `::test_unknown_state_rejected_unless_manual_other` |
| §4.5 Canonical form | Uppercase, no separators, RTO 2 digits; store canonical and raw | Implemented | `plates.analyse`; `RecognitionEvent.plate_raw` and `plate_canonical` | `test_plates.py::test_valid_formats` |

## §5 Functional requirements

### §5.1 Camera and ANPR

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| CAM-01 (M) | Connect to each IP camera over RTSP (ONVIF optional); admin can add, edit, disable a camera and set its role | Needs deployment environment | `backend/app/services/source_service.py` (create/update/disable, owner only, URL encrypted); `backend/app/api/routes/sources.py` (start/stop); `stream_manager.py`; `frontend/src/pages/Sources.tsx`. The admin side is done. ONVIF is not implemented. Stream workers are **not restarted automatically** after a server restart; the owner must press Start again | `test_api.py::test_secrets_never_returned`, `::test_role_permissions`. Never connected to a real camera |
| CAM-02 (M) | Detect vehicles in a configurable ROI per camera; ignore people and passing traffic | Implemented | `InputSource.roi` / `trigger_line`; `backend/app/vision/aggregator.py`, `geometry.py`, `processor.qualifies`; detector keeps only COCO vehicle classes (`yolox_detector.py`) | Not verified by a test with ROI set; real-site ROI is a deployment task |
| CAM-03 (M) | Return canonical plate, raw text, confidence, vehicle crop and full-frame snapshot | Implemented | `backend/app/jobs/emitter.py` (snapshot and crop stored); `RecognitionEvent` fields | `test_ai_pipeline.py::test_operational_image_creates_visit`, `::test_all_reported_confidences_come_from_models`; DEMO_RESULTS scenarios A, B, H |
| CAM-04 (S) | Suggest vehicle type (car, lorry, bike) from the image | Partial | COCO class mapped to `CAR`/`BIKE`/`BUS`/`LORRY` in `yolox_detector.py`; stored on the visit. `RegisterModal` submits it without letting staff change it there | DEMO_RESULTS scenarios A/B (classes observed). Not tested |
| CAM-05 (M) | Debounce: one event per vehicle per camera within a window (10 min entry, 2 min bays) | Implemented | Tracker aggregates per track (`vision/tracker.py`, `aggregator.py`); `recognition_service._find_duplicate` with `dedup.entry_seconds`/`dedup.bay_seconds` and a per-source override | `test_recognition_flow.py::test_duplicate_entry_within_window_is_suppressed`, `test_ai_pipeline.py::test_video_two_vehicles_tracked_once_each`; DEMO_RESULTS scenario C |
| CAM-06 (S) | Bay occupancy: know whether Bay 1 and Bay 2 are occupied even without a readable plate | Not implemented | No occupancy detection. Bay position comes only from plate reads at a `BAY1_TO_BAY2` source or the staff "Move to Bay 2" tap (`visit_service.staff_set_location`). A no-plate bay event only creates a review item | Not verified |
| CAM-07 (M) | Alert the owner and counter if a stream is down for more than 2 minutes | Partial | `source_service.check_health` (every 30 s, `health.source_offline_seconds` = 120) raises a `SOURCE_DOWN` alert. Alerts are visible in-app on the owner Dashboard and Health page (owner only). Counter and bay staff see only the source status on `Sources.tsx`, with no alert banner. There is no push or WhatsApp alert to the owner's phone | Not verified by a test |
| CAM-08 (M) | Buffer events locally when the internet is down and sync in order afterwards | Partial | No buffer exists. In the built single-process design, camera events are written directly to the local database, so an internet outage does not lose them. For an external edge producer, `POST /ingest/events` is idempotent (`event_uid`) and late events are backfilled without moving status backwards. The producer-side buffer/outbox is not built | `test_recognition_flow.py::test_same_event_uid_is_idempotent`, `::test_late_event_backfills_without_moving_backwards`, `test_api.py::test_external_ingest_with_api_key` |

### §5.2 Customers and vehicles

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| CUS-01 (M) | Register a customer: +91 mobile validated, optional name, WhatsApp consent | Implemented | `backend/app/domain/phone.py`; `customer_service.create`; `ConsentRecord` with method, notice version and user | `test_plates.py::test_phone_normalisation_and_masking`, `test_api.py::test_validation_errors_are_readable` |
| CUS-02 (M) | Register a vehicle: canonical plate, type, optional make/model/colour; link to one customer | Implemented | `customer_service.register_vehicle`, `register_walk_in` | `test_api_endpoints.py::test_all_get_endpoints` (seeding), DEMO_RESULTS scenario D |
| CUS-03 (M) | One customer, many vehicles; search by plate, phone or name | Implemented | `customer_service.search`, `search_vehicles` | `test_api_endpoints.py::test_all_get_endpoints` (`?q=anu`, `?q=KL07`) |
| CUS-04 (S) | Transfer a vehicle to another customer, keeping visit history | Implemented | `customer_service.transfer_vehicle`; `VehicleOwnership`; closed visits keep their `customer_id` snapshot (blueprint D1) | Not verified by a test |
| CUS-05 (M) | Edit or delete a customer; delete removes or anonymises personal data | Partial | Edit: `customer_service.update` (audited). Delete: `customer_service.anonymise` clears name, phone and notes, unlinks vehicles, scrubs bill name snapshots, notification phones/bodies and inbound messages, and redacts personal values in the customer's `audit_log` rows (`audit_service.redact_personal_data`). **Not removed:** plate images and plate text on past visits (vehicle data kept for the business record; retention settings apply) | `test_notifications.py::test_anonymised_customer_not_messaged`, `::test_anonymise_erases_personal_data_from_audit_log` |
| CUS-06 (M) | Customer history: all visits, bills and messages | Implemented | `GET /customers/{id}` with visits including bill summary (`api/serialize.py`); messages via the Notifications page filtered by customer (`Customers.tsx`) | `test_api_endpoints.py::test_all_get_endpoints` (endpoint only) |

### §5.3 Visits and status tracking

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| VIS-01 (M) | Create a visit automatically on entry, or manually | Implemented | `recognition_service._handle_entry`; `visit_service.create_manual` | `test_recognition_flow.py::test_new_vehicle_creates_visit_flagged_new`, `test_workflow_billing.py::test_manual_visit_and_normal_transitions`, `test_recognition_flow.py::test_manual_event_works_with_ai_disabled` |
| VIS-02 (M) | Move status automatically from camera events per §4.1 | Implemented | `visit_service.camera_observed`, `check_camera_transition` | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras`, `::test_multiple_active_vehicles_are_independent`, `::test_low_confidence_bay_read_does_not_change_status`. Simulated events only; on-site rate is AC-4 |
| VIS-03 (M) | Bay tablet live queue: waiting, Bay 1, Bay 2, ready; plate, type, time in status | Implemented | `frontend/src/pages/Board.tsx` (columns by status, Bay 1/Bay 2 location badge, minutes in stage); `GET /visits/board` | Manual |
| VIS-04 (M) | Big buttons to set status, with an override reason list | Implemented | `Board.tsx` (`size="lg"`, h-12 = 48 px); override dialog in `VisitDetail.tsx` using `OVERRIDE_REASONS` from `GET /visits/rules` | Manual; rules covered by `test_workflow_billing.py::test_backward_move_requires_override_reason` |
| VIS-05 (M) | "Needs review" queue for low-confidence reads and unidentified vehicles | Implemented | `backend/app/services/review_service.py`, `backend/app/api/routes/review.py`, `frontend/src/pages/Review.tsx` (photo, suggestions, one-tap confirm) | `test_workflow_billing.py::test_review_confirm_plate_resolves_and_links` |
| VIS-06 (S) | Merge two visits created by mistake | Partial | `visit_service.merge` and `POST /visits/merge`. In the UI it is reachable only from review-queue "merge" suggestions (`Review.tsx`); there is no general "merge these visits" action on the visit page | Not verified by a test |
| VIS-07 (M) | Live updates on all screens within 3 s without refresh | Implemented | `backend/app/realtime/hub.py`, `backend/app/api/ws.py`, `frontend/src/lib/realtime.ts` (topic-based refetch; full resync after reconnect) | `test_api.py::test_websocket_requires_session` (push received). The 3 s target has not been measured |
| VIS-08 (S) | Alert staff when a vehicle stays in one status too long | Implemented | `visit_service.check_overstay` (scheduler, `workflow.overstay_minutes`); `OVERSTAY` flag shown red on board cards plus a `SystemAlert` | Not verified by a test |

### §5.4 WhatsApp notifications

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| NOT-01 (M) | Pre-approved English templates via the WhatsApp Business Platform: check-in, ready, receipt | Needs deployment environment | `notification_service.DEFAULT_TEMPLATES`, `enqueue`, `dispatch_due`; `WhatsAppCloudProvider.send_template` (Graph API). Default provider is `mock`. Templates must be approved by Meta | `test_notifications.py::test_ready_message_queued_once_and_simulated` (mock only) |
| NOT-02 (M) | Send only to consented customers; never to unregistered vehicles | Implemented | `notification_service.eligibility`, checked when queuing and again before sending (`_deliver`); review/unidentified visits blocked | `test_notifications.py::test_no_message_without_consent`, `::test_anonymised_customer_not_messaged` |
| NOT-03 (M) | Track sent/delivered/read/failed from webhooks; show on the visit | Implemented (code) / Needs deployment environment (real webhooks) | `POST /webhooks/whatsapp` with signature check (`routes/notifications.py`); `apply_status_update` (forward-only); visit timeline in `visit_service.timeline` | Not verified. No test posts a signed webhook |
| NOT-04 (M) | Retry failed sends up to 3 times; show failures to counter with a Resend button | Implemented | `_deliver` (backoff 30/120/600 s, `max_attempts` 3, permanent errors not retried); `NOTIFICATION_FAILED` alert; Resend in `frontend/src/pages/Notifications.tsx` (counter and owner) | `test_notifications.py::test_mock_failure_suffix_records_failure` (asserts FAILED **or** QUEUED, so the 3-attempt limit is not strictly asserted) |
| NOT-05 (M) | Never send the same ready message twice unless staff resends | Implemented | `dedup_key` `visit:{id}:{code}:g{n}` plus unique constraint; `manual=True` only on resend | `test_notifications.py::test_ready_message_queued_once_and_simulated` |
| NOT-06 (M) | STOP sets consent false and stops all messages | Implemented | `notification_service.handle_inbound` (STOP/UNSUBSCRIBE…, START re-grants; queued messages cancelled; consent record written) | `test_notifications.py::test_stop_reply_withdraws_consent_and_cancels_queue` (simulated inbound) |
| NOT-07 (S) | Templates and language configurable, so Malayalam can be added without code changes | Implemented | `MessageTemplate(code, language)`; `notifications.language` setting with English fallback; template create/edit in `frontend/src/pages/Settings.tsx` | Not verified by a test |
| NOT-08 (C) | Owner daily WhatsApp summary | Not implemented | Only an enum value `DAILY_SUMMARY` exists in `backend/app/domain/enums.py` | — |

### §5.5 Billing

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| BIL-01 (M) | Price list by vehicle type, editable by the owner | Implemented | `billing_service.set_price` (owner only, audited, effective-dated `PriceListEntry`); Settings prices tab | `test_workflow_billing.py::test_bill_totals_sequence_and_gst` (seeded prices) |
| BIL-02 (M) | One bill per visit, pre-filled with the type price; amount editable; extra lines with a note | Implemented | `billing_service.create`, `draft_lines`, `update_lines`, `_require_note_for_price_change`; `BillLine` table | `test_workflow_billing.py::test_one_active_bill_per_visit_and_cancel_needs_reason`, `test_api.py::test_changed_base_price_needs_and_accepts_a_note` |
| BIL-03 (M) | Payment mode (cash, UPI, card) and paid/unpaid | Implemented | `billing_service.pay`; `BillStatus.UNPAID/PAID` | `test_workflow_billing.py::test_delivery_requires_paid_bill` |
| BIL-04 (M) | Printable receipt (80 mm thermal and A4) and receipt via WhatsApp | Partial | Browser print with `@page` 80 mm / A4 in `frontend/src/pages/Billing.tsx` and `index.css`; WhatsApp receipt queued on payment (`on_bill_paid`). Printing on the actual thermal printer and real WhatsApp delivery are unproven | `test_workflow_billing.py::test_bill_totals_sequence_and_gst` (receipt data); printing: manual |
| BIL-05 (M) | Sequential bill numbers per financial year; no delete, only cancel with a reason | Implemented | `billing_service._allocate_number` (`BillSequence` per FY, row lock), `cancel`; no delete route exists in `routes/billing.py` | `test_workflow_billing.py::test_bill_totals_sequence_and_gst`, `::test_one_active_bill_per_visit_and_cancel_needs_reason` |
| BIL-06 (S) | Switchable GST fields (GSTIN, rate) | Implemented | `billing.gst_enabled`, `gst_rate_percent`, `sac_code`; branch GSTIN validated in `routes/admin.py`; CGST/SGST split in `receipt()` | `test_workflow_billing.py::test_bill_totals_sequence_and_gst` |

### §5.6 Owner dashboard and reports

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| DSH-01 (M) | Live view: on site, each bay, waiting, ready not collected | Implemented | `analytics_service.live`; `Dashboard.tsx`. Per-bay counts are only correct when Bay 2 entry is recorded (camera at `BAY1_TO_BAY2` or staff tap) | `test_api_endpoints.py::test_all_get_endpoints` (endpoint only) |
| DSH-02 (M) | KPIs for today/range with previous-period comparison (full list in PRD) | Partial | `analytics_service.kpis`, `kpis_with_comparison`. Every listed KPI is computed. Bay utilisation is wash-line occupancy, with per-bay figures only where Bay 2 entry is known. The figures are not checked against a manual count | Not verified. No test checks KPI values (AC-10) |
| DSH-03 (M) | Charts: daily vehicles and revenue, hourly heatmap, vehicle-type split | Implemented | `analytics_service.charts`; `frontend/src/pages/Analytics.tsx` | `test_api_endpoints.py::test_all_get_endpoints` (endpoint only) |
| DSH-04 (S) | Customer list with visit count, last visit, total spend; "not visited in 30/60/90 days" filter | Implemented | `customer_service.search(inactive_days=…)`; `Customers.tsx` (`INACTIVE_OPTIONS`) | `test_api_endpoints.py::test_all_get_endpoints` (no inactive filter case) |
| DSH-05 (S) | Export any report to CSV or Excel | Partial | `GET /analytics/export` exports visits and bills only (CSV/XLSX, with formula-injection guard). The KPI summary, customer list and notifications cannot be exported | `test_api_endpoints.py::test_all_get_endpoints` (visits CSV/XLSX, bills CSV) |
| DSH-06 (M) | Mobile-friendly | Implemented | Responsive Tailwind layout (`frontend/src/components/Layout.tsx`) | Manual |

### §5.7 Administration

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| ADM-01 (M) | Users with the §3 roles; login by phone or email with password; optional OTP | Implemented (OTP not built) | `backend/app/services/auth_service.py` (Argon2id, lockout, sessions), `backend/app/core/security.py`; Settings staff tab | `test_api.py::test_requires_login`, `::test_wrong_password_is_generic`, `::test_lockout_after_repeated_failures`, `::test_session_cookie_flags`, `::test_logout_revokes_session`, `::test_password_change_revokes_other_sessions` |
| ADM-02 (M) | Settings: opening hours, thresholds, ready delay, overstay, prices, templates, business details | Implemented | `backend/app/services/settings_service.py` (typed and bounded), `routes/admin.py`, `Settings.tsx`. Caveat: `retention.inactive_customer_years` is editable but **not read by any code** | Not verified by a dedicated test (the billing test changes `gst_enabled`) |
| ADM-03 (M) | Audit log of every manual change: who, what, when, old and new | Implemented | `backend/app/services/audit_service.py`, called by visit, customer, vehicle, bill, price, settings, user, source and template changes; owner view in `frontend/src/pages/Health.tsx` | `test_workflow_billing.py::test_correct_plate_records_audit`. "Who" is limited by shared logins (see §4.1 Overrides) |

## §6 Technical requirements

### §6.1 Non-functional requirements

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §6.1 Latency | Plate read to screen ≤5 s; status change to WhatsApp send ≤60 s | Needs deployment environment | Events are emitted when a track ends; scheduler tick every 5 s; WebSocket push | ANPR_EVALUATION: median 1.39 s, p90 2.69 s per image (CPU). DEMO_RESULTS C: about 2.4 fps processing. End-to-end time has not been measured |
| §6.1 ANPR accuracy | ≥90% day, ≥80% night on a labelled set from the site's own cameras | Needs deployment environment | `scripts/evaluate_anpr.py` (harness exists) | ANPR_EVALUATION: 82.8% plate recall on 29 Wikimedia plates. **Not site footage; no day/night split** |
| §6.1 Capacity | 20/day, up to 200/day and 5 cameras without redesign | Needs deployment environment | One stream thread per source and a shared analyzer lock (`processor.py`). On CPU, about 0.4 s per frame for a single stream | Not verified with 5 streams |
| §6.1 Availability | 99.5% uptime; tablet works in manual mode if cameras or ANPR fail | Partial | Manual mode always available; `recognition.enabled` switch; buttons do not depend on the cameras. Uptime is a deployment matter | `test_recognition_flow.py::test_manual_event_works_with_ai_disabled`; DEMO_RESULTS J |
| §6.1 Offline tolerance | Edge box buffers ≥24 h; staff app records taps offline and syncs (S) | Not implemented | No edge buffer and no offline queue in the web app (no service worker or IndexedDB). The UI shows "Offline – retrying" (`Layout.tsx`) | — |
| §6.1 Security: HTTPS | HTTPS everywhere | Needs deployment environment | The app serves plain HTTP. In production, `validate_for_runtime` refuses to start unless `QW_COOKIE_SECURE=true`; HSTS is sent when secure. No TLS proxy config in the repo | `test_api.py::test_session_cookie_flags`, `::test_security_headers` |
| §6.1 Security: passwords | Passwords hashed | Implemented | Argon2id (`core/security.py`) | `test_api.py::test_wrong_password_is_generic` |
| §6.1 Security: RBAC | Role-based access | Implemented | `api/deps.py`, service-level checks | `test_api.py::test_role_permissions`, `::test_csrf_header_required_for_cookie_writes` |
| §6.1 Security: streams | Camera streams never exposed to the internet | Partial | Stream URLs Fernet-encrypted and never returned (`source_service`, `serialize.source_out`). Network isolation is a site task | `test_api.py::test_secrets_never_returned` |
| §6.1 Security: secrets | Secrets in a vault or environment config | Implemented | `QW_*` environment variables / `.env` (`core/config.py`); production refuses default keys | Not verified by a test |
| §6.1 Data residency | Hosting in an India region | Needs deployment environment | Runs on whatever host it is installed on (on-site by default) | — |
| §6.1 Usability | Tablet buttons ≥48 px; bright daylight; English UI | Implemented | `components/ui.tsx` `lg` = h-12 (48 px); English strings | Manual. The daylight check needs the site |
| §6.1 Maintainability | IaC; automated tests for status rules and plate normalisation; logs and metrics with alerts | Partial | Tests: `test_plates.py`, `test_workflow_billing.py`, `test_policy_and_migrations.py`. Structured logging (`core/logging.py`), `/system/health`, `/system/logs`, in-app alerts. **No IaC** (only `setup.ps1`/`setup.sh`/`start.*`), and no external metrics or alerting | `test_policy_and_migrations.py::test_alembic_migration_matches_models` |
| §6.1 Multi-branch ready | Every table carries `branch_id` | Implemented | `BranchMixin` in `backend/app/models/base.py` on all business tables. Child tables `bill_lines` and `user_sessions` inherit it through their parent. The WhatsApp webhook assumes the first branch | `test_policy_and_migrations.py::test_alembic_migration_matches_models` |
| §6.1 Backups | Daily backups kept 30 days; quarterly restore test | Needs deployment environment | **Nothing in the repo**: no backup script, schedule or restore procedure. The default database is a SQLite file in `data/` | — |

### §6.2 Proposed architecture

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §6.2 Edge box | On-site device reads RTSP, runs ANPR, posts events, stores snapshots | Partial | Done in-process by the main server (`ingest/stream_manager.py`, `vision/*`). The edge-to-cloud split is not built; `routes/ingest.py` is ready for an external producer | `test_api.py::test_external_ingest_with_api_key` |
| §6.2 ANPR engine | Open-source or commercial engine chosen in Phase 0 | Implemented (open-source) | YOLOX vehicle detector, open-image-models plate detector, fast-plate-ocr plus RapidOCR (`vision/registry.py`, `scripts/download_models.py`) | ANPR_EVALUATION (non-site) |
| §6.2 Backend | REST plus WebSocket; PostgreSQL; object storage; job queue | Partial | REST and WebSocket are done. Storage is SQLite by default (`QW_DATABASE_URL` can point elsewhere; PostgreSQL is not tested). Images go to the local disk (`storage/backend.py`, `local` only). Jobs run on in-process threads and the scheduler (`jobs/runner.py`, `jobs/scheduler.py`) | `test_api.py::test_data_persists_across_restart`; DEMO_RESULTS K |
| §6.2 Web app | One responsive app with role views | Implemented | `frontend/src` (Vite + React) | Manual |
| §6.2 WhatsApp | Meta Cloud API direct or via a BSP | Needs deployment environment | `WhatsAppCloudProvider` (direct Graph API) | — |

### §6.3 Data model

| Entity | Status | Where implemented | Notes |
| --- | --- | --- | --- |
| Branch, User | Implemented | `backend/app/models/org.py` | User has a password hash, lockout fields and an active flag |
| Customer | Implemented | `backend/app/models/customers.py` | Consent fields plus a `ConsentRecord` history (blueprint data-model gap D4) |
| Vehicle | Implemented | `models/customers.py` | Plus `VehicleOwnership` history (blueprint D1) |
| Camera | Implemented (as `InputSource`) | `models/sources.py` | Encrypted URL, ROI, trigger line, role, `last_seen_at`, API key hash |
| PlateRead | Implemented (as `RecognitionEvent`; `PlateRead` holds per-frame diagnostics) | `models/recognition.py` | Raw and canonical plate, confidence, crop/frame media, corrections, `event_uid` (idempotency) |
| Visit | Implemented | `models/visits.py` | Plus `version` (optimistic locking), `flags`, plate/customer snapshots, location |
| StatusEvent | Implemented | `models/visits.py` (`VisitStatusEvent`, plus `VisitLocationEvent`) | `occurred_at` and `recorded_at` (blueprint D6) |
| Notification | Implemented | `models/notifications.py` | Plus `NotificationEvent`, `InboundMessage` (D7) and `send_group`/`dedup_key` |
| PriceList, Bill | Implemented | `models/billing.py` | `BillSequence` per FY (D9) and a `BillLine` table (D11) |
| AuditLog | Implemented | `models/org.py` | Personal fields are not masked (see CUS-05) |

### §6.4 Integrations

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §6.4 IP cameras | RTSP video, optional ONVIF | Needs deployment environment | See CAM-01; ONVIF not implemented | — |
| §6.4 WhatsApp | Template messages and delivery webhooks | Needs deployment environment | `notifications/providers.py`, `routes/notifications.py` (verify token and `X-Hub-Signature-256` check) | Mock provider only |
| §6.4 Thermal printer | 80 mm ESC/POS via the browser or a print agent | Needs deployment environment | Browser print CSS only (no ESC/POS agent) | Manual, on the real printer |
| §6.4 Templates | Check-in, Ready, Receipt drafts | Implemented | `DEFAULT_TEMPLATES` (with "Reply STOP" and a "there" fallback when the name is missing) | `test_notifications.py::test_ready_message_queued_once_and_simulated` |

### §6.5 Privacy and DPDP Act

| ID | Requirement summary | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| §6.5 Notice and consent | Notice shown; consent recorded with time, method and staff user; printed notice and CCTV signboard | Partial | `ConsentRecord` (method, `notice_version`, `user_id`); notice text from `business.consent_notice_text` shown in `RegisterModal` only, not in `WalkInModal`. Signboard and printed notice are site tasks | Not verified by a test |
| §6.5 Purpose limitation | Data used only for tracking, notifications, billing and reports; no marketing without separate consent | Implemented | No marketing sends exist; a `marketing_consent` field is kept separately | — |
| §6.5 Withdrawal and erasure | Withdraw via STOP or counter; deletion removes name and phone, unlinks plate, keeps anonymised totals | Partial | `set_consent`, `handle_inbound`, `anonymise`. Images and the plate on past visits remain (see CUS-05) | `test_notifications.py::test_stop_reply_withdraws_consent_and_cancels_queue`, `::test_anonymised_customer_not_messaged`, `::test_anonymise_erases_personal_data_from_audit_log` |
| §6.5 Retention | No raw video; crops/frames deleted after 90 days; unregistered reads after 30 days; bills kept | Partial | `retention_service.run` (hourly): expired media deleted; images of unregistered reads deleted after 30 days; per-frame `PlateRead` rows deleted. **The plate text of unregistered `RecognitionEvent` rows and visits is kept.** The 3-year inactivity rule is not implemented. Live streams store no video; uploads expire | Not verified by a test |
| §6.5 Security safeguards | Encryption in transit and at rest, role access, audit, breach steps | Partial | Role access and audit are done. Only stream URLs are encrypted at rest (SQLite file unencrypted). There is no breach-response runbook in the repo | — |
| §6.5 Processors | Contracts with host, BSP and ANPR vendor | Needs deployment environment | Legal/contract task; ANPR runs locally (no ANPR API processor) | — |
| §6.5 Access requests | Owner exports all data about a customer | Implemented | `customer_service.export_data` (owner only, audited); JSON download in `Customers.tsx` | `test_api_endpoints.py::test_all_get_endpoints` (`/customers/{id}/export`) |

## §7 Acceptance criteria

All 14 criteria must pass **on site over 5 consecutive working days**, so none can be accepted from this repository alone. The table shows how ready the code is for each one.

| ID | Criterion (short) | Status | Where implemented | How verified |
| --- | --- | --- | --- | --- |
| AC-1 | Registered car gets an ARRIVED visit within 5 s, linked, with no input | Needs deployment environment | §4.3, §6.1 Latency | `test_recognition_flow.py::test_returning_customer_is_linked` (logic only) |
| AC-2 | Unregistered vehicle shows "New vehicle"; registered in under 60 s; visit linked | Partial | §4.2 (vehicle type not selectable in `RegisterModal`) | DEMO_RESULTS D (linking only); not timed |
| AC-3 | Misread goes to "Needs review" with photo; one-tap correction; correction logged | Implemented | VIS-05, §4.4 | `test_workflow_billing.py::test_review_confirm_plate_resolves_and_links`, `::test_correct_plate_records_audit` |
| AC-4 | Bay 1 entry and Bay 2 exit set statuses from cameras in ≥90% of visits | Needs deployment environment | VIS-02 | Simulated only |
| AC-5 | Every override records user, time and reason in the audit log | Partial | ADM-03. Shared tablet logins do not identify the person (D19 not built) | `test_workflow_billing.py::test_backward_move_requires_override_reason` (does not assert the audit row) |
| AC-6 | Ready message received within 2 min; delivery status on the visit; Resend on failure | Needs deployment environment | NOT-01/03/04 | Mock only |
| AC-7 | STOP means no further messages | Implemented (code) | NOT-06 | `test_notifications.py::test_stop_reply_withdraws_consent_and_cancels_queue`. A real inbound webhook has not been tested |
| AC-8 | No message ever to unregistered or non-consented numbers | Implemented | NOT-02 | `test_notifications.py::test_no_message_without_consent` |
| AC-9 | Bill created, paid, printed on thermal, sent on WhatsApp; numbers sequential; no delete | Partial | BIL-01..05 (printer and WhatsApp unproven) | `test_workflow_billing.py::test_bill_totals_sequence_and_gst` |
| AC-10 | Dashboard KPIs match a manual count (±1 vehicle, ±1 min wash time) | Needs deployment environment | DSH-02 | Not verified (no KPI value tests) |
| AC-11 | Unplugging a camera raises an alert within 2 min; tablet continues manually | Partial | CAM-07 (owner-only alert view; streams not auto-restarted) | Not verified |
| AC-12 | 30 min internet cut loses no events; they appear in the cloud within 5 min | Not implemented (for the edge→cloud design) | CAM-08. In the single local server, camera events do not need the internet, but WhatsApp sends retry for only about 2.5 min (3 attempts; back-offs 30 s and 120 s) before FAILED | — |
| AC-13 | Every §4.5 format (two-line bike, yellow commercial) read or correctable | Partial | §4.5; manual correction works for all formats | `test_plates.py`; ANPR_EVALUATION (two-line 4/6) |
| AC-14 | Deleting a customer removes name and phone everywhere; anonymised totals kept | Implemented (name/phone) | CUS-05; plate text/images on past visits are kept | `test_notifications.py::test_anonymise_erases_personal_data_from_audit_log` |

## Blueprint decisions and questions cited in the code

| Blueprint item | What it says | Status in code | Where | How verified |
| --- | --- | --- | --- | --- |
| D20 (decision) | Delivery with an unpaid bill: block by default; owner override | Implemented | `workflow.require_paid_bill_for_delivery` read in `visit_service._check_delivery_payment` | `test_workflow_billing.py::test_delivery_requires_paid_bill` (block path; owner override not tested) |
| Q14 / B8 | Some vehicles skip a bay or use Bay 1 only | Implemented | WASH_STARTED→WASH_COMPLETED without a Bay 2 entry is flagged `SKIPPED_BAY` when `workflow.allow_bay_skip` is on, otherwise `MISSING_STEP` (`visit_service._apply_status`). A missed CAM-2B read cannot be told apart from a real Bay-1-only wash, so the flag means "Bay 2 not observed" | `test_workflow_billing.py::test_bay1_only_wash_follows_allow_bay_skip_setting` |
| D18 | Bay position tracking | Implemented | Staff "Move to Bay 2" tap (`Board.tsx`, `staff_set_location`) plus an optional `BAY1_TO_BAY2` camera role | `test_recognition_flow.py::test_full_lifecycle_through_virtual_cameras` |
| D19 | Shared tablet identity (personal PIN for overrides) | Not implemented | — | — |
| D21 | Customer replies on WhatsApp (auto-reply or coexistence) | Not implemented | Inbound messages are stored (`InboundMessage`); no auto-reply | — |
| Data-model gaps D1–D12 | Ownership history, plate snapshot, `branch_id` everywhere, consent records, idempotency, two timestamps, inbound table, device identity, bill sequence, optimistic locking, bill lines, settings/templates | Implemented | See §6.3; device identity is an API key per `EXTERNAL` source | `test_recognition_flow.py::test_same_event_uid_is_idempotent`, `test_workflow_billing.py::test_optimistic_concurrency`, `test_api.py::test_external_ingest_with_api_key` |
| C11 | Retention periods pending legal review (DPDP Rule 8(3)) | Open | Defaults in `settings_service.py`, applied by `retention_service.py` | — |

---

## Gaps, ordered by importance

1. **ANPR accuracy, latency and capacity are unproven on site** (§6.1 ANPR accuracy, AC-1, AC-4, AC-13). The only measurement is 82.8% recall on 29 Wikimedia plates, with no day/night split, no bay cameras and no 5-stream load test. The PRD needs ≥90% day and ≥80% night on the site's own footage.
2. **Nothing has run against real cameras or real WhatsApp** (CAM-01, NOT-01, NOT-03, AC-6/7). RTSP, Cloud API sends and signed webhooks are code-only. Templates still need Meta approval.
3. **Customer erasure keeps vehicle data** (CUS-05, §6.5, AC-14). Name and phone are now removed everywhere, including the audit log; plate images and plate text on past visits are kept (needs a legal decision).
4. **There are no backups or restore procedure**, and the default database is an unencrypted SQLite file (§6.1 Backups, §6.5 encryption at rest). There is no IaC and no HTTPS proxy config.
5. **Offline and buffering requirements are not built** (CAM-08, §6.1 Offline tolerance, AC-12). There is no edge outbox and no offline queue for tablet taps. WhatsApp sends give up after about 2.5 min (3 attempts), so a long internet outage turns ready messages into failures that need a manual Resend.
6. **Camera health alerts reach only the owner, and only in the app** (CAM-07, AC-11). Counter and bay screens have no alert banner and nothing is pushed to the owner's phone. RTSP stream workers do not restart after a server restart.
7. **Override identity on a shared tablet** (AC-5, ADM-03, blueprint D19). Audit rows record the logged-in account, not the person, and no personal PIN exists.
8. **Retention is only partly enforced** (§6.5). Plate text of unregistered reads is never deleted, and the 3-year inactive-customer rule (`retention.inactive_customer_years`) is unused.
9. **The new-customer flow differs from §4.2.** No welcome/check-in message is sent after a late registration. The board does not show the visit count (§4.3).
10. **KPI correctness is untested** (DSH-02, AC-10). No test checks KPI values against a known dataset.
11. **Smaller functional gaps:**
    - CAM-06 bay occupancy is not implemented.
    - VIS-06 merge is only reachable from review suggestions.
    - DSH-05 exports cover only visits and bills.
    - NOT-08 daily summary is not implemented.
    - D21 auto-reply is not implemented.
    - ONVIF and OTP are not implemented.
12. **Test coverage holes for implemented features:**
    - Vehicle transfer (CUS-04), merge (VIS-06), overstay (VIS-08), camera health (CAM-07), retention, signed webhooks (NOT-03) and the D20 owner override have no tests.
    - `test_mock_failure_suffix_records_failure` does not strictly assert the 3-attempt limit.

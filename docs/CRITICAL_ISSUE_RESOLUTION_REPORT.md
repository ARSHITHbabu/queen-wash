# Critical issue resolution report

Resolution of the critical and high-priority issues found in the vehicle-category and ANPR
capability audit (`docs/evaluation/VEHICLE_CATEGORY_AND_ANPR_CAPABILITY_AUDIT.md`).

| | |
|---|---|
| Branch | `critical-fixes` (created from `audit-improvements`; baseline tag `baseline-pre-audit`) |
| State | **All changes are uncommitted and nothing was pushed**, at the owner's request |
| Benchmarks | `docs/evaluation/POST_FIX_BENCHMARK_RESULTS.md` |
| Related | `WASH_BAY_WORKFLOW_AND_CONCURRENCY.md`, `AI_RESEARCH_DEPENDENCIES.md` |

Status vocabulary:
- **RESOLVED AND VERIFIED**: fixed, with automated tests or measurements that pass.
- **IMPROVED AND VERIFIED**: better and measured, but not fully solved.
- **MITIGATED THROUGH SAFE FALLBACK**: the root cause remains, and the app now degrades to manual confirmation instead of a wrong outcome.
- **IMPLEMENTED BUT NOT FULLY VERIFIED**: code is in place, but there is no measurement on real conditions.
- **PENDING AI RESEARCH**, **BLOCKED BY SITE FOOTAGE**, **BLOCKED BY EXTERNAL INTEGRATION**: outside what this code change can close.

## 1. Issue resolution matrix

### Critical

| # | Issue | Root cause | What changed | Evidence | Status |
|---|---|---|---|---|---|
| C1 | **Vehicle classification affects billing.** Autos and vans were detected as LORRY and would be priced as lorries. | The COCO detector has no auto, van or pickup class, and the detector's type was written straight into `visit.vehicle_type`, which set the price. | A category model with a separate raw AI class, AI type, AI confidence, suggested and confirmed category, status (CONFIRMED / SUGGESTED / UNKNOWN), source (VEHICLE_RECORD / STAFF / AI), and who confirmed it and when. AI output is only ever a **suggestion**. | `test_ai_truck_is_only_a_suggestion_and_blocks_billing`; capability set: classification unchanged (0/3 autos, 0/14 LCVs), now harmless | **MITIGATED THROUGH SAFE FALLBACK** (classifier: PENDING AI RESEARCH, R1/R2) |
| C2 | **Wrong commercial prices.** | Price came from the AI type; an unknown type fell back to the OTHER price. | Bills cannot be created while the category is unconfirmed (`409 vehicle_type_unconfirmed`). The draft shows "price pending" with the reason; staff confirm in the same step (`confirm_vehicle_type`). OTHER is never substituted. An unpaid bill is repriced when the category changes. A paid bill is never edited: changing the category after payment needs the owner and a reason. Price overrides still need a note, and discounts above the limit need the owner. | `test_unknown_category_never_silently_billed_as_other`, `test_billing_every_confirmed_category` (all 7 categories), `test_confirmation_propagates_…_reprices_unpaid_bill`, `test_paid_bill_category_change_needs_owner…` | **RESOLVED AND VERIFIED** |
| C3 | **Duplicate or false visits.** KURTC video: 3 visits for 2 buses, one from plate-only text "1175". | Plate-only text with no valid plate and no vehicle created a low-confidence visit; fragments of one vehicle created separate visits. | Plate-only invalid text now produces a `PLATE_ONLY_READ` review item, not a visit. Text that fails validation but comes with a detected vehicle still creates a reviewable visit, so no vehicle is lost. The tracker skips "plate-only text without a valid plate or a vehicle". | KURTC re-run: **2 visits for 2 buses**, no "1175" visit; `test_plate_only_invalid_text_creates_no_visit`, `test_invalid_text_with_a_vehicle_still_creates_reviewable_visit` | **RESOLVED AND VERIFIED** (on the available video) |
| C4 | **Vehicle type lost when a duplicate event is suppressed.** | Debounce dropped the later event, which carried the BUS type, entirely. | Duplicate and "already checked in" events **enrich** the visit. They can add a category suggestion (higher confidence only), a missing snapshot or a missing crop. They never touch staff-confirmed data, corrected plates, customer links or bills. Every enrichment is audited (`visit.category_suggested`) and shown in the event outcome. | KURTC: `duplicate … ; visit enriched: category suggestion BUS`; `test_duplicate_event_enriches_missing_category_bus_video_regression`, `test_enrichment_never_overrides_staff_confirmation` | **RESOLVED AND VERIFIED** |
| C5 | **Vehicle-to-plate association.** | Only "plate box ≥ 70 % inside vehicle box" counted. Plates on the edge of large vehicles stayed plate-only and started their own tracks. | Second pass: a plate whose centre lies in the slightly expanded box of **exactly one** plate-less vehicle is attached ("near"). In video, a plate-only observation joins the single live vehicle track whose predicted box contains it ("track"). If more than one vehicle is plausible, the plate is marked ambiguous and **not attached**. | `test_association.py` (7 tests); KURTC still shows plate-only fragments (geometry of that camera angle) | **IMPLEMENTED BUT NOT FULLY VERIFIED** on real CCTV (R6) |
| C6 | **Bay occupancy and lifecycle.** | No capacity model; a camera event could move any vehicle into any bay; no Bay 1 done / waiting state; bay timing was not stored per bay. | Capacity per bay (setting), atomic bay guard, no eviction, `BAY_CONFLICT` flag and review, "Bay 1 done / waiting to transfer", per-bay timestamps (first wins), camera never moves backwards, occupancy endpoint and board strip. | `test_bays.py` scenarios A–J and extras (16 tests); demo J now checks that a start into an occupied bay is refused | **RESOLVED AND VERIFIED** (logical occupancy; physical accuracy BLOCKED BY SITE FOOTAGE) |
| C7 | **Concurrency.** | Possible double visit or double bill under simultaneous events. | Existing unique indexes are kept (one open visit per plate, one active bill per visit, unique event uid, unique notification key). Recognition processing now runs in a savepoint and re-processes on `IntegrityError`. The bay check and the move happen in one write transaction. | `test_scenario_e_…threads` (4 threads), `test_concurrent_bill_creation_yields_one_bill`, `test_same_event_uid_is_idempotent` | **RESOLVED AND VERIFIED** (SQLite, single process) |

### High priority

| # | Issue | What changed | Evidence | Status |
|---|---|---|---|---|
| H1 | OCR selection picked a lone confident read over agreeing reads | Agreement-based selection (`ocr_selection.py`). Readings are grouped by plate text and ranked by: valid format, completeness, distinct engines, reading count, then confidence. Original and enhanced passes of one crop count as **one** engine. Raw candidates and the selection reason are kept and shown in review. | Test split n = 487: exact 44.97 → **46.61 %**, character 65.1 → **67.1 %**, wrong accepts 0 → 0; 10 reads fixed, 0 broken; audit cases commons:4 and commons:31 are regression tests | **IMPROVED AND VERIFIED** |
| H2 | Two-line plates | Completeness ranking prefers full readings over truncated ones. No new two-line reader. | Indirect (H1) | **PENDING AI RESEARCH** (R4) |
| H3 | Government / series-less formats (KL 15 9914) | Plate grammar reports `registration_form` (STANDARD / SERIES_LESS / BH / TEMPORARY / …) with an accurate reason. Characters are never substituted. Optional auto-accept only for an exactly registered plate with no lookalike; **off by default**. | 5 plate-grammar tests | **RESOLVED AND VERIFIED** (grammar); acceptance **MITIGATED THROUGH SAFE FALLBACK** (R5) |
| H4 | Low auto-accept rate (4.1 %) | Not loosened: no evidence supports a lower bar. Review is faster instead (H8). | 0 wrong accepts on 847 public images | **PENDING AI RESEARCH** (R3) |
| H5 | Fragmented bus and lorry tracks | Track anchoring (C5) plus enrichment (C4) plus debounce | KURTC: fragments still occur but create no extra visits | **MITIGATED THROUGH SAFE FALLBACK** (R6) |
| H6 | Multi-vehicle frames | Ambiguous plates are left unattached rather than guessed; one event per vehicle track | `test_association.py`; demo B (multi-vehicle images) and demo C (one event per vehicle in video) pass | **IMPROVED AND VERIFIED** |
| H7 | Partial vehicles and plate-only observations | See C3 | as C3 | **RESOLVED AND VERIFIED** |
| H8 | Manual review efficiency | Review shows ranked alternatives and why one was chosen; plate **and category** confirmed in one step; new review kinds *Bay conflict* (acknowledge) and *Plate text without a vehicle*. The visit page has a category card that shows the camera class, the suggestion and the confirmed value separately. | Browser tests (see benchmark results) | **IMPLEMENTED BUT NOT FULLY VERIFIED** (no timed operator study) |
| H9 | Confidence calibration | Thresholds unchanged and conservative | Calibration split n = 360 | **BLOCKED BY SITE FOOTAGE** (R7) |
| H10 | Camera / stream reliability | Tracks still open when a stream drops are emitted instead of discarded; reconnect backoff 5 s doubling up to 60 s, reset on frames; uids are unique per connection; the status message shows the retry time | Code review only; no automated disconnect test | **IMPLEMENTED BUT NOT FULLY VERIFIED** |
| H11 | Missing and out-of-order lifecycle events | Camera evidence never moves a visit backwards; late events never reopen a finished visit; missing steps flagged (`MISSING_STEP` / `SKIPPED_BAY`) and never invented | Scenarios C, D, J | **RESOLVED AND VERIFIED** |
| H12 | Restart recovery | Occupancy derived from the database; open tracks flushed on stream drop | Scenario G; demo K (real server restart) | **RESOLVED AND VERIFIED** |
| H13 | Notification deduplication | READY only on wash completion (after Bay 2), never after Bay 1 alone; one per visit and generation (unique `dedup_key`); messages never state an unconfirmed vehicle type ("your vehicle" instead of a guessed "your lorry") | `test_ready_notification_only_after_full_wash_and_once`, `test_customer_message_never_states_an_unconfirmed_type` | **RESOLVED AND VERIFIED** |
| H14 | Real WhatsApp delivery | Unchanged (mock provider) | – | **BLOCKED BY EXTERNAL INTEGRATION** |

## 2. Vehicle category model

| Field | Meaning |
|---|---|
| `ai_vehicle_class` | Raw detector class, e.g. `truck` (also stored per event as `recognition_events.vehicle_class`) |
| `ai_vehicle_type`, `ai_vehicle_confidence` | Business category the detector class maps to, with confidence |
| `vehicle_type` | Current category used by the workflow (suggested or confirmed) |
| `vehicle_type_status` | `CONFIRMED`, `SUGGESTED` or `UNKNOWN` |
| `vehicle_type_source` | `VEHICLE_RECORD` (registered vehicle), `STAFF`, or `AI` |
| `vehicle_type_confirmed_by`, `vehicle_type_confirmed_at` | Who confirmed it, and when |
| `vehicles.vehicle_type` | The registered vehicle's category: the source of truth for returning vehicles |

**Precedence:** registered vehicle record > staff > AI suggestion > unknown.

- AI can only replace an earlier AI suggestion, and only with higher confidence.
- AI never replaces a confirmed category.
- Confirming a category, through the visit page, the bill dialog or the review queue, does all of the following:
  1. updates the vehicle record (when there is one);
  2. updates that vehicle's other open visits;
  3. reprices an unpaid bill.

  Each step is audited.
- Analytics count a category only when it is confirmed; AI suggestions are shown as UNCONFIRMED. The CSV export includes `vehicle_type_status`.
- The workflow is never blocked: washing, bay moves and READY all continue while the category is pending. Only bill creation waits.
- `vehicle_category.ai_auto_confirm_types` (default empty) lets the business auto-confirm specific AI types later, once site evaluation shows they are reliable.

## 3. Billing rules

| Rule | Where |
|---|---|
| No bill while the category is SUGGESTED or UNKNOWN (`billing.require_confirmed_vehicle_type`, default on) | `BillingService.create` |
| Staff confirm the category in the bill dialog; the price comes from the price list for the confirmed type | `confirm_vehicle_type`; UI category selector re-prices the line |
| OTHER is never used as a fallback price | `draft` returns no BASE line for an unknown type |
| Changed price or any discount needs a note; large discounts need the owner (unchanged) | `_require_note_for_price_change` |
| Unpaid bill repriced on a category change (price-list lines only) | `VehicleCategoryService._reprice_unpaid` |
| Paid bill never modified; category change after payment needs the owner and a reason | `VehicleCategoryService.confirm` |
| One active bill per visit | partial unique index plus `Conflict bill_exists` |

## 4. Wash bays

See `WASH_BAY_WORKFLOW_AND_CONCURRENCY.md`.

## 5. Database changes

Migration `0002_category_bays_raw_class` is additive and non-destructive:
- **New columns on `visits`:** the category fields above, plus `bay1_entered_at`, `bay1_completed_at` and `bay2_completed_at`.
- **New column on `recognition_events`:** `vehicle_class`.
- **Backfill:**
  - visits linked to a vehicle become CONFIRMED / VEHICLE_RECORD;
  - staff-created visits with a type become CONFIRMED / STAFF;
  - other typed visits become SUGGESTED / AI;
  - bay timestamps are derived from the existing status times.
- **Downgrade:** provided.
- **Startup:** the migration runs automatically on startup, as before (it was exercised by every demo and browser-test server start).

## 6. API changes

| Endpoint | Change |
|---|---|
| `POST /visits/{id}/category` | New: confirm or correct the category (with an optional reason) |
| `POST /visits/{id}/bay-done` | New: Bay 1 work finished; the vehicle waits to transfer |
| `GET /bays/occupancy` | New: bays (capacity, occupants, free, over capacity), queue lists, conflicts, unconfirmed categories, plus a visits map; `logical: true` |
| `POST /visits/{id}/location` | New `force` (needs a reason) and `expected_version`; `409 bay_occupied` lists the occupants |
| `GET /visits/{id}/bill-draft` | Adds `price_pending`, `pending_reason`, category status and source, `ai_vehicle_class` and the price list |
| `POST /bills` | New `confirm_vehicle_type`; `409 vehicle_type_unconfirmed` |
| `PATCH /visits/{id}` | `vehicle_type` now goes through category confirmation (validated); optional `reason` |
| `POST /recognition/events` | Accepts `vehicle_class` |
| Visit objects | Include all new fields |

## 7. Security regression check

- **No new unauthenticated endpoints.** All new routes use the existing staff dependency; BAY-role masking is unchanged.
- **Same protections on mutations.** All new mutations go through the same CSRF header check and audit log.
- **No sensitive data added.** No secrets, customer data or private images were added to the repository. Annotated plate images from the evaluations are now listed in `.gitignore`.
- **Inputs validated.**
  - Category values are checked against the enum.
  - Bay capacity must be an integer from 1 to 10, with exact keys.
  - Force moves require a reason.
- The full backend suite, including the existing security and permission tests, passes.

## 8. Changed behaviour that users will notice

1. Camera-created visits for unregistered vehicles show *"Lorry? (AI suggestion)"*. Before billing, the bill shows **Price pending** until staff pick the category.
2. Starting a wash, or moving a vehicle into a full bay, is refused with an explanation. Staff can record it anyway with a reason; nobody is evicted.
3. Plate-only text that is not a valid plate goes to the review queue instead of creating a visit.
4. Analytics show unconfirmed categories as **UNCONFIRMED** instead of the AI guess.
5. WhatsApp messages say "your vehicle" when the category is not confirmed.

## 9. Tests changed

`test_retention_and_kpis.py::test_kpis_match_hand_computed_values` used vehicle type `"SUV"`. That is
not a business category and is now rejected by validation. The test now uses `"AUTO"`, with the
expected value `{"CAR": 2, "AUTO": 1}` and a comment explaining the change. No other existing test
was changed. No evaluation labels were changed.

## 10. What still needs real-world validation

See `AI_RESEARCH_DEPENDENCIES.md` and `KNOWN_LIMITATIONS.md`. In short:
- **Not yet measured on site.** Classification of autos, vans and LCVs, the auto-accept rate, two-line plates, track fragmentation on the site's own camera angles, and calibration all need site CCTV and the AI research track.
- **Not commercially ready.** The application is not ready for commercial production until:
  - site validation is done;
  - model licences are confirmed;
  - real WhatsApp delivery is integrated;
  - the production infrastructure is in place.

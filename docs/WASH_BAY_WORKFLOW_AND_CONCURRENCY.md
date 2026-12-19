# Wash bay workflow and concurrency

How a vehicle moves through the two sequential wash bays, how the system keeps bay occupancy correct
when several vehicles and cameras act at once, and what it does when the evidence is incomplete or
contradictory. Implemented on branch `critical-fixes`. Tested by `backend/tests/test_bays.py`
(scenarios A–J) and `backend/tests/test_critical_fixes.py`.

## 1. The physical flow

```
ARRIVAL ──► WAITING ──► BAY 1 ──► BAY 2 ──► WASH COMPLETED ──► READY ──► DELIVERED
 CAM-1                   CAM-2    CAM-2B     CAM-3                 (staff)
                      (Bay 1 entry) (Bay 1→2)  (Bay 2 exit)
```

- The bays are **in series**: every vehicle goes Bay 1 → Bay 2.
- The bays work **concurrently**: vehicle A can be in Bay 2 while vehicle B is in Bay 1.
- Capacity is set per bay in Settings with `workflow.bay_capacity` (default `{"BAY_1": 1, "BAY_2": 1}`, allowed range 1–10).
- **Waiting to transfer.** Bay 1 work can finish while Bay 2 is still busy. Staff press **Bay 1 done** (`POST /visits/{id}/bay-done`). The vehicle **stays in Bay 1**, still occupying it, and the board shows it as *waiting to transfer*.

## 2. Separate state dimensions

A visit no longer packs everything into one status. Each dimension is stored and shown separately:

| Dimension | Field(s) | Values |
|---|---|---|
| Lifecycle status | `status` | ARRIVED, WASH_STARTED, WASH_COMPLETED, READY_FOR_PICKUP, DELIVERED, CANCELLED |
| Physical location | `location` | WAITING_AREA, BAY_1, BAY_2, PICKUP_AREA, EXITED, UNKNOWN |
| Bay stage timestamps | `bay1_entered_at`, `bay1_completed_at`, `bay2_entered_at`, `bay2_completed_at` | first observation wins; source in the location history |
| Recognition | `needs_review`, flags | NEEDS_REVIEW, UNIDENTIFIED, … |
| Category | `vehicle_type`, `vehicle_type_status`, `vehicle_type_source`, `ai_vehicle_*` | CONFIRMED / SUGGESTED / UNKNOWN (see the critical issue report) |
| Billing | `bill.status` | none, UNPAID, PAID, CANCELLED |
| Notification | `notifications.status` + `dedup_key` | one READY message per visit and generation |
| Exceptions | flags | BAY_CONFLICT, MISSING_STEP, SKIPPED_BAY, LATE_EVENTS, … |

Every status and location change writes a history row with its source (CAMERA / STAFF / SYSTEM),
origin, time and reason. The visit timeline shows these rows.

## 3. Rules

1. **Never double-book a bay automatically.** If a camera reports vehicle B entering a full bay, B is *held* where it was:
   - B is not moved.
   - The occupant is not evicted.
   - Both visits get the `BAY_CONFLICT` flag.
   - A `BAY_CONFLICT` review item is created, with the occupant(s) listed.

   The event outcome reads `held: …`.
2. **Staff can record physical reality.** A staff move into a full bay is refused with `409 bay_occupied`. They can repeat it with `force: true` and a reason, for example "long bay holds two bikes":
   - The occupant is still not evicted.
   - Both vehicles are flagged.
   - Occupancy shows `over_capacity: true` until it is resolved.
   - Acknowledging the review item clears the flags.
3. **Camera evidence never moves a vehicle backwards.** A late or out-of-order camera event for an earlier point (e.g. a Bay 1 sighting after the vehicle reached Bay 2) is recorded but ignored: `ignored: vehicle is already at …`. Staff corrections may move a vehicle back; they are audited.
4. **Late events never reopen a finished visit.** After WASH_COMPLETED, READY or DELIVERED, a repeated Bay-2-exit sighting changes nothing:
   - within the debounce window it is recorded as a duplicate;
   - after the window it is recorded but does not change the status or send another message.
5. **Missing steps are flagged, not invented.**
   - A vehicle first seen in Bay 2 is moved there with `MISSING_STEP`; `bay1_entered_at` stays empty.
   - A wash completed from Bay 1 gets `SKIPPED_BAY` if `workflow.allow_bay_skip` is on, otherwise `MISSING_STEP`.
6. **Re-wash resets the bay stages.** An owner override back to WASH_STARTED clears the four bay timestamps, and the vehicle returns to Bay 1.
7. **READY only after the full wash, and only once.**
   - READY is sent on WASH_COMPLETED, after Bay 2, never after Bay 1 alone.
   - Notifications use a unique `dedup_key` (`visit:{id}:{code}:g{n}`), so duplicate completions cannot send a second message.
8. **Retroactive visits respect capacity.** A vehicle first seen at a bay camera with no entry sighting gets a visit. If that bay is full, the visit's location is `UNKNOWN` with `BAY_CONFLICT` instead of a second occupant.

## 4. Concurrency

| Risk | Protection | Verified by |
|---|---|---|
| Two cameras or workers write at once | SQLite WAL, one writer; write sessions start with `BEGIN IMMEDIATE`, so read-modify-write is serialised | `test_scenario_e_simultaneous_events_two_vehicles_threads` (4 threads, 2 vehicles → exactly 2 open visits) |
| Two visits for one plate | partial unique index: one open visit per plate; the recognition service retries on `IntegrityError` inside a savepoint | same test; `test_same_event_uid_is_idempotent` |
| Same event delivered twice (camera retry, reconnect) | `event_uid` unique; uids are prefixed per connection | `test_same_event_uid_is_idempotent` |
| Two bills for one visit | partial unique index: one active bill per visit | `test_concurrent_bill_creation_yields_one_bill` |
| Two READY messages | unique `dedup_key` | `test_ready_notification_only_after_full_wash_and_once` |
| Lost update from a stale screen | optional `expected_version` on status and location changes (409 on mismatch) | existing API tests |
| Bay check vs. move race | occupancy is checked inside the same write transaction (flush, then read, then move) | scenarios A, B, I |

Limits: this design is for **one server process with SQLite**. Moving to PostgreSQL with several
workers needs row locks on the bay (`SELECT … FOR UPDATE` is already in the query, but SQLite ignores
it) and a fresh concurrency test run against PostgreSQL. See `INFRASTRUCTURE_MIGRATION_PLAN.md`.

## 5. Restart recovery

Occupancy is **derived from visit rows**, not kept in memory. After a restart,
`GET /bays/occupancy` returns the same picture, and the next camera event continues the lifecycle
(scenario G; demo scenario K restarts a real server process).

When a stream drops, a camera worker now:
- emits any vehicle tracks still in progress (they used to be discarded);
- reconnects with a capped backoff: 5 s, doubling up to 60 s, reset once frames flow.

A vehicle seen again after reconnecting is caught by the recognition debounce, so it does not create
a second visit.

## 6. Scenarios tested (`backend/tests/test_bays.py`)

| # | Scenario | Result |
|---|---|---|
| A | Normal concurrent operation: A in Bay 2 while B is in Bay 1 | pass |
| B | Bay 2 occupied: the vehicle waits in Bay 1 ("waiting to transfer"), then moves when Bay 2 frees | pass |
| C | Duplicate bay events do not reset bay timestamps | pass |
| D | Missing Bay 1 event: moved to Bay 2 with `MISSING_STEP`, no invented Bay 1 time | pass |
| E | Simultaneous events for two vehicles in separate threads | pass |
| F | Manual correction keeps occupancy consistent and audited | pass |
| G | Restart: occupancy identical after an engine dispose and reconnect; work continues | pass |
| H | Mixed categories (bus + bike) progress independently; each billed at its confirmed price | pass |
| I | Two vehicles, one bay: held, both flagged, review item; staff force with a reason; no eviction | pass |
| J | Bay-1-only wash, both `allow_bay_skip` settings | pass (2 cases) |

Plus:
- capacity configurable (and validated);
- READY once and only after the full wash;
- re-wash reset;
- retroactive visit into a full bay;
- the `/bays/occupancy` API.

## 7. Operator interface

- **Live tracking board.** Shows a bay strip with:
  - Bay 1 and Bay 2: occupants, capacity, free / full / over capacity, and *waiting to transfer* marks;
  - counters for waiting, waiting to transfer, wash complete, ready, bay conflicts, location unknown, category unconfirmed, needs review and billing pending.
- **Visit page.** Has:
  - a **Bay 1 done** button;
  - a bay-full explanation, with a "Record move anyway" option that requires a reason.
- **Review queue.** Has a *Bay conflict* item with an *Acknowledge (positions checked)* action.

Occupancy is **logical**: it is derived from camera and staff events, not sensed. Its accuracy at the
site depends on camera placement and coverage, which can only be confirmed with the site's own CCTV
(see `KNOWN_LIMITATIONS.md`).

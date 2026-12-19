# Browser test results

Source of truth: `docs/evaluation/browser_results.json` (written by `scripts/browser_test.py`), screenshots in
`docs/evaluation/browser_screens/` (46 files). Everything below comes from the runs made on 2026-12-16 while the flows were being written. The final full run
(22:08 IST, after all audit changes, including the "Visit not found" page and the BAY today-only history) is the
headline result.

**Final run (22:08 IST): 146 passed, 0 failed, 1 not tested, out of 147 checks.** 0 unclassified console errors, 0
uncaught page errors, 0 failed requests. Classified noise: 35 allow-listed status messages, 17 requests aborted by
navigation, 4 expected during the deliberate server outage. The extra check compared with the 20:20 run is
`/visits/abc` showing "Visit not found" rather than a raw validation error.

## Post-fix run (2026-12-19, branch `critical-fixes`)

**146 passed / 0 failed / 1 not tested (147)**, with 0 console errors, page errors or failed requests.

The first post-fix run failed one flow. After registration, the visit page's bill section showed a
stale "price pending" draft, and *Create bill* was disabled. The fix was to refresh the bill draft on
any visit change; the full suite was then re-run. Details are in
evaluation/POST_FIX_BENCHMARK_RESULTS.md §5.

## Method

- `scripts/browser_test.py` starts a real server (`Server` from `scripts/run_demos.py`): uvicorn on port 8030, a fresh
  SQLite data folder `demo_data/browser`, the real ANPR models on CPU, the scheduler running every 1 s, and the
  **mock** WhatsApp provider. The frontend is the production build in `frontend/dist`, served by the backend.
- Playwright 1.65.3 (Python, sync API) drives the installed Microsoft Edge (`channel="msedge"`, headless),
  **version 159.0.4402.55**. No browser was downloaded.
- Each flow uses its own browser context and signs in through the login form as OWNER, COUNTER or BAY. Setup that a
  camera or another user would do (camera events, a second client's status change) goes through the HTTP API:
  `POST /api/v1/ingest/events` with a CAM-1 device key, or the staff API. All assertions are made on the rendered UI.
- Test media: `sample_media/images/kl_plate_crop_kodungallur.jpg` (manifest plate KL47F7878) and the synthetic clip
  `sample_media/demo_videos/single_car_TS02EH8889.webm`. Phone numbers are synthetic.
- Noise classification (in `attach()` / `Run.finalize()`):
  - A console message "Failed to load resource: … status of N" counts as expected only if a response with status N
    was allow-listed in that test. Examples: 401 from `/auth/me` before login, 403 when probing forbidden pages,
    422 when submitting invalid forms on purpose, 404 for not-found routes. Any other such message counts as a
    console error.
  - `net::ERR_ABORTED` is counted as `aborted_by_navigation` only if a main-frame navigation or page close happened
    within 3 s of it. Otherwise it counts as a failed request.
  - Failed requests and console errors logged while the test has deliberately stopped the server are recorded
    separately as `expected_during_outage`.

## Results per flow (final run)

| # | Flow | Result | Evidence |
|---|------|--------|----------|
| — | Login (wrong password, then success) | 3/3 pass | Shows "Incorrect login or password" and stays on /login |
| — | All pages render: owner 13, counter 9, bay 5 | 30/30 pass | Screenshots `owner_*`, `counter_*`, `bay_*` |
| — | Role restrictions (counter, bay) | 9/9 pass | Forbidden routes redirect to the role's home page |
| — | Static assets | 1/1 pass | `/favicon.svg` returns 200 `image/svg+xml` (file exists in `frontend/public` and `dist`) |
| 11a | Empty, loading and error states | 6/6 pass | Empty review queue shows "Nothing to review"; the empty board has 4× "No vehicles"; a held `/visits/board` request shows the "Loading…" spinner; an injected 500 shows the error message while the page frame stays rendered |
| 1a | Recognition: image upload | 7/7 pass | Job COMPLETED; plate read `KL47F7878` (matches the manifest); boxes are drawn **server-side** into the "annotated" image (no DOM overlay): 1491 of 152 800 sampled pixels strongly differ from the original; plate-crop thumbnail rendered; UI plate count matches the API |
| 1b | Recognition: video upload with progress | 7 pass, 1 not tested | Frame counter seen live: 0→1→5→8→…→24, never decreasing; COMPLETED; 28 frames analysed; track plate `TS02EH8889` (matches the manifest). The upload (XHR) progress bar was **not tested** because a 2 MB upload to localhost finishes too fast to observe |
| 2 | Live updates (WebSocket) | 5/5 pass | A camera event shows on the open board after 0.3–0.4 s with no reload (window marker kept); `visit.created` WS message received; a status change made by another client moves the card to "Washing" |
| 3 | Review queue | 8/8 pass | An ingested read with confidence 0.45 gets NEEDS_REVIEW. The card shows the confidence and a pre-filled plate. After "Confirm plate" the card leaves the queue (Open 1 → 0) and appears under Resolved; the visit no longer needs review |
| 4 | Visit detail → notifications | 18/18 pass | Register customer with consent; the consent notice is shown; an invalid phone shows "Enter a valid Indian mobile number…". Status changed to Wash complete through the dialog; the system moved it to Ready at once (`workflow.ready_delay_minutes` default 0). Bill QW/2026-27/000001 for ₹400 created → Paid (CASH) → Delivered. The receipt page shows Paid. The visit page shows "Mock provider – nothing is really sent". Messages read "SIMULATED DELIVERED" (Ready + Receipt). The Notifications page shows the "Simulation mode … no messages are actually sent" notice and SIMULATED badges |
| 5 | Customers & vehicles | 8/8 pass | An invalid phone gives a visible error and the dialog stays open; the customer is created. An invalid plate gives live feedback ("does not match any supported Indian plate format") and the server rejects it; the vehicle KL 07 DD 5678 is then registered and listed on the customer and on Vehicles |
| 6 | Settings + analytics | 8/8 pass | An out-of-range value shows an inline error and disables Save; 120 → 777 is saved and still there after a reload (then restored). Analytics: Arrivals 2, Revenue ₹400, 6 recharts SVGs, simulated notifications labelled |
| 7 | BAY data minimisation | 7/7 pass | The visit is linked to a registered customer. BAY sees `+91******5501` and never the full number in the page text or in any JSON API response it received. Bill and WhatsApp sections are hidden. The customer **name** is visible to BAY; by design `serialize.phone_for` masks only the phone |
| 8 | Mobile 390×844 | 9/9 pass | No horizontal overflow (scrollWidth 390 = innerWidth) on login, board, visit history and visit detail. Navigation works through the "Open menu" drawer, which closes after navigating. "Change status" button and dialog fit the screen |
| 9 | Session expiry | 6/6 pass | After the `qw_session` cookie is deleted, client-side navigation goes to /login; 0 API calls in the next 5 s (no loop). Sign-in works again. A deep link without a session goes to /login |
| 11b | Not-found routes | 7/7 pass | /visits, /customers, /vehicles, /billing, /recognition/jobs with id 999999 show "… not found". An unknown route redirects to /dashboard. /visits/abc shows an error box (see limitations) |
| 10 | Reconnection | 7/7 pass | After `srv.stop()` the header shows "Offline – retrying", the board stays rendered and no page errors occur. After `srv.start()` (4.4 s, same data folder) the header shows "Live" again with no reload and no new login, and a new camera event appears live |

## Bugs found and fixed

No application bug was found that needed a code change. Every failure in the intermediate runs was traced to the
test itself, and the test was corrected without weakening any assertion:

- `innerText` applies CSS `uppercase`. The test now waits for the consent notice text and matches case-insensitively.
- "Resolved" is a `role=tab`, not a button.
- With `workflow.ready_delay_minutes` = 0 (the default) the system moves Wash complete straight to Ready. This was
  confirmed in `visit_status_events`: SYSTEM, reason "ready delay 0 min". The test now accepts either state and
  records which one happened.
- `ZZ12` is a valid manual "OTHER" plate (4–12 alphanumerics, `domain/plates.py`). The negative test now uses a
  14-character string.
- The test printed results through the Windows cp1252 console, which broke on non-ASCII characters (₹, emoji). It
  now writes UTF-8.

## Remaining console and network messages (final run)

- Unclassified console errors: none. Uncaught page errors: none. Failed requests: none.
- 37 expected console messages: 401 from `/auth/me` before each login, 403 from forbidden-page probes, 422 from
  deliberate invalid input, 404 from not-found routes.
- 20 `aborted_by_navigation`: `/api/v1/visits/board`, `/api/v1/review/count`, `/favicon.svg` and the video
  `/api/v1/media/4`, each cancelled by a following `page.goto`. `favicon.svg` exists and returns 200, so these are
  not 404s.
- 4 `expected_during_outage`: WebSocket `ERR_CONNECTION_REFUSED` console messages while the server was deliberately
  stopped.
- Server log: during these runs the only ERROR lines are asyncio `_call_connection_lost` / `WinError 10054`.
  These come from the Windows Proactor event loop when the browser drops a connection; they are not application
  errors. The "database is locked" tracebacks in the same log file are from 19:49, before the SQLite locking fix,
  and are not from these runs.

## Findings not fixed (low severity)

- `/visits/abc` (non-numeric id) shows the raw validation text "Input should be a valid integer, unable to parse
  string as an integer" instead of "Visit not found". The page is not blank.
- Accessibility: `Field` (`frontend/src/components/ui.tsx`) wraps hints, errors and the plate-input suggestions
  inside the `<label>`. The accessible name of the input therefore changes as validation text appears; for example
  the input labelled "Plate" is no longer found by its exact label once feedback is shown. This does not affect
  function.
- The previous `browser_results.json` (before this work) recorded one intermittent failure: "wrong password shows
  an error message", together with an aborted `POST /auth/login`. It passed in all four runs today and was not
  reproduced.

## Limitations and what was NOT tested

- The upload (XHR) progress bar during file transfer was not tested (see flow 1b).
- Only headless Edge (Chromium) was tested. Firefox, Safari and real phones were not. "Mobile" means a 390×844
  viewport with touch emulation.
- Uploads go through the file input; drag-and-drop was not tested.
- Session expiry was simulated by deleting the cookie, not by the server-side session timeout. When the WebSocket
  gets close code 4401 with no API call afterwards, the client stays "Offline" and does not log out. This was not
  exercised.
- Live updates were tested on the board and, indirectly, on the job page. Other pages rely on the same WS
  invalidation code but were not checked one by one.
- Not covered: the change-password dialog; Sources/camera stream start and stop; bill cancellation; notification
  resend; simulate-inbound (STOP); customer export and anonymise; Settings tabs other than General; the System health
  page beyond rendering.
- Each run starts from a fresh database. Behaviour with large data sets (pagination, slow queries) was not tested.
- WhatsApp delivery is simulated: "SIMULATED DELIVERED" is the mock provider's status, not a real delivery.
